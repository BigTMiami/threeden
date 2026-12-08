import Foundation
import Observation

/// One Board on the phone (Cycle 13): its posts, and posting, liking,
/// commenting and "seen".
@MainActor
@Observable
final class BoardModel {
    private(set) var board: Board?
    private(set) var error: String?

    let spaceID: String
    let moduleID: String
    let meID: String
    private let api: EventsAPI
    private let onError: @MainActor (APIError) -> Void

    init(spaceID: String, moduleID: String, meID: String, api: EventsAPI,
         onError: @escaping @MainActor (APIError) -> Void = { _ in }) {
        self.spaceID = spaceID
        self.moduleID = moduleID
        self.meID = meID.lowercased()
        self.api = api
        self.onError = onError
    }

    var posts: [BoardPost] { board?.posts ?? [] }
    var canPost: Bool { board?.allowed.post ?? false }

    func post(_ id: String) -> BoardPost? { posts.first { $0.id == id } }

    func load() async {
        do {
            board = try await api.board(in: spaceID, module: moduleID)
            error = nil
        } catch {
            show(error)
        }
    }

    /// Post on the Board. Returns why not, or nil when it's posted.
    func post(title: String, body: String) async -> String? {
        let words = body.trimmingCharacters(in: .whitespacesAndNewlines)
        let heading = title.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !(words.isEmpty && heading.isEmpty) else { return "Write something first." }
        do {
            put(try await api.post(title: heading, body: words, in: spaceID, module: moduleID))
            return nil
        } catch {
            show(error)
            return error.localizedDescription
        }
    }

    func toggleLike(_ post: BoardPost) async {
        do { put(try await api.like(post.id, !likes(post))) } catch { show(error) }
    }

    func comment(on post: BoardPost, _ text: String) async {
        let words = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !words.isEmpty else { return }
        do { put(try await api.comment(on: post.id, words)) } catch { show(error) }
    }

    /// Opened: it's not unread any more.
    func see(_ post: BoardPost) async {
        guard !post.seen else { return }
        if let seen = try? await api.see(post.id) { put(seen) }
    }

    func likes(_ post: BoardPost) -> Bool { post.likedBy.contains { $0.lowercased() == meID } }

    private func put(_ post: BoardPost) {
        guard var board else { return }
        if let index = board.posts.firstIndex(where: { $0.id == post.id }) {
            board.posts[index] = post
        } else {
            board.posts.insert(post, at: board.posts.firstIndex { !$0.pinned } ?? board.posts.count)
        }
        board.unread = board.posts.filter { !$0.seen }.count
        self.board = board
        error = nil
    }

    private func show(_ error: APIError) {
        onError(error)
        self.error = error.localizedDescription
    }

    // MARK: What the card says

    /// The pinned post, else the newest: (its name, "Maya · 2 unread").
    nonisolated static func cardLines(_ board: Board?) -> (String, String) {
        guard let board else { return ("", "") }
        guard let first = board.posts.first else { return ("No posts yet", "") }
        let name = first.title.isEmpty ? first.body : first.title
        var detail = [first.author?.name.split(separator: " ").first.map(String.init) ?? "Someone"]
        if board.unread > 0 { detail.append("\(board.unread) unread") }
        return ((first.pinned ? "📌 " : "") + name, detail.joined(separator: " · "))
    }
}

/// One Forum on the phone (Cycle 13): its threads, starting one, replying
/// (to the thread or to a reply), following, and "seen".
@MainActor
@Observable
final class ForumModel {
    private(set) var forum: Forum?
    private(set) var error: String?

    let spaceID: String
    let moduleID: String
    private let api: EventsAPI
    private let onError: @MainActor (APIError) -> Void

    init(spaceID: String, moduleID: String, api: EventsAPI, onError: @escaping @MainActor (APIError) -> Void = { _ in }) {
        self.spaceID = spaceID
        self.moduleID = moduleID
        self.api = api
        self.onError = onError
    }

    var threads: [ForumThread] { forum?.threads ?? [] }
    var canStart: Bool { forum?.allowed.start ?? false }

    func thread(_ id: String) -> ForumThread? { threads.first { $0.id == id } }

    func load() async {
        do {
            forum = try await api.forum(in: spaceID, module: moduleID)
            error = nil
        } catch {
            show(error)
        }
    }

    /// Start a thread. Returns why not, or nil when it's started.
    func start(title: String, body: String) async -> String? {
        let heading = title.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !heading.isEmpty else { return "A thread needs a title." }
        do {
            put(try await api.startThread(
                title: heading, body: body.trimmingCharacters(in: .whitespacesAndNewlines), in: spaceID, module: moduleID))
            return nil
        } catch {
            show(error)
            return error.localizedDescription
        }
    }

    func reply(in thread: ForumThread, _ text: String, to parent: String? = nil) async {
        let words = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !words.isEmpty else { return }
        do { put(try await api.reply(in: thread.id, words, to: parent)) } catch { show(error) }
    }

    func toggleFollow(_ thread: ForumThread) async {
        do { put(try await api.follow(thread.id, !thread.following)) } catch { show(error) }
    }

    /// Opened: its replies aren't new any more.
    func see(_ thread: ForumThread) async {
        if let seen = try? await api.see(thread: thread.id) { put(seen) }
    }

    private func put(_ thread: ForumThread) {
        guard var forum else { return }
        if let index = forum.threads.firstIndex(where: { $0.id == thread.id }) {
            forum.threads[index] = thread
        } else {
            forum.threads.insert(thread, at: forum.threads.firstIndex { !$0.pinned } ?? forum.threads.count)
        }
        self.forum = forum
        error = nil
    }

    private func show(_ error: APIError) {
        onError(error)
        self.error = error.localizedDescription
    }

    // MARK: Helpers

    /// Replies in reading order, each with how deep it sits (0 answers the
    /// thread; deeper ones answer a reply). Past four levels they line up.
    nonisolated static func tree(_ replies: [ForumReply]) -> [(reply: ForumReply, depth: Int)] {
        let children = Dictionary(grouping: replies) { $0.parentId ?? "" }
        let known = Set(replies.map(\.id))
        var out: [(ForumReply, Int)] = []
        func walk(_ parent: String, _ depth: Int) {
            for reply in children[parent] ?? [] {
                out.append((reply, min(depth, 4)))
                walk(reply.id, depth + 1)
            }
        }
        walk("", 0)
        // A reply whose parent is gone shows at the top level.
        for reply in replies where reply.parentId.map({ !known.contains($0) }) ?? false {
            out.append((reply, 0))
            walk(reply.id, 1)
        }
        return out
    }

    /// The first thread (pinned, else the most active): (its title, "3 threads · 2 new").
    nonisolated static func cardLines(_ forum: Forum?) -> (String, String) {
        guard let forum else { return ("", "") }
        guard let first = forum.threads.first else { return ("No threads yet", "") }
        let count = forum.threads.count
        var detail = [count == 1 ? "1 thread" : "\(count) threads"]
        let new = forum.threads.reduce(0) { $0 + $1.newReplies }
        if new > 0 { detail.append("\(new) new") }
        return ((first.pinned ? "📌 " : "") + first.title, detail.joined(separator: " · "))
    }
}
