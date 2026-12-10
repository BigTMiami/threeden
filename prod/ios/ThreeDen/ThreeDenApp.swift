import SwiftUI
import UserNotifications

@main
struct ThreeDenApp: App {
    /// Apple's push callbacks (Notifications/Push.swift).
    @UIApplicationDelegateAdaptor(AppDelegate.self) private var appDelegate
    @State private var session: SessionModel
    @State private var hello: HelloModel
    private let events: EventsAPI

    init() {
        let tokens = TokenStore(keychain: .forServer(AppConfig.apiBaseURL))
        #if DEBUG
        // Development only: start signed in with a token from the launch
        // environment (`SIMCTL_CHILD_THREEDEN_DEV_TOKEN=… xcrun simctl launch …`),
        // for looking at screens from the command line.
        if let token = ProcessInfo.processInfo.environment["THREEDEN_DEV_TOKEN"], !token.isEmpty {
            tokens.set(token)
        }
        #endif
        let api = APIClient(baseURL: AppConfig.apiBaseURL, tokens: tokens)
        let session = SessionModel(api: api)
        #if DEBUG
        // Development only: open the Groups tab at a group (or, with an id
        // that isn't one of yours, just the Groups tab).
        if let group = ProcessInfo.processInfo.environment["THREEDEN_DEV_OPEN_GROUP"], !group.isEmpty {
            session.openGroupID = group
        }
        #endif
        _session = State(initialValue: session)
        _hello = State(initialValue: HelloModel(api: api))
        events = EventsAPI(api: api) {
            Task { @MainActor in await Push.shared.askAfterGoing() }
        }
    }

    var body: some Scene {
        WindowGroup {
            RootView(session: session, hello: hello, events: events)
                .tint(.threeDenAccent)
        }
    }
}

/// Signed in: the app. Signed out: the sign-in screen.
struct RootView: View {
    let session: SessionModel
    let hello: HelloModel
    let events: EventsAPI

    var body: some View {
        Group {
            switch session.state {
            case .checking:
                ProgressView("Checking your sign-in…")
            case .signedOut:
                AuthView(session: session, events: events)
            case .signedIn(let account):
                MainTabs(session: session, account: account, hello: hello, events: events)
                    // A new person signed in: start their tabs afresh.
                    .id(account.id)
            case .unreachable(let message):
                ContentUnavailableView {
                    Label("Can't reach 3den", systemImage: "wifi.exclamationmark")
                } description: {
                    Text("\(message)\n\(session.api.baseURL.absoluteString)")
                } actions: {
                    Button("Try again") { Task { await session.restore() } }
                        .buttonStyle(.borderedProminent)
                }
            }
        }
        .task { await session.restore() }
    }
}

/// The tab bar, as in the prototype's phone layout: Home (what needs you, and
/// what's coming up), Groups (each group's events and members), Messages
/// (Cycle 14), and Me. A
/// threeden://join/<code> link opens the Groups tab's Join sheet. Just after
/// signing up with an invite, the Groups tab opens the group joined; after
/// signing in with a link in hand, it shows that link's Join sheet.
struct MainTabs: View {
    let session: SessionModel
    let account: Account
    let hello: HelloModel
    let events: EventsAPI
    @State private var groups: GroupsModel
    @State private var home: HomeModel
    @State private var upcoming: UpcomingModel
    @State private var notifications: NotificationsModel
    @State private var notificationSettings: NotificationSettingsModel
    /// Messages (Cycle 14): your conversations, and the open one.
    @State private var conversations: ConversationsModel
    @State private var messagesPath: [MessagesRoute] = []
    /// Group chats on Home (Cycle 16).
    @State private var groupChats: GroupChatsModel
    /// People's profile photos (Cycle 19), for every face in the app.
    @State private var photos: ProfilePhotos
    @State private var tab = AppTab.home
    /// Live updates while the app is open (Live/LiveConnection.swift).
    @State private var live: LiveConnection?
    @State private var reload: Task<Void, Never>?
    @Environment(\.scenePhase) private var scenePhase

    init(session: SessionModel, account: Account, hello: HelloModel, events: EventsAPI) {
        self.session = session
        self.account = account
        self.hello = hello
        self.events = events
        let meID = account.id.uuidString
        _groups = State(initialValue: GroupsModel(api: events, meID: meID) { error in session.handle(error) })
        _home = State(initialValue: HomeModel(api: events, meID: meID) { error in session.handle(error) })
        _upcoming = State(initialValue: UpcomingModel(api: events) { error in session.handle(error) })
        _notifications = State(initialValue: NotificationsModel(api: events) { error in session.handle(error) })
        _notificationSettings = State(initialValue: NotificationSettingsModel(api: events))
        _conversations = State(initialValue: ConversationsModel(api: events, meID: meID) { error in session.handle(error) })
        _groupChats = State(initialValue: GroupChatsModel(api: events, meID: meID) { error in session.handle(error) })
        _photos = State(initialValue: ProfilePhotos(api: session.api))
    }

    /// The number on the app's icon: the bell's unread, plus unread messages.
    private var badge: Int { notifications.unread + conversations.unread }

    /// Each group's small picture, for lists that show more than one group
    /// (Cycle 18): from the groups' covers, with your photo (or name) for
    /// your own items (Cycle 19).
    private var pictures: GroupPictures {
        let covers = groups.spaces.compactMap { space in space.cover.map { (space.id.lowercased(), $0) } }
        return GroupPictures(
            covers: groups.covers, coverByID: Dictionary(covers) { first, _ in first }, myName: account.name,
            myPhotoID: account.photoKey)
    }

    var body: some View {
        TabView(selection: $tab) {
            Tab("Home", systemImage: "house", value: AppTab.home) {
                HomeView(model: home, upcoming: upcoming, notifications: notifications, groupChats: groupChats,
                         onOpenChat: { id in
                             tab = .messages
                             messagesPath = [.conversation(id)]
                         }) { tab = .groups }
            }
            Tab("Groups", systemImage: "person.3", value: AppTab.groups) {
                GroupsView(model: groups)
            }
            Tab("Messages", systemImage: "bubble.left.and.bubble.right", value: AppTab.messages) {
                MessagesScreen(model: conversations, path: $messagesPath) { error in session.handle(error) }
            }
            .badge(conversations.unread)
            Tab("Me", systemImage: "person.crop.circle", value: AppTab.me) {
                NavigationStack {
                    MeView(session: session, account: account, hello: hello, notificationSettings: notificationSettings, events: events)
                }
            }
        }
        .environment(\.groupPictures, pictures)
        .environment(\.profilePhotos, photos)
        .task { if !groups.loaded { await groups.load() } }  // their covers, for the small pictures
        .onChange(of: tab) { old, new in
            // Leaving Home settles what you answered there; coming back reloads it.
            if old == .home { home.settle() }
            if new == .home { Task { await home.load() } }
        }
        .onChange(of: scenePhase) { _, phase in
            guard phase == .active else { return }
            if tab == .home && home.loaded { Task { await home.load() } }
            Task { await notifications.refreshCount() }  // back in front: the bell's number
            Task { await conversations.load() }  // and the Messages tab's
            if groupChats.loaded { Task { await groupChats.load() } }  // and Home's group chats
        }
        .task { await Push.shared.signedIn(events) }
        .task { await conversations.load() }
        .onChange(of: scenePhase, initial: true) { _, phase in
            // Live while the app is in front; closed in the background.
            if live == nil {
                live = LiveConnection(api: session.api, onChange: liveChanged) {
                    session.handle(.http(status: 401, detail: nil))  // signed out elsewhere
                }
            }
            if phase == .active { live?.start() } else { live?.stop() }
        }
        .onDisappear { live?.stop() }  // signed out
        .task(id: scenePhase) {
            // A slow check of the bell too, in case the live connection dies
            // without anyone noticing. Stops in the background.
            guard scenePhase == .active else { return }
            while !Task.isCancelled {
                try? await Task.sleep(for: .seconds(5 * 60))
                if Task.isCancelled { break }
                await notifications.refreshCount()
            }
        }
        .onChange(of: Push.shared.tapped) { _, target in
            if target != nil { tab = .home }  // Home opens it
        }
        .onChange(of: Push.shared.tappedConversation) { _, conversation in
            // A message push: its conversation, in the Messages tab.
            guard let conversation else { return }
            Push.shared.tappedConversation = nil
            tab = .messages
            messagesPath = [.conversation(conversation)]
        }
        .onChange(of: Push.shared.arrivals) { _, _ in
            Task { await notifications.refreshCount() }
            Task { await conversations.load() }
        }
        .onChange(of: badge) { _, count in
            // The number on the app's icon: the bell's, plus unread messages.
            UNUserNotificationCenter.current().setBadgeCount(count)
        }
        .onReceive(NotificationCenter.default.publisher(for: .chatUnreadChanged)) { note in
            if let total = note.object as? Int { conversations.unread = total }
        }
        .onOpenURL { url in
            guard let code = InviteLink.code(from: url.absoluteString) else { return }
            tab = .groups
            groups.pendingCode = code
        }
        .onAppear {
            if let id = session.openGroupID {
                session.openGroupID = nil
                tab = .groups
                groups.pendingOpen = id
            } else if let code = session.pendingInviteCode {
                session.pendingInviteCode = nil
                tab = .groups
                groups.pendingCode = code
            }
        }
    }
}

extension MainTabs {
    /// A live message: refresh what it's about.
    private func liveChanged(_ change: LiveConnection.Change) {
        switch change {
        case .bell:
            Task {
                await notifications.refreshCount()
                if notifications.loaded { await notifications.load() }
            }
        case .event(let id, let space):
            NotificationCenter.default.post(name: .liveEventChanged, object: id)
            NotificationCenter.default.post(name: .liveSpaceChanged, object: space)
            reloadSoon()
        case .space(let space):
            NotificationCenter.default.post(name: .liveSpaceChanged, object: space)
            reloadSoon()
        case .board(let space, let module):
            NotificationCenter.default.post(name: .liveBoardChanged, object: module)
            NotificationCenter.default.post(name: .liveBoardSpaceChanged, object: space)
        case .page(let space):
            // The group's screen is its page: it reloads.
            NotificationCenter.default.post(name: .liveSpaceChanged, object: space)
        case .tasks(let list, let space):
            NotificationCenter.default.post(name: .liveTaskListChanged, object: list)
            if let space { NotificationCenter.default.post(name: .liveTasksChanged, object: space) }
            reloadSoon()  // Home's Your tasks
        case .chat(let conversation):
            NotificationCenter.default.post(name: .liveChatChanged, object: conversation)
            Task { await conversations.load() }
            if groupChats.loaded { Task { await groupChats.load() } }
        case .chats:
            Task { await conversations.load() }
        case .reconnected:
            reloadSoon()
            Task { await notifications.refreshCount() }
            Task { await conversations.load() }
            if groupChats.loaded { Task { await groupChats.load() } }
        }
    }

    /// Home and Groups again, once for several messages close together.
    private func reloadSoon() {
        reload?.cancel()
        reload = Task {
            try? await Task.sleep(for: .milliseconds(300))
            guard !Task.isCancelled else { return }
            if home.loaded { await home.load(keepingAnswers: true) }
            if upcoming.loaded { await upcoming.load() }
            await groups.load()
        }
    }
}

enum AppTab: Hashable {
    case home, groups, messages, me
}

extension Color {
    /// The prototype's --color-accent (#3366cc).
    static let threeDenAccent = Color(red: 0x33 / 255, green: 0x66 / 255, blue: 0xCC / 255)
}
