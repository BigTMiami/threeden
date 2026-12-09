import Foundation
import Observation

/// Group chats on Home (Cycle 16; docs/dev_plan_3.md): the newest messages
/// from all your groups' chats together, newest first, each with its group.
/// You can reply from Home (the reply goes to that group's chat, quoting the
/// message) and choose which groups' chats show here. Seeing a message here
/// doesn't mark it read: opening the chat or replying does.
@MainActor
@Observable
final class GroupChatsModel {
    private(set) var messages: [HomeMessage] = []
    /// There are earlier messages to load.
    private(set) var more = false
    /// Your groups' chats, for Choose groups.
    private(set) var chats: [ConversationBrief] = []
    private(set) var loaded = false
    private(set) var error: String?

    let api: EventsAPI
    let meID: String
    private let onError: @MainActor (APIError) -> Void

    init(api: EventsAPI, meID: String, onError: @escaping @MainActor (APIError) -> Void = { _ in }) {
        self.api = api
        self.meID = meID.lowercased()
        self.onError = onError
    }

    /// The newest page again. Earlier pages already loaded stay below it.
    func load() async {
        do {
            let found = try await api.groupMessages()
            let all = try await api.conversations()
            let oldest = found.messages.last?.createdAt ?? .distantPast
            let earlier = messages.filter { $0.createdAt < oldest }
            messages = found.messages + earlier
            more = earlier.isEmpty ? found.more : more
            chats = all.conversations.filter { $0.kind == .group }
            error = nil
        } catch {
            self.error = error.localizedDescription
            onError(error)
        }
        loaded = true
    }

    /// The next page, older than the oldest shown.
    func loadEarlier() async {
        guard let last = messages.last else { return }
        do {
            let found = try await api.groupMessages(before: last.id)
            let have = Set(messages.map(\.id))
            messages += found.messages.filter { !have.contains($0.id) }
            more = found.more
        } catch {
            self.error = error.localizedDescription
        }
    }

    /// Reply in the message's group chat, quoting it. Nil once it's sent;
    /// otherwise why not.
    func reply(to message: HomeMessage, _ text: String) async -> String? {
        let body = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !body.isEmpty else { return "Write something first." }
        do {
            _ = try await api.send(body, in: message.conversationId, replyingTo: message.id)
        } catch {
            return error.localizedDescription
        }
        await load()
        // Replying read the chat: the Messages tab's number changes.
        if let total = try? await api.conversations().unread {
            NotificationCenter.default.post(name: .chatUnreadChanged, object: total)
        }
        return nil
    }

    /// Show a group's chat on your Home, or hide it.
    func show(_ chat: ConversationBrief, _ shown: Bool) async {
        do {
            let changed = try await api.showOnHome(chat.id, shown)
            chats = chats.map { $0.id == changed.id ? changed : $0 }
            messages = []  // its messages come or go
            await load()
        } catch {
            self.error = error.localizedDescription
        }
    }

    // MARK: Words (no state; tested on their own)

    /// "Maya in 14 Juniper Lane", or "You in 14 Juniper Lane".
    nonisolated static func heading(_ message: HomeMessage, meID: String) -> String {
        let who = message.author?.id == meID.lowercased() ? "You" : message.author?.name ?? "Former member"
        return "\(who) in \(message.space.name)"
    }

    /// The quoted message's first line: "↩ Maya: Who's around Saturday?".
    nonisolated static func quote(_ message: HomeMessage) -> String? {
        guard let quote = message.replyTo else { return nil }
        let who = quote.author.map { $0.name.split(separator: " ").first.map(String.init) ?? $0.name } ?? "Someone"
        return "↩ \(who): \(quote.deleted ? "Message deleted" : quote.body)"
    }
}
