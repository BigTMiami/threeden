import Foundation
import Testing
@testable import ThreeDen

/// A group's Board and Forum on the phone (Cycle 13): loading, posting,
/// commenting, liking, replies as a tree, the cards, notifications, and the
/// live message.
@MainActor
struct BoardsTests {
    nonisolated static let juniper = "f100fa1f-e31c-5ebe-a154-337c55391ad0"
    nonisolated static let leo = "a0000000-0000-4000-8000-000000000001"
    nonisolated static let rent = "01930000-0000-7000-8000-0000000000c1"

    nonisolated static func person(_ name: String) -> String {
        #"{"id":"\#(leo)","name":"\#(name)","username":"\#(name.lowercased())"}"#
    }

    nonisolated static func post(title: String = "Rent", likes: String = "[]", comments: String = "[]", seen: Bool = false) -> String {
        """
        {"id":"\(rent)","space_id":"\(juniper)","module_id":"mod-board","author":\(person("Maya")),
         "title":"\(title)","body":"Rent is due Friday","pinned":true,"pinned_at":"2026-12-07T15:00:00Z",
         "pin_until":null,"created_at":"2026-12-07T15:00:00Z","edited_at":null,"liked_by":\(likes),
         "seen":\(seen),"comments":\(comments),"allowed":{"edit":false,"delete":false,"pin":false}}
        """
    }

    nonisolated static let comment = #"[{"id":"c1","author":\#(person("Leo")),"body":"Paid","created_at":"2026-12-07T16:00:00Z","edited_at":null,"allowed":{"edit":true,"delete":true}}]"#

    /// A fake server: the Board, and a log of what was sent.
    final class Server: @unchecked Sendable {
        private let lock = NSLock()
        private var _sent: [(String, String)] = []
        var sent: [(String, String)] { lock.withLock { _sent } }

        func client() -> EventsAPI {
            let tokens = TokenStore(keychain: nil)
            tokens.set("good-token")
            let api = APIClient(baseURL: URL(string: "http://test.local:8080")!, tokens: tokens) { [self] request in
                let path = request.url!.path()
                let method = request.httpMethod ?? "GET"
                lock.withLock { _sent.append((method, path)) }
                let (status, body): (Int, String) = switch (method, path) {
                case ("GET", "/api/v1/spaces/\(BoardsTests.juniper)/boards/mod-board"):
                    (200, #"{"space_id":"\#(BoardsTests.juniper)","module_id":"mod-board","posts":[\#(BoardsTests.post())],"unread":1,"allowed":{"post":true,"pin":false,"moderate":false}}"#)
                case ("PUT", "/api/v1/board-posts/\(BoardsTests.rent)/like"):
                    (200, BoardsTests.post(likes: #"["\#(BoardsTests.leo)"]"#, seen: true))
                case ("PUT", "/api/v1/board-posts/\(BoardsTests.rent)/seen"):
                    (200, BoardsTests.post(seen: true))
                case ("POST", "/api/v1/board-posts/\(BoardsTests.rent)/comments"):
                    (201, BoardsTests.post(comments: BoardsTests.comment, seen: true))
                default:
                    (404, #"{"detail":"Not found."}"#)
                }
                let response = HTTPURLResponse(
                    url: request.url!, statusCode: status, httpVersion: nil,
                    headerFields: ["Content-Type": "application/json"])!
                return (Data(body.utf8), response)
            }
            return EventsAPI(api: api)
        }
    }

    private func board(_ server: Server) async -> BoardModel {
        let model = BoardModel(spaceID: Self.juniper, moduleID: "mod-board", meID: Self.leo, api: server.client())
        await model.load()
        return model
    }

    @Test func theBoardLoadsAndItsCardSaysSo() async {
        let model = await board(Server())
        #expect(model.posts.map(\.title) == ["Rent"])
        #expect(model.canPost)
        let (first, detail) = BoardModel.cardLines(model.board)
        #expect(first == "📌 Rent" && detail == "Maya · 1 unread")
        #expect(BoardModel.cardLines(nil) == ("", ""))
    }

    @Test func likingSeeingAndCommenting() async throws {
        let server = Server()
        let model = await board(server)
        let rent = try #require(model.post(Self.rent))
        await model.see(rent)
        #expect(model.board?.unread == 0)
        await model.toggleLike(try #require(model.post(Self.rent)))
        #expect(model.likes(try #require(model.post(Self.rent))))
        await model.comment(on: try #require(model.post(Self.rent)), "  Paid ")
        #expect(model.post(Self.rent)?.comments.map(\.body) == ["Paid"])
        #expect(server.sent.map(\.0) == ["GET", "PUT", "PUT", "POST"])
    }

    @Test func emptyPostsAreRefusedHere() async {
        let model = await board(Server())
        #expect(await model.post(title: " ", body: "\n") == "Write something first.")
    }

    @Test func repliesAsATree() throws {
        func reply(_ id: String, _ parent: String?) -> String {
            let parentJSON = parent.map { "\"\($0)\"" } ?? "null"
            return #"{"id":"\#(id)","parent_id":\#(parentJSON),"author":null,"body":"\#(id)","deleted":false,"created_at":"2026-12-07T15:00:00Z","edited_at":null,"allowed":{"edit":false,"delete":false}}"#
        }
        let json = "[" + [reply("a", nil), reply("b", nil), reply("a1", "a"), reply("a1x", "a1"), reply("orphan", "gone")]
            .joined(separator: ",") + "]"
        let decoder = JSONDecoder()
        decoder.dateDecodingStrategy = .iso8601
        let replies = try decoder.decode([ForumReply].self, from: Data(json.utf8))
        let tree = ForumModel.tree(replies).map { "\($0.reply.id):\($0.depth)" }
        #expect(tree == ["a:0", "a1:1", "a1x:2", "b:0", "orphan:0"])
    }

    @Test func boardNotificationsAndPushesOpenThePost() {
        let place = NotificationTarget.BoardPlace(spaceID: Self.juniper, moduleID: "mod-board", postID: Self.rent, threadID: nil)
        #expect(NotificationTarget(eventID: nil, spaceID: Self.juniper, kind: "board_post", moduleID: "mod-board",
                                   postID: Self.rent) == .board(place))
    }

    @Test func liveBoardAndForumMessages() {
        typealias M = LiveConnection.Message
        #expect(M(#"{"t":"board","space":"s1","module":"m1"}"#) == .change(.board(space: "s1", module: "m1")))
        #expect(M(#"{"t":"forum","space":"s1","module":"m2"}"#) == .change(.board(space: "s1", module: "m2")))
        #expect(M(#"{"t":"board","space":"s1"}"#) == nil)
    }
}
