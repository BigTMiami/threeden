import Foundation
import Observation
import UIKit

/// Who's signed in on this device. The token lives in the Keychain
/// (TokenStore); the server can revoke it at any time, and a 401 from any
/// call signs out here.
@MainActor
@Observable
final class SessionModel {
    enum State: Equatable {
        case checking
        case signedOut
        case signedIn(Account)
        /// Has a token, but couldn't reach the server to check it.
        case unreachable(String)
    }

    private(set) var state: State = .checking
    private(set) var devices: [DeviceSession] = []
    private(set) var devicesError: String?
    /// The server only lets people with an invite link make an account
    /// (/api/health's `signup`). Checked by the sign-in screen.
    private(set) var inviteOnly = false

    /// For the tabs, once signed in: the group a new account joined as it was
    /// made (open it), or an invite link someone signed in to use (show it).
    var openGroupID: String?
    var pendingInviteCode: String?

    let api: APIClient
    private let deviceName: String

    init(api: APIClient, deviceName: String = SessionModel.defaultDeviceName) {
        self.api = api
        self.deviceName = deviceName
    }

    /// "iPhone (3den app)". (iOS doesn't tell apps the name you gave your phone.)
    static var defaultDeviceName: String { "\(UIDevice.current.model) (3den app)" }

    var account: Account? {
        if case .signedIn(let account) = state { return account }
        return nil
    }

    /// On launch: check the saved token with the server.
    func restore() async {
        guard api.tokens.token != nil else {
            state = .signedOut
            return
        }
        state = .checking
        do {
            state = .signedIn(try await api.me())
        } catch let error where error.isUnauthorized {
            endLocally()
        } catch {
            state = .unreachable(error.localizedDescription)
        }
    }

    /// Throws APIError with the server's message (wrong password, too many tries…).
    func signIn(login: String, password: String) async throws(APIError) {
        let request = SignInRequest(
            login: login.trimmingCharacters(in: .whitespaces), password: password,
            deviceName: deviceName)
        start(try await api.signIn(request))
    }

    /// With an invite code, the new account joins that group too (and the
    /// Groups tab opens it).
    func signUp(name: String, username: String, email: String, password: String,
                inviteCode: String? = nil) async throws(APIError) {
        let request = SignUpRequest(
            name: name.trimmingCharacters(in: .whitespaces),
            username: username.trimmingCharacters(in: .whitespaces).lowercased(),
            email: email.trimmingCharacters(in: .whitespaces),
            password: password, deviceName: deviceName, inviteCode: inviteCode)
        let signedIn = try await api.signUp(request)
        openGroupID = signedIn.joined?.id
        start(signedIn)
    }

    /// Asks the server who may sign up. If it can't be reached, nothing
    /// changes: sign-up itself then says what's wrong.
    func checkSignUp() async {
        if let health = try? await api.health() { inviteOnly = health.inviteOnly }
    }

    /// Signs out here at once, and tells the server (if it can be reached).
    func signOut() async {
        try? await api.signOut()
        endLocally()
    }

    /// Save changes to your profile (Cycle 19). Everything that shows your
    /// account (the Me tab, your small picture on Home) then shows the new one.
    /// Throws APIError with the server's message ("@maya is taken.").
    func saveProfile(_ changes: ProfileChanges) async throws(APIError) {
        guard !changes.isEmpty else { return }
        do {
            state = .signedIn(try await api.updateProfile(changes))
        } catch {
            handle(error)
            throw error
        }
    }

    func loadDevices() async {
        do {
            devices = try await api.sessions()
            devicesError = nil
        } catch {
            handle(error)
            devicesError = error.localizedDescription
        }
    }

    func signOutDevice(_ device: DeviceSession) async {
        do {
            try await api.deleteSession(device.id)
            if device.current {
                endLocally()
            } else {
                devices.removeAll { $0.id == device.id }
            }
        } catch {
            handle(error)
            devicesError = error.localizedDescription
        }
    }

    /// Any call that got 401: this device's session has ended (signed out elsewhere).
    func handle(_ error: APIError) {
        if error.isUnauthorized { endLocally() }
    }

    private func start(_ signedIn: SignedIn) {
        api.tokens.set(signedIn.token)
        state = signedIn.token == nil ? .signedOut : .signedIn(signedIn.account)
    }

    private func endLocally() {
        api.tokens.set(nil)
        devices = []
        state = .signedOut
    }
}
