import Foundation

// A group's Board and Forum (Cycle 13; docs/dev_plan_3.md). Each is a module
// on the group's page, so it's found by the group and the module's id.
typealias Board = Components.Schemas.BoardOut
typealias BoardPost = Components.Schemas.PostOut
typealias BoardComment = Components.Schemas.CommentOut
typealias Forum = Components.Schemas.ForumOut
typealias ForumThread = Components.Schemas.ThreadOut
typealias ForumReply = Components.Schemas.ReplyOut

extension EventsAPI {
    // MARK: Board

    func board(in spaceID: String, module moduleID: String) async throws(APIError) -> Board {
        try await call { try await client.board(path: .init(spaceId: spaceID, moduleId: moduleID)).ok.body.json }
    }

    /// Post on the Board. The id is made here, so sending it twice makes one post.
    func post(title: String, body: String, in spaceID: String, module moduleID: String) async throws(APIError) -> BoardPost {
        let id = UUID().uuidString.lowercased()
        return try await call {
            try await client.createPost(
                path: .init(spaceId: spaceID, moduleId: moduleID),
                body: .json(.init(id: id, title: title, body: body))
            ).created.body.json
        }
    }

    func like(_ postID: String, _ like: Bool) async throws(APIError) -> BoardPost {
        try await call { try await client.likePost(path: .init(postId: postID), body: .json(.init(like: like))).ok.body.json }
    }

    /// You've seen it: it's no longer unread.
    func see(_ postID: String) async throws(APIError) -> BoardPost {
        try await call { try await client.seePost(path: .init(postId: postID), body: .json(.init(seen: true))).ok.body.json }
    }

    func comment(on postID: String, _ body: String) async throws(APIError) -> BoardPost {
        let id = UUID().uuidString.lowercased()
        return try await call {
            try await client.createComment(path: .init(postId: postID), body: .json(.init(id: id, body: body)))
                .created.body.json
        }
    }

    // MARK: Forum

    func forum(in spaceID: String, module moduleID: String) async throws(APIError) -> Forum {
        try await call { try await client.forum(path: .init(spaceId: spaceID, moduleId: moduleID)).ok.body.json }
    }

    func startThread(title: String, body: String, in spaceID: String, module moduleID: String) async throws(APIError) -> ForumThread {
        let id = UUID().uuidString.lowercased()
        return try await call {
            try await client.createThread(
                path: .init(spaceId: spaceID, moduleId: moduleID),
                body: .json(.init(id: id, title: title, body: body))
            ).created.body.json
        }
    }

    /// Reply to the thread, or (with `parent`) to one of its replies.
    func reply(in threadID: String, _ body: String, to parent: String? = nil) async throws(APIError) -> ForumThread {
        let id = UUID().uuidString.lowercased()
        return try await call {
            try await client.createReply(path: .init(threadId: threadID), body: .json(.init(id: id, body: body, parentId: parent)))
                .created.body.json
        }
    }

    func follow(_ threadID: String, _ follow: Bool) async throws(APIError) -> ForumThread {
        try await call {
            try await client.followThread(path: .init(threadId: threadID), body: .json(.init(follow: follow))).ok.body.json
        }
    }

    /// You opened it: its replies so far aren't new any more.
    func see(thread threadID: String) async throws(APIError) -> ForumThread {
        try await call { try await client.seeThread(path: .init(threadId: threadID)).ok.body.json }
    }
}
