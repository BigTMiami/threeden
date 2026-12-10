import SwiftUI

/// A group's Members screen (from its page's toolbar): inviting people who
/// are already on 3den (Cycle 17), the invite link to share, people asking
/// to join, everyone's role, and leaving, handing over,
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
            if model.space.allowed.shareInvite {
                invitePeopleSection
                if !model.invited.isEmpty { invitedSection }
                inviteSection
            }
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
                ShareLink(
                    item: InviteLink.message(group: model.space.name, code: invite.code, server: model.api.serverURL),
                    subject: Text("Join \(model.space.name) on 3den")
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
            Text("Invite link")
        } footer: {
            Text("Anyone with the link can join, so share it only with people you want in.")
        }
    }

    /// Invite someone who's already on 3den: type a username, or pick
    /// someone from your other groups (Cycle 17).
    private var invitePeopleSection: some View {
        Section {
            HStack {
                TextField("@username", text: $model.inviteText)
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled()
                    .submitLabel(.send)
                    .onSubmit { Task { await model.invite() } }
                Button("Invite") { Task { await model.invite() } }
                    .buttonStyle(.borderedProminent)
                    .disabled(model.inviteText.trimmingCharacters(in: .whitespaces).isEmpty)
            }
            if let note = model.sentNote {
                Label(note, systemImage: "checkmark.circle").foregroundStyle(.green)
            }
            ForEach(model.matchingSuggestions.prefix(8), id: \.id) { person in
                Button {
                    Task { await model.invite(person) }
                } label: {
                    HStack {
                        PersonText(person: person)
                        Spacer()
                        Image(systemName: "plus.circle").accessibilityLabel("Invite \(person.name)")
                    }
                }
                .foregroundStyle(.primary)
            }
        } header: {
            Text("Invite people")
        } footer: {
            Text(model.suggestions.isEmpty
                 ? "Invite someone who’s already on 3den. They join when they say yes."
                 : "Invite someone who’s already on 3den, or pick someone from your other groups. They join when they say yes.")
        }
    }

    private var invitedSection: some View {
        Section("Invited, waiting for an answer") {
            ForEach(model.invited, id: \.account.id) { invitation in
                HStack {
                    PersonText(person: invitation.account)
                    Spacer()
                    if model.canCancel(invitation) {
                        Button("Cancel") { Task { await model.cancel(invitation) } }
                            .buttonStyle(.borderless)
                            .foregroundStyle(.red)
                    }
                }
            }
        }
    }

    private var requestsSection: some View {
        Section("Asking to join") {
            ForEach(model.requests, id: \.account.id) { request in
                HStack {
                    PersonText(person: request.account)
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
                    PersonText(person: member.account, you: model.isMe(member))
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
                    PersonText(person: member.account)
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

/// Their face (Cycle 19), then "Maya Chen" over "@maya".
struct PersonText: View {
    let person: Person
    /// Adds " (you)" after the name.
    var you = false

    var body: some View {
        HStack(spacing: 10) {
            PersonFace(person: person, size: 32)
            VStack(alignment: .leading, spacing: 1) {
                Text(person.name + (you ? " (you)" : ""))
                Text("@\(person.username)").font(.caption).foregroundStyle(.secondary)
            }
        }
    }
}
