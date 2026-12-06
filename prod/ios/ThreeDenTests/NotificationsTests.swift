import Foundation
import Testing
@testable import ThreeDen

/// A fake 3den server for the bell and notification settings: two lines (one
/// unread, about an event; one read, about a join request), and a log of
/// what was asked.
private final class FakeBellServer: @unchecked Sendable {
    private let lock = NSLock()
    private var _requests: [URLRequest] = []
    var requests: [URLRequest] { lock.withLock { _requests } }
    private var email = "on"
    private var push = "needs"
    private var unread = 1

    static let line = "0193a000-0000-7000-8000-000000000001"
    static let older = "0193a000-0000-7000-8000-000000000002"
    static let event = "7d361297-c54b-5dd0-8306-f68d029fb1fc"
    static let juniper = "f100fa1f-e31c-5ebe-a154-337c55391ad0"

    var lastBody: [String: Any] {
        guard let body = requests.last?.httpBody else { return [:] }
        return (try? JSONSerialization.jsonObject(with: body) as? [String: Any]) ?? [:]
    }

    func client(signedIn: Bool = true) -> EventsAPI {
        let tokens = TokenStore(keychain: nil)
        if signedIn { tokens.set("good-token") }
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
        return EventsAPI(api: api)
    }

    private func answer(_ request: URLRequest) -> (Int, String) {
        guard request.value(forHTTPHeaderField: "Authorization") == "Bearer good-token" else {
            return (401, #"{"detail":"Please sign in."}"#)
        }
        switch (request.httpMethod ?? "GET", request.url!.path()) {
        case ("GET", "/api/v1/me/notifications"):
            return (200, """
                {"lines":[
                  {"id":"\(Self.line)","ids":["\(Self.line)"],"kind":"event_added",
                   "text":"Maya Okafor added “Potluck” to 14 Juniper Lane · Sat, Dec 12, 6 pm",
                   "actors":[{"id":"a0000000-0000-4000-8000-000000000001","name":"Maya Okafor","username":"maya"}],
                   "actor_count":1,
                   "space":{"id":"\(Self.juniper)","slug":"juniper","kind":"group","name":"14 Juniper Lane","visibility":"private"},
                   "event_id":"\(Self.event)","created_at":"2026-12-05T17:00:00.123456Z","read":\(unread == 0),"needs_you":true},
                  {"id":"\(Self.older)","ids":["\(Self.older)"],"kind":"join_requested",
                   "text":"Sam Lee asked to join 14 Juniper Lane",
                   "actors":[{"id":"a0000000-0000-4000-8000-000000000002","name":"Sam Lee","username":"sam"}],
                   "actor_count":1,
                   "space":{"id":"\(Self.juniper)","slug":"juniper","kind":"group","name":"14 Juniper Lane","visibility":"private"},
                   "event_id":null,"created_at":"2026-12-04T17:00:00Z","read":true,"needs_you":true}
                ],"next":null}
                """)
        case ("GET", "/api/v1/me/notifications/unread-count"):
            return (200, #"{"count":\#(unread)}"#)
        case ("POST", "/api/v1/me/notifications/read"), ("POST", "/api/v1/me/notifications/read-all"):
            unread = 0
            return (200, #"{"count":0}"#)
        case ("PUT", "/api/v1/me/devices"):
            return (204, "")
        case ("GET", "/api/v1/me/notification-settings"):
            return (200, #"{"email":"\#(email)","push":"\#(push)"}"#)
        case ("PATCH", "/api/v1/me/notification-settings"):
            let body = (try? JSONSerialization.jsonObject(with: request.httpBody ?? Data()) as? [String: String]) ?? [:]
            if body["email"] == "weekly" { return (422, #"{"detail":"No such choice."}"#) }
            email = body["email"] ?? email
            push = body["push"] ?? push
            return (200, #"{"email":"\#(email)","push":"\#(push)"}"#)
        default:
            return (404, #"{"detail":"Not found."}"#)
        }
    }
}

@MainActor
struct NotificationsTests {
    @Test func theBellCountsUnreadLines() async throws {
        let server = FakeBellServer()
        let model = NotificationsModel(api: server.client())
        await model.refreshCount()
        #expect(model.unread == 1)
        #expect(model.lines.isEmpty)  // the list waits until it's opened
    }

    @Test func theListShowsTheServersLines() async throws {
        let server = FakeBellServer()
        let model = NotificationsModel(api: server.client())
        await model.load()
        #expect(model.loaded && model.error == nil)
        #expect(model.lines.map(\.text) == [
            "Maya Okafor added “Potluck” to 14 Juniper Lane · Sat, Dec 12, 6 pm",
            "Sam Lee asked to join 14 Juniper Lane",
        ])
        #expect(model.lines.first?.actors.first?.username == "maya")
        #expect(model.unread == 1)
        #expect(model.next == nil)
    }

    @Test func openingALineMarksItReadAndSaysWhereItLeads() async throws {
        let server = FakeBellServer()
        let model = NotificationsModel(api: server.client())
        await model.load()
        let line = try #require(model.lines.first)
        #expect(NotificationTarget(line) == .event(FakeBellServer.event))
        #expect(NotificationTarget(model.lines[1]) == .members(FakeBellServer.juniper))

        await model.open(line)
        #expect(model.unread == 0)
        #expect(model.lines.first?.read == true)
        #expect(server.requests.last?.url?.path() == "/api/v1/me/notifications/read")
        #expect(server.lastBody["ids"] as? [String] == [FakeBellServer.line])

        let asked = server.requests.count
        await model.open(model.lines[0])  // read already: nothing sent
        #expect(server.requests.count == asked)
    }

    @Test func markingAllRead() async throws {
        let server = FakeBellServer()
        let model = NotificationsModel(api: server.client())
        await model.load()
        await model.markAllRead()
        #expect(model.unread == 0)
        let allRead = model.lines.allSatisfy { $0.read }
        #expect(allRead)
        #expect(server.requests.last?.url?.path() == "/api/v1/me/notifications/read-all")
    }

    @Test func signedOutTheBellSaysSo() async throws {
        let server = FakeBellServer()
        var errors: [APIError] = []
        let model = NotificationsModel(api: server.client(signedIn: false)) { errors.append($0) }
        await model.load()
        #expect(model.error != nil)
        #expect(errors.count == 1)
    }

    @Test func settingsLoadAndSave() async throws {
        let server = FakeBellServer()
        let model = NotificationSettingsModel(api: server.client())
        await model.load()
        #expect(model.settings?.email == .on)
        #expect(model.settings?.push == .needs)

        await model.set(email: .off)
        #expect(model.settings?.email == .off)
        #expect(server.lastBody as? [String: String] == ["email": "off"])

        await model.set(push: .all)
        #expect(model.settings?.push == .all)
        #expect(model.settings?.email == .off)
        #expect(model.error == nil)
    }

    @Test func aPhonesTokenGoesToTheServer() async throws {
        let server = FakeBellServer()
        try await server.client().registerDevice(token: "ab12", environment: "production", appVersion: "0.9.3")
        #expect(server.requests.last?.httpMethod == "PUT")
        #expect(server.requests.last?.url?.path() == "/api/v1/me/devices")
        #expect(server.lastBody as? [String: String] == [
            "token": "ab12", "environment": "production", "app_version": "0.9.3",
        ])
    }

    @Test func aTappedPushOpensWhatItsAbout() {
        #expect(NotificationTarget(eventID: "e1", spaceID: "s1", kind: "event_added") == .event("e1"))
        #expect(NotificationTarget(eventID: nil, spaceID: "s1", kind: "join_requested") == .members("s1"))
        #expect(NotificationTarget(eventID: nil, spaceID: "s1", kind: "join_accepted") == nil)
    }

    @Test func aPushTappedBeforeSignInIsMarkedReadAfter() async throws {
        let server = FakeBellServer()
        let push = Push()
        await push.open(id: FakeBellServer.line, eventID: FakeBellServer.event, spaceID: nil, kind: "event_added")
        #expect(push.tapped == .event(FakeBellServer.event))
        #expect(server.requests.isEmpty)

        await push.signedIn(server.client())
        let read = try #require(server.requests.first { $0.url?.path() == "/api/v1/me/notifications/read" })
        let body = try JSONSerialization.jsonObject(with: try #require(read.httpBody)) as? [String: [String]]
        #expect(body?["ids"] == [FakeBellServer.line])
    }

    @Test func theSimulatorUsesApplesSandbox() {
        #expect(Push.environment == "sandbox")
    }
}
