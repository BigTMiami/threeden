import Foundation
import Testing
@testable import ThreeDen

/// Messages on the phone (Cycle 14): the list, titles and unread, sending
/// (the id made here, quoting a message), the live messages, the push that
/// opens a conversation, and the Messages setting.
@MainActor
struct ChatTests {
    nonisolated static let me = "a0000000-0000-4000-8000-000000000001"
    nonisolated static let maya = "a0000000-0000-4000-8000-000000000002"
    nonisolated static let grace = "a0000000-0000-4000-8000-000000000003"
    nonisolated static let direct = "c0000000-0000-7000-8000-000000000001"
    nonisolated static let first = "d0000000-0000-7000-8000-000000000001"

    nonisolated static func person(_ id: String, _ name: String) -> String {
        #"{"id":"\#(id)","name":"\#(name)","username":"\#(name.lowercased().split(separator: " ")[0])"}"#
    }

    nonisolated static func message(_ id: String, by author: String, _ name: String, _ body: String,
                                    deleted: Bool = false, replyTo: String = "null") -> String {
        """
        {"id":"\(id)","conversation_id":"\(direct)","author":\(person(author, name)),"body":"\(body)",
         "reply_to":\(replyTo),"created_at":"2026-12-08T15:00:00Z","edited_at":null,"deleted":\(deleted),
         "reactions":[{"emoji":"👍","people":["\(me)"]}],"allowed":{"edit":false,"delete":false}}
        """
    }

    nonisolated static let allowed = #""on_home":false,"allowed":{"send":true,"rename":false,"leave":false}"#

    nonisolated static var conversationJSON: String {
        """
        {"id":"\(direct)","kind":"direct","name":"","space":null,"module_id":null,
         "people":[\(person(me, "Leo Lane")),\(person(maya, "Maya Okafor"))],
         "created_at":"2026-12-08T14:00:00Z","last_message":null,"unread":1,"read_at":null,"blocked_by_me":false,
         \(allowed),"messages":[\(message(first, by: maya, "Maya Okafor", "Soup or salad?"))],"more":false}
        """
    }

    nonisolated static var listJSON: String {
        """
        {"unread":3,"conversations":[
         {"id":"\(direct)","kind":"direct","name":"","space":null,"module_id":null,
          "people":[\(person(me, "Leo Lane")),\(person(maya, "Maya Okafor"))],
          "created_at":"2026-12-08T14:00:00Z","last_message":\(message(first, by: maya, "Maya Okafor", "Soup or salad?")),
          "unread":2,"read_at":null,"blocked_by_me":false,\(allowed)},
         {"id":"c2","kind":"group","name":"","space":{"id":"s1","slug":null,"kind":"group","name":"14 Juniper Lane","visibility":"private"},
          "module_id":"mod-chat","people":[],"created_at":"2026-12-08T14:00:00Z",
          "last_message":\(message("m2", by: me, "Leo Lane", "See you Saturday")),
          "unread":1,"read_at":null,"blocked_by_me":false,\(allowed)},
         {"id":"c3","kind":"small","name":"","space":null,"module_id":null,
          "people":[\(person(me, "Leo Lane")),\(person(maya, "Maya Okafor")),\(person(grace, "Grace Hill"))],
          "created_at":"2026-12-08T14:00:00Z","last_message":\(message("m3", by: grace, "Grace Hill", "", deleted: true)),
          "unread":0,"read_at":null,"blocked_by_me":false,\(allowed)}
        ]}
        """
    }

    nonisolated static let juniper = #"{"id":"s1","slug":null,"kind":"group","name":"14 Juniper Lane","visibility":"private"}"#

    /// Home's group chats (Cycle 16): Leo's reply, quoting Maya's unread message.
    nonisolated static var homeJSON: String {
        """
        {"more":true,"messages":[
         {"id":"m8","conversation_id":"c2","author":\(person(me, "Leo Lane")),"body":"Me!",
          "reply_to":{"id":"m7","author":\(person(maya, "Maya Okafor")),"body":"Who's around Saturday?","deleted":false},
          "created_at":"2026-12-09T15:01:00Z","edited_at":null,"deleted":false,"reactions":[],
          "allowed":{"edit":true,"delete":true},"space":\(juniper),"module_id":"mod-chat","unread":false},
         {"id":"m7","conversation_id":"c2","author":\(person(maya, "Maya Okafor")),"body":"Who's around Saturday?",
          "reply_to":null,"created_at":"2026-12-09T15:00:00Z","edited_at":null,"deleted":false,"reactions":[],
          "allowed":{"edit":false,"delete":false},"space":\(juniper),"module_id":"mod-chat","unread":true}
        ]}
        """
    }

    nonisolated static func juniperChat(onHome: Bool) -> String {
        """
        {"id":"c2","kind":"group","name":"","space":\(juniper),"module_id":"mod-chat","people":[],
         "created_at":"2026-12-08T14:00:00Z","last_message":null,"unread":0,"read_at":null,"blocked_by_me":false,
         "on_home":\(onHome),"allowed":{"send":true,"rename":false,"leave":false}}
        """
    }

    /// A fake server, with a log of what it was sent.
    final class Fake: @unchecked Sendable {
        private let lock = NSLock()
        private var _sent: [(String, String, String)] = []
        var sent: [(String, String, String)] { lock.withLock { _sent } }

        func client() -> EventsAPI {
            let tokens = TokenStore(keychain: nil)
            tokens.set("good-token")
            let api = APIClient(baseURL: URL(string: "http://test.local:8080")!, tokens: tokens) { [self] request in
                let path = request.url!.path()
                let method = request.httpMethod ?? "GET"
                let body = request.httpBody.map { String(decoding: $0, as: UTF8.self) } ?? ""
                lock.withLock { _sent.append((method, path, body)) }
                let (status, answer): (Int, String) = switch (method, path) {
                case ("GET", "/api/v1/conversations"): (200, ChatTests.listJSON)
                case ("GET", "/api/v1/conversations/\(ChatTests.direct)"): (200, ChatTests.conversationJSON)
                case ("PUT", "/api/v1/conversations/\(ChatTests.direct)/read"): (200, #"{"unread":0,"total":2}"#)
                case ("POST", "/api/v1/conversations/\(ChatTests.direct)/messages"):
                    (201, ChatTests.message("d0000000-0000-7000-8000-000000000002", by: ChatTests.me, "Leo Lane", "Soup!"))
                case ("PATCH", "/api/v1/me/notification-settings"): (200, #"{"email":"on","push":"needs","messages":"off"}"#)
                case ("GET", "/api/v1/me/group-messages"): (200, ChatTests.homeJSON)
                case ("POST", "/api/v1/conversations/c2/messages"):
                    (201, ChatTests.message("m9", by: ChatTests.me, "Leo Lane", "Me!"))
                case ("PUT", "/api/v1/conversations/c2/home"): (200, ChatTests.juniperChat(onHome: false))
                default: (404, #"{"detail":"Not found."}"#)
                }
                let response = HTTPURLResponse(
                    url: request.url!, statusCode: status, httpVersion: nil,
                    headerFields: ["Content-Type": "application/json"])!
                return (Data(answer.utf8), response)
            }
            return EventsAPI(api: api)
        }
    }

    @Test func theListTitlesAndUnread() async {
        let model = ConversationsModel(api: Fake().client(), meID: Self.me.uppercased())
        await model.load()
        #expect(model.unread == 3)
        let titles = model.conversations.map { ConversationsModel.title($0, meID: model.meID) }
        #expect(titles == ["Maya Okafor", "14 Juniper Lane", "Maya, Grace"])
        let previews = model.conversations.map { ConversationsModel.preview($0.lastMessage, meID: model.meID) }
        #expect(previews == ["Maya: Soup or salad?", "You: See you Saturday", "Message deleted"])
        #expect(model.conversations.map(\.unread) == [2, 1, 0])
    }

    @Test func titlesForNamedConversations() {
        let named = ConversationsModel.title(kind: .small, name: "Saturday ride", space: nil, people: [], meID: Self.me)
        #expect(named == "Saturday ride")
        let channel = ConversationsModel.title(
            kind: .group, name: "supplies",
            space: .init(id: "s1", kind: .group, name: "14 Juniper Lane", visibility: ._private), people: [], meID: Self.me)
        #expect(channel == "14 Juniper Lane · supplies")
    }

    @Test func sendingMakesTheIDAndQuotes() async throws {
        let fake = Fake()
        let model = ConversationModel(source: .id(Self.direct), meID: Self.me, api: fake.client())
        await model.load()
        #expect(model.messages.map(\.body) == ["Soup or salad?"])
        #expect(ConversationModel.reacted(.init(rawValue: "👍")!, to: model.messages[0], by: Self.me))
        model.replyingTo = model.messages.first
        #expect(await model.send("  Soup!  ") == nil)
        #expect(model.replyingTo == nil)
        #expect(model.messages.map(\.body) == ["Soup or salad?", "Soup!"])
        let post = try #require(fake.sent.first { $0.0 == "POST" })
        let body = try #require(try JSONSerialization.jsonObject(with: Data(post.2.utf8)) as? [String: Any])
        #expect(body["body"] as? String == "Soup!")
        #expect(body["reply_to_id"] as? String == Self.first)
        let id = try #require(body["id"] as? String)
        #expect(UUID(uuidString: id) != nil && id == id.lowercased())  // made here, lowercase
        #expect(await model.send("   ") == "Write something first.")
    }

    @Test func readingUpToTheNewest() async throws {
        let fake = Fake()
        let model = ConversationModel(source: .id(Self.direct), meID: Self.me, api: fake.client())
        await model.load()
        await model.markRead()
        let read = try #require(fake.sent.first { $0.0 == "PUT" })
        #expect(read.2.contains(Self.first))
        #expect(model.conversation?.unread == 0)
        await model.markRead()  // nothing unread now: not sent again
        #expect(fake.sent.filter { $0.0 == "PUT" }.count == 1)
    }

    @Test func liveChatMessages() {
        typealias M = LiveConnection.Message
        #expect(M(#"{"t":"chat","conversation":"c1"}"#) == .change(.chat("c1")))
        #expect(M(#"{"t":"chats"}"#) == .change(.chats))
        #expect(M(#"{"t":"chat"}"#) == nil)
    }

    @Test func aMessagePushOpensItsConversation() {
        #expect(Push.conversation(kind: "message", conversationID: "c1") == "c1")
        #expect(Push.conversation(kind: "board_post", conversationID: nil) == nil)
        // A chat @mention has the group but no module: it isn't a Board target.
        #expect(NotificationTarget(eventID: nil, spaceID: "s1", kind: "message") == nil)
    }

    @Test func theMessagesSetting() async throws {
        let fake = Fake()
        let settings = try await fake.client().saveNotificationSettings(messages: .off)
        #expect(settings.messages == .off)
        let patch = try #require(fake.sent.first { $0.0 == "PATCH" })
        let sent = try #require(try JSONSerialization.jsonObject(with: Data(patch.2.utf8)) as? [String: Any])
        #expect(sent as? [String: String] == ["messages": "off"])  // only what changes
    }

    // MARK: Group chats on Home (Cycle 16)

    @Test func groupChatsOnHome() async {
        let model = GroupChatsModel(api: Fake().client(), meID: Self.me.uppercased())
        await model.load()
        #expect(model.messages.map(\.body) == ["Me!", "Who's around Saturday?"])
        #expect(model.messages.map(\.unread) == [false, true])
        #expect(model.more)
        let headings = model.messages.map { GroupChatsModel.heading($0, meID: model.meID) }
        #expect(headings == ["You in 14 Juniper Lane", "Maya Okafor in 14 Juniper Lane"])
        #expect(GroupChatsModel.quote(model.messages[0]) == "↩ Maya: Who's around Saturday?")
        #expect(GroupChatsModel.quote(model.messages[1]) == nil)
        #expect(model.chats.map(\.id) == ["c2"])  // only the group's chat, for Choose groups
    }

    @Test func replyingFromHomeQuotesTheMessage() async throws {
        let fake = Fake()
        let model = GroupChatsModel(api: fake.client(), meID: Self.me)
        await model.load()
        let maya = try #require(model.messages.last)
        #expect(await model.reply(to: maya, "   ") == "Write something first.")
        #expect(await model.reply(to: maya, " Me! ") == nil)
        let post = try #require(fake.sent.first { $0.0 == "POST" })
        #expect(post.1 == "/api/v1/conversations/c2/messages")  // the group's chat
        let body = try #require(try JSONSerialization.jsonObject(with: Data(post.2.utf8)) as? [String: Any])
        #expect(body["body"] as? String == "Me!")
        #expect(body["reply_to_id"] as? String == "m7")
    }

    @Test func hidingAGroupsChatFromHome() async throws {
        let fake = Fake()
        let model = GroupChatsModel(api: fake.client(), meID: Self.me)
        await model.load()
        let chat = try #require(model.chats.first)
        await model.show(chat, false)
        let put = try #require(fake.sent.first { $0.0 == "PUT" })
        #expect(put.1 == "/api/v1/conversations/c2/home")
        let sent = try #require(try JSONSerialization.jsonObject(with: Data(put.2.utf8)) as? [String: Bool])
        #expect(sent == ["shown": false])
        #expect(model.chats.first?.onHome == false)
    }
}
