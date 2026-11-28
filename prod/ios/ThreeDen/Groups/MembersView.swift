import SwiftUI

/// A group's Members screen (from its page's toolbar): the invite link to
/// share, people asking to join, everyone's role, and leaving, handing over,
/// or deleting the group. Like the prototype's Settings › Members.
struct MembersScreen: View {
    @State private var model: MembersModel
    /// Called when you're no longer in the group (left it, or deleted it).
    let onGone: () -> Void

    @State private var confirmLeave = false
    @State private var confirmDelete = false
    @State private var handingOver = false
    @State private var removing: Member?

    init(space: Space, meID: String, api: EventsAPI, onError: @escaping @MainActor (APIError) -> Void, onGone: @escaping () -> Void) {
        _model = State(initialValue: MembersModel(space: space, meID: meID, api: api, onError: onError))
        self.onGone = onGone
    }

    var body: some View {
        List {
            if let error = model.error {
                Section { Label(error, systemImage: "exclamationmark.circle").foregroundStyle(.red) }
            }
            if model.space.allowed.shareInvite { inviteSection }
            if !model.requests.isEmpty { requestsSection }
            membersSection
            if model.loaded { endSection }
        }
        .navigationTitle("Members")
        .disabled(model.working)
        .task { if !model.loaded { await model.load() } }
        .refreshable { await model.load() }
        .confirmationDialog("Leave \(model.space.name)?", isPresented: $confirmLeave, titleVisibility: .visible) {
            Button("Leave group", role: .destructive) {
                Task { if await model.leave() { onGone() } }
            }
        } message: {
            Text("To come back, you’ll need a new invite.")
        }
        .confirmationDialog("Delete \(model.space.name) for everyone?", isPresented: $confirmDelete, titleVisibility: .visible) {
            Button("Delete group", role: .destructive) {
                Task { if await model.deleteGroup() { onGone() } }
            }
        } message: {
            Text("Its events go too. This can’t be undone.")
        }
        .confirmationDialog(
            "Remove \(removing?.account.name ?? "them")?", isPresented: .init(get: { removing != nil }, set: { if !$0 { removing = nil } }),
            titleVisibility: .visible, presenting: removing
        ) { member in
            Button("Remove", role: .destructive) { Task { await model.remove(member) } }
        }
        .sheet(isPresented: $handingOver) { handOverSheet }
    }

    // MARK: Sections

    private var inviteSection: some View {
        Section {
            if let invite = model.invite {
                let web = InviteLink.web(invite.code, server: model.api.serverURL)
                ShareLink(
                    item: web,
                    subject: Text("Join \(model.space.name) on 3den"),
                    message: Text("Join \(model.space.name) on 3den. With the 3den app: \(InviteLink.app(invite.code).absoluteString)")
                ) {
                    Label("Share the invite link", systemImage: "square.and.arrow.up")
                }
                LabeledContent("Code", value: invite.code)
                    .textSelection(.enabled)
                if let expires = invite.expiresAt {
                    LabeledContent("Works until", value: expires.formatted(date: .abbreviated, time: .omitted))
                }
            } else {
                Text("There’s no working invite link (it may have expired).")
                    .foregroundStyle(.secondary)
            }
            if model.space.allowed.manageMembers {
                Button(model.invite == nil ? "Make an invite link" : "New link (the old one stops working)") {
                    Task { await model.newLink() }
                }
            }
        } header: {
            Text("Invite")
        } footer: {
            Text("Anyone with the link can join, so share it only with people you want in.")
        }
    }

    private var requestsSection: some View {
        Section("Asking to join") {
            ForEach(model.requests, id: \.account.id) { request in
                HStack {
                    PersonText(name: request.account.name, username: request.account.username)
                    Spacer()
                    Button("Decline") { Task { await model.answer(request, yes: false) } }
                        .buttonStyle(.borderless)
                        .foregroundStyle(.red)
                    Button("Accept") { Task { await model.answer(request, yes: true) } }
                        .buttonStyle(.borderedProminent)
                }
            }
        }
    }

    private var membersSection: some View {
        Section(model.members.count == 1 ? "1 member" : "\(model.members.count) members") {
            ForEach(model.members, id: \.account.id) { member in
                HStack {
                    PersonText(name: member.account.name + (model.isMe(member) ? " (you)" : ""), username: member.account.username)
                    Spacer()
                    Text(member.role.label)
                        .font(.caption)
                        .foregroundStyle(member.role == .member ? .secondary : .primary)
                    if model.canChangeRole(of: member) || model.canRemove(member) {
                        actions(for: member)
                    }
                }
            }
        }
    }

    private func actions(for member: Member) -> some View {
        Menu {
            if model.canChangeRole(of: member) {
                if member.role == .member {
                    Button("Make admin", systemImage: "star") { Task { await model.setRole(.admin, of: member) } }
                } else {
                    Button("Make member", systemImage: "person") { Task { await model.setRole(.member, of: member) } }
                }
            }
            if model.canRemove(member) {
                Button("Remove from group", systemImage: "person.badge.minus", role: .destructive) { removing = member }
            }
        } label: {
            Image(systemName: "ellipsis.circle")
                .accessibilityLabel("Change \(member.account.name)")
        }
    }

    private var endSection: some View {
        Section {
            if model.isOwner {
                Button("Hand the group over…") { handingOver = true }
                    .disabled(model.others.isEmpty)
                Button("Delete group", role: .destructive) { confirmDelete = true }
            } else {
                Button("Leave group", role: .destructive) { confirmLeave = true }
            }
        } footer: {
            if model.isOwner {
                Text("Owners can’t leave without handing the group to someone else first.")
            }
        }
    }

    private var handOverSheet: some View {
        NavigationStack {
            List(model.others, id: \.account.id) { member in
                Button {
                    handingOver = false
                    Task { await model.handOver(to: member) }
                } label: {
                    PersonText(name: member.account.name, username: member.account.username)
                }
                .foregroundStyle(.primary)
            }
            .navigationTitle("New owner")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel") { handingOver = false } }
            }
            .safeAreaInset(edge: .bottom) {
                Text("They’ll own \(model.space.name); you’ll be an admin.")
                    .font(.footnote)
                    .foregroundStyle(.secondary)
                    .padding()
            }
        }
        .presentationDetents([.medium, .large])
    }
}

/// "Maya Chen" over "@maya".
struct PersonText: View {
    let name: String
    let username: String

    var body: some View {
        VStack(alignment: .leading, spacing: 1) {
            Text(name)
            Text("@\(username)").font(.caption).foregroundStyle(.secondary)
        }
    }
}
