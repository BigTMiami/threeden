import Foundation
import Observation

/// The Home tab, after the web Dashboard: what needs you (events to answer,
/// people asking to join, your own requests) and what's coming up for you,
/// from GET /me/home; your groups too, for + and the Members links.
@MainActor
@Observable
final class HomeModel {
    private(set) var toAnswer: [Event] = []
    private(set) var comingUp: [Event] = []
    private(set) var joinRequests: [Components.Schemas.JoinRequestsWaiting] = []
    private(set) var myRequests: [SpaceBrief] = []
    private(set) var spaces: [Space] = []
    /// Open tasks that are yours, from every group and your own list (Cycle 11).
    private(set) var myTasks: [HomeTask] = []
    /// Group tasks nobody is on, due soon or just added: "Take it".
    private(set) var tasksToTake: [HomeTask] = []
    private(set) var error: String?
    private(set) var loaded = false
    /// Why the last answer didn't go through, and for which event.
    private(set) var refused: (eventID: String, message: String)?
    private(set) var sending: Set<String> = []
    /// Answered on Home this time: they stay under For you, with the answer
    /// filled in, until you leave the tab (as on the web).
    private(set) var answeredHere: Set<String> = []

    let api: EventsAPI
    /// Your account id: "You're hosting", and your place on a waitlist.
    let meID: String
    let onError: @MainActor (APIError) -> Void

    /// Uploads a new event's cover photo (Cycle 18).
    let covers: CoverModel

    init(api: EventsAPI, meID: String = "", covers: CoverModel? = nil,
         onError: @escaping @MainActor (APIError) -> Void = { _ in }) {
        self.api = api
        self.meID = meID.lowercased()
        self.covers = covers ?? CoverModel(api: api)
        self.onError = onError
    }

    /// Everything again. `keepingAnswers` (a live update, Cycle 10): what you
    /// answered here stays under For you, as it would until you leave the tab.
    func load(keepingAnswers: Bool = false) async {
        let kept = keepingAnswers ? toAnswer.filter { answeredHere.contains($0.id) } : []
        do {
            async let home = api.home()
            async let spaces = api.mySpaces()
            let (now, groups) = try await (home, spaces)
            toAnswer = now.toAnswer
            comingUp = now.comingUp
            joinRequests = now.joinRequests
            myRequests = now.myRequests
            myTasks = now.myTasks ?? []
            tasksToTake = now.tasksToTake ?? []
            self.spaces = groups
            if keepingAnswers {
                for event in kept where !toAnswer.contains(where: { $0.id == event.id }) {
                    toAnswer.append(now.comingUp.first { $0.id == event.id } ?? event)
                }
                toAnswer.sort { ($0.startsAt, $0.title) < ($1.startsAt, $1.title) }
            } else {
                answeredHere = []
            }
            error = nil
        } catch let error as APIError {
            onError(error)
            self.error = error.localizedDescription
        } catch {
            self.error = error.localizedDescription
        }
        loaded = true
    }

    /// Coming up, without what's still under For you.
    var comingUpShown: [Event] {
        let above = Set(toAnswer.map(\.id))
        return comingUp.filter { !above.contains($0.id) }
    }

    /// For you's rows: events, join requests, and your requests.
    var forYouCount: Int { toAnswer.count + joinRequests.count + myRequests.count + tasksToTake.count }

    // MARK: Tasks

    /// Tick off one of your tasks. It leaves the list (a repeating one stays,
    /// with its next due date).
    func tick(_ item: HomeTask) async {
        do {
            let saved = try await api.tick(item.task.id, done: true)
            myTasks.removeAll { $0.task.id == saved.id }
            if !saved.done {
                var kept = item
                kept.task = saved
                myTasks.append(kept)
            }
        } catch {
            onError(error)
            self.error = error.localizedDescription
        }
    }

    /// "Take it": the task moves from For you to Your tasks.
    func take(_ item: HomeTask) async {
        do {
            var mine = item
            mine.task = try await api.answerTask(item.task.id, yes: true)
            tasksToTake.removeAll { $0.task.id == item.task.id }
            myTasks.append(mine)
        } catch {
            onError(error)
            self.error = error.localizedDescription
        }
    }

    /// Groups where you may add events, for "New event in…".
    var creatable: [Space] { spaces.filter(\.allowed.createEvents) }

    /// The full group, for its Members screen.
    func space(_ id: String) -> Space? { spaces.first { $0.id == id } }

    /// As on the event page: shown at once, put back if the server says no.
    func answer(_ event: Event, _ answer: Answer) async {
        guard !sending.contains(event.id) else { return }
        let next: Answer? = event.myAnswer == answer ? nil : answer
        replace(event.answered(next))
        answeredHere.insert(event.id)
        refused = nil
        sending.insert(event.id)
        defer { sending.remove(event.id) }
        do {
            replace(try await api.answer(event.id, next, version: event.version))
        } catch {
            replace(event)
            refused = (event.id, error.localizedDescription)
            onError(error)
            if case .http(409, _) = error, let now = try? await api.event(event.id) { replace(now) }
        }
    }

    /// Leaving Home: what you answered moves to Coming up (or drops off, if
    /// you can't go or took your answer back).
    func settle() {
        guard !answeredHere.isEmpty else { return }
        let answered = toAnswer.filter { answeredHere.contains($0.id) }
        toAnswer.removeAll { answeredHere.contains($0.id) }
        for event in answered where [.going, .maybe, .waitlist].contains(event.myAnswer) {
            put(event, in: &comingUp)
        }
        answeredHere = []
    }

    /// After answering, editing, or Undo on the event's page: show it here too.
    func replace(_ event: Event) {
        var found = false
        if let index = toAnswer.firstIndex(where: { $0.id == event.id }) {
            toAnswer[index] = event
            found = true
        }
        if let index = comingUp.firstIndex(where: { $0.id == event.id }) {
            comingUp[index] = event
            found = true
        }
        if !found { put(event, in: &comingUp) }  // Undo after a delete
    }

    /// Deleted on its page.
    func remove(_ eventID: String) {
        toAnswer.removeAll { $0.id == eventID }
        comingUp.removeAll { $0.id == eventID }
    }

    /// New event: returns why not, or nil when it's made (you host it, so it's coming up).
    func create(_ draft: EventDraft, in spaceID: String) async -> String? {
        let (ready, photoProblem) = await covers.prepare(draft, in: spaceID)
        do {
            put(try await api.create(ready.newEvent(), in: spaceID), in: &comingUp)
            error = photoProblem
            return nil
        } catch {
            onError(error)
            return error.localizedDescription
        }
    }

    private func put(_ event: Event, in list: inout [Event]) {
        list.removeAll { $0.id == event.id }
        list.append(event)
        list.sort { ($0.startsAt, $0.title) < ($1.startsAt, $1.title) }
    }

    /// Why it's in Coming up: "You're hosting", "You're going", "On the waitlist · #2", …
    func role(of event: Event) -> String {
        let mine = event.host.map { $0.id.lowercased() == meID } ?? false
        if !event.isEvent { return mine ? "You added it" : "" }
        if mine || event.cohosts.contains(where: { $0.id.lowercased() == meID }) { return "You’re hosting" }
        switch event.myAnswer {
        case .going: return "You’re going"
        case .maybe: return "Maybe"
        case .waitlist: return event.waitlistPlace(of: meID).map { "On the waitlist · #\($0)" } ?? "On the waitlist"
        case .no: return "Can’t go"
        case nil: return "Invited"
        }
    }
}
