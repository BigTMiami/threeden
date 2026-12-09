import Foundation
import Testing
@testable import ThreeDen

/// A fake 3den server for one group, 14 Juniper Lane: Leo (you) and its
/// members, its invite link, and Olive asking to join. `myRole` decides
/// what the server says you may do; a log keeps what was asked.
private final class FakeGroupsServer: @unchecked Sendable {
    private let lock = NSLock()
    private var _requests: [(method: String, path: String, body: [String: Any]?)] = []
    var requests: [(method: String, path: String, body: [String: Any]?)] { lock.withLock { _requests } }

    var myRole = "owner"
    var roles = ["leo": "owner", "maya": "admin", "theo": "member"]
    /// Set to refuse changes with this status and message.
    var refuse: (Int, String)?

    static let juniper = "f100fa1f-e31c-5ebe-a154-337c55391ad0"
    static let ids = [
        "leo": "0193a1b2-0000-7000-8000-00000000000b",
        "maya": "0193a1b2-0000-7000-8000-00000000000a",
        "theo": "0193a1b2-0000-7000-8000-00000000000c",
        "olive": "0193a1b2-0000-7000-8000-00000000000d",
        "grace": "0193a1b2-0000-7000-8000-00000000000e",
    ]
    /// Who's invited to Juniper, and by whom (Cycle 17).
    var invited = ["olive": "leo"]
    /// Whether you have an invitation, to Eastside Mutual Aid from Grace.
    var myInvitations = true
    static let aid = "a1d0fa1f-e31c-5ebe-a154-337c55391ad0"
    static let code = "abcd2345efgh"

    func client() -> EventsAPI {
        let tokens = TokenStore(keychain: nil)
        tokens.set("good-token")
        let api = APIClient(baseURL: URL(string: "http://test.local:8080")!, tokens: tokens) { [self] request in
            let (status, body) = lock.withLock {
                let json = request.httpBody.flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] }
                _requests.append((request.httpMethod ?? "GET", request.url!.path(), json))
                return answer(request, json)
            }
            let response = HTTPURLResponse(
                url: request.url!, statusCode: status, httpVersion: nil,
                headerFields: ["Content-Type": "application/json"])!
            return (Data(body.utf8), response)
        }
        return EventsAPI(api: api)
    }

    private func answer(_ request: URLRequest, _ body: [String: Any]?) -> (Int, String) {
        let path = request.url!.path()
        let method = request.httpMethod ?? "GET"
        let group = "/api/v1/spaces/\(Self.juniper)"
        if method != "GET", let (status, detail) = refuse { return (status, #"{"detail":"\#(detail)"}"#) }
        switch (method, path) {
        case ("POST", "/api/v1/spaces"):
            return (201, spaceJSON(name: body?["name"] as? String ?? "?", role: "owner"))
        case ("GET", group):
            return (200, spaceJSON(role: myRole))
        case ("GET", "\(group)/members"):
            let members = ["leo", "maya", "theo"].filter { roles[$0] != nil }.map { name in
                #"{"account":\#(person(name)),"role":"\#(roles[name]!)","joined_at":"2026-11-20T10:00:00Z"}"#
            }
            return (200, "[\(members.joined(separator: ","))]")
        case ("GET", "\(group)/invite"):
            return (200, #"{"invite":{"code":"\#(Self.code)","created_at":"2026-11-28T10:00:00Z","expires_at":"2026-12-28T10:00:00Z","created_by":\#(person("leo"))}}"#)
        case ("POST", "\(group)/invite"):
            return (200, #"{"code":"zzzz2345efgh","created_at":"2026-11-28T11:00:00Z","expires_at":null,"created_by":\#(person("leo"))}"#)
        case ("GET", "\(group)/join-requests"):
            return (200, #"[{"account":\#(person("olive")),"created_at":"2026-11-27T10:00:00Z"}]"#)
        case ("PATCH", _) where path.hasPrefix("\(group)/members/"):
            if let name = Self.ids.first(where: { path.hasSuffix($0.value) })?.key {
                roles[name] = body?["role"] as? String
            }
            return (200, spaceJSON(role: myRole))
        case ("DELETE", _) where path.hasPrefix("\(group)/members/"):
            if let name = Self.ids.first(where: { path.hasSuffix($0.value) })?.key { roles[name] = nil }
            return (204, "")
        case ("GET", "/api/v1/invites/\(Self.code)"):
            return (200, """
                {"space":{"id":"\(Self.juniper)","slug":null,"kind":"group","name":"14 Juniper Lane","visibility":"private"},
                 "description":"The house.","member_count":3,"invited_by":\(person("leo")),"expires_at":null,"role":null}
                """)
        case ("POST", "/api/v1/invites/\(Self.code)/accept"):
            return (200, spaceJSON(role: "member"))
        // Invitations and covers (Cycle 17).
        case ("GET", "\(group)/invitations"):
            let rows = invited.keys.sorted().map { name in
                #"{"account":\#(person(name)),"invited_by":\#(person(invited[name]!)),"created_at":"2026-12-09T10:00:00Z"}"#
            }
            return (200, "[\(rows.joined(separator: ","))]")
        case ("GET", "\(group)/people-to-invite"):
            return (200, "[\(person("grace"))]")
        case ("POST", "\(group)/invitations"):
            let typed = (body?["username"] as? String)?.lowercased()
                .replacingOccurrences(of: "@", with: "").trimmingCharacters(in: .whitespaces)
            let name = typed ?? Self.ids.first { $0.value == body?["account_id"] as? String }?.key ?? "?"
            guard Self.ids[name] != nil else { return (404, #"{"detail":"There’s no one on 3den with that username."}"#) }
            invited[name] = "leo"
            return (201, #"{"account":\#(person(name)),"invited_by":\#(person("leo")),"created_at":"2026-12-09T10:00:00Z"}"#)
        case ("DELETE", _) where path.hasPrefix("\(group)/invitations/"):
            if let name = Self.ids.first(where: { path.hasSuffix($0.value) })?.key { invited[name] = nil }
            return (204, "")
        case ("GET", "/api/v1/me/invitations"):
            guard myInvitations else { return (200, "[]") }
            return (200, """
                [{"space":{"id":"\(Self.aid)","slug":null,"kind":"group","name":"Eastside Mutual Aid","visibility":"public"},
                  "description":"Neighbors helping.","member_count":12,
                  "cover":{"kind":"preset","preset":"harbor","file_id":null,"height":"short"},
                  "invited_by":\(person("grace")),"created_at":"2026-12-09T10:00:00Z"}]
                """)
        case ("POST", "/api/v1/me/invitations/\(Self.aid)/accept"):
            myInvitations = false
            return (200, spaceJSON(name: "Eastside Mutual Aid", role: "member", id: Self.aid))
        case ("DELETE", "/api/v1/me/invitations/\(Self.aid)"):
            myInvitations = false
            return (204, "")
        case ("PUT", "\(group)/cover"):
            return (200, spaceJSON(role: myRole))
        case ("GET", "/api/v1/me/spaces"):
            return (200, "[\(spaceJSON(role: myRole))]")
        case ("GET", _):
            return (404, #"{"detail":"This invite link doesn’t work."}"#)
        default:
            return (405, #"{"detail":"Method Not Allowed"}"#)
        }
    }

    private func person(_ name: String) -> String {
        #"{"id":"\#(Self.ids[name]!)","name":"\#(name.capitalized)","username":"\#(name)"}"#
    }

    private func spaceJSON(name: String = "14 Juniper Lane", role: String, id: String = juniper) -> String {
        let admin = role == "owner" || role == "admin"
        return """
            {"id":"\(id)","slug":null,"kind":"group","name":"\(name)","visibility":"private",
             "description":"The house.","role":"\(role)","member_count":\(roles.count),"joining":"invite",
             "invite_expiry":"30d","permissions":{},"version":1,"requested":false,
             "allowed":{"edit_details":\(admin),"manage_members":\(admin),"manage_roles":\(admin),
                        "share_invite":true,"create_events":true,"customize_appearance":\(admin),
                        "delete":\(role == "owner")},
             "cover":{"kind":"photo","preset":"","file_id":"c0ffee00-0000-7000-8000-000000000001","height":"tall"}}
            """
    }
}

@MainActor
private func membersModel(_ server: FakeGroupsServer) async -> MembersModel {
    let api = server.client()
    let space = try! await api.space(FakeGroupsServer.juniper)
    let model = MembersModel(space: space, meID: FakeGroupsServer.ids["leo"]!.uppercased(), api: api)
    await model.load()
    return model
}

// MARK: - Invite links

@Test func inviteCodesComeOutOfWhateverWasPasted() {
    #expect(InviteLink.code(from: "http://Tonys-Mac.local:8080/index.html#join-abcd2345efgh") == "abcd2345efgh")
    #expect(InviteLink.code(from: "  threeden://join/ABCD2345EFGH \n") == "abcd2345efgh")
    #expect(InviteLink.code(from: "abcd2345efgh") == "abcd2345efgh")
    #expect(InviteLink.code(from: "Come to the party!") == nil)
    #expect(InviteLink.code(from: "https://example.com/#join-no") == nil)
}

@Test func inviteLinksForTheWebAndTheApp() {
    let server = URL(string: "http://Tonys-Mac.local:8080")!
    #expect(InviteLink.web("abcd2345efgh", server: server).absoluteString == "http://Tonys-Mac.local:8080/index.html#join-abcd2345efgh")
    let testing = URL(string: "https://testing.threeden.com")!
    #expect(InviteLink.web("abcd2345efgh", server: testing).absoluteString == "https://testing.threeden.com/index.html#join-abcd2345efgh")
    #expect(InviteLink.app("abcd2345efgh").absoluteString == "threeden://join/abcd2345efgh")
    // What Share (and Copy) sends: both links, and pasting all of it works.
    let message = InviteLink.message(group: "PBallers!", code: "abcd2345efgh", server: testing)
    #expect(message.contains("https://testing.threeden.com/index.html#join-abcd2345efgh"))
    #expect(message.contains("threeden://join/abcd2345efgh"))
    #expect(InviteLink.code(from: message) == "abcd2345efgh")
    #expect(InviteLink.code(from: "Join PBallers! on 3den. With the 3den app: threeden://join/2qymqezu5s5y") == "2qymqezu5s5y")
}

// MARK: - Members

@Test @MainActor func theOwnerSeesEverythingAndMayChangeOthers() async {
    let model = await membersModel(FakeGroupsServer())
    #expect(model.members.map(\.account.username) == ["leo", "maya", "theo"])
    #expect(model.invite?.code == FakeGroupsServer.code)
    #expect(model.requests.map(\.account.username) == ["olive"])
    #expect(model.isOwner)
    let leo = model.members[0], maya = model.members[1], theo = model.members[2]
    #expect(model.isMe(leo))  // the id matches whatever its case
    #expect(!model.canChangeRole(of: leo) && !model.canRemove(leo))  // the owner, and you
    #expect(model.canChangeRole(of: maya) && model.canRemove(maya))
    #expect(model.canChangeRole(of: theo) && model.canRemove(theo))
    #expect(model.others.map(\.account.username) == ["maya", "theo"])
}

@Test @MainActor func aMemberSeesTheLinkButChangesNoOne() async {
    let server = FakeGroupsServer()
    server.myRole = "member"
    let model = await membersModel(server)
    #expect(model.invite?.code == FakeGroupsServer.code)  // invite only: every member shares it
    #expect(model.requests.isEmpty)
    #expect(!server.requests.contains { $0.path.hasSuffix("/join-requests") })
    #expect(model.members.allSatisfy { !model.canChangeRole(of: $0) && !model.canRemove($0) })
}

@Test @MainActor func makingSomeoneAnAdminAsksTheServerThenReloads() async {
    let server = FakeGroupsServer()
    let model = await membersModel(server)
    await model.setRole(.admin, of: model.members[2])
    let patch = server.requests.first { $0.method == "PATCH" }
    #expect(patch?.path == "/api/v1/spaces/\(FakeGroupsServer.juniper)/members/\(FakeGroupsServer.ids["theo"]!)")
    #expect(patch?.body?["role"] as? String == "admin")
    #expect(model.members.first { $0.account.username == "theo" }?.role == .admin)
}

@Test @MainActor func removingAndAnsweringRequests() async {
    let server = FakeGroupsServer()
    let model = await membersModel(server)
    await model.remove(model.members[2])
    #expect(model.members.map(\.account.username) == ["leo", "maya"])
    await model.answer(model.requests[0], yes: false)
    #expect(server.requests.contains { $0.method == "DELETE" && $0.path.hasSuffix("/join-requests/\(FakeGroupsServer.ids["olive"]!)") })
}

@Test @MainActor func aRefusalIsShownInTheServersWords() async {
    let server = FakeGroupsServer()
    let model = await membersModel(server)
    server.refuse = (409, "The owner can’t leave. Hand the group to someone else first, or delete it.")
    let left = await model.leave()
    #expect(!left)
    #expect(model.error?.hasPrefix("The owner can’t leave") == true)
    let delete = server.requests.last { $0.method == "DELETE" }
    #expect(delete?.path.hasSuffix(FakeGroupsServer.ids["leo"]!.lowercased()) == true)  // your own id: leaving
}

// MARK: - New groups, and joining

@Test @MainActor func makingAGroup() async {
    let server = FakeGroupsServer()
    let model = NewGroupModel(api: server.client())
    #expect(!model.canCreate)
    model.name = "  Book club "
    model.visibility = ._public
    let space = await model.create()
    #expect(space?.name == "Book club")
    let body = server.requests.first { $0.method == "POST" }?.body
    #expect(body?["name"] as? String == "Book club")
    #expect(body?["visibility"] as? String == "public")
    #expect(body?["joining"] as? String == "invite")
}

@Test @MainActor func joiningWithAPastedLink() async {
    let server = FakeGroupsServer()
    let rubbish = JoinModel(api: server.client())
    rubbish.text = "see you there"
    await rubbish.look()
    #expect(rubbish.error?.contains("isn’t an invite link") == true)
    #expect(server.requests.isEmpty)

    let model = JoinModel(code: "http://Tonys-Mac.local:8080/index.html#join-\(FakeGroupsServer.code)", api: server.client())
    await model.look()
    #expect(model.preview?.space.name == "14 Juniper Lane")
    #expect(model.preview?.invitedBy?.name == "Leo")
    let space = await model.join()
    #expect(space?.role == .member)
    #expect(server.requests.last?.path == "/api/v1/invites/\(FakeGroupsServer.code)/accept")
}

@Test @MainActor func aLinkThatDoesntWork() async {
    let model = JoinModel(code: "zzzzzzzzzzzz", api: FakeGroupsServer().client())
    await model.look()
    #expect(model.preview == nil)
    #expect(model.error == "This invite link doesn’t work.")
}

// MARK: - Inviting people already on 3den, and covers (Cycle 17)

@Test @MainActor func membersShowWhosInvitedAndWhoToSuggest() async {
    let model = await membersModel(FakeGroupsServer())
    #expect(model.invited.map(\.account.username) == ["olive"])
    #expect(model.invited.first?.invitedBy?.name == "Leo")
    #expect(model.suggestions.map(\.username) == ["grace"])
    // The suggestions narrow as you type, by username or name.
    model.inviteText = "@GR"
    #expect(model.matchingSuggestions.map(\.username) == ["grace"])
    model.inviteText = "zz"
    #expect(model.matchingSuggestions.isEmpty)
    // You sent Olive's, so you can cancel it.
    #expect(model.canCancel(model.invited[0]))
}

@Test @MainActor func invitingByUsernameAndFromTheSuggestions() async {
    let server = FakeGroupsServer()
    let model = await membersModel(server)
    model.inviteText = " @Theo "
    await model.invite()
    let typed = server.requests.last { $0.method == "POST" }
    #expect(typed?.path == "/api/v1/spaces/\(FakeGroupsServer.juniper)/invitations")
    #expect(typed?.body?["username"] as? String == "@Theo")
    #expect(model.sentNote?.hasPrefix("Invited Theo.") == true)
    #expect(model.inviteText.isEmpty)
    #expect(model.invited.map(\.account.username).contains("theo"))
    // Picked from the suggestions: the id goes, not the username.
    await model.invite(model.suggestions[0])
    let picked = server.requests.last { $0.method == "POST" }
    #expect(picked?.body?["account_id"] as? String == FakeGroupsServer.ids["grace"])
    #expect(picked?.body?["username"] == nil)
    // Nothing typed: nothing sent.
    let sent = server.requests.count
    await model.invite()
    #expect(server.requests.count == sent)
    #expect(model.error == "Type their username.")
}

@Test @MainActor func aUsernameNobodyHasSaysSo() async {
    let model = await membersModel(FakeGroupsServer())
    model.inviteText = "nobody"
    await model.invite()
    #expect(model.error == "There’s no one on 3den with that username.")
    #expect(model.sentNote == nil)
    #expect(model.inviteText == "nobody")  // kept, so it can be fixed
}

@Test @MainActor func cancellingAnInvitation() async {
    let server = FakeGroupsServer()
    server.invited = ["olive": "maya"]
    server.myRole = "member"
    let member = await membersModel(server)
    #expect(!member.canCancel(member.invited[0]))  // Maya sent it, and members don't manage members
    server.myRole = "owner"
    let owner = await membersModel(server)
    #expect(owner.canCancel(owner.invited[0]))
    await owner.cancel(owner.invited[0])
    #expect(server.requests.contains {
        $0.method == "DELETE" && $0.path.hasSuffix("/invitations/\(FakeGroupsServer.ids["olive"]!)")
    })
    #expect(owner.invited.isEmpty)
}

@Test @MainActor func answeringAnInvitationOnTheGroupsTab() async {
    let server = FakeGroupsServer()
    let model = GroupsModel(api: server.client())
    await model.load()
    #expect(model.invitations.map(\.space.name) == ["Eastside Mutual Aid"])
    #expect(GroupsModel.invitationLine(model.invitations[0]) == "Grace invited you · 12 members")
    #expect(model.invitations[0].cover.preset == "harbor")
    let joined = await model.answer(model.invitations[0], yes: true)
    #expect(joined?.name == "Eastside Mutual Aid")
    #expect(server.requests.contains { $0.method == "POST" && $0.path.hasSuffix("/me/invitations/\(FakeGroupsServer.aid)/accept") })
    #expect(model.invitations.isEmpty)
}

@Test @MainActor func groupsComeWithTheirCover() async {
    let model = GroupsModel(api: FakeGroupsServer().client())
    await model.load()
    #expect(model.spaces.first?.cover?.kind == .photo)
    #expect(model.spaces.first?.cover?.height == .tall)
    #expect(model.spaces.first?.allowed.customizeAppearance == true)
}

@Test @MainActor func choosingADesignOrNoCover() async {
    let server = FakeGroupsServer()
    let covers = CoverModel(api: server.client())
    let result = await covers.setDesign("harbor", in: FakeGroupsServer.juniper, height: .tall)
    if case .failure(let problem) = result { Issue.record("refused: \(problem.message)") }
    let put = server.requests.last { $0.method == "PUT" }
    #expect(put?.path == "/api/v1/spaces/\(FakeGroupsServer.juniper)/cover")
    #expect(put?.body?["kind"] as? String == "preset")
    #expect(put?.body?["preset"] as? String == "harbor")
    #expect(put?.body?["height"] as? String == "tall")
    _ = await covers.setDesign(nil, in: FakeGroupsServer.juniper)
    #expect(server.requests.last { $0.method == "PUT" }?.body?["kind"] as? String == "none")
    // Every design the website has, the phone can draw.
    #expect(CoverModel.designs.map(\.id) == ["meadow", "sunrise", "harbor", "brick", "blueprint", "night", "sand", "stripes"])
    #expect(CoverModel.design("night")?.label == "Night sky")
    #expect(CoverModel.design("nope") == nil)
}

@Test func invitationPushesOpenTheInvitation() {
    #expect(NotificationTarget(eventID: nil, spaceID: "s1", kind: "group_invited") == .invitation("s1"))
}
