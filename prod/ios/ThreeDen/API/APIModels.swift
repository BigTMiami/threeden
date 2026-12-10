import Foundation

// MARK: Hello World

/// GET /api/health
struct Health: Codable, Sendable, Equatable {
    let status: String
    let database: String
    /// The server's version (prod/shared/version.json); missing from servers before 0.4.1.
    var version: String?
    /// Who may make an account: "open", or "invite" (only with a group's
    /// invite link). Missing from servers before 0.8.1, which are open.
    var signup: String?

    var databaseOK: Bool { database == "ok" }
    var inviteOnly: Bool { signup == "invite" }
}

/// One greeting, as returned by the hello endpoints.
struct Greeting: Codable, Sendable, Equatable, Identifiable {
    let id: Int
    let message: String
    let createdAt: Date
}

/// GET /api/v1/hello
struct HelloResponse: Codable, Sendable, Equatable {
    let count: Int
    let latest: [Greeting]
}

/// POST /api/v1/hello
struct NewGreeting: Codable, Sendable, Equatable {
    static let maxLength = 200
    let message: String
}

// MARK: Accounts and sessions

/// GET /api/v1/me
struct Account: Codable, Sendable, Equatable, Identifiable {
    let id: UUID
    let username: String
    let email: String
    let name: String
    let createdAt: Date
    /// Your profile (Cycle 19). Missing from servers before 0.20.0.
    var bio: String? = nil
    /// The color behind your initials ("#3366CC"), or nil (the app picks one).
    var color: String? = nil
    /// Your profile photo (GET /photos/{id}/link), or nil.
    var photoId: UUID? = nil

    /// The photo id as the server writes it (lowercase), for the picture store.
    var photoKey: String? { photoId?.uuidString.lowercased() }
}

/// PATCH /api/v1/me (Cycle 19): only what's set is sent. `color` and
/// `photoId` can also be sent as null: `.some(nil)` lets the app pick a
/// color again, or removes your photo.
struct ProfileChanges: Encodable, Sendable, Equatable {
    var name: String?
    var username: String?
    var bio: String?
    var color: String??
    var photoId: UUID??

    var isEmpty: Bool { name == nil && username == nil && bio == nil && color == nil && photoId == nil }

    private enum CodingKeys: String, CodingKey { case name, username, bio, color, photoId }

    func encode(to encoder: Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encodeIfPresent(name, forKey: .name)
        try container.encodeIfPresent(username, forKey: .username)
        try container.encodeIfPresent(bio, forKey: .bio)
        if let color {
            if let color { try container.encode(color, forKey: .color) } else { try container.encodeNil(forKey: .color) }
        }
        if let photoId {
            if let photoId {
                try container.encode(photoId.uuidString.lowercased(), forKey: .photoId)
            } else {
                try container.encodeNil(forKey: .photoId)
            }
        }
    }
}

/// POST /api/v1/me/photo/uploads: where to send a new profile photo.
struct PhotoUpload: Codable, Sendable, Equatable {
    let photoId: UUID
    let url: String
    let fields: [String: String]
}

/// GET /api/v1/photos/{id}/link
struct PhotoLink: Codable, Sendable, Equatable {
    let url: String
}

/// POST /api/v1/auth/signin
struct SignInRequest: Codable, Sendable, Equatable {
    let login: String
    let password: String
    var client = "ios"
    let deviceName: String
}

/// POST /api/v1/auth/signup
struct SignUpRequest: Codable, Sendable, Equatable {
    let name: String
    let username: String
    let email: String
    let password: String
    var client = "ios"
    let deviceName: String
    /// A group's invite link code: the new account joins that group too.
    /// Required when the server's sign-up is invite-only. Left out when nil.
    var inviteCode: String?
}

/// The answer to sign-in and sign-up. Apps get a token; keep it in the Keychain.
struct SignedIn: Codable, Sendable, Equatable {
    let account: Account
    let token: String?
    /// Sign-up with an invite code: the group the new account is now in.
    var joined: JoinedGroup?
}

/// The group a new account joined as it was made (SpaceBrief, in part).
struct JoinedGroup: Codable, Sendable, Equatable {
    let id: String
    let name: String
}

/// GET /api/v1/me/sessions: one signed-in device.
struct DeviceSession: Codable, Sendable, Equatable, Identifiable {
    let id: UUID
    let client: String
    let deviceName: String
    let createdAt: Date
    let lastUsedAt: Date
    let current: Bool
}

/// The rules the server applies (app/accounts/rules.py), checked here first
/// so mistakes show before sending.
enum AccountRules {
    static let minPasswordLength = 8

    static func usernameProblem(_ username: String) -> String? {
        let ok = username.wholeMatch(of: /[a-z0-9_.]{3,20}/) != nil
        return ok ? nil : "Use 3–20 lowercase letters, numbers, dots, or underscores."
    }

    static func passwordProblem(_ password: String) -> String? {
        password.count < minPasswordLength ? "Use at least \(minPasswordLength) characters." : nil
    }

    static let maxBioLength = 300

    static func nameProblem(_ name: String) -> String? {
        let trimmed = name.trimmingCharacters(in: .whitespaces)
        if trimmed.isEmpty { return "Add your name." }
        return trimmed.count > 100 ? "Use at most 100 characters for your name." : nil
    }

    static func emailProblem(_ email: String) -> String? {
        let ok = email.count <= 254 && email.wholeMatch(of: /[^\s@]+@[^\s@]+\.[^\s@]+/) != nil
        return ok ? nil : "That doesn’t look like an email address."
    }

    /// The first problem in a new account's details, starting with the box
    /// it's about ("Email: That doesn’t look like an email address."), so
    /// it's clear which box to fix even once the boxes are filled in.
    static func signUpProblem(username: String, email: String, password: String) -> String? {
        if let problem = usernameProblem(username) { return "Username: \(problem)" }
        if let problem = emailProblem(email) { return "Email: \(problem)" }
        if let problem = passwordProblem(password) { return "Password: \(problem)" }
        return nil
    }
}
