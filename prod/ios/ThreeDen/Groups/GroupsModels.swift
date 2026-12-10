import Foundation
import Observation

/// Your groups (the Groups tab).
@MainActor
@Observable
final class GroupsModel {
    private(set) var spaces: [Space] = []
    /// Groups you've been invited to (Cycle 17), newest first.
    private(set) var invitations: [MyInvitation] = []
    private(set) var error: String?
    private(set) var loaded = false
    /// Saying yes or no to an invitation.
    private(set) var answering = false

    /// An invite code from a threeden://join/… link, for the tab to open.
    var pendingCode: String?
    /// A group to open (the one a new account joined as it was made).
    var pendingOpen: String?

    let api: EventsAPI
    /// Your account id, for the Members screen.
    let meID: String
    /// Called with any error, so a 401 can sign out (SessionModel.handle).
    let onError: @MainActor (APIError) -> Void

    /// Each group's cover photo, downloaded once (Cycle 17).
    let covers: CoverModel

    init(api: EventsAPI, meID: String = "", onError: @escaping @MainActor (APIError) -> Void = { _ in }) {
        self.api = api
        self.meID = meID.lowercased()
        self.onError = onError
        self.covers = CoverModel(api: api)
    }

    func load() async {
        do {
            spaces = try await api.mySpaces()
            error = nil
        } catch {
            onError(error)
            self.error = error.localizedDescription
        }
        // An older server has no invitations: the list just stays empty.
        if let invitations = try? await api.myInvitations() { self.invitations = invitations }
        loaded = true
    }

    /// Say yes (you're in the group: it's returned) or no to an invitation.
    func answer(_ invitation: MyInvitation, yes: Bool) async -> Space? {
        answering = true
        defer { answering = false }
        do {
            var joined: Space?
            if yes {
                joined = try await api.acceptInvitation(to: invitation.space.id)
            } else {
                try await api.declineInvitation(to: invitation.space.id)
            }
            error = nil
            await load()
            return joined
        } catch {
            onError(error)
            self.error = error.localizedDescription
            await load()
            return nil
        }
    }

    /// "Maya invited you · 4 members"
    nonisolated static func invitationLine(_ invitation: MyInvitation) -> String {
        let members = invitation.memberCount == 1 ? "1 member" : "\(invitation.memberCount) members"
        guard let by = invitation.invitedBy else { return members }
        return "\(by.name) invited you · \(members)"
    }
}

/// One group's upcoming events and calendar entries, by day.
@MainActor
@Observable
final class GroupEventsModel {
    struct Day: Identifiable {
        let id: String  // "2026-11-30"
        let date: Date  // its first event's start, for the heading
        let zone: TimeZone
        var events: [Event]
    }

    let space: Space
    private(set) var events: [Event] = []
    private(set) var error: String?
    private(set) var loaded = false

    private let api: EventsAPI
    private let onError: @MainActor (APIError) -> Void
    /// Uploads a new event's cover photo (Cycle 18).
    private let covers: CoverModel

    init(space: Space, api: EventsAPI, covers: CoverModel? = nil, onError: @escaping @MainActor (APIError) -> Void = { _ in }) {
        self.space = space
        self.api = api
        self.covers = covers ?? CoverModel(api: api)
        self.onError = onError
    }

    func load() async {
        do {
            events = try await api.events(in: space.id)
            error = nil
        } catch {
            onError(error)
            self.error = error.localizedDescription
        }
        loaded = true
    }

    /// After answering or editing on the event's page: show it here too
    /// (back in its place, if Undo brought it back).
    func replace(_ event: Event) {
        if let index = events.firstIndex(where: { $0.id == event.id }) {
            events[index] = event
        } else {
            events.append(event)
        }
        events.sort { ($0.startsAt, $0.title) < ($1.startsAt, $1.title) }
    }

    /// Deleted on its page.
    func remove(_ eventID: String) {
        events.removeAll { $0.id == eventID }
    }

    /// May you add events here? (The group's createEvents permission.)
    var canCreate: Bool { space.allowed.createEvents }

    /// New event: returns why not, or nil when it's made. A cover photo that
    /// doesn't go doesn't stop it: `error` then says so.
    func create(_ draft: EventDraft) async -> String? {
        let (ready, photoProblem) = await covers.prepare(draft, in: space.id)
        do {
            replace(try await api.create(ready.newEvent(), in: space.id))
            error = photoProblem
            return nil
        } catch {
            onError(error)
            return error.localizedDescription
        }
    }

    /// The events grouped by the day they start (where they happen), soonest first.
    var days: [Day] { Self.days(of: events) }

    static func days(of events: [Event]) -> [Day] {
        var days: [Day] = []
        for event in events {
            let d = event.day
            let id = String(format: "%04d-%02d-%02d", d.year ?? 0, d.month ?? 0, d.day ?? 0)
            if let last = days.indices.last, days[last].id == id {
                days[last].events.append(event)
            } else {
                days.append(Day(id: id, date: event.startsAt, zone: event.zone, events: [event]))
            }
        }
        return days
    }
}

/// One event's page: its details, the RSVP buttons, and who's going; Edit,
/// Delete (and Undo), and the choice when someone else changed it meanwhile.
@MainActor
@Observable
final class EventModel {
    /// Someone else saved (or deleted) the event while you were editing.
    struct Conflict: Identifiable {
        let id = UUID()
        /// "Maya"
        let who: String
        /// Deleted meanwhile: put it back with your changes, or leave it.
        let deleted: Bool
        /// The fields you both changed, differently: (label, theirs, yours).
        let rows: [(label: String, theirs: String, mine: String)]
        fileprivate let mine: EventDraft
        fileprivate let yourFields: [EventDraft.Field]
        fileprivate let clashing: [EventDraft.Field]
        fileprivate let theirs: Event

        /// "Name: Maya’s “Potluck”, yours “Dinner”."
        var message: String {
            if deleted { return "It was deleted while you were editing it." }
            let lines = rows.map { "\($0.label): \(who)’s “\($0.theirs)”, yours “\($0.mine)”." }
            return "You both changed this.\n" + lines.joined(separator: "\n")
        }
    }

    private(set) var event: Event
    /// Why the last answer or change didn't go through, if it didn't.
    private(set) var message: String?
    private(set) var sending = false
    /// Deleted from this page: Undo can bring it back.
    private(set) var deleted = false
    /// Waiting for your choice (shown as an alert).
    var conflict: Conflict?

    private let api: EventsAPI
    private let onError: @MainActor (APIError) -> Void
    private let onChange: @MainActor (Event) -> Void
    private let onRemove: @MainActor (String) -> Void
    /// Uploads a cover photo picked in Edit (Cycle 18).
    private let covers: CoverModel

    init(
        event: Event, api: EventsAPI, covers: CoverModel? = nil, onError: @escaping @MainActor (APIError) -> Void = { _ in },
        onChange: @escaping @MainActor (Event) -> Void = { _ in },
        onRemove: @escaping @MainActor (String) -> Void = { _ in }
    ) {
        self.event = event
        self.api = api
        self.covers = covers ?? CoverModel(api: api)
        self.onError = onError
        self.onChange = onChange
        self.onRemove = onRemove
    }

    var canEdit: Bool { event.allowed.edit && !deleted }

    func refresh() async {
        guard !deleted else { return }
        do {
            show(try await api.event(event.id))
        } catch {
            onError(error)
            message = error.localizedDescription
        }
    }

    /// Answer, or take back the answer you already gave (as on the web).
    /// The buttons change at once; if the server says no, they change back
    /// and `message` says why.
    func answer(_ answer: Answer) async {
        guard !sending else { return }
        let before = event
        let next: Answer? = event.myAnswer == answer ? nil : answer
        event = event.answered(next)
        message = nil
        sending = true
        defer { sending = false }
        do {
            show(try await api.answer(before.id, next, version: before.version))
        } catch {
            event = before
            message = error.localizedDescription
            onError(error)
            // Changed (or full) since you looked: show it as it is now.
            if case .http(409, _) = error, let now = try? await api.event(before.id) { show(now) }
        }
    }

    // MARK: Editing

    /// Save the Edit form: only the fields you changed, from the version you
    /// opened. Returns why not, or nil (also when someone else's change needs
    /// your choice: `conflict` is then set).
    func save(_ picked: EventDraft, from base: EventDraft) async -> String? {
        guard !picked.changed(from: base).isEmpty else { return nil }
        // A photo picked for the cover goes up first; if it doesn't, the rest still saves.
        let (mine, photoProblem) = await covers.prepare(picked, from: base, in: event.space.id)
        let fields = mine.changed(from: base)
        guard !fields.isEmpty else {
            message = photoProblem
            return nil
        }
        do {
            switch try await api.update(event.id, mine.changes(fields, version: event.version)) {
            case .saved(let saved):
                show(saved)
            case .conflict(let theirs):
                try await resolve(base: base, mine: mine, fields: fields, theirs: theirs)
            }
            message = photoProblem
            return nil
        } catch {
            onError(error)
            return error.localizedDescription
        }
    }

    /// Different fields: send yours on top, without asking. The same ones,
    /// or deleted: ask (`conflict`).
    private func resolve(base: EventDraft, mine: EventDraft, fields: [EventDraft.Field], theirs: Event) async throws(APIError) {
        let who = theirs.updatedBy.map { $0.name.split(separator: " ").first.map(String.init) ?? $0.name } ?? "Someone"
        if theirs.deletedAt != nil {
            conflict = Conflict(who: who, deleted: true, rows: [], mine: mine, yourFields: fields, clashing: [], theirs: theirs)
            return
        }
        let theirsDraft = EventDraft(event: theirs)
        let theirFields = theirsDraft.changed(from: base)
        let clashing = fields.filter { theirFields.contains($0) && !mine.same($0, as: theirsDraft) }
        if clashing.isEmpty {
            try await sendOnTop(mine, fields: fields, of: theirs)
            return
        }
        show(theirs)
        conflict = Conflict(
            who: who, deleted: false,
            rows: clashing.map { ($0.label, theirsDraft.describe($0), mine.describe($0)) },
            mine: mine, yourFields: fields, clashing: clashing, theirs: theirs)
    }

    private func sendOnTop(_ mine: EventDraft, fields: [EventDraft.Field], of theirs: Event) async throws(APIError) {
        guard !fields.isEmpty else { show(theirs); return }
        switch try await api.update(theirs.id, mine.changes(fields, version: theirs.version)) {
        case .saved(let saved):
            show(saved)
        case .conflict(let newer):
            // Changed again in the meantime: compare with the newer copy.
            try await resolve(base: EventDraft(event: theirs), mine: mine, fields: fields, theirs: newer)
        }
    }

    /// Use mine (or, deleted: put it back with my changes).
    func keepMine(_ conflict: Conflict) async {
        self.conflict = nil
        do {
            if conflict.deleted {
                let restored = try await api.restore(conflict.theirs.id)
                deleted = false
                try await sendOnTop(conflict.mine, fields: conflict.mine.changed(from: EventDraft(event: restored)), of: restored)
            } else {
                try await sendOnTop(conflict.mine, fields: conflict.yourFields, of: conflict.theirs)
            }
        } catch {
            onError(error)
            message = error.localizedDescription
        }
    }

    /// Use theirs: your other changes still go (or, deleted: leave it deleted).
    func keepTheirs(_ conflict: Conflict) async {
        self.conflict = nil
        if conflict.deleted {
            deleted = true
            onRemove(event.id)
            return
        }
        do {
            let rest = conflict.yourFields.filter { !conflict.clashing.contains($0) }
            try await sendOnTop(conflict.mine, fields: rest, of: conflict.theirs)
        } catch {
            onError(error)
            message = error.localizedDescription
        }
    }

    // MARK: Deleting

    func delete() async {
        do {
            try await api.delete(event.id)
            deleted = true
            message = nil
            onRemove(event.id)
        } catch {
            onError(error)
            message = error.localizedDescription
        }
    }

    func undoDelete() async {
        do {
            let restored = try await api.restore(event.id)
            deleted = false
            show(restored)
        } catch {
            onError(error)
            message = error.localizedDescription
        }
    }

    private func show(_ event: Event) {
        self.event = event
        onChange(event)
    }
}
