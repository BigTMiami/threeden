import Foundation
import Testing
@testable import ThreeDen

/// A fake 3den server for sign-in: one account, one valid token, and a log
/// of what was asked.
private final class FakeAuthServer: @unchecked Sendable {
    private let lock = NSLock()
    private var _requests: [URLRequest] = []
    var requests: [URLRequest] { lock.withLock { _requests } }

    var validToken = "good-token"
    var reachable = true
    /// SIGNUP_MODE=invite: sign-up needs an invite code.
    var inviteOnly = false
    /// nil: a server from before 0.8.1, whose health has no `signup`.
    var saysSignup = true

    static let inviteCode = "porchcode2345"
    static let porchID = "0193a1b2-0000-7000-8000-0000000000aa"

    static let account = #"""
        {"id":"0193a1b2-c3d4-7e5f-8a9b-0c1d2e3f4a5b","username":"rosa.parks",
         "email":"rosa@example.com","name":"Rosa Parks","created_at":"2026-11-25T10:00:00.123456Z"}
        """#

    func client(tokens: TokenStore = TokenStore(keychain: nil)) -> APIClient {
        APIClient(baseURL: URL(string: "http://test.local:8080")!, tokens: tokens) { [self] request in
            lock.withLock { _requests.append(request) }
            guard reachable else { throw URLError(.cannotConnectToHost) }
            let (status, body) = answer(request)
            let response = HTTPURLResponse(
                url: request.url!, statusCode: status, httpVersion: nil, headerFields: nil)!
            return (Data(body.utf8), response)
        }
    }

    private func answer(_ request: URLRequest) -> (Int, String) {
        let path = request.url!.path()
        let signedIn = request.value(forHTTPHeaderField: "Authorization") == "Bearer \(validToken)"
        switch (request.httpMethod ?? "GET", path) {
        case ("POST", "/api/v1/auth/signin"):
            let body = try! JSONSerialization.jsonObject(with: request.httpBody!) as! [String: Any]
            if body["password"] as? String == "correct horse battery" {
                return (200, #"{"account":\#(Self.account),"token":"\#(validToken)"}"#)
            }
            return (401, #"{"detail":"That username or email and password don’t match."}"#)
        case ("GET", "/api/health"):
            let signup = saysSignup ? #","signup":"\#(inviteOnly ? "invite" : "open")""# : ""
            return (200, #"{"status":"ok","database":"ok","version":"0.8.1"\#(signup)}"#)
        case ("POST", "/api/v1/auth/signup"):
            let body = try! JSONSerialization.jsonObject(with: request.httpBody!) as! [String: Any]
            if body["invite_code"] as? String == Self.inviteCode {
                let joined = #"{"id":"\#(Self.porchID)","slug":null,"kind":"group","name":"Porch Lights","visibility":"private"}"#
                return (201, #"{"account":\#(Self.account),"token":"\#(validToken)","joined":\#(joined)}"#)
            }
            if body["invite_code"] != nil {
                return (403, #"{"detail":"This invite link doesn’t work."}"#)
            }
            if inviteOnly {
                return (403, #"{"detail":"3den is invite-only for now. Ask someone in a group for an invite link."}"#)
            }
            return (409, #"{"detail":"@rosa.parks is taken."}"#)
        case ("POST", "/api/v1/auth/signout"):
            return (204, "")
        case ("GET", "/api/v1/me"):
            return signedIn ? (200, Self.account) : (401, #"{"detail":"Please sign in."}"#)
        case ("GET", "/api/v1/me/sessions"):
            guard signedIn else { return (401, #"{"detail":"Please sign in."}"#) }
            return (200, """
                [{"id":"0193a1b2-0000-7000-8000-000000000001","client":"ios","device_name":"iPhone (3den app)",
                  "created_at":"2026-11-25T10:00:00Z","last_used_at":"2026-11-25T10:05:00Z","current":true},
                 {"id":"0193a1b2-0000-7000-8000-000000000002","client":"web","device_name":"Safari on Mac",
                  "created_at":"2026-11-24T09:00:00Z","last_used_at":"2026-11-24T09:30:00Z","current":false}]
                """)
        case ("DELETE", _) where path.hasPrefix("/api/v1/me/sessions/"):
            return signedIn ? (204, "") : (401, #"{"detail":"Please sign in."}"#)
        default:
            return (404, #"{"detail":"Not Found"}"#)
        }
    }
}

@MainActor
@Suite("Signing in")
struct SessionTests {
    @Test func signInKeepsTheTokenAndSendsIt() async throws {
        let server = FakeAuthServer()
        let tokens = TokenStore(keychain: nil)
        let session = SessionModel(api: server.client(tokens: tokens), deviceName: "Test iPhone")

        try await session.signIn(login: " rosa.parks ", password: "correct horse battery")

        #expect(session.account?.username == "rosa.parks")
        #expect(tokens.token == "good-token")

        // What was sent: an app sign-in, with this device's name.
        let sent = try JSONSerialization.jsonObject(
            with: try #require(server.requests.last?.httpBody)) as! [String: String]
        #expect(sent["login"] == "rosa.parks")
        #expect(sent["client"] == "ios")
        #expect(sent["device_name"] == "Test iPhone")

        // Later calls carry the token.
        await session.loadDevices()
        #expect(server.requests.last?.value(forHTTPHeaderField: "Authorization") == "Bearer good-token")
        #expect(session.devices.map(\.deviceName) == ["iPhone (3den app)", "Safari on Mac"])
        #expect(session.devices.first?.current == true)
    }

    @Test func wrongPasswordShowsTheServersMessage() async {
        let session = SessionModel(api: FakeAuthServer().client())
        await #expect {
            try await session.signIn(login: "rosa.parks", password: "nope nope")
        } throws: { error in
            (error as? APIError)?.localizedDescription == "That username or email and password don’t match."
        }
        #expect(session.account == nil)
    }

    @Test func takenUsernameShowsTheServersMessage() async {
        let session = SessionModel(api: FakeAuthServer().client())
        await #expect(throws: APIError.http(status: 409, detail: "@rosa.parks is taken.")) {
            try await session.signUp(name: "Rosa", username: "rosa.parks", email: "r@example.com",
                                     password: "correct horse battery")
        }
    }

    @Test func restoreWithAGoodToken() async {
        let tokens = TokenStore(keychain: nil)
        tokens.set("good-token")
        let session = SessionModel(api: FakeAuthServer().client(tokens: tokens))
        await session.restore()
        #expect(session.account?.name == "Rosa Parks")
    }

    @Test func restoreWithARevokedTokenSignsOut() async {
        let tokens = TokenStore(keychain: nil)
        tokens.set("revoked-token")
        let session = SessionModel(api: FakeAuthServer().client(tokens: tokens))
        await session.restore()
        #expect(session.state == .signedOut)
        #expect(tokens.token == nil)
    }

    @Test func restoreWithoutATokenNeedsNoServer() async {
        let server = FakeAuthServer()
        let session = SessionModel(api: server.client())
        await session.restore()
        #expect(session.state == .signedOut)
        #expect(server.requests.isEmpty)
    }

    @Test func restoreOfflineKeepsTheToken() async {
        let server = FakeAuthServer()
        server.reachable = false
        let tokens = TokenStore(keychain: nil)
        tokens.set("good-token")
        let session = SessionModel(api: server.client(tokens: tokens))
        await session.restore()
        #expect(session.state == .unreachable("Couldn't reach the server."))
        #expect(tokens.token == "good-token") // not thrown away just for being offline
    }

    @Test func signOutForgetsTheTokenEvenOffline() async throws {
        let server = FakeAuthServer()
        let tokens = TokenStore(keychain: nil)
        let session = SessionModel(api: server.client(tokens: tokens))
        try await session.signIn(login: "rosa.parks", password: "correct horse battery")

        server.reachable = false
        await session.signOut()
        #expect(session.state == .signedOut)
        #expect(tokens.token == nil)
    }

    @Test func signedOutElsewhereIsNoticed() async throws {
        let server = FakeAuthServer()
        let session = SessionModel(api: server.client())
        try await session.signIn(login: "rosa.parks", password: "correct horse battery")

        server.validToken = "a-different-token" // the web signed this phone out
        await session.loadDevices()
        #expect(session.state == .signedOut)
    }

    @Test func signingOutAnotherDeviceRemovesIt() async throws {
        let server = FakeAuthServer()
        let session = SessionModel(api: server.client())
        try await session.signIn(login: "rosa.parks", password: "correct horse battery")
        await session.loadDevices()

        let web = try #require(session.devices.first { !$0.current })
        await session.signOutDevice(web)
        #expect(session.devices.map(\.deviceName) == ["iPhone (3den app)"])
        #expect(server.requests.last?.httpMethod == "DELETE")
        #expect(server.requests.last?.url?.path() == "/api/v1/me/sessions/0193a1b2-0000-7000-8000-000000000002")
        #expect(session.account != nil)
    }

    @Test func signUpWithAnInviteJoinsAndOpensTheGroup() async throws {
        let server = FakeAuthServer()
        server.inviteOnly = true
        let session = SessionModel(api: server.client())
        try await session.signUp(name: "Rosa Parks", username: "rosa.parks", email: "rosa@example.com",
                                 password: "correct horse battery", inviteCode: FakeAuthServer.inviteCode)
        #expect(session.account?.username == "rosa.parks")
        #expect(session.openGroupID == FakeAuthServer.porchID) // the Groups tab opens it

        let sent = try JSONSerialization.jsonObject(
            with: try #require(server.requests.last?.httpBody)) as! [String: String]
        #expect(sent["invite_code"] == FakeAuthServer.inviteCode)
    }

    @Test func signUpWithoutAnInviteSendsNoCode() async throws {
        let server = FakeAuthServer()
        let session = SessionModel(api: server.client())
        _ = try? await session.signUp(name: "Rosa", username: "rosa.parks", email: "r@example.com",
                                      password: "correct horse battery")
        let sent = try JSONSerialization.jsonObject(
            with: try #require(server.requests.last?.httpBody)) as! [String: String]
        #expect(sent["invite_code"] == nil)
        #expect(session.openGroupID == nil)
    }

    @Test func inviteOnlySignUpShowsTheServersMessage() async {
        let server = FakeAuthServer()
        server.inviteOnly = true
        let session = SessionModel(api: server.client())
        await #expect {
            try await session.signUp(name: "Rosa", username: "rosa.parks", email: "r@example.com",
                                     password: "correct horse battery")
        } throws: { error in
            (error as? APIError)?.localizedDescription.hasPrefix("3den is invite-only for now.") == true
        }
        #expect(session.account == nil)
    }

    @Test func whoMaySignUpComesFromHealth() async {
        let server = FakeAuthServer()
        let session = SessionModel(api: server.client())
        await session.checkSignUp()
        #expect(!session.inviteOnly)

        server.inviteOnly = true
        await session.checkSignUp()
        #expect(session.inviteOnly)

        server.reachable = false // offline: keeps what it knew
        await session.checkSignUp()
        #expect(session.inviteOnly)

        let older = FakeAuthServer()
        older.saysSignup = false // before 0.8.1: open
        let other = SessionModel(api: older.client())
        await other.checkSignUp()
        #expect(!other.inviteOnly)
    }

    @Test func whenSignUpNeedsTheInviteLink() {
        // Invite-only: only after the link has been looked up.
        #expect(!AuthView.inviteReady(inviteOnly: true, text: "", looked: false))
        #expect(!AuthView.inviteReady(inviteOnly: true, text: "porchcode2345", looked: false))
        #expect(AuthView.inviteReady(inviteOnly: true, text: "porchcode2345", looked: true))
        // Open: no link is fine, but a typed one must be looked up first.
        #expect(AuthView.inviteReady(inviteOnly: false, text: " ", looked: false))
        #expect(!AuthView.inviteReady(inviteOnly: false, text: "porchcode2345", looked: false))
        #expect(AuthView.inviteReady(inviteOnly: false, text: "porchcode2345", looked: true))
    }

    @Test func localRulesMatchTheServers() {
        #expect(AccountRules.usernameProblem("rosa.parks") == nil)
        #expect(AccountRules.usernameProblem("ro") != nil)
        #expect(AccountRules.usernameProblem("Rosa") != nil)
        #expect(AccountRules.passwordProblem("1234567") != nil)
        #expect(AccountRules.passwordProblem("12345678") == nil)
        #expect(AccountRules.emailProblem("maya@example.com") == nil)
        #expect(AccountRules.emailProblem("hunter2hunter2") != nil)
        // A password typed in the Email box: the message names the box.
        #expect(AccountRules.signUpProblem(username: "maya", email: "hunter2hunter2", password: "hunter2hunter2")
                == "Email: That doesn’t look like an email address.")
        #expect(AccountRules.signUpProblem(username: "maya@example.com", email: "maya@example.com",
                                           password: "hunter2hunter2")?.hasPrefix("Username: ") == true)
        #expect(AccountRules.signUpProblem(username: "maya", email: "maya@example.com", password: "12345678") == nil)
    }
}

@Suite("Keychain", .serialized)
struct KeychainTests {
    private let keychain = Keychain(service: "com.threeden.tests", account: "token")

    @Test func roundTrip() {
        keychain.delete()
        #expect(keychain.read() == nil)
        #expect(keychain.save("first"))
        #expect(keychain.read() == "first")
        #expect(keychain.save("second")) // replaces
        #expect(keychain.read() == "second")
        keychain.delete()
        #expect(keychain.read() == nil)
    }

    @Test func tokenStoreReadsWhatWasSaved() {
        keychain.delete()
        TokenStore(keychain: keychain).set("kept")
        #expect(TokenStore(keychain: keychain).token == "kept")
        TokenStore(keychain: keychain).set(nil)
        #expect(TokenStore(keychain: keychain).token == nil)
    }

    @Test func eachServerHasItsOwnToken() {
        let mac = Keychain.forServer(URL(string: "http://test.local:8080")!, service: "com.threeden.tests")
        let testing = Keychain.forServer(URL(string: "https://test.example")!, service: "com.threeden.tests")
        mac.delete()
        testing.delete()
        TokenStore(keychain: mac).set("the Mac's")
        #expect(TokenStore(keychain: testing).token == nil)
        TokenStore(keychain: testing).set("the testing server's")
        TokenStore(keychain: testing).set(nil) // signing out of one…
        #expect(TokenStore(keychain: mac).token == "the Mac's") // …leaves the other
        mac.delete()
    }
}
