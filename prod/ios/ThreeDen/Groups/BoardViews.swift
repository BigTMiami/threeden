import SwiftUI

/// A group's Board (Cycle 13): pinned posts first, then the newest. Tap a
/// post to read it with its comments; + writes one.
///
///     📌 Rent is due Friday                  ● (unread)
///        Maya · 2h · ♥ 1 · 💬 2
struct BoardScreen: View {
    @State private var model: BoardModel
    @State private var writing = false

    init(spaceID: String, moduleID: String, meID: String, api: EventsAPI, onError: @escaping @MainActor (APIError) -> Void) {
        _model = State(initialValue: BoardModel(spaceID: spaceID, moduleID: moduleID, meID: meID, api: api, onError: onError))
    }

    var body: some View {
        List {
            if let error = model.error {
                Label(error, systemImage: "exclamationmark.circle").foregroundStyle(.red)
            }
            ForEach(model.posts, id: \.id) { post in
                NavigationLink {
                    PostScreen(postID: post.id, model: model)
                } label: {
                    PostRow(post: post, likes: model.likes(post))
                }
            }
        }
        .overlay {
            if model.board != nil && model.posts.isEmpty {
                ContentUnavailableView(
                    "No posts yet", systemImage: "megaphone",
                    description: Text(model.canPost ? "Write the first one with +." : "Posts on this Board show up here."))
            }
        }
        .navigationTitle("Board")
        .toolbar {
            if model.canPost {
                ToolbarItem(placement: .primaryAction) {
                    Button { writing = true } label: { Label("New post", systemImage: "plus") }
                }
            }
        }
        .sheet(isPresented: $writing) {
            ComposeView(heading: "New post", titleHint: "Title (optional)", bodyHint: "Share something with the group",
                        button: "Post") { title, body in await model.post(title: title, body: body) }
        }
        .task { await model.load() }
        .refreshable { await model.load() }
        .onReceive(NotificationCenter.default.publisher(for: .liveBoardChanged)) { note in
            if note.object as? String == model.moduleID { Task { await model.load() } }
        }
    }
}

private struct PostRow: View {
    let post: BoardPost
    let likes: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack(alignment: .firstTextBaseline) {
                if post.pinned { Image(systemName: "pin.fill").foregroundStyle(.orange).accessibilityLabel("Pinned") }
                Text(post.title.isEmpty ? post.body : post.title)
                    .font(.headline)
                    .lineLimit(2)
                Spacer()
                if !post.seen {
                    Circle().fill(Color.threeDenAccent).frame(width: 8, height: 8).accessibilityLabel("Unread")
                }
            }
            if !post.title.isEmpty && !post.body.isEmpty {
                Text(post.body).font(.subheadline).foregroundStyle(.secondary).lineLimit(2)
            }
            Text(meta).font(.caption).foregroundStyle(.secondary)
        }
        .padding(.vertical, 2)
    }

    /// "Maya · 2 hours ago · ♥ 1 · 💬 2"
    private var meta: String {
        var parts = [post.author?.name ?? "Someone", post.createdAt.formatted(.relative(presentation: .named))]
        if !post.likedBy.isEmpty { parts.append("♥ \(post.likedBy.count)") }
        if !post.comments.isEmpty { parts.append("💬 \(post.comments.count)") }
        return parts.joined(separator: " · ")
    }
}

/// One post: its words, a like, and its comments, with a box to add one.
struct PostScreen: View {
    let postID: String
    let model: BoardModel
    @State private var comment = ""

    var body: some View {
        Group {
            if let post = model.post(postID) {
                List {
                    Section {
                        if !post.title.isEmpty { Text(post.title).font(.title3.bold()) }
                        if !post.body.isEmpty { Text(post.body) }
                        Text("\(post.author?.name ?? "Someone") · \(post.createdAt.formatted(date: .abbreviated, time: .shortened))")
                            .font(.caption).foregroundStyle(.secondary)
                        Button {
                            Task { await model.toggleLike(post) }
                        } label: {
                            Label(post.likedBy.isEmpty ? "Like" : "\(post.likedBy.count)",
                                  systemImage: model.likes(post) ? "heart.fill" : "heart")
                        }
                        .accessibilityLabel(model.likes(post) ? "Unlike" : "Like")
                    }
                    Section(post.comments.isEmpty ? "No comments yet" : "Comments") {
                        ForEach(post.comments, id: \.id) { c in
                            VStack(alignment: .leading, spacing: 2) {
                                Text(c.author?.name ?? "Someone").font(.caption.bold())
                                Text(c.body)
                            }
                        }
                    }
                }
                .safeAreaInset(edge: .bottom) {
                    SendBar(text: $comment, hint: "Write a comment") {
                        let words = comment
                        comment = ""
                        await model.comment(on: post, words)
                    }
                }
                .task { await model.see(post) }
            } else {
                ContentUnavailableView("This post is gone", systemImage: "megaphone")
            }
        }
        .navigationTitle("Post")
        .navigationBarTitleDisplayMode(.inline)
    }
}

/// A group's Forum (Cycle 13): pinned threads first, then the most active.
/// Tap one to read it and reply; + starts one.
struct ForumScreen: View {
    @State private var model: ForumModel
    @State private var writing = false

    init(spaceID: String, moduleID: String, api: EventsAPI, onError: @escaping @MainActor (APIError) -> Void) {
        _model = State(initialValue: ForumModel(spaceID: spaceID, moduleID: moduleID, api: api, onError: onError))
    }

    var body: some View {
        List {
            if let error = model.error {
                Label(error, systemImage: "exclamationmark.circle").foregroundStyle(.red)
            }
            if let guidelines = model.forum?.settings.guidelines, !guidelines.isEmpty {
                Text(guidelines).font(.footnote).foregroundStyle(.secondary)
            }
            ForEach(model.threads, id: \.id) { thread in
                NavigationLink {
                    ThreadScreen(threadID: thread.id, model: model)
                } label: {
                    ThreadRow(thread: thread)
                }
            }
        }
        .overlay {
            if model.forum != nil && model.threads.isEmpty {
                ContentUnavailableView(
                    "No threads yet", systemImage: "bubble.left.and.bubble.right",
                    description: Text(model.canStart ? "Start one with +." : "Threads in this Forum show up here."))
            }
        }
        .navigationTitle("Forum")
        .toolbar {
            if model.canStart {
                ToolbarItem(placement: .primaryAction) {
                    Button { writing = true } label: { Label("New thread", systemImage: "plus") }
                }
            }
        }
        .sheet(isPresented: $writing) {
            ComposeView(heading: "New thread", titleHint: "Title", bodyHint: "What do you want to discuss?",
                        button: "Post") { title, body in await model.start(title: title, body: body) }
        }
        .task { await model.load() }
        .refreshable { await model.load() }
        .onReceive(NotificationCenter.default.publisher(for: .liveBoardChanged)) { note in
            if note.object as? String == model.moduleID { Task { await model.load() } }
        }
    }
}

private struct ThreadRow: View {
    let thread: ForumThread

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack(alignment: .firstTextBaseline) {
                if thread.pinned { Image(systemName: "pin.fill").foregroundStyle(.orange).accessibilityLabel("Pinned") }
                if thread.locked { Image(systemName: "lock.fill").foregroundStyle(.secondary).accessibilityLabel("Locked") }
                Text(thread.title).font(.headline).lineLimit(2)
                Spacer()
                if thread.newReplies > 0 {
                    Text("\(thread.newReplies) new")
                        .font(.caption.bold())
                        .padding(.horizontal, 6).padding(.vertical, 2)
                        .background(Color.threeDenAccent.opacity(0.15), in: Capsule())
                }
            }
            Text(meta).font(.caption).foregroundStyle(.secondary)
        }
        .padding(.vertical, 2)
    }

    /// "General · Leo · 3 replies"
    private var meta: String {
        let count = thread.replies.filter { !$0.deleted }.count
        return [thread.tag, thread.author?.name ?? "Someone", count == 1 ? "1 reply" : "\(count) replies"]
            .filter { !$0.isEmpty }.joined(separator: " · ")
    }
}

/// One thread: its words, then its replies (nested), each with Reply; the
/// box at the bottom answers the thread, or the reply you picked.
struct ThreadScreen: View {
    let threadID: String
    let model: ForumModel
    @State private var text = ""
    @State private var replyingTo: ForumReply?

    var body: some View {
        Group {
            if let thread = model.thread(threadID) {
                List {
                    Section {
                        Text(thread.title).font(.title3.bold())
                        if !thread.body.isEmpty { Text(thread.body) }
                        Text([thread.tag, thread.author?.name ?? "Someone",
                              thread.createdAt.formatted(date: .abbreviated, time: .shortened)]
                            .filter { !$0.isEmpty }.joined(separator: " · "))
                            .font(.caption).foregroundStyle(.secondary)
                    }
                    Section(thread.replies.isEmpty ? "No replies yet" : "Replies") {
                        ForEach(ForumModel.tree(thread.replies), id: \.reply.id) { item in
                            replyView(item.reply, thread: thread)
                                .padding(.leading, CGFloat(item.depth) * 14)
                        }
                    }
                }
                .safeAreaInset(edge: .bottom) {
                    if thread.allowed.reply {
                        VStack(spacing: 0) {
                            if let parent = replyingTo {
                                HStack {
                                    Text("Replying to \(parent.author?.name ?? "someone")").font(.caption)
                                    Spacer()
                                    Button("Cancel") { replyingTo = nil }.font(.caption)
                                }
                                .padding(.horizontal).padding(.top, 6)
                            }
                            SendBar(text: $text, hint: "Write a reply") {
                                let words = text
                                let parent = replyingTo?.id
                                text = ""
                                replyingTo = nil
                                await model.reply(in: thread, words, to: parent)
                            }
                        }
                    } else if thread.locked {
                        Label("Locked: no new replies", systemImage: "lock").font(.footnote).padding()
                    }
                }
                .toolbar {
                    ToolbarItem(placement: .primaryAction) {
                        Button {
                            Task { await model.toggleFollow(thread) }
                        } label: {
                            Label(thread.following ? "Following" : "Follow",
                                  systemImage: thread.following ? "bell.fill" : "bell")
                        }
                    }
                }
                .task { await model.see(thread) }
            } else {
                ContentUnavailableView("This thread is gone", systemImage: "bubble.left.and.bubble.right")
            }
        }
        .navigationTitle("Thread")
        .navigationBarTitleDisplayMode(.inline)
    }

    private func replyView(_ reply: ForumReply, thread: ForumThread) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            if reply.deleted {
                Text("[deleted]").foregroundStyle(.secondary)
            } else {
                Text(reply.author?.name ?? "Someone").font(.caption.bold())
                Text(reply.body)
                if thread.allowed.reply {
                    Button("Reply") { replyingTo = reply }
                        .font(.caption)
                        .buttonStyle(.borderless)
                }
            }
        }
    }
}

/// A text box with Send, at the bottom of a post or thread.
struct SendBar: View {
    @Binding var text: String
    let hint: String
    let send: () async -> Void

    var body: some View {
        HStack {
            TextField(hint, text: $text, axis: .vertical)
                .lineLimit(1...4)
                .textFieldStyle(.roundedBorder)
            Button {
                Task { await send() }
            } label: {
                Image(systemName: "arrow.up.circle.fill").font(.title2)
            }
            .disabled(text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
            .accessibilityLabel("Send")
        }
        .padding()
        .background(.bar)
    }
}

/// Writing a new post or thread: a title, the words, and Post.
struct ComposeView: View {
    let heading: String
    let titleHint: String
    let bodyHint: String
    let button: String
    /// Returns why not, or nil when it's saved.
    let save: (String, String) async -> String?

    @Environment(\.dismiss) private var dismiss
    @State private var title = ""
    @State private var text = ""
    @State private var problem: String?
    @State private var saving = false

    var body: some View {
        NavigationStack {
            Form {
                TextField(titleHint, text: $title)
                TextField(bodyHint, text: $text, axis: .vertical).lineLimit(4...12)
                if let problem { Text(problem).foregroundStyle(.red) }
            }
            .navigationTitle(heading)
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    Button(button) {
                        saving = true
                        Task {
                            problem = await save(title, text)
                            saving = false
                            if problem == nil { dismiss() }
                        }
                    }
                    .disabled(saving)
                }
            }
        }
    }
}

extension Notification.Name {
    /// A Board or Forum changed (a live update); the object is its module id.
    static let liveBoardChanged = Notification.Name("liveBoardChanged")
    /// The same, with the group's id, for the group's page.
    static let liveBoardSpaceChanged = Notification.Name("liveBoardSpaceChanged")
}
