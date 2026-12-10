import Foundation
import Testing
@testable import ThreeDen

/// A fake 3den server for groups and events: 14 Juniper Lane and its House
/// meeting (Maya going), answers kept per request, and a log of what was asked.
private final class FakeEventsServer: @unchecked Sendable {
    private let lock = NSLock()
    private var _requests: [URLRequest] = []
    private var myAnswer: String?
    var requests: [URLRequest] { lock.withLock { _requests } }

    /// Set to refuse answers with this status and message.
    var refuse: (Int, String)?
    var version = 1
    // The House meeting as it is now (Maya's changes come through `theyChange`).
    var title = "House meeting"
    var location = "Living room"
    var capacity: Int?
    var deleted = false
    var updatedBy = "maya"
    var made: [String: Any]?

    /// Maya saves a change from her phone.
    func theyChange(title: String? = nil, location: String? = nil, delete: Bool = false) {
        lock.withLock {
            if let title { self.title = title }
            if let location { self.location = location }
            if delete { deleted = true }
            version += 1
            updatedBy = "maya"
        }
    }

    /// What the last request sent, as JSON.
    var lastBody: [String: Any] {
        guard let body = requests.last?.httpBody else { return [:] }
        return (try? JSONSerialization.jsonObject(with: body) as? [String: Any]) ?? [:]
    }

    static let juniper = "f100fa1f-e31c-5ebe-a154-337c55391ad0"
    static let meeting = "7d361297-c54b-5dd0-8306-f68d029fb1fc"
    static let rent = "1f2f73e4-67da-51aa-ab3c-e2f5a24cc21a"

    func client(afterGoing: @escaping @Sendable () -> Void = {}) -> EventsAPI {
        let tokens = TokenStore(keychain: nil)
        tokens.set("good-token")
        let api = APIClient(baseURL: URL(string: "http://test.local:8080")!, tokens: tokens) { [self] request in
            let (status, body) = lock.withLock {
                _requests.append(request)
                return answer(request)
            }
            let response = HTTPURLResponse(
                url: request.url!, statusCode: status, httpVersion: nil,
                headerFields: ["Content-Type": "application/json"])!
            return (Data(body.utf8), response)
        }
        return EventsAPI(api: api, afterGoing: afterGoing)
    }

    private func answer(_ request: URLRequest) -> (Int, String) {
        let path = request.url!.path()
        guard request.value(forHTTPHeaderField: "Authorization") == "Bearer good-token" else {
            return (401, #"{"detail":"Please sign in."}"#)
        }
        switch (request.httpMethod ?? "GET", path) {
        case ("GET", "/api/v1/me/spaces"):
            return (200, """
                [{"id":"\(Self.juniper)","slug":"juniper","kind":"group","name":"14 Juniper Lane",
                  "visibility":"private","description":"The house.","role":"owner","member_count":4,
                  "joining":"invite","invite_expiry":"30d","permissions":{},"version":1,"requested":false,
                  "allowed":{"edit_details":true,"manage_members":true,"manage_roles":true,"share_invite":true,
                             "create_events":true,"delete":true}}]
                """)
        case ("GET", "/api/v1/me/home"):
            // The meeting needs Leo until he answers; then it's coming up (unless he can't go).
            let unanswered = myAnswer == nil
            let mine = ["going", "maybe", "waitlist"].contains(myAnswer ?? "")
            return (200, """
                {"to_answer":[\(unanswered ? meetingJSON() : "")],
                 "join_requests":[{"space":\(Self.space),"count":2}],
                 "my_requests":[],
                 "coming_up":[\(mine ? meetingJSON() : "")]}
                """)
        case ("GET", "/api/v1/spaces/\(Self.juniper)/events"):
            return (200, "[\(meetingJSON()),\(Self.rentJSON)]")
        case ("GET", "/api/v1/events/\(Self.meeting)"):
            return deleted ? (404, #"{"detail":"This event doesn’t exist, or it’s private."}"#) : (200, meetingJSON())
        case ("PATCH", "/api/v1/events/\(Self.meeting)"):
            let body = try! JSONSerialization.jsonObject(with: request.httpBody!) as! [String: Any]
            if deleted || body["version"] as? Int != version {
                let detail = deleted ? "Someone deleted this event while you were editing." : "Someone else changed this event while you were editing."
                return (409, #"{"detail":"\#(detail)","event":\#(meetingJSON())}"#)
            }
            if let t = body["title"] as? String { title = t }
            if let l = body["location"] as? String { location = l }
            if let c = body["capacity"] as? Int { capacity = c }
            if (body["clear"] as? [String])?.contains("capacity") == true { capacity = nil }
            version += 1
            updatedBy = "leo"
            return (200, meetingJSON())
        case ("DELETE", "/api/v1/events/\(Self.meeting)"):
            deleted = true
            version += 1
            updatedBy = "leo"
            return (204, "")
        case ("POST", "/api/v1/events/\(Self.meeting)/restore"):
            if deleted { deleted = false; version += 1; updatedBy = "leo" }
            return (200, meetingJSON())
        case ("POST", "/api/v1/spaces/\(Self.juniper)/events"):
            made = try! JSONSerialization.jsonObject(with: request.httpBody!) as? [String: Any]
            title = made?["title"] as? String ?? title
            updatedBy = "leo"
            return (201, meetingJSON())
        case ("PUT", "/api/v1/events/\(Self.meeting)/rsvp"):
            if let (status, detail) = refuse { return (status, #"{"detail":"\#(detail)"}"#) }
            let body = try! JSONSerialization.jsonObject(with: request.httpBody!) as! [String: Any]
            myAnswer = body["answer"] as? String
            return (200, meetingJSON())
        case ("GET", _), ("PUT", _), ("PATCH", _), ("DELETE", _), ("POST", _):
            return (404, #"{"detail":"This event doesn’t exist, or it’s private."}"#)
        default:
            return (405, #"{"detail":"Method Not Allowed"}"#)
        }
    }

    private static let space = """
        {"id":"\(juniper)","slug":"juniper","kind":"group","name":"14 Juniper Lane","visibility":"private"}
        """
    private static let maya = #"{"id":"0193a1b2-0000-7000-8000-00000000000a","name":"Maya Chen","username":"maya"}"#
    private static let leo = #"{"id":"0193a1b2-0000-7000-8000-00000000000b","name":"Leo L","username":"leo"}"#

    /// The House meeting, with Maya going and Leo's answer (if any). Times as the server sends them.
    private func meetingJSON() -> String {
        var rsvps = [#"{"account":\#(Self.maya),"answer":"going","answered_at":"2026-11-25T10:00:00.123456Z"}"#]
        if let myAnswer {
            rsvps.append(#"{"account":\#(Self.leo),"answer":"\#(myAnswer)","answered_at":"2026-11-26T10:00:00Z"}"#)
        }
        let count = { (answer: String) in (self.myAnswer == answer ? 1 : 0) + (answer == "going" ? 1 : 0) }
        let waitlist = myAnswer == "waitlist" ? Self.leo : ""
        return """
            {"id":"\(Self.meeting)","space":\(Self.space),"kind":"event","title":"\(title)",
             "starts_at":"2026-12-01T00:00:00Z","ends_at":"2026-12-01T01:30:00Z","all_day":false,
             "time_zone":"America/New_York","location":"\(location)","notes":"Agenda is in the note.",
             "color":"blue","visibility":"group","capacity":\(capacity.map(String.init) ?? "null"),
             "cover":{"kind":"none"},"host":\(Self.maya),"cohosts":[],"version":\(version),
             "updated_by":\(updatedBy == "maya" ? Self.maya : Self.leo),"updated_at":"2026-11-29T10:00:00Z",
             "deleted_at":\(deleted ? #""2026-11-29T11:00:00Z""# : "null"),
             "counts":{"going":\(count("going")),"maybe":\(count("maybe")),"no":\(count("no")),
                       "waitlist":\(count("waitlist"))},
             "my_answer":\(myAnswer.map { "\"\($0)\"" } ?? "null"),
             "rsvps":[\(rsvps.joined(separator: ","))],"waitlist":[\(waitlist)],"invitees":[],
             "allowed":{"edit":true,"delete":true}}
            """
    }

    /// An all-day calendar entry: no host, no end of its own beyond midnight.
    private static let rentJSON = """
        {"id":"\(rent)","space":\(space),"kind":"entry","title":"Rent due",
         "starts_at":"2026-12-15T05:00:00Z","ends_at":"2026-12-16T05:00:00Z","all_day":true,
         "time_zone":"America/New_York","location":"","notes":"","color":"red","visibility":"group",
         "capacity":null,"cover":{"kind":"none"},"host":null,"cohosts":[],"version":1,"updated_by":null,
         "updated_at":"2026-11-20T10:00:00Z","deleted_at":null,"counts":{"going":0,"maybe":0,"no":0,"waitlist":0},
         "my_answer":null,"rsvps":[],"waitlist":[],"invitees":[],"allowed":{"edit":true,"delete":true}}
        """
}

@Suite("Groups and events API")
struct EventsAPITests {
    @Test func readsYourGroups() async throws {
        let spaces = try await FakeEventsServer().client().mySpaces()
        #expect(spaces.map(\.name) == ["14 Juniper Lane"])
        #expect(spaces.first?.role == .owner)
        #expect(spaces.first?.memberCount == 4)
        #expect(spaces.first?.visibility.rawValue == "private")
    }

    @Test func readsEventsWithMicrosecondsAndNulls() async throws {
        let events = try await FakeEventsServer().client().events(in: FakeEventsServer.juniper)
        #expect(events.map(\.title) == ["House meeting", "Rent due"])
        let meeting = try #require(events.first)
        #expect(meeting.kind == .event)
        #expect(meeting.host?.name == "Maya Chen")
        #expect(meeting.counts.going == 1)
        #expect(meeting.myAnswer == nil)
        #expect(meeting.rsvps.first?.answer == .going)
        let rent = try #require(events.last)
        #expect(rent.host == nil)
        #expect(!rent.isEvent)
    }

    @Test func showsTimesWhereTheEventHappens() async throws {
        let events = try await FakeEventsServer().client().events(in: FakeEventsServer.juniper)
        let meeting = try #require(events.first)
        // Midnight UTC on Dec 1 is 7pm on Nov 30 in New York.
        #expect(meeting.day.month == 11 && meeting.day.day == 30)
        #expect(meeting.timeText.contains("7:00"))
        let rent = try #require(events.last)
        #expect(rent.timeText == "All day")
        #expect(rent.day.day == 15)
    }

    @Test func answeringSendsTheAnswerAndVersion() async throws {
        let server = FakeEventsServer()
        let event = try await server.client().answer(FakeEventsServer.meeting, .maybe, version: 1)
        #expect(event.myAnswer == .maybe)
        #expect(event.counts.maybe == 1)

        let sent = try #require(server.requests.last)
        #expect(sent.httpMethod == "PUT")
        #expect(sent.value(forHTTPHeaderField: "Authorization") == "Bearer good-token")
        let body = try JSONSerialization.jsonObject(with: try #require(sent.httpBody)) as! [String: Any]
        #expect(body["answer"] as? String == "maybe")
        #expect(body["version"] as? Int == 1)
    }

    @Test func onlyGoingAsksAboutPushes() async throws {
        let server = FakeEventsServer()
        let asked = Counter()
        let api = server.client { asked.add() }
        _ = try await api.answer(FakeEventsServer.meeting, .maybe, version: 1)
        #expect(asked.value == 0)
        _ = try await api.answer(FakeEventsServer.meeting, .going, version: 1)
        #expect(asked.value == 1)
    }

    @Test func refusalsCarryTheServersWords() async throws {
        let server = FakeEventsServer()
        server.refuse = (409, "This event changed since you opened it. Have a look, then answer again.")
        await #expect(throws: APIError.http(
            status: 409, detail: "This event changed since you opened it. Have a look, then answer again.")
        ) {
            try await server.client().answer(FakeEventsServer.meeting, .going, version: 1)
        }
        await #expect(throws: APIError.http(status: 404, detail: "This event doesn’t exist, or it’s private.")) {
            try await server.client().event("00000000-0000-7000-8000-000000000000")
        }
    }
}

@MainActor
@Suite("Event page")
struct EventModelTests {
    private func model(_ server: FakeEventsServer, changes: @escaping @MainActor (Event) -> Void = { _ in }) async throws
        -> EventModel
    {
        let api = server.client()
        return EventModel(event: try await api.event(FakeEventsServer.meeting), api: api, onChange: changes)
    }

    @Test func answeringUpdatesTheCountsAndTellsTheList() async throws {
        var told: [Answer?] = []
        let model = try await model(FakeEventsServer()) { told.append($0.myAnswer) }
        await model.answer(.going)
        #expect(model.event.myAnswer == .going)
        #expect(model.event.counts.going == 2)
        #expect(model.event.people(answering: .going).map(\.username) == ["maya", "leo"])
        #expect(told == [.going])
    }

    @Test func tappingYourAnswerAgainTakesItBack() async throws {
        let model = try await model(FakeEventsServer())
        await model.answer(.maybe)
        await model.answer(.maybe)
        #expect(model.event.myAnswer == nil)
        #expect(model.event.counts.maybe == 0)
    }

    @Test func aRefusalPutsTheOldAnswerBack() async throws {
        let server = FakeEventsServer()
        let model = try await model(server)
        server.refuse = (409, "It’s full.")
        await model.answer(.going)
        #expect(model.event.myAnswer == nil)
        #expect(model.event.counts.going == 1)
        #expect(model.message == "It’s full.")
    }

    @Test func theOptimisticCopyMovesCounts() {
        // Answered locally before the server agrees: counts follow the change.
        let counts = Components.Schemas.RsvpCounts(going: 2, maybe: 1, no: 0, waitlist: 0)
        var c = counts
        c.set(.maybe, c.maybe - 1)
        c.set(.going, c.going + 1)
        #expect(c == Components.Schemas.RsvpCounts(going: 3, maybe: 0, no: 0, waitlist: 0))
    }
}

@MainActor
@Suite("Coming up")
struct UpcomingModelTests {
    @Test func listsYourGroupsEventsAndAnswersInPlace() async throws {
        let server = FakeEventsServer()
        let model = UpcomingModel(api: server.client())
        await model.load()
        #expect(model.events.map(\.title) == ["House meeting", "Rent due"])
        #expect(model.days.count == 2)

        let meeting = try #require(model.events.first)
        await model.answer(meeting, .going)
        #expect(model.events.first?.myAnswer == .going)
        #expect(model.events.first?.counts.going == 2)

        server.refuse = (409, "It’s full.")
        await model.answer(try #require(model.events.first), .maybe)
        #expect(model.events.first?.myAnswer == .going)  // put back
        #expect(model.refused?.message == "It’s full.")
    }
}

@MainActor
@Suite("Home")
struct HomeModelTests {
    private static let leo = "0193a1b2-0000-7000-8000-00000000000b"

    private func loaded(_ server: FakeEventsServer) async -> HomeModel {
        let model = HomeModel(api: server.client(), meID: Self.leo)
        await model.load()
        return model
    }

    @Test func showsWhatNeedsYou() async throws {
        let server = FakeEventsServer()
        let model = await loaded(server)
        #expect(model.toAnswer.map(\.title) == ["House meeting"])
        #expect(model.joinRequests.map(\.count) == [2])
        #expect(model.space(FakeEventsServer.juniper)?.name == "14 Juniper Lane")  // for its Members link
        #expect(model.forYouCount == 2)
        #expect(model.comingUpShown.isEmpty)
        #expect(model.creatable.map(\.name) == ["14 Juniper Lane"])
        #expect(server.requests.contains { $0.url?.query()?.contains("days=30") == true })
    }

    @Test func aLiveUpdateKeepsWhatYouJustAnswered() async throws {
        let server = FakeEventsServer()
        let model = await loaded(server)
        await model.answer(try #require(model.toAnswer.first), .going)
        await model.load(keepingAnswers: true)  // your own answer, coming back live
        #expect(model.toAnswer.map(\.title) == ["House meeting"])
        #expect(model.toAnswer.first?.myAnswer == .going)
        #expect(model.comingUpShown.isEmpty)  // not twice
        await model.load()  // an ordinary reload: it moves on
        #expect(model.toAnswer.isEmpty)
    }

    @Test func anAnswerStaysUntilYouLeaveThenMovesToComingUp() async throws {
        let server = FakeEventsServer()
        let model = await loaded(server)
        await model.answer(try #require(model.toAnswer.first), .going)
        #expect(model.toAnswer.first?.myAnswer == .going)  // still under For you
        #expect(model.comingUpShown.isEmpty)  // and not twice
        model.settle()
        #expect(model.toAnswer.isEmpty)
        #expect(model.comingUpShown.map(\.title) == ["House meeting"])
        #expect(model.role(of: try #require(model.comingUp.first)) == "You’re going")
        await model.load()  // the server agrees
        #expect(model.comingUp.map(\.title) == ["House meeting"])
    }

    @Test func cantGoDropsOff() async throws {
        let server = FakeEventsServer()
        let model = await loaded(server)
        await model.answer(try #require(model.toAnswer.first), .no)
        model.settle()
        #expect(model.toAnswer.isEmpty)
        #expect(model.comingUp.isEmpty)
    }

    @Test func aRefusalPutsItBack() async throws {
        let server = FakeEventsServer()
        let model = await loaded(server)
        server.refuse = (409, "It’s full.")
        await model.answer(try #require(model.toAnswer.first), .going)
        #expect(model.toAnswer.first?.myAnswer == nil)
        #expect(model.refused?.message == "It’s full.")
    }

    @Test func whyItsComingUp() async throws {
        let server = FakeEventsServer()
        let model = await loaded(server)
        let meeting = try #require(model.toAnswer.first)  // Maya hosts it
        #expect(model.role(of: meeting) == "Invited")
        #expect(model.role(of: meeting.answered(.maybe)) == "Maybe")
        let leo = Person(id: Self.leo, name: "Leo L", username: "leo")
        var hosting = meeting
        hosting.host = leo
        #expect(model.role(of: hosting) == "You’re hosting")
        var cohosting = meeting
        cohosting.cohosts = [leo]
        #expect(model.role(of: cohosting) == "You’re hosting")
        var entry = hosting
        entry.kind = .entry
        #expect(model.role(of: entry) == "You added it")
    }

    @Test func aNewEventIsComingUp() async throws {
        let server = FakeEventsServer()
        let model = await loaded(server)
        var draft = EventDraft()
        draft.title = "Game night"
        #expect(await model.create(draft, in: FakeEventsServer.juniper) == nil)
        #expect(server.made?["title"] as? String == "Game night")
        #expect(model.comingUp.map(\.title) == ["Game night"])
    }

    @Test func deletedOnItsPageLeavesHome() async throws {
        let server = FakeEventsServer()
        let model = await loaded(server)
        model.remove(FakeEventsServer.meeting)
        #expect(model.toAnswer.isEmpty)
    }
}

@MainActor
@Suite("Making and editing events")
struct EventEditingTests {
    private func model(_ server: FakeEventsServer) async throws -> EventModel {
        let api = server.client()
        return EventModel(event: try await api.event(FakeEventsServer.meeting), api: api)
    }

    @Test func aNewEventSendsItsFields() async throws {
        let server = FakeEventsServer()
        let api = server.client()
        let space = try #require(try await api.mySpaces().first)
        let groups = GroupEventsModel(space: space, api: api)
        #expect(groups.canCreate)
        var draft = EventDraft(timeZone: TimeZone(identifier: "America/Chicago")!)
        draft.title = "  Game night "
        draft.location = "Den"
        draft.limit = 8
        #expect(await groups.create(draft) == nil)
        let sent = try #require(server.made)
        #expect(sent["title"] as? String == "Game night")
        #expect(sent["time_zone"] as? String == "America/Chicago")
        #expect(sent["capacity"] as? Int == 8)
        #expect(sent["kind"] as? String == "event")
        #expect(groups.events.map(\.title) == ["Game night"])
    }

    @Test func allDayRunsMidnightToMidnightWhereItHappens() {
        let zone = TimeZone(identifier: "America/New_York")!
        var draft = EventDraft(timeZone: zone)
        draft.allDay = true
        draft.start = Date(timeIntervalSince1970: 1_796_500_000)  // Dec 5, 2026, afternoon in New York
        draft.end = draft.start.addingTimeInterval(86_400)  // through the 6th
        let (startsAt, endsAt) = draft.serverTimes
        #expect(startsAt.formatted(.iso8601) == "2026-12-05T05:00:00Z")
        #expect(endsAt.formatted(.iso8601) == "2026-12-07T05:00:00Z")
    }

    @Test func savingSendsOnlyWhatChanged() async throws {
        let server = FakeEventsServer()
        let model = try await model(server)
        let base = EventDraft(event: model.event)
        var mine = base
        mine.location = "Kitchen"
        #expect(await model.save(mine, from: base) == nil)
        #expect(Set(server.lastBody.keys) == ["version", "location"])
        #expect(server.lastBody["version"] as? Int == 1)
        #expect(model.event.location == "Kitchen")
        #expect(model.event.version == 2)
    }

    @Test func clearingTheLimitSaysSo() async throws {
        let server = FakeEventsServer()
        server.capacity = 10
        let model = try await model(server)
        let base = EventDraft(event: model.event)
        var mine = base
        mine.limit = nil
        _ = await model.save(mine, from: base)
        #expect(server.lastBody["clear"] as? [String] == ["capacity"])
        #expect(model.event.capacity == nil)
    }

    @Test func differentFieldsGoOnTopWithoutAsking() async throws {
        let server = FakeEventsServer()
        let model = try await model(server)
        let base = EventDraft(event: model.event)
        server.theyChange(title: "House meeting (moved)")  // Maya, meanwhile
        var mine = base
        mine.location = "Kitchen"
        #expect(await model.save(mine, from: base) == nil)
        #expect(model.conflict == nil)
        #expect(model.event.title == "House meeting (moved)")
        #expect(model.event.location == "Kitchen")
    }

    @Test func theSameFieldAsks() async throws {
        let server = FakeEventsServer()
        let model = try await model(server)
        let base = EventDraft(event: model.event)
        server.theyChange(title: "Maya’s name")
        var mine = base
        mine.title = "Leo’s name"
        mine.location = "Kitchen"
        _ = await model.save(mine, from: base)
        let conflict = try #require(model.conflict)
        #expect(conflict.who == "Maya")
        #expect(conflict.rows.map(\.label) == ["Name"])
        #expect(conflict.rows.first?.theirs == "Maya’s name")
        #expect(conflict.rows.first?.mine == "Leo’s name")

        // Use Maya's: her name stays, Leo's place still goes.
        await model.keepTheirs(conflict)
        #expect(model.event.title == "Maya’s name")
        #expect(model.event.location == "Kitchen")
    }

    @Test func useMineKeepsMine() async throws {
        let server = FakeEventsServer()
        let model = try await model(server)
        let base = EventDraft(event: model.event)
        server.theyChange(title: "Maya’s name")
        var mine = base
        mine.title = "Leo’s name"
        _ = await model.save(mine, from: base)
        await model.keepMine(try #require(model.conflict))
        #expect(model.event.title == "Leo’s name")
    }

    @Test func deletedMeanwhileCanBePutBack() async throws {
        let server = FakeEventsServer()
        let model = try await model(server)
        let base = EventDraft(event: model.event)
        server.theyChange(delete: true)
        var mine = base
        mine.title = "Still on"
        _ = await model.save(mine, from: base)
        let conflict = try #require(model.conflict)
        #expect(conflict.deleted)
        await model.keepMine(conflict)
        #expect(!server.deleted)
        #expect(model.event.title == "Still on")
    }

    @Test func deleteAndUndo() async throws {
        let server = FakeEventsServer()
        var removed: [String] = []
        let api = server.client()
        let model = EventModel(event: try await api.event(FakeEventsServer.meeting), api: api, onRemove: { removed.append($0) })
        await model.delete()
        #expect(model.deleted && server.deleted)
        #expect(!model.canEdit)
        #expect(removed == [FakeEventsServer.meeting])
        await model.undoDelete()
        #expect(!model.deleted && !server.deleted)
    }

    @Test func aFullEventOffersTheWaitlist() async throws {
        let server = FakeEventsServer()
        server.capacity = 1  // Maya has the one spot
        let model = try await model(server)
        #expect(model.event.isFull)
        await model.answer(.waitlist)
        #expect(server.lastBody["answer"] as? String == "waitlist")
        #expect(model.event.myAnswer == .waitlist)
        #expect(model.event.waitlistPlace(of: "0193a1b2-0000-7000-8000-00000000000b") == 1)
    }
}

/// Counts calls from any thread.
private final class Counter: @unchecked Sendable {
    private let lock = NSLock()
    private var count = 0
    var value: Int { lock.withLock { count } }
    func add() { lock.withLock { count += 1 } }
}
