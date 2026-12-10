import SwiftUI

/// Where the Messages tab goes: one conversation.
enum MessagesRoute: Hashable {
    case conversation(String)
}

/// The Messages tab (Cycle 14): your conversations, the newest message
/// first. + starts one with people from your groups.
///
///     Maya                                   9:14 AM   (2)
///     Maya: are you coming tonight?
///     14 Juniper Lane
///     You: see you Saturday
struct MessagesScreen: View {
    let model: ConversationsModel
    @Binding var path: [MessagesRoute]
    let onError: @MainActor (APIError) -> Void
    @State private var starting = false

    var body: some View {
        NavigationStack(path: $path) {
            List {
                if let error = model.error {
                    Label(error, systemImage: "exclamationmark.circle").foregroundStyle(.red)
                }
                ForEach(model.conversations, id: \.id) { brief in
                    NavigationLink(value: MessagesRoute.conversation(brief.id)) {
                        ConversationRow(brief: brief, meID: model.meID)
                    }
                }
            }
            .overlay {
                if model.loaded && model.conversations.isEmpty && model.error == nil {
                    ContentUnavailableView(
                        "No messages yet", systemImage: "bubble.left.and.bubble.right",
                        description: Text("Message someone from your groups with +."))
                }
            }
            .navigationTitle("Messages")
            .toolbar {
                ToolbarItem(placement: .primaryAction) {
                    Button { starting = true } label: { Label("New message", systemImage: "square.and.pencil") }
                }
            }
            .navigationDestination(for: MessagesRoute.self) { route in
                switch route {
                case .conversation(let id):
                    ConversationScreen(source: .id(id), meID: model.meID, api: model.api, onError: onError) {
                        Task { await model.load() }
                    }
                }
            }
            .sheet(isPresented: $starting) {
                NewConversationSheet(model: model) { id in path = [.conversation(id)] }
            }
            .task { await model.load() }
            .refreshable { await model.load() }
        }
    }
}

private struct ConversationRow: View {
    let brief: ConversationBrief
    let meID: String

    var body: some View {
        HStack(alignment: .top) {
            if brief.kind == .group {
                // A group's chat: the group's small picture (Cycle 18).
                MiniPicture(space: brief.space)
            } else if let other = brief.people.first(where: { $0.id.lowercased() != meID.lowercased() }) {
                // Someone else's face (Cycle 19); in a small group, the first.
                PersonFace(person: other, size: 32)
            }
            VStack(alignment: .leading, spacing: 2) {
                Text(ConversationsModel.title(brief, meID: meID))
                    .font(brief.unread > 0 ? .headline : .body)
                    .lineLimit(1)
                Text(ConversationsModel.preview(brief.lastMessage, meID: meID))
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
                    .lineLimit(2)
            }
            Spacer()
            VStack(alignment: .trailing, spacing: 4) {
                if let last = brief.lastMessage {
                    Text(last.createdAt, format: .relative(presentation: .numeric, unitsStyle: .abbreviated))
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }
                if brief.unread > 0 {
                    Text("\(brief.unread)")
                        .font(.caption.bold())
                        .foregroundStyle(.white)
                        .padding(.horizontal, 7)
                        .padding(.vertical, 2)
                        .background(.tint, in: Capsule())
                        .accessibilityLabel("\(brief.unread) unread")
                }
            }
        }
    }
}

/// One conversation: its messages, oldest at the top, and a box to write in.
/// A long press on a message reacts, replies, edits or deletes it. The ⋯
/// menu renames or leaves a small conversation, or blocks the other person
/// in a direct one.
struct ConversationScreen: View {
    @State private var model: ConversationModel
    @State private var draft = ""
    @State private var editing: ChatMessage?
    @State private var renaming = false
    @State private var confirming: Confirm?
    @State private var problem: String?
    @State private var sending = false
    @Environment(\.dismiss) private var dismiss
    /// Something changed that the list of conversations shows (you read or left it).
    private let onChange: () -> Void

    private enum Confirm: Identifiable {
        case leave, block
        var id: Self { self }
    }

    init(source: ConversationModel.Source, meID: String, api: EventsAPI,
         onError: @escaping @MainActor (APIError) -> Void, onChange: @escaping () -> Void = {}) {
        _model = State(initialValue: ConversationModel(source: source, meID: meID, api: api, onError: onError))
        self.onChange = onChange
    }

    var body: some View {
        ScrollViewReader { reader in
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 10) {
                    if model.more {
                        Button("Show earlier messages") { Task { await model.loadEarlier() } }
                            .frame(maxWidth: .infinity)
                    }
                    if let error = model.error {
                        Label(error, systemImage: "exclamationmark.circle").foregroundStyle(.red)
                    }
                    if model.conversation != nil && model.messages.isEmpty {
                        Text("No messages yet. Say hello!")
                            .foregroundStyle(.secondary)
                            .frame(maxWidth: .infinity)
                            .padding(.top, 40)
                    }
                    ForEach(model.messages, id: \.id) { message in
                        MessageRow(message: message, mine: model.isMine(message), meID: model.meID)
                            .id(message.id)
                            .contextMenu { menu(for: message) }
                    }
                }
                .padding()
            }
            .defaultScrollAnchor(.bottom)
            .onChange(of: model.messages.last?.id) { _, last in
                if let last { withAnimation { reader.scrollTo(last, anchor: .bottom) } }
            }
        }
        .safeAreaInset(edge: .bottom) { composer }
        .navigationTitle(model.title)
        .navigationBarTitleDisplayMode(.inline)
        .toolbar { toolbar }
        .task {
            model.onScreen = true
            await model.load()
            await model.markRead()
            onChange()
        }
        .onDisappear { model.onScreen = false }
        .refreshable { await model.load() }
        .onReceive(NotificationCenter.default.publisher(for: .liveChatChanged)) { note in
            if let id = model.id, note.object as? String == id { Task { await model.load() } }
        }
        .alert("Edit message", isPresented: Binding(get: { editing != nil }, set: { if !$0 { editing = nil } })) {
            TextField("Message", text: $draftEdit)
            Button("Cancel", role: .cancel) {}
            Button("Save") {
                guard let editing else { return }
                Task { if let why = await model.edit(editing, to: draftEdit) { problem = why } }
            }
        }
        .alert("Rename", isPresented: $renaming) {
            TextField("Name", text: $draftName)
            Button("Cancel", role: .cancel) {}
            Button("Save") { Task { if let why = await model.rename(to: draftName) { problem = why } } }
        } message: {
            Text("Leave it empty to show the people’s names instead.")
        }
        .confirmationDialog(confirmTitle, isPresented: Binding(get: { confirming != nil }, set: { if !$0 { confirming = nil } }),
                            titleVisibility: .visible) {
            switch confirming {
            case .leave:
                Button("Leave", role: .destructive) {
                    Task {
                        if await model.leave() {
                            onChange()
                            dismiss()
                        }
                    }
                }
            case .block:
                Button("Block", role: .destructive) { Task { await model.block(true); onChange() } }
            case nil:
                EmptyView()
            }
        } message: {
            Text(confirmMessage)
        }
        .alert("Not done", isPresented: Binding(get: { problem != nil }, set: { if !$0 { problem = nil } })) {
            Button("OK") { problem = nil }
        } message: {
            Text(problem ?? "")
        }
    }

    @State private var draftEdit = ""
    @State private var draftName = ""

    private var confirmTitle: String {
        switch confirming {
        case .leave: "Leave “\(model.title)”?"
        case .block: "Block \(model.other?.name ?? "them")?"
        case nil: ""
        }
    }

    private var confirmMessage: String {
        switch confirming {
        case .leave: "The others keep the conversation and your messages. You won’t see new ones."
        case .block: "Neither of you can message the other, and this conversation is hidden from you. They aren’t told."
        case nil: ""
        }
    }

    // MARK: The box to write in

    @ViewBuilder
    private var composer: some View {
        if model.conversation == nil {
            EmptyView()
        } else if !model.canSend {
            HStack {
                if model.blockedByMe, let other = model.other {
                    Text("You blocked \(other.name).")
                    Button("Unblock") { Task { await model.block(false); onChange() } }
                } else {
                    Text("You can’t message this person.")
                }
            }
            .font(.subheadline)
            .foregroundStyle(.secondary)
            .frame(maxWidth: .infinity)
            .padding()
            .background(.bar)
        } else {
            VStack(spacing: 6) {
                if let quoted = model.replyingTo {
                    HStack {
                        Image(systemName: "arrowshape.turn.up.left")
                        Text("Replying to \(quoted.author?.name ?? "someone"): \(quoted.body)").lineLimit(1)
                        Spacer()
                        Button { model.replyingTo = nil } label: { Image(systemName: "xmark.circle.fill") }
                            .accessibilityLabel("Don’t reply to it")
                    }
                    .font(.footnote)
                    .foregroundStyle(.secondary)
                }
                HStack(alignment: .bottom) {
                    TextField("Write a message", text: $draft, axis: .vertical)
                        .lineLimit(1...5)
                        .textFieldStyle(.roundedBorder)
                    Button {
                        let text = draft
                        draft = ""
                        sending = true
                        Task {
                            if let why = await model.send(text) {
                                draft = text
                                problem = why
                            }
                            sending = false
                        }
                    } label: {
                        Image(systemName: "arrow.up.circle.fill").font(.title2)
                    }
                    .disabled(sending || draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                    .accessibilityLabel("Send")
                }
            }
            .padding(.horizontal)
            .padding(.vertical, 8)
            .background(.bar)
        }
    }

    // MARK: Menus

    @ViewBuilder
    private func menu(for message: ChatMessage) -> some View {
        if !message.deleted {
            ForEach(ChatReaction.allCases, id: \.self) { emoji in
                let mine = ConversationModel.reacted(emoji, to: message, by: model.meID)
                Button(mine ? "Take back \(emoji.rawValue)" : emoji.rawValue) {
                    Task { await model.toggle(emoji, on: message) }
                }
            }
            if model.canSend {
                Button { model.replyingTo = message } label: { Label("Reply", systemImage: "arrowshape.turn.up.left") }
            }
            Button { UIPasteboard.general.string = message.body } label: { Label("Copy", systemImage: "doc.on.doc") }
            if message.allowed.edit {
                Button {
                    draftEdit = message.body
                    editing = message
                } label: { Label("Edit", systemImage: "pencil") }
            }
            if message.allowed.delete {
                Button(role: .destructive) { Task { await model.delete(message) } } label: {
                    Label("Delete", systemImage: "trash")
                }
            }
        }
    }

    @ToolbarContentBuilder
    private var toolbar: some ToolbarContent {
        if let conversation = model.conversation, conversation.allowed.rename || conversation.allowed.leave || model.isDirect {
            ToolbarItem(placement: .primaryAction) {
                Menu {
                    if conversation.allowed.rename {
                        Button {
                            draftName = conversation.name
                            renaming = true
                        } label: { Label("Rename", systemImage: "pencil") }
                    }
                    if conversation.allowed.leave {
                        Button(role: .destructive) { confirming = .leave } label: {
                            Label("Leave", systemImage: "rectangle.portrait.and.arrow.right")
                        }
                    }
                    if model.isDirect {
                        if model.blockedByMe {
                            Button { Task { await model.block(false); onChange() } } label: {
                                Label("Unblock", systemImage: "person.crop.circle.badge.checkmark")
                            }
                        } else {
                            Button(role: .destructive) { confirming = .block } label: {
                                Label("Block", systemImage: "hand.raised")
                            }
                        }
                    }
                } label: {
                    Label("More", systemImage: "ellipsis.circle")
                }
            }
        }
    }
}

/// One message: who and when (not on your own), the quote it replies to,
/// its words, and its reactions.
private struct MessageRow: View {
    let message: ChatMessage
    let mine: Bool
    let meID: String

    var body: some View {
        VStack(alignment: mine ? .trailing : .leading, spacing: 3) {
            HStack(spacing: 6) {
                if !mine {
                    if let author = message.author { PersonFace(person: author, size: 20) }
                    Text(message.author?.name ?? "Former member").font(.caption.bold())
                }
                Text(message.createdAt, style: .time).font(.caption).foregroundStyle(.secondary)
                if message.editedAt != nil && !message.deleted {
                    Text("edited").font(.caption).foregroundStyle(.secondary)
                }
            }
            VStack(alignment: .leading, spacing: 4) {
                if let quote = message.replyTo {
                    Text("\(quote.author?.name ?? "Someone"): \(quote.deleted ? "Message deleted" : quote.body)")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                        .lineLimit(2)
                        .padding(.leading, 6)
                        .overlay(alignment: .leading) { Rectangle().fill(.secondary).frame(width: 2) }
                }
                Text(message.deleted ? "Message deleted" : message.body)
                    .italic(message.deleted)
                    .foregroundStyle(message.deleted ? .secondary : .primary)
            }
            .padding(.horizontal, 12)
            .padding(.vertical, 8)
            .background(mine ? Color.accentColor.opacity(0.15) : Color(.secondarySystemBackground),
                        in: RoundedRectangle(cornerRadius: 14))
            if !message.reactions.isEmpty {
                HStack(spacing: 4) {
                    ForEach(message.reactions, id: \.emoji) { reaction in
                        let yours = reaction.people.contains(meID)
                        Text("\(reaction.emoji.rawValue) \(reaction.people.count)")
                            .font(.caption)
                            .padding(.horizontal, 6)
                            .padding(.vertical, 2)
                            .background(yours ? Color.accentColor.opacity(0.2) : Color(.tertiarySystemFill), in: Capsule())
                            .accessibilityLabel("\(reaction.emoji.rawValue) \(reaction.people.count)\(yours ? ", including you" : "")")
                    }
                }
            }
        }
        .frame(maxWidth: .infinity, alignment: mine ? .trailing : .leading)
        .accessibilityElement(children: .combine)
        .accessibilityHint("Long press to react, reply, edit or delete")
    }
}

/// New message: pick people from your groups. One starts a direct
/// conversation (or opens the one you have); several start a small one,
/// with an optional name.
private struct NewConversationSheet: View {
    let model: ConversationsModel
    let onStarted: (String) -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var people: [Person] = []
    @State private var loading = true
    @State private var chosen: Set<String> = []
    @State private var name = ""
    @State private var problem: String?
    @State private var starting = false

    var body: some View {
        NavigationStack {
            List {
                if let problem {
                    Label(problem, systemImage: "exclamationmark.circle").foregroundStyle(.red)
                }
                if chosen.count > 1 {
                    Section("Name (optional)") {
                        TextField("e.g. Saturday ride", text: $name)
                    }
                }
                Section {
                    ForEach(people, id: \.id) { person in
                        Button {
                            if chosen.contains(person.id) { chosen.remove(person.id) } else { chosen.insert(person.id) }
                        } label: {
                            HStack {
                                VStack(alignment: .leading) {
                                    Text(person.name).foregroundStyle(.primary)
                                    Text("@\(person.username)").font(.caption).foregroundStyle(.secondary)
                                }
                                Spacer()
                                if chosen.contains(person.id) { Image(systemName: "checkmark").foregroundStyle(.tint) }
                            }
                        }
                        .accessibilityAddTraits(chosen.contains(person.id) ? .isSelected : [])
                    }
                } header: {
                    Text("To")
                } footer: {
                    Text("One person starts a direct message; two or more start a group conversation. You can message people in your groups.")
                }
            }
            .overlay {
                if loading {
                    ProgressView()
                } else if people.isEmpty {
                    ContentUnavailableView("No one to message yet", systemImage: "person.2",
                                           description: Text("Join a group to message the people in it."))
                }
            }
            .navigationTitle("New message")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Start") {
                        starting = true
                        Task {
                            let (made, why) = await model.start(with: Array(chosen), name: name)
                            starting = false
                            if let made {
                                dismiss()
                                onStarted(made.id)
                            } else {
                                problem = why
                            }
                        }
                    }
                    .disabled(chosen.isEmpty || starting)
                }
            }
            .task {
                people = await model.people()
                loading = false
            }
        }
    }
}
