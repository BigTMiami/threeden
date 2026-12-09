import SwiftUI

/// The Groups tab: invitations to answer (Cycle 17), then your groups, each
/// with its cover. Tap one for its page (and, from there, its members).
/// + makes a group or joins one with an invite link.
struct GroupsView: View {
    let model: GroupsModel
    /// Groups, then their events: a group's events open on the same stack.
    @State private var path = NavigationPath()
    @State private var sheet: GroupsSheet?

    var body: some View {
        NavigationStack(path: $path) {
            List {
                if let error = model.error {
                    Text(error).foregroundStyle(.red)
                }
                if !model.invitations.isEmpty {
                    Section("Invitations") {
                        ForEach(model.invitations, id: \.space.id) { invitation in
                            InvitationRow(invitation: invitation, covers: model.covers, working: model.answering) { yes in
                                Task {
                                    if let space = await model.answer(invitation, yes: yes) {
                                        path = NavigationPath([model.spaces.first { $0.id == space.id } ?? space])
                                    }
                                }
                            }
                        }
                    }
                }
                Section {
                    ForEach(model.spaces, id: \.id) { space in
                        NavigationLink(value: space) {
                            GroupRow(space: space, covers: model.covers)
                        }
                    }
                } header: {
                    if !model.invitations.isEmpty && !model.spaces.isEmpty { Text("Your groups") }
                }
            }
            .overlay {
                if model.loaded && model.spaces.isEmpty && model.invitations.isEmpty && model.error == nil {
                    ContentUnavailableView {
                        Label("No groups yet", systemImage: "person.3")
                    } description: {
                        Text("Make one, or join one with an invite link someone sent you.")
                    } actions: {
                        Button("New group") { sheet = .new }
                        Button("Join with a link") { sheet = .join(nil) }
                    }
                }
            }
            .navigationTitle("Groups")
            .toolbar {
                ToolbarItem(placement: .primaryAction) {
                    Menu {
                        Button("New group", systemImage: "plus") { sheet = .new }
                        Button("Join with a link", systemImage: "link") { sheet = .join(nil) }
                    } label: {
                        Image(systemName: "plus").accessibilityLabel("New group or join")
                    }
                }
            }
            .navigationDestination(for: Space.self) { space in
                GroupEventsScreen(
                    space: space, meID: model.meID, api: model.api, covers: model.covers, onError: model.onError,
                    onCoverChanged: { Task { await model.load() } },
                    onGone: {
                        // Left or deleted: back to the list, without it.
                        path = NavigationPath()
                        Task { await model.load() }
                    })
            }
            .sheet(item: $sheet) { sheet in
                switch sheet {
                case .new:
                    NewGroupSheet(api: model.api, covers: model.covers, onError: model.onError) { space in opened(space) }
                case .join(let code):
                    JoinSheet(code: code, api: model.api, onError: model.onError) { space in opened(space) }
                }
            }
            .task { if !model.loaded { await model.load() } }
            .refreshable { await model.load() }
            .onChange(of: model.pendingCode, initial: true) { _, code in
                guard let code else { return }
                model.pendingCode = nil
                path = NavigationPath()
                sheet = .join(code)
            }
            .onChange(of: model.pendingOpen, initial: true) { _, id in
                guard let id else { return }
                model.pendingOpen = nil
                Task {
                    await model.load()
                    if let space = model.spaces.first(where: { $0.id == id }) {
                        path = NavigationPath([space])
                    }
                }
            }
        }
    }

    /// After making or joining a group: the list again, then the group.
    private func opened(_ space: Space) {
        Task {
            await model.load()
            path = NavigationPath([model.spaces.first { $0.id == space.id } ?? space])
        }
    }
}

enum GroupsSheet: Identifiable {
    case new
    case join(String?)

    var id: String {
        switch self {
        case .new: "new"
        case .join(let code): "join-\(code ?? "")"
        }
    }
}

/// An invitation to a group: who invited you, and Accept or Decline.
struct InvitationRow: View {
    let invitation: MyInvitation
    let covers: CoverModel
    let working: Bool
    let onAnswer: (Bool) -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 12) {
                CoverThumb(name: invitation.space.name, cover: invitation.cover, covers: covers)
                VStack(alignment: .leading, spacing: 2) {
                    Text(invitation.space.name).font(.headline)
                    Text(GroupsModel.invitationLine(invitation)).font(.caption).foregroundStyle(.secondary)
                }
            }
            if !invitation.description.isEmpty {
                Text(invitation.description).font(.subheadline).lineLimit(3)
            }
            HStack {
                Button("Accept") { onAnswer(true) }.buttonStyle(.borderedProminent)
                Button("Decline") { onAnswer(false) }.buttonStyle(.bordered)
            }
            .disabled(working)
        }
        .padding(.vertical, 4)
    }
}

private struct GroupRow: View {
    let space: Space
    let covers: CoverModel

    var body: some View {
        HStack(spacing: 12) {
            CoverThumb(name: space.name, cover: space.cover, covers: covers)
            VStack(alignment: .leading, spacing: 2) {
                Text(space.name).font(.headline)
                HStack(spacing: 4) {
                    Image(systemName: space.visibility == ._public ? "globe" : "lock")
                    Text(details)
                }
                .font(.caption)
                .foregroundStyle(.secondary)
            }
        }
    }

    /// "4 members · Owner"
    private var details: String {
        let members = space.memberCount == 1 ? "1 member" : "\(space.memberCount) members"
        switch space.role {
        case .owner?: return "\(members) · Owner"
        case .admin?: return "\(members) · Admin"
        default: return members
        }
    }
}

/// An invitation opened from its notification (Cycle 17): the group, who
/// invited you, and Accept or Decline. Afterwards it says what happened;
/// the group is then in the Groups tab.
struct InvitationScreen: View {
    let spaceID: String
    let api: EventsAPI
    let onError: @MainActor (APIError) -> Void

    @State private var invitation: MyInvitation?
    @State private var covers: CoverModel?
    @State private var loaded = false
    @State private var working = false
    @State private var outcome: String?

    var body: some View {
        List {
            if let outcome {
                Label(outcome, systemImage: "checkmark.circle")
            } else if let invitation, let covers {
                InvitationRow(invitation: invitation, covers: covers, working: working) { yes in
                    Task { await answer(invitation, yes: yes) }
                }
            }
        }
        .overlay {
            if loaded && invitation == nil && outcome == nil {
                ContentUnavailableView(
                    "No invitation", systemImage: "envelope.open",
                    description: Text("It may have been answered already, or cancelled."))
            } else if !loaded {
                ProgressView()
            }
        }
        .navigationTitle("Invitation")
        .task {
            covers = CoverModel(api: api)
            do throws(APIError) {
                invitation = try await api.myInvitations().first { $0.space.id == spaceID }
            } catch {
                onError(error)
            }
            loaded = true
        }
    }

    private func answer(_ invitation: MyInvitation, yes: Bool) async {
        working = true
        defer { working = false }
        do throws(APIError) {
            if yes {
                _ = try await api.acceptInvitation(to: invitation.space.id)
                outcome = "You’re in \(invitation.space.name). It’s in your Groups tab."
            } else {
                try await api.declineInvitation(to: invitation.space.id)
                outcome = "You said no to \(invitation.space.name)."
            }
        } catch {
            onError(error)
            outcome = nil
        }
    }
}
