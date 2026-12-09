import Foundation
import Observation

/// A group's Members screen: who's in it, the invite link, inviting people
/// already on 3den (Cycle 17), requests to join, and what you may change (the server's `allowed`, so the rules live in one
/// place). Every change reloads from the server.
@MainActor
@Observable
final class MembersModel {
    private(set) var space: Space
    private(set) var members: [Member] = []
    private(set) var invite: Invite?
    private(set) var requests: [JoinRequest] = []
    /// People invited who haven't answered yet (Cycle 17).
    private(set) var invited: [Invitation] = []
    /// People in your other groups, to pick from when inviting.
    private(set) var suggestions: [Person] = []
    /// What was typed in Invite people.
    var inviteText = ""
    /// "Invited Maya." after an invitation goes out.
    private(set) var sentNote: String?
    private(set) var error: String?
    private(set) var loaded = false
    private(set) var working = false

    /// Your account id (lowercase, as the server writes it).
    let meID: String
    let api: EventsAPI
    let onError: @MainActor (APIError) -> Void

    init(space: Space, meID: String, api: EventsAPI, onError: @escaping @MainActor (APIError) -> Void = { _ in }) {
        self.space = space
        self.meID = meID.lowercased()
        self.api = api
        self.onError = onError
    }

    func load() async {
        do {
            space = try await api.space(space.id)
            members = try await api.members(of: space.id)
            invite = space.allowed.shareInvite ? try await api.invite(for: space.id) : nil
            requests = space.allowed.manageMembers ? try await api.joinRequests(for: space.id) : []
            // Invitations (Cycle 17); an older server has none, so these don't fail the screen.
            invited = space.allowed.shareInvite ? ((try? await api.invitations(in: space.id)) ?? []) : []
            suggestions = space.allowed.shareInvite ? ((try? await api.peopleToInvite(to: space.id)) ?? []) : []
            error = nil
        } catch {
            onError(error)
            self.error = error.localizedDescription
        }
        loaded = true
    }

    var isOwner: Bool { space.role == .owner }
    func isMe(_ member: Member) -> Bool { member.account.id.lowercased() == meID }

    /// Admins and the owner change roles; never the owner's, never their own.
    func canChangeRole(of member: Member) -> Bool {
        space.allowed.manageRoles && member.role != .owner && !isMe(member)
    }

    /// `manageMembers`; never the owner or yourself (that's Leave), and only
    /// admins and the owner remove an admin.
    func canRemove(_ member: Member) -> Bool {
        space.allowed.manageMembers && member.role != .owner && !isMe(member)
            && (member.role != .admin || space.allowed.manageRoles)
    }

    /// Everyone but you, for handing the group over.
    var others: [Member] { members.filter { !isMe($0) } }

    func setRole(_ role: Role, of member: Member) async {
        await perform { [api, space] () async throws(APIError) in
            try await api.setRole(role, of: member.account.id, in: space.id)
        }
    }

    func remove(_ member: Member) async {
        await perform { [api, space] () async throws(APIError) in
            try await api.remove(member.account.id, from: space.id)
        }
    }

    // MARK: Inviting people already on 3den (Cycle 17)

    /// The suggestions that match what's typed (all of them when nothing is).
    var matchingSuggestions: [Person] {
        Self.matching(suggestions, inviteText)
    }

    nonisolated static func matching(_ people: [Person], _ text: String) -> [Person] {
        let typed = text.trimmingCharacters(in: .whitespaces).lowercased().replacingOccurrences(of: "@", with: "")
        guard !typed.isEmpty else { return people }
        return people.filter { $0.username.lowercased().contains(typed) || $0.name.lowercased().contains(typed) }
    }

    /// Invite by the typed username, or someone picked from the suggestions.
    func invite(_ person: Person? = nil) async {
        let typed = inviteText.trimmingCharacters(in: .whitespaces)
        guard person != nil || !typed.isEmpty else {
            error = "Type their username."
            return
        }
        var name = ""
        let sent = await perform { [api, space] () async throws(APIError) in
            let invitation = if let person {
                try await api.invite(accountID: person.id, to: space.id)
            } else {
                try await api.invite(username: typed, to: space.id)
            }
            name = invitation.account.name
        }
        if sent {
            inviteText = ""
            sentNote = "Invited \(name). They’ll get a notification and can say yes from their Groups tab."
        } else {
            sentNote = nil
        }
    }

    /// Whoever sent it, or anyone who manages members, can cancel it.
    func canCancel(_ invitation: Invitation) -> Bool {
        invitation.invitedBy?.id.lowercased() == meID || space.allowed.manageMembers
    }

    func cancel(_ invitation: Invitation) async {
        sentNote = nil
        await perform { [api, space] () async throws(APIError) in
            try await api.cancelInvitation(of: invitation.account.id, in: space.id)
        }
    }

    func newLink() async {
        await perform { [api, space] () async throws(APIError) in _ = try await api.newInvite(for: space.id) }
    }

    func answer(_ request: JoinRequest, yes: Bool) async {
        await perform { [api, space] () async throws(APIError) in
            try await api.answerRequest(from: request.account.id, in: space.id, yes: yes)
        }
    }

    func handOver(to member: Member) async {
        await perform { [api, space] () async throws(APIError) in
            try await api.handOver(space.id, to: member.account.id)
        }
    }

    /// Leave the group. True if you're out (the screen then closes).
    func leave() async -> Bool {
        await perform(reload: false) { [api, space, meID] () async throws(APIError) in
            try await api.remove(meID, from: space.id)
        }
    }

    /// Delete it (the owner). True if it's gone.
    func deleteGroup() async -> Bool {
        await perform(reload: false) { [api, space] () async throws(APIError) in try await api.deleteGroup(space.id) }
    }

    @discardableResult
    private func perform(reload: Bool = true, _ body: () async throws(APIError) -> Void) async -> Bool {
        working = true
        defer { working = false }
        do {
            try await body()
            error = nil
        } catch {
            onError(error)
            self.error = error.localizedDescription
            return false
        }
        if reload { await load() }
        return true
    }
}

/// Making a group (Groups tab → +).
@MainActor
@Observable
final class NewGroupModel {
    var name = ""
    var description = ""
    var visibility: SpaceVisibility = ._private
    /// A cover photo from Photos (Cycle 17), uploaded once the group is made.
    var coverPhoto: Data?
    private(set) var error: String?
    private(set) var working = false

    let api: EventsAPI
    let onError: @MainActor (APIError) -> Void

    init(api: EventsAPI, onError: @escaping @MainActor (APIError) -> Void = { _ in }) {
        self.api = api
        self.onError = onError
    }

    var canCreate: Bool { !name.trimmingCharacters(in: .whitespaces).isEmpty && !working }

    /// Make the group, then (if one was picked) give it the cover photo. If
    /// only the photo fails, the group is still made and opened: its screen
    /// offers Add a cover, so the photo can be tried again there.
    func create(covers: CoverModel? = nil) async -> Space? {
        working = true
        defer { working = false }
        do {
            var space = try await api.createGroup(
                name: name.trimmingCharacters(in: .whitespaces),
                description: description.trimmingCharacters(in: .whitespacesAndNewlines),
                visibility: visibility)
            if let coverPhoto, let covers, case .success(let withCover) = await covers.setPhoto(coverPhoto, in: space.id) {
                space = withCover
            }
            error = nil
            return space
        } catch {
            onError(error)
            self.error = error.localizedDescription
            return nil
        }
    }
}

/// Joining with an invite link: paste it (or open a threeden:// link), see
/// what it's for, then join.
@MainActor
@Observable
final class JoinModel {
    var text: String
    private(set) var preview: InvitePreview?
    private(set) var error: String?
    private(set) var working = false

    let api: EventsAPI
    let onError: @MainActor (APIError) -> Void

    init(code: String? = nil, api: EventsAPI, onError: @escaping @MainActor (APIError) -> Void = { _ in }) {
        text = code ?? ""
        self.api = api
        self.onError = onError
    }

    var code: String? { InviteLink.code(from: text) }

    /// Start over with another link.
    func clear() {
        text = ""
        preview = nil
        error = nil
    }

    func look() async {
        guard let code else {
            error = "That isn’t an invite link. It looks like …#join-abcd2345efgh."
            preview = nil
            return
        }
        working = true
        defer { working = false }
        do {
            preview = try await api.previewInvite(code)
            error = nil
        } catch {
            preview = nil
            onError(error)
            self.error = error.localizedDescription
        }
    }

    func join() async -> Space? {
        guard let code else { return nil }
        working = true
        defer { working = false }
        do {
            let space = try await api.acceptInvite(code)
            error = nil
            return space
        } catch {
            onError(error)
            self.error = error.localizedDescription
            return nil
        }
    }
}
