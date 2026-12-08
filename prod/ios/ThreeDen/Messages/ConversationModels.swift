import Foundation
import Observation

/// The Messages tab's list (Cycle 14): your conversations, the newest
/// message first, each with its unread count, and the total for the tab.
@MainActor
@Observable
final class ConversationsModel {
    private(set) var conversations: [ConversationBrief] = []
    /// Unread messages in all of them: the number on the Messages tab.
    var unread = 0
    private(set) var loaded = false
    private(set) var error: String?

    let meID: String
    let api: EventsAPI
    private let onError: @MainActor (APIError) -> Void

    init(api: EventsAPI, meID: String, onError: @escaping @MainActor (APIError) -> Void = { _ in }) {
        self.api = api
        self.meID = meID.lowercased()
        self.onError = onError
    }

    func load() async {
        do {
            let found = try await api.conversations()
            conversations = found.conversations
            unread = found.unread
            error = nil
        } catch {
            self.error = error.localizedDescription
            onError(error)
        }
        loaded = true
    }

    /// Start a conversation: one person is a direct one (the one you already
    /// have, if there is one); several make a small one. Nil and why if not.
    func start(with people: [String], name: String = "") async -> (Conversation?, String?) {
        guard !people.isEmpty else { return (nil, "Choose someone to message.") }
        do {
            let made = try await api.startConversation(
                with: people, name: people.count > 1 ? name.trimmingCharacters(in: .whitespacesAndNewlines) : "")
            await load()
            return (made, nil)
        } catch {
            return (nil, error.localizedDescription)
        }
    }

    /// Everyone you share a group with, A–Z, for "New message".
    func people() async -> [Person] {
        guard let spaces = try? await api.mySpaces() else { return [] }
        var found: [String: Person] = [:]
        for space in spaces {
            for member in (try? await api.members(of: space.id)) ?? [] where member.account.id != meID {
                found[member.account.id] = member.account
            }
        }
        return found.values.sorted { $0.name.localizedStandardCompare($1.name) == .orderedAscending }
    }

    // MARK: What a conversation is called, and its last line (no state; tested on their own)

    /// Direct: the other person. Small: its name, or the others' first names.
    /// A group's chat: the group, and its name if it has one.
    nonisolated static func title(kind: Components.Schemas.ConversationKind, name: String, space: SpaceBrief?,
                                  people: [Person], meID: String) -> String {
        switch kind {
        case .direct:
            return people.first { $0.id != meID.lowercased() }?.name ?? "Just you"
        case .group:
            let group = space?.name ?? "Group chat"
            return name.isEmpty ? group : "\(group) · \(name)"
        case .small:
            if !name.isEmpty { return name }
            let others = people.filter { $0.id != meID.lowercased() }
                .map { $0.name.split(separator: " ").first.map(String.init) ?? $0.name }
            return others.isEmpty ? "Just you" : others.joined(separator: ", ")
        }
    }

    nonisolated static func title(_ brief: ConversationBrief, meID: String) -> String {
        title(kind: brief.kind, name: brief.name, space: brief.space, people: brief.people, meID: meID)
    }

    nonisolated static func title(_ conversation: Conversation, meID: String) -> String {
        title(kind: conversation.kind, name: conversation.name, space: conversation.space,
              people: conversation.people, meID: meID)
    }

    /// "You: see you there", "Maya: are you coming?", or "Message deleted".
    nonisolated static func preview(_ message: ChatMessage?, meID: String) -> String {
        guard let message else { return "No messages yet" }
        if message.deleted { return "Message deleted" }
        let who = message.author?.id == meID.lowercased()
            ? "You" : message.author.map { $0.name.split(separator: " ").first.map(String.init) ?? $0.name } ?? "Someone"
        return "\(who): \(message.body)"
    }

    /// A group's Chat card: the newest message, and how many are unread.
    nonisolated static func cardLines(_ chat: Conversation?, meID: String) -> (String, String) {
        guard let chat, let last = chat.messages.last else { return ("", "") }
        return (preview(last, meID: meID), chat.unread == 0 ? "" : "\(chat.unread) unread")
    }
}

/// One conversation (Cycle 14): its messages, a page at a time, and
/// sending, replying, editing, deleting, reacting and reading.
@MainActor
@Observable
final class ConversationModel {
    /// Where it comes from: its id, or a group's Chat module.
    enum Source: Hashable {
        case id(String)
        case groupChat(space: String, module: String)
    }

    private(set) var conversation: Conversation?
    /// Oldest first: the newest page, plus any earlier pages loaded.
    private(set) var messages: [ChatMessage] = []
    /// There are earlier messages than these.
    private(set) var more = false
    private(set) var error: String?
    /// The message the next one quotes (Reply).
    var replyingTo: ChatMessage?
    /// True while the screen shows it, so new messages are marked read.
    var onScreen = false

    let source: Source
    let meID: String
    private let api: EventsAPI
    private let onError: @MainActor (APIError) -> Void

    init(source: Source, meID: String, api: EventsAPI, onError: @escaping @MainActor (APIError) -> Void = { _ in }) {
        self.source = source
        self.meID = meID.lowercased()
        self.api = api
        self.onError = onError
    }

    var id: String? { conversation?.id ?? { if case .id(let id) = source { id } else { nil } }() }
    var title: String { conversation.map { ConversationsModel.title($0, meID: meID) } ?? "" }
    var canSend: Bool { conversation?.allowed.send ?? false }
    var blockedByMe: Bool { conversation?.blockedByMe ?? false }
    var isDirect: Bool { conversation?.kind == .direct }
    /// The other person, in a direct conversation.
    var other: Person? { isDirect ? conversation?.people.first { $0.id != meID } : nil }

    func isMine(_ message: ChatMessage) -> Bool { message.author?.id == meID }

    /// The newest messages again. Earlier pages already loaded stay.
    func load() async {
        do {
            let found = switch source {
            case .id(let id): try await api.conversation(id)
            case .groupChat(let space, let module): try await api.groupChat(in: space, module: module)
            }
            let first = found.messages.first
            let earlier = first.map { start in messages.filter { $0.createdAt < start.createdAt } } ?? []
            if earlier.isEmpty { more = found.more }
            messages = earlier + found.messages
            conversation = found
            error = nil
            if onScreen { await markRead() }
        } catch {
            show(error)
        }
    }

    func loadEarlier() async {
        guard let id, let first = messages.first else { return }
        do {
            let page = try await api.earlierMessages(in: id, before: first.id)
            messages = page.messages + messages
            more = page.more
        } catch {
            show(error)
        }
    }

    /// Read up to the newest message, if anything is unread.
    func markRead() async {
        guard let id, let last = messages.last, (conversation?.unread ?? 0) > 0 else { return }
        if let read = try? await api.markRead(conversation: id, upTo: last.id) {
            conversation?.unread = read.unread
            NotificationCenter.default.post(name: .chatUnreadChanged, object: read.total)
        }
    }

    // MARK: Messages

    /// Send what's typed (quoting `replyingTo`). Returns why not, or nil.
    func send(_ text: String) async -> String? {
        let words = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !words.isEmpty, let id else { return "Write something first." }
        do {
            put(try await api.send(words, in: id, replyingTo: replyingTo?.id))
            replyingTo = nil
            return nil
        } catch {
            show(error)
            return error.localizedDescription
        }
    }

    func edit(_ message: ChatMessage, to text: String) async -> String? {
        let words = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !words.isEmpty, words != message.body else { return nil }
        do {
            put(try await api.editMessage(message.id, to: words))
            return nil
        } catch {
            show(error)
            return error.localizedDescription
        }
    }

    func delete(_ message: ChatMessage) async {
        do { put(try await api.deleteMessage(message.id)) } catch { show(error) }
    }

    /// Add your reaction, or take it back if it's there.
    func toggle(_ emoji: ChatReaction, on message: ChatMessage) async {
        let mine = Self.reacted(emoji, to: message, by: meID)
        do { put(try await api.react(to: message.id, with: emoji, on: !mine)) } catch { show(error) }
    }

    nonisolated static func reacted(_ emoji: ChatReaction, to message: ChatMessage, by meID: String) -> Bool {
        message.reactions.first { $0.emoji == emoji }?.people.contains(meID.lowercased()) ?? false
    }

    // MARK: The conversation

    func rename(to name: String) async -> String? {
        guard let id else { return nil }
        do {
            conversation = try await api.renameConversation(id, to: name.trimmingCharacters(in: .whitespacesAndNewlines))
            return nil
        } catch {
            show(error)
            return error.localizedDescription
        }
    }

    /// Leave a small conversation. True when you're out.
    func leave() async -> Bool {
        guard let id else { return false }
        do {
            try await api.leaveConversation(id)
            return true
        } catch {
            show(error)
            return false
        }
    }

    /// Block (or unblock) the other person in a direct conversation.
    func block(_ blocked: Bool) async {
        guard let other else { return }
        do {
            _ = try await api.block(other.id, blocked)
            await load()
        } catch {
            show(error)
        }
    }

    /// A message from the server, in its place (or at the end).
    private func put(_ message: ChatMessage) {
        if let index = messages.firstIndex(where: { $0.id == message.id }) {
            messages[index] = message
        } else {
            messages.append(message)
        }
    }

    private func show(_ error: APIError) {
        self.error = error.localizedDescription
        onError(error)
    }
}

extension Notification.Name {
    /// A live message said this conversation changed (`object` is its id).
    static let liveChatChanged = Notification.Name("ThreeDen.liveChatChanged")
    /// You read a conversation: `object` is your unread total now (an Int).
    static let chatUnreadChanged = Notification.Name("ThreeDen.chatUnreadChanged")
}
