import SwiftUI

/// A group's screen: its page (Cycle 12), each tab's modules as cards, like
/// the prototype's phone layout. Up next opens the next event; Upcoming
/// events and Calendar open the events by day; Tasks opens its list; a
/// Document opens to read. + makes an event; Tasks opens all the lists;
/// Members (top right) opens who's in it. The group's cover goes across the
/// top (Cycle 17), with Change cover for those who can.
///
/// On a server from before pages, it shows the events by day, as before.
struct GroupEventsScreen: View {
    @State private var model: GroupEventsModel
    @State private var page: GroupPageModel
    private let api: EventsAPI
    private let meID: String
    private let onError: @MainActor (APIError) -> Void
    private let onGone: () -> Void
    @State private var making = false
    @State private var changingCover = false
    /// The covers' photos, shared with the Groups list (Cycle 17).
    private let covers: CoverModel
    /// Called after the cover changes, so the Groups list shows the new one.
    private let onCoverChanged: () -> Void

    init(
        space: Space, meID: String = "", api: EventsAPI, covers: CoverModel? = nil,
        onError: @escaping @MainActor (APIError) -> Void,
        onCoverChanged: @escaping () -> Void = {}, onGone: @escaping () -> Void = {}
    ) {
        _model = State(initialValue: GroupEventsModel(space: space, api: api, onError: onError))
        _page = State(initialValue: GroupPageModel(spaceID: space.id, api: api))
        self.covers = covers ?? CoverModel(api: api)
        self.onCoverChanged = onCoverChanged
        self.api = api
        self.meID = meID
        self.onError = onError
        self.onGone = onGone
    }

    var body: some View {
        Group {
            if page.page != nil {
                pageList
            } else {
                GroupEventsList(model: model)
            }
        }
        .navigationTitle(model.space.name)
        .toolbar {
            if model.canCreate {
                ToolbarItem(placement: .primaryAction) {
                    Button { making = true } label: { Label("New event", systemImage: "plus") }
                }
            }
            ToolbarItem(placement: .primaryAction) {
                NavigationLink {
                    GroupTaskListsScreen(space: model.space, meID: meID, api: api, onError: onError)
                } label: {
                    Label("Tasks", systemImage: "checklist")
                }
            }
            ToolbarItem(placement: .primaryAction) {
                NavigationLink {
                    MembersScreen(space: model.space, meID: meID, api: api, onError: onError, onGone: onGone)
                } label: {
                    Label("Members", systemImage: "person.2")
                }
            }
        }
        .navigationDestination(for: GroupRoute.self) { route in
            switch route {
            case .events:
                GroupEventsList(model: model).navigationTitle("Events")
            case .taskList(let id):
                if let list = page.list(id) {
                    TaskListScreen(list: list, meID: meID, api: api, onError: onError)
                } else {
                    ContentUnavailableView("This list is gone", systemImage: "checklist")
                }
            case .board(let id):
                BoardScreen(spaceID: model.space.id, moduleID: id, meID: meID, api: api, onError: onError)
            case .forum(let id):
                ForumScreen(spaceID: model.space.id, moduleID: id, api: api, onError: onError)
            case .files(let id):
                FilesScreen(spaceID: model.space.id, moduleID: id, title: page.module(id)?.title ?? "Files",
                            api: api, onError: onError)
            case .chat(let id):
                ConversationScreen(source: .groupChat(space: model.space.id, module: id), meID: meID, api: api,
                                   onError: onError) { Task { await page.load() } }
            case .document(let id):
                if let module = page.module(id) {
                    DocumentScreen(module: module)
                } else {
                    ContentUnavailableView("This Document is gone", systemImage: "doc.text")
                }
            }
        }
        .navigationDestination(for: Event.self) { event in
            EventScreen(
                event: event, meID: meID, api: api, onError: onError,
                onChange: { model.replace($0) }, onRemove: { model.remove($0) })
        }
        .sheet(isPresented: $making) {
            EventFormView(heading: "New event", draft: EventDraft()) { draft in await model.create(draft) }
        }
        .sheet(isPresented: $changingCover) {
            CoverSheet(space: model.space, current: cover, covers: covers) { _ in
                Task { await page.load() }
                onCoverChanged()
            }
        }
        .task { if !model.loaded { await load() } }
        .refreshable { await load() }
        .onReceive(NotificationCenter.default.publisher(for: .liveSpaceChanged)) { note in
            // This group, its page, or one of its events changed just now (a live update).
            if note.object as? String == model.space.id { Task { await load() } }
        }
        .onReceive(NotificationCenter.default.publisher(for: .liveBoardSpaceChanged)) { note in
            // A Board, Forum or Files module on this page changed: its card.
            if note.object as? String == model.space.id { Task { await page.load() } }
        }
        .onReceive(NotificationCenter.default.publisher(for: .liveChatChanged)) { note in
            // A message in one of this page's chats: its card.
            if let id = note.object as? String, page.chats.values.contains(where: { $0.id == id }) {
                Task { await page.load() }
            }
        }
        .onReceive(NotificationCenter.default.publisher(for: .liveTasksChanged)) { note in
            if note.object as? String == model.space.id { Task { await page.load() } }
        }
    }

    private func load() async {
        async let events: Void = model.load()
        async let cards: Void = page.load()
        _ = await (events, cards)
    }

    /// The group's cover: the page's (it updates live), or the one it came with.
    private var cover: Cover? { page.page?.cover ?? model.space.cover }

    /// Whether you can change the cover ("Change how the group looks").
    private var canChangeCover: Bool {
        page.page?.allowed.customize ?? model.space.allowed.customizeAppearance ?? false
    }

    /// The cover across the top, with Change cover for those who can; for
    /// them, Add a cover when there's none.
    @ViewBuilder private var coverRow: some View {
        if let cover, cover.kind != CoverKind.none {
            CoverBanner(cover: cover, covers: covers)
                .overlay(alignment: .bottomTrailing) {
                    if canChangeCover {
                        Button("Change cover", systemImage: "photo") { changingCover = true }
                            .font(.footnote.bold())
                            .buttonStyle(.borderedProminent)
                            .tint(.black.opacity(0.55))
                            .foregroundStyle(.white)
                            .padding(8)
                    }
                }
                .listRowInsets(EdgeInsets())
                .listRowBackground(Color.clear)
        } else if canChangeCover {
            Button("Add a cover", systemImage: "photo.badge.plus") { changingCover = true }
        }
    }

    /// The cover, the tab picker (with more than one tab), then the shown tab's cards.
    private var pageList: some View {
        List {
            if let error = model.error {
                Text(error).foregroundStyle(.red)
            }
            Section { coverRow }
            if page.tabs.count > 1 {
                Picker("Tab", selection: $page.tabID) {
                    ForEach(page.tabs, id: \.id) { tab in Text(tab.name).tag(tab.id) }
                }
                .pickerStyle(.segmented)
                .listRowBackground(Color.clear)
                .listRowInsets(EdgeInsets())
            }
            ForEach(page.modules, id: \.id) { module in
                Section {
                    PageCard(module: module, events: model.events, list: page.list(module.listId),
                             board: page.boards[module.id], forum: page.forums[module.id],
                             files: page.files[module.id], chat: page.chats[module.id], meID: meID)
                }
            }
        }
        .overlay {
            if page.modules.isEmpty {
                ContentUnavailableView(
                    "Nothing on this tab", systemImage: "square.grid.2x2",
                    description: Text("Modules added on the 3den website show up here."))
            }
        }
    }
}

struct EventRow: View {
    let event: Event

    var body: some View {
        VStack(alignment: .leading, spacing: 3) {
            HStack(alignment: .firstTextBaseline) {
                Text(event.title)
                    .font(event.isEvent ? .headline : .body)
                    .foregroundStyle(event.isEvent ? .primary : .secondary)
                Spacer()
                if let mine = event.myAnswer {
                    Text("\(mine.emoji) \(mine.label)")
                        .font(.caption)
                        .padding(.horizontal, 6)
                        .padding(.vertical, 2)
                        .background(.tint.opacity(0.15), in: Capsule())
                }
            }
            Text(event.location.isEmpty ? event.timeText : "\(event.timeText) · \(event.location)")
                .font(.subheadline)
                .foregroundStyle(.secondary)
            if event.isEvent {
                Text(summary).font(.caption).foregroundStyle(.secondary)
            }
        }
        .padding(.vertical, 2)
    }

    /// "3 going · 1 maybe"
    private var summary: String {
        var parts = ["\(event.counts.going) going"]
        if event.counts.maybe > 0 { parts.append("\(event.counts.maybe) maybe") }
        if let capacity = event.capacity {
            let left = max(0, capacity - event.counts.going)
            parts.append(left == 0 ? "full" : left == 1 ? "1 spot left" : "\(left) spots left")
        }
        return parts.joined(separator: " · ")
    }
}
