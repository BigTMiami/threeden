import Foundation

// Group covers and inviting people who are already on 3den (Cycle 17;
// docs/dev_plan_3.md), and event covers (Cycle 18).
typealias Cover = Components.Schemas.Cover
typealias EventCover = Components.Schemas.EventCover
typealias Invitation = Components.Schemas.InvitationOut
typealias MyInvitation = Components.Schemas.MyInvitation

extension EventsAPI {
    // MARK: Covers

    /// An upload link for a cover photo (for those who can change the cover).
    func startCoverUpload(size: Int, in spaceID: String, name: String = "cover.jpg") async throws(APIError) -> UploadTicket {
        let id = UUID().uuidString.lowercased()
        return try await call {
            try await client.startCoverUpload(
                path: .init(spaceId: spaceID),
                body: .json(.init(id: id, name: name, size: size, _type: "image/jpeg"))
            ).created.body.json
        }
    }

    /// An upload link for an event's cover photo (Cycle 18), for those who can
    /// add events to the group. It works before the event is made.
    func startEventCoverUpload(size: Int, in spaceID: String, name: String = "cover.jpg") async throws(APIError) -> UploadTicket {
        let id = UUID().uuidString.lowercased()
        return try await call {
            try await client.startEventCoverUpload(
                path: .init(spaceId: spaceID),
                body: .json(.init(id: id, name: name, size: size, _type: "image/jpeg"))
            ).created.body.json
        }
    }

    /// Save just the group's cover. Returns the group, with its new cover.
    func setCover(_ cover: Cover, in spaceID: String) async throws(APIError) -> Space {
        try await call { try await client.saveCover(path: .init(spaceId: spaceID), body: .json(cover)).ok.body.json }
    }

    // MARK: A group's invitations

    /// Who's been invited and hasn't answered yet.
    func invitations(in spaceID: String) async throws(APIError) -> [Invitation] {
        try await call { try await client.invitations(path: .init(spaceId: spaceID)).ok.body.json }
    }

    /// Invite someone by username, or (picked from the suggestions) by id.
    func invite(username: String? = nil, accountID: String? = nil, to spaceID: String) async throws(APIError) -> Invitation {
        try await call {
            try await client.invite(
                path: .init(spaceId: spaceID), body: .json(.init(username: username, accountId: accountID))
            ).created.body.json
        }
    }

    func cancelInvitation(of accountID: String, in spaceID: String) async throws(APIError) {
        _ = try await call {
            try await client.cancelInvitation(path: .init(spaceId: spaceID, accountId: accountID)).noContent
        }
    }

    /// People in your other groups who aren't in this one or invited to it.
    func peopleToInvite(to spaceID: String) async throws(APIError) -> [Person] {
        try await call { try await client.peopleToInvite(path: .init(spaceId: spaceID)).ok.body.json }
    }

    // MARK: Yours

    /// Groups you've been invited to, newest first.
    func myInvitations() async throws(APIError) -> [MyInvitation] {
        try await call { try await client.myInvitations().ok.body.json }
    }

    /// Say yes: you're in the group.
    func acceptInvitation(to spaceID: String) async throws(APIError) -> Space {
        try await call { try await client.acceptInvitation(path: .init(spaceId: spaceID)).ok.body.json }
    }

    /// Say no. Whoever invited you isn't told.
    func declineInvitation(to spaceID: String) async throws(APIError) {
        _ = try await call { try await client.declineInvitation(path: .init(spaceId: spaceID)).noContent }
    }
}
