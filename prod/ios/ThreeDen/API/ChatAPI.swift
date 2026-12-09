import Foundation

// Messages (Cycle 14; docs/dev_plan_3.md): direct conversations, small ones
// with a few people, and each group's Chat module. Also blocking.
typealias ConversationList = Components.Schemas.ConversationList
typealias ConversationBrief = Components.Schemas.ConversationBrief
typealias Conversation = Components.Schemas.ConversationOut
typealias ChatMessage = Components.Schemas.MessageOut
typealias ChatReaction = Components.Schemas.Reaction
typealias ReadState = Components.Schemas.ReadOut
/// A message from one of your groups' chats, for Home (Cycle 16).
typealias HomeMessage = Components.Schemas.HomeMessage

extension EventsAPI {
    // MARK: Conversations

    /// Yours, the newest message first, with unread counts and the total.
    func conversations() async throws(APIError) -> ConversationList {
        try await call { try await client.conversations().ok.body.json }
    }

    /// One person: your direct conversation with them (made if it's new).
    /// Several: a new small conversation. The id is made here, so sending it
    /// twice makes one.
    func startConversation(with people: [String], name: String = "") async throws(APIError) -> Conversation {
        let id = UUID().uuidString.lowercased()
        return try await call {
            try await client.startConversation(body: .json(.init(id: id, people: people, name: name))).ok.body.json
        }
    }

    /// A conversation with its newest 50 messages.
    func conversation(_ id: String) async throws(APIError) -> Conversation {
        try await call { try await client.conversation(path: .init(conversationId: id)).ok.body.json }
    }

    /// The 50 messages before `before`, oldest first.
    func earlierMessages(in id: String, before: String) async throws(APIError) -> Components.Schemas.MessagePage {
        try await call {
            try await client.earlierMessages(path: .init(conversationId: id), query: .init(before: before)).ok.body.json
        }
    }

    func renameConversation(_ id: String, to name: String) async throws(APIError) -> Conversation {
        try await call {
            try await client.renameConversation(path: .init(conversationId: id), body: .json(.init(name: name))).ok.body.json
        }
    }

    func leaveConversation(_ id: String) async throws(APIError) {
        _ = try await call { try await client.leaveConversation(path: .init(conversationId: id)).noContent }
    }

    /// You've read it up to this message.
    func markRead(conversation id: String, upTo messageID: String) async throws(APIError) -> ReadState {
        try await call {
            try await client.readConversation(path: .init(conversationId: id), body: .json(.init(upTo: messageID)))
                .ok.body.json
        }
    }

    /// A group's Chat module: its conversation (made the first time).
    func groupChat(in spaceID: String, module moduleID: String) async throws(APIError) -> Conversation {
        try await call { try await client.groupChat(path: .init(spaceId: spaceID, moduleId: moduleID)).ok.body.json }
    }

    // MARK: Messages

    /// Send a message, maybe quoting another. The id is made here, so
    /// sending it twice sends it once.
    func send(_ body: String, in conversationID: String, replyingTo replyID: String? = nil,
              id: String = UUID().uuidString.lowercased()) async throws(APIError) -> ChatMessage {
        try await call {
            try await client.sendMessage(
                path: .init(conversationId: conversationID),
                body: .json(.init(id: id, body: body, replyToId: replyID))
            ).created.body.json
        }
    }

    func editMessage(_ id: String, to body: String) async throws(APIError) -> ChatMessage {
        try await call { try await client.editMessage(path: .init(messageId: id), body: .json(.init(body: body))).ok.body.json }
    }

    func deleteMessage(_ id: String) async throws(APIError) -> ChatMessage {
        try await call { try await client.deleteMessage(path: .init(messageId: id)).ok.body.json }
    }

    /// Add your 👍 ❤️ 😂 or 🎉, or (on: false) take it back.
    func react(to id: String, with emoji: ChatReaction, on: Bool) async throws(APIError) -> ChatMessage {
        try await call {
            try await client.react(path: .init(messageId: id), body: .json(.init(emoji: emoji, on: on))).ok.body.json
        }
    }

    // MARK: Group chats on Home (Cycle 16)

    /// The newest messages from all your groups' chats together, newest
    /// first, 20 at a time: those before `before` if it's given.
    func groupMessages(before: String? = nil) async throws(APIError) -> Components.Schemas.HomeMessages {
        try await call { try await client.groupMessages(query: .init(before: before)).ok.body.json }
    }

    /// Show a group's chat on your Home, or hide it.
    func showOnHome(_ conversationID: String, _ shown: Bool) async throws(APIError) -> ConversationBrief {
        try await call {
            try await client.showOnHome(path: .init(conversationId: conversationID), body: .json(.init(shown: shown)))
                .ok.body.json
        }
    }

    // MARK: Blocking

    func blocked() async throws(APIError) -> [Person] {
        try await call { try await client.blocks().ok.body.json.people }
    }

    /// Block someone, or unblock them. They aren't told.
    func block(_ accountID: String, _ blocked: Bool) async throws(APIError) -> [Person] {
        try await call {
            try await client.block(path: .init(accountId: accountID), body: .json(.init(blocked: blocked))).ok.body.json.people
        }
    }
}
