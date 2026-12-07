import Foundation

// Making groups and bringing people in (Cycle 6), through the same generated
// client as EventsAPI.
typealias Member = Components.Schemas.MemberOut
typealias Role = Components.Schemas.Role
typealias Invite = Components.Schemas.InviteOut
typealias InvitePreview = Components.Schemas.InvitePreview
typealias JoinRequest = Components.Schemas.JoinRequestOut
typealias SpaceVisibility = Components.Schemas.SpaceVisibility

extension EventsAPI {
    // MARK: Groups

    /// A new group; you're its owner, and it comes with an invite link.
    func createGroup(name: String, description: String, visibility: SpaceVisibility) async throws(APIError) -> Space {
        try await call {
            try await client.createSpace(
                body: .json(.init(name: name, description: description, visibility: visibility, joining: .invite))
            ).created.body.json
        }
    }

    func space(_ id: String) async throws(APIError) -> Space {
        try await call { try await client.readSpace(path: .init(spaceId: id)).ok.body.json }
    }

    func deleteGroup(_ id: String) async throws(APIError) {
        try await call { _ = try await client.deleteSpace(path: .init(spaceId: id)).noContent }
    }

    // MARK: Members

    /// Owner and admins first, then by name.
    func members(of spaceID: String) async throws(APIError) -> [Member] {
        try await call { try await client.spaceMembers(path: .init(spaceId: spaceID)).ok.body.json }
    }

    /// Make someone an admin or a member (admins and the owner).
    func setRole(_ role: Role, of accountID: String, in spaceID: String) async throws(APIError) {
        try await call {
            _ = try await client.changeRole(
                path: .init(spaceId: spaceID, accountId: accountID), body: .json(.init(role: role))
            ).ok
        }
    }

    /// Remove someone, or, with your own id, leave.
    func remove(_ accountID: String, from spaceID: String) async throws(APIError) {
        try await call {
            _ = try await client.removeMember(path: .init(spaceId: spaceID, accountId: accountID)).noContent
        }
    }

    /// Hand the group to another member; you become an admin.
    func handOver(_ spaceID: String, to accountID: String) async throws(APIError) {
        try await call {
            _ = try await client.transferOwnership(
                path: .init(spaceId: spaceID), body: .json(.init(accountId: accountID))
            ).ok
        }
    }

    // MARK: Invite links

    /// The group's working link, or nil if it's off or expired.
    func invite(for spaceID: String) async throws(APIError) -> Invite? {
        try await call { try await client.readInvite(path: .init(spaceId: spaceID)).ok.body.json.invite }
    }

    /// A new link; the old one stops working.
    func newInvite(for spaceID: String) async throws(APIError) -> Invite {
        try await call { try await client.resetInvite(path: .init(spaceId: spaceID)).ok.body.json }
    }

    /// What a link is for, before joining.
    func previewInvite(_ code: String) async throws(APIError) -> InvitePreview {
        try await call { try await client.previewInvite(path: .init(code: code)).ok.body.json }
    }

    /// Join the group (in already: nothing changes).
    func acceptInvite(_ code: String) async throws(APIError) -> Space {
        try await call { try await client.acceptInvite(path: .init(code: code)).ok.body.json }
    }

    // MARK: Join requests

    func joinRequests(for spaceID: String) async throws(APIError) -> [JoinRequest] {
        try await call { try await client.joinRequests(path: .init(spaceId: spaceID)).ok.body.json }
    }

    /// Say yes (they become a member) or no.
    func answerRequest(from accountID: String, in spaceID: String, yes: Bool) async throws(APIError) {
        try await call {
            if yes {
                _ = try await client.acceptJoinRequest(path: .init(spaceId: spaceID, accountId: accountID)).ok
            } else {
                _ = try await client.declineJoinRequest(path: .init(spaceId: spaceID, accountId: accountID)).noContent
            }
        }
    }
}

/// Invite links, as people share them: the code alone, the web link
/// (`…/#join-<code>`), or the app's (`threeden://join/<code>`).
enum InviteLink {
    static let scheme = "threeden"

    /// The code in a pasted link (or a whole pasted invite message), or nil
    /// if there isn't one.
    static func code(from text: String) -> String? {
        let text = text.trimmingCharacters(in: .whitespacesAndNewlines)
        var candidate = text
        for marker in ["#join-", "\(scheme)://join/"] {
            if let range = text.range(of: marker, options: .caseInsensitive) {
                // The letters and digits after it; whatever follows isn't the code.
                candidate = String(text[range.upperBound...].prefix { $0.isASCII && ($0.isLetter || $0.isNumber) })
                break
            }
        }
        candidate = candidate.lowercased()
        let allowed = CharacterSet(charactersIn: "abcdefghijklmnopqrstuvwxyz0123456789")
        guard (8...20).contains(candidate.count),
              candidate.unicodeScalars.allSatisfy(allowed.contains) else { return nil }
        return candidate
    }

    /// What the Share button sends: one piece of text with both links, so
    /// Copy keeps the web link too (a link shared beside its text is lost).
    static func message(group: String, code: String, server: URL) -> String {
        "Join \(group) on 3den: \(web(code, server: server).absoluteString)\n\nWith the 3den app: \(app(code).absoluteString)"
    }

    /// The web link, which works for anyone (with or without the app).
    static func web(_ code: String, server: URL) -> URL {
        URL(string: "\(server.absoluteString)/index.html#join-\(code)")!
    }

    /// The link that opens the app.
    static func app(_ code: String) -> URL {
        URL(string: "\(scheme)://join/\(code)")!
    }
}

extension Role {
    var label: String {
        switch self {
        case .owner: "Owner"
        case .admin: "Admin"
        case .member: "Member"
        }
    }
}
