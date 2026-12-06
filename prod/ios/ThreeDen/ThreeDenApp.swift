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
        _session = State(initialValue: SessionModel(api: api))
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
/// what's coming up), Groups (each group's events and members), and Me. A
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
    @State private var tab = AppTab.home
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
    }

    var body: some View {
        TabView(selection: $tab) {
            Tab("Home", systemImage: "house", value: AppTab.home) {
                HomeView(model: home, upcoming: upcoming, notifications: notifications) { tab = .groups }
            }
            Tab("Groups", systemImage: "person.3", value: AppTab.groups) {
                GroupsView(model: groups)
            }
            Tab("Me", systemImage: "person.crop.circle", value: AppTab.me) {
                NavigationStack {
                    MeView(session: session, account: account, hello: hello, notificationSettings: notificationSettings)
                }
            }
        }
        .onChange(of: tab) { old, new in
            // Leaving Home settles what you answered there; coming back reloads it.
            if old == .home { home.settle() }
            if new == .home { Task { await home.load() } }
        }
        .onChange(of: scenePhase) { _, phase in
            guard phase == .active else { return }
            if tab == .home && home.loaded { Task { await home.load() } }
            Task { await notifications.refreshCount() }  // back in front: the bell's number
        }
        .task { await Push.shared.signedIn(events) }
        .task(id: scenePhase) {
            // While the app is open, check the bell every minute, as the
            // website does. Stops when the app goes to the background.
            guard scenePhase == .active else { return }
            while !Task.isCancelled {
                try? await Task.sleep(for: .seconds(60))
                if Task.isCancelled { break }
                await notifications.refreshCount()
            }
        }
        .onChange(of: Push.shared.tapped) { _, target in
            if target != nil { tab = .home }  // Home opens it
        }
        .onChange(of: Push.shared.arrivals) { _, _ in
            Task { await notifications.refreshCount() }
        }
        .onChange(of: notifications.unread) { _, count in
            // The number on the app's icon follows the bell's.
            UNUserNotificationCenter.current().setBadgeCount(count)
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

enum AppTab: Hashable {
    case home, groups, me
}

extension Color {
    /// The prototype's --color-accent (#3366cc).
    static let threeDenAccent = Color(red: 0x33 / 255, green: 0x66 / 255, blue: 0xCC / 255)
}
