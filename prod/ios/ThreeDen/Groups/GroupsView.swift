import SwiftUI

/// The Groups tab: your groups. Tap one for its upcoming events (and, from
/// there, its members). + makes a group or joins one with an invite link.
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
                ForEach(model.spaces, id: \.id) { space in
                    NavigationLink(value: space) {
                        GroupRow(space: space)
                    }
                }
            }
            .overlay {
                if model.loaded && model.spaces.isEmpty && model.error == nil {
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
                GroupEventsScreen(space: space, meID: model.meID, api: model.api, onError: model.onError) {
                    // Left or deleted: back to the list, without it.
                    path = NavigationPath()
                    Task { await model.load() }
                }
            }
            .sheet(item: $sheet) { sheet in
                switch sheet {
                case .new:
                    NewGroupSheet(api: model.api, onError: model.onError) { space in opened(space) }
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

private struct GroupRow: View {
    let space: Space

    var body: some View {
        HStack(spacing: 12) {
            Text(String(space.name.prefix(2)).uppercased())
                .font(.headline)
                .foregroundStyle(.white)
                .frame(width: 40, height: 40)
                .background(Color.threeDenAccent, in: RoundedRectangle(cornerRadius: 8))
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
