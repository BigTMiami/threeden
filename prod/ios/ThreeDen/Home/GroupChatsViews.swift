import SwiftUI

/// Group chats on Home (Cycle 16): the section on the Home tab, the full
/// list (See all), the Reply sheet and Choose groups.
///
///     GROUP CHATS
///     ● Maya in 14 Juniper Lane · 5 minutes ago        [Reply]
///       Who's around Saturday?
///     See all
///
/// Tapping a message opens its chat in the Messages tab.
struct GroupChatsSection: View {
    let model: GroupChatsModel
    let onOpen: (String) -> Void
    @Binding var replying: HomeMessage?

    /// Home shows this many; See all shows the rest.
    private let firstFew = 5

    var body: some View {
        // No group has a chat: nothing to show yet.
        if model.loaded && !(model.chats.isEmpty && model.messages.isEmpty) {
            Section("Group chats") {
                if model.messages.isEmpty {
                    Text(model.chats.contains(where: \.onHome)
                         ? "No messages in your groups’ chats yet."
                         : "You hid every group’s chat from Home.")
                        .foregroundStyle(.secondary)
                }
                ForEach(model.messages.prefix(firstFew), id: \.id) { message in
                    GroupChatRow(message: message, meID: model.meID, onOpen: onOpen) { replying = message }
                }
                NavigationLink(value: HomeRoute.groupChats) {
                    Text(model.messages.count > firstFew ? "See all" : "Choose groups")
                }
            }
        }
    }
}

/// One message on Home: who, which group, when, and Reply.
struct GroupChatRow: View {
    let message: HomeMessage
    let meID: String
    let onOpen: (String) -> Void
    let onReply: () -> Void

    var body: some View {
        HStack(alignment: .top, spacing: 8) {
            Button { onOpen(message.conversationId) } label: {
                HStack(alignment: .top, spacing: 8) {
                    Circle()
                        .fill(message.unread ? Color.threeDenAccent : .clear)
                        .frame(width: 8, height: 8)
                        .padding(.top, 6)
                        .accessibilityHidden(true)
                    MiniPicture(space: message.space)
                    VStack(alignment: .leading, spacing: 2) {
                        HStack(spacing: 5) {
                            if let author = message.author { PersonFace(person: author, size: 18) }
                            Text(GroupChatsModel.heading(message, meID: meID))
                                .font(.subheadline.bold())
                        }
                        Text(message.createdAt.formatted(.relative(presentation: .named)))
                            .font(.caption).foregroundStyle(.secondary)
                        if let quote = GroupChatsModel.quote(message) {
                            Text(quote).font(.caption).foregroundStyle(.secondary).lineLimit(1)
                        }
                        Text(message.body)
                            .fontWeight(message.unread ? .semibold : .regular)
                            .lineLimit(3)
                    }
                    Spacer(minLength: 0)
                }
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityElement(children: .combine)
            .accessibilityLabel("\(message.unread ? "Unread. " : "")\(GroupChatsModel.heading(message, meID: meID)): \(message.body)")
            .accessibilityHint("Opens the chat")

            Button("Reply", action: onReply)
                .buttonStyle(.bordered)
                .controlSize(.small)
                .accessibilityLabel("Reply in \(message.space.name)")
        }
        .padding(.vertical, 2)
    }
}

/// See all: every message loaded, Show earlier, and Choose groups.
struct GroupChatsScreen: View {
    let model: GroupChatsModel
    let onOpen: (String) -> Void
    @State private var replying: HomeMessage?
    @State private var choosing = false
    @State private var loadingEarlier = false

    var body: some View {
        List {
            if let error = model.error {
                Label(error, systemImage: "exclamationmark.circle").foregroundStyle(.red)
            }
            ForEach(model.messages, id: \.id) { message in
                GroupChatRow(message: message, meID: model.meID, onOpen: onOpen) { replying = message }
            }
            if model.more {
                Button(loadingEarlier ? "Loading…" : "Show earlier") {
                    loadingEarlier = true
                    Task { await model.loadEarlier(); loadingEarlier = false }
                }
                .disabled(loadingEarlier)
            }
        }
        .overlay {
            if model.loaded && model.messages.isEmpty {
                ContentUnavailableView(
                    "No messages here", systemImage: "bubble.left.and.bubble.right",
                    description: Text("Messages from your groups’ chats show here."))
            }
        }
        .navigationTitle("Group chats")
        .toolbar {
            ToolbarItem(placement: .primaryAction) {
                Button("Choose groups") { choosing = true }
            }
        }
        .refreshable { await model.load() }
        .sheet(item: $replying) { message in
            GroupChatReplySheet(message: message, model: model)
        }
        .sheet(isPresented: $choosing) {
            ChooseGroupChatsSheet(model: model)
        }
    }
}

/// Reply from Home: it goes to the message's group chat, quoting it.
struct GroupChatReplySheet: View {
    let message: HomeMessage
    let model: GroupChatsModel
    @Environment(\.dismiss) private var dismiss
    @State private var text = ""
    @State private var sending = false
    @State private var problem: String?
    @FocusState private var focused: Bool

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    VStack(alignment: .leading, spacing: 4) {
                        Text(message.author?.name ?? "Former member").font(.caption.bold())
                        Text(message.body).foregroundStyle(.secondary).lineLimit(4)
                    }
                } header: {
                    Text("Replying to")
                }
                Section {
                    TextField("Reply in \(message.space.name)", text: $text, axis: .vertical)
                        .lineLimit(2...6)
                        .focused($focused)
                } footer: {
                    Text("Everyone in \(message.space.name) sees it in the group’s chat.")
                }
                if let problem {
                    Label(problem, systemImage: "exclamationmark.circle").foregroundStyle(.red)
                }
            }
            .navigationTitle("Reply in \(message.space.name)")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Send") {
                        sending = true
                        Task {
                            problem = await model.reply(to: message, text)
                            sending = false
                            if problem == nil { dismiss() }
                        }
                    }
                    .disabled(sending || text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                }
            }
            .onAppear { focused = true }
        }
        .presentationDetents([.medium, .large])
    }
}

/// Which groups' chats show on your Home. Your choice alone.
struct ChooseGroupChatsSheet: View {
    let model: GroupChatsModel
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            List {
                Section {
                    ForEach(model.chats, id: \.id) { chat in
                        Toggle(chat.space?.name ?? "A group", isOn: Binding(
                            get: { chat.onHome },
                            set: { shown in Task { await model.show(chat, shown) } }))
                    }
                } footer: {
                    Text("A hidden group’s chat is still in the Messages tab.")
                }
            }
            .navigationTitle("Show on Home")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) { Button("Done") { dismiss() } }
            }
        }
    }
}

extension Components.Schemas.HomeMessage: Identifiable {}
