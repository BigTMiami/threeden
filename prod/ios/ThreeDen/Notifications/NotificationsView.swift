import SwiftUI

/// The bell on Home: a bell, with the number of unread lines on it.
struct BellButton: View {
    let unread: Int
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            // The number beside the bell, not on it: the toolbar's glass
            // button would clip a badge in the corner.
            HStack(spacing: 3) {
                Image(systemName: "bell")
                if unread > 0 {
                    Text(unread > 9 ? "9+" : "\(unread)")
                        .font(.caption.bold())
                        .monospacedDigit()
                        .foregroundStyle(.white)
                        .padding(.horizontal, 5)
                        .frame(minWidth: 18, minHeight: 18)
                        .background(.red, in: Capsule())
                }
            }
        }
        .accessibilityLabel(unread > 0 ? "Notifications, \(unread) unread" : "Notifications")
    }
}

/// The notifications list, newest first, as on the website's bell:
///
///     Notifications                     Mark all read
///     (M) Maya added “Potluck” to 14 Juniper Lane ·        •
///         Sat, Dec 12, 6 pm
///         2 hours ago
///
/// Tapping a line marks it read and opens the event (or, for someone asking
/// to join, the group's members).
struct NotificationsList: View {
    let model: NotificationsModel
    /// Where a line leads.
    let onOpen: (NotificationTarget) -> Void

    var body: some View {
        List {
            if let error = model.error {
                Label(error, systemImage: "exclamationmark.circle").foregroundStyle(.red)
            }
            if model.loaded && model.lines.isEmpty && model.error == nil {
                ContentUnavailableView(
                    "Nothing yet", systemImage: "bell",
                    description: Text("You’ll hear here about new events in your groups, invitations, and changes to events you’re going to."))
            }
            ForEach(model.lines, id: \.id) { line in
                Button {
                    Task { await model.open(line) }
                    if let target = NotificationTarget(line) { onOpen(target) }
                } label: {
                    NotificationRow(line: line)
                }
                .buttonStyle(.plain)
                if line.waiting == true {
                    // "Maya asked you to do …": yes or no, right here.
                    HStack {
                        Button("Yes, I’ll do it") { Task { await model.answer(line, yes: true) } }
                            .buttonStyle(.borderedProminent)
                        Button("No") { Task { await model.answer(line, yes: false) } }
                            .buttonStyle(.bordered)
                    }
                    .controlSize(.small)
                    .padding(.leading, 44)
                }
            }
            if model.next != nil {
                Button("Show older") { Task { await model.loadMore() } }
            }
        }
        .overlay { if !model.loaded { ProgressView() } }
        .navigationTitle("Notifications")
        .toolbar {
            if model.unread > 0 {
                ToolbarItem(placement: .primaryAction) {
                    Button("Mark all read") { Task { await model.markAllRead() } }
                }
            }
        }
        .task { await model.load() }
        .refreshable { await model.load() }
    }
}

struct NotificationRow: View {
    let line: NotificationLine

    var body: some View {
        HStack(alignment: .top, spacing: 12) {
            Faces(people: line.actors)
                .overlay(alignment: .bottomTrailing) {
                    // Which group it's about (Cycle 18), on the faces' corner.
                    if let space = line.space {
                        MiniPicture(space: space, size: 18)
                            .clipShape(Circle())
                            .overlay(Circle().stroke(.background, lineWidth: 1.5))
                            .offset(x: 5, y: 5)
                    }
                }
            VStack(alignment: .leading, spacing: 2) {
                Text(line.text)
                    .font(.subheadline)
                    .fontWeight(line.read ? .regular : .semibold)
                Text(line.createdAt, format: .relative(presentation: .named))
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
            Spacer(minLength: 0)
            if !line.read {
                Circle().fill(Color.threeDenAccent).frame(width: 8, height: 8)
                    .padding(.top, 6)
                    .accessibilityLabel("Unread")
            }
        }
        .contentShape(Rectangle())
        .padding(.vertical, 2)
    }
}

/// Up to three people's initials, overlapping; a bell when no one did it.
private struct Faces: View {
    let people: [Person]

    var body: some View {
        ZStack(alignment: .leading) {
            if people.isEmpty {
                Image(systemName: "bell.fill")
                    .font(.caption)
                    .foregroundStyle(.white)
                    .frame(width: 32, height: 32)
                    .background(Color.threeDenAccent, in: Circle())
            }
            ForEach(Array(people.prefix(3).enumerated()), id: \.offset) { index, person in
                Text(initials(person.name))
                    .font(.caption.bold())
                    .foregroundStyle(.white)
                    .frame(width: 32, height: 32)
                    .background(color(person.id), in: Circle())
                    .overlay(Circle().stroke(Color(.systemBackground), lineWidth: 2))
                    .offset(x: CGFloat(index) * 12)
            }
        }
        .frame(width: 32 + CGFloat(max(0, min(people.count, 3) - 1)) * 12, alignment: .leading)
        .accessibilityHidden(true)
    }

    private func initials(_ name: String) -> String {
        name.split(separator: " ").prefix(2).compactMap(\.first).map(String.init).joined().uppercased()
    }

    /// The same person gets the same color each time.
    private func color(_ id: String) -> Color {
        let colors: [Color] = [.blue, .purple, .orange, .teal, .pink, .green, .indigo]
        return colors[id.unicodeScalars.reduce(0) { $0 + Int($1.value) } % colors.count]
    }
}

/// Where a notification leads.
enum NotificationTarget: Hashable {
    case event(String)
    case members(String)
    /// An invitation to a group (Cycle 17): the group's id.
    case invitation(String)
    case task(TaskPlace)
    case board(BoardPlace)

    /// A Board post or Forum thread (Cycle 13): its group and module, and
    /// which post or thread.
    struct BoardPlace: Hashable {
        let spaceID: String
        let moduleID: String
        let postID: String?
        let threadID: String?
    }

    /// A task, and where to find it: its list (in a group, or your own).
    struct TaskPlace: Hashable {
        let taskID: String
        let listID: String
        let spaceID: String?
    }

    init?(_ line: NotificationLine) {
        if let eventID = line.eventId {
            self = .event(eventID)
        } else if let taskID = line.taskId, let listID = line.taskListId {
            self = .task(TaskPlace(taskID: taskID, listID: listID, spaceID: line.space?.id))
        } else if let moduleID = line.moduleId, let space = line.space {
            self = .board(BoardPlace(spaceID: space.id, moduleID: moduleID, postID: line.postId, threadID: line.threadId))
        } else if line.kind == .joinRequested, let space = line.space {
            self = .members(space.id)
        } else if line.kind == .groupInvited, let space = line.space {
            self = .invitation(space.id)
        } else {
            return nil
        }
    }
}

/// Loads what a notification points to, then shows it.
struct NotificationDestination: View {
    let target: NotificationTarget
    let meID: String
    let api: EventsAPI
    let onError: @MainActor (APIError) -> Void
    /// After a change on the event's page, or leaving the members screen.
    let onChange: @MainActor () -> Void
    let onDone: () -> Void

    @State private var event: Event?
    @State private var space: Space?
    @State private var list: TaskList?
    @State private var problem: String?

    var body: some View {
        Group {
            if case .board(let place) = target {
                BoardOpener(place: place, meID: meID, api: api, onError: onError)
                    .onDisappear { onChange() }
            } else if case .invitation(let spaceID) = target {
                InvitationScreen(spaceID: spaceID, api: api, onError: onError)
                    .onDisappear { onChange() }
            } else if let list, case .task(let place) = target {
                TaskOpener(list: list, taskID: place.taskID, meID: meID, api: api, onError: onError)
                    .onDisappear { onChange() }
            } else if let event {
                EventScreen(
                    event: event, meID: meID, api: api, onError: onError,
                    onChange: { _ in onChange() }, onRemove: { _ in onChange() })
            } else if let space {
                MembersScreen(space: space, meID: meID, api: api, onError: onError, onGone: onDone)
                    .onDisappear { onChange() }
            } else if let problem {
                ContentUnavailableView("Can’t open this", systemImage: "questionmark.circle", description: Text(problem))
            } else {
                ProgressView()
            }
        }
        .task {
            do throws(APIError) {
                switch target {
                case .event(let id): event = try await api.event(id)
                case .members(let id): space = try await api.space(id)
                case .board, .invitation: break  // BoardOpener and InvitationScreen load theirs
                case .task(let place):
                    if let spaceID = place.spaceID {
                        list = try await api.taskLists(in: spaceID).first { $0.id == place.listID }
                    } else {
                        list = try await api.myTaskList()
                    }
                    if list?.tasks.contains(where: { $0.id == place.taskID }) != true {
                        list = nil
                        problem = "It may have been done and deleted, or you can’t see it any more."
                    }
                }
            } catch {
                onError(error)
                if case .http(404, _) = error {
                    problem = "It may have been deleted, or you can’t see it any more."
                } else {
                    problem = error.localizedDescription
                }
            }
        }
    }
}

/// A Board post or Forum thread opened from a notification: it, with its
/// Board or Forum behind it, so a comment or reply saves as it does there.
struct BoardOpener: View {
    let place: NotificationTarget.BoardPlace
    @State private var board: BoardModel
    @State private var forum: ForumModel

    init(place: NotificationTarget.BoardPlace, meID: String, api: EventsAPI, onError: @escaping @MainActor (APIError) -> Void) {
        self.place = place
        _board = State(initialValue: BoardModel(spaceID: place.spaceID, moduleID: place.moduleID, meID: meID, api: api, onError: onError))
        _forum = State(initialValue: ForumModel(spaceID: place.spaceID, moduleID: place.moduleID, api: api, onError: onError))
    }

    var body: some View {
        Group {
            if let threadID = place.threadID {
                if forum.forum == nil { ProgressView() } else { ThreadScreen(threadID: threadID, model: forum) }
            } else if let postID = place.postID {
                if board.board == nil { ProgressView() } else { PostScreen(postID: postID, model: board) }
            } else {
                ContentUnavailableView("Can’t open this", systemImage: "questionmark.circle")
            }
        }
        .task {
            if place.threadID != nil { await forum.load() } else { await board.load() }
        }
    }
}

/// A task opened from a notification (or Home): its screen, with its list
/// behind it, so changes save as they do from the list.
struct TaskOpener: View {
    @State private var model: TaskListModel
    let taskID: String

    init(list: TaskList, taskID: String, meID: String, api: EventsAPI, onError: @escaping @MainActor (APIError) -> Void) {
        _model = State(initialValue: TaskListModel(list: list, api: api, meID: meID, onError: onError))
        self.taskID = taskID
    }

    var body: some View {
        TaskScreen(taskID: taskID, model: model)
    }
}
