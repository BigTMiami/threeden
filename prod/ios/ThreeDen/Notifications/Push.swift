import SwiftUI
import UIKit
import UserNotifications

/// Pushes to this phone (Cycle 9, step 9.9).
///
/// 1. After your first Going, the app asks iOS for permission. (Asked too
///    early, people often say no, and can then only change it in Settings.)
/// 2. iOS gives the app a device token: an address for 3den on this phone.
/// 3. The app sends it to the server (PUT /me/devices) each time you're
///    signed in and the app starts, since the token can change.
/// 4. The server's worker sends pushes through Apple.
/// 5. Tapping a push opens what it's about, on Home, and marks it read.
///
/// Signing out tells the server, which forgets this phone.
@MainActor
@Observable
final class Push {
    static let shared = Push()

    /// What a tapped push leads to, until Home opens it.
    var tapped: NotificationTarget?
    /// A tapped message push's conversation, until the Messages tab opens it (Cycle 14).
    var tappedConversation: String?
    /// Goes up when a push arrives while the app is open, so the bell's
    /// number can be checked again.
    private(set) var arrivals = 0

    private var api: EventsAPI?
    /// A tapped push's notification, to mark read once signed in. (Tapping a
    /// push when the app was closed starts it, and the tap comes first.)
    private var toMarkRead: String?

    /// Signed in: if pushes are allowed, get this phone's token again.
    func signedIn(_ api: EventsAPI) async {
        self.api = api
        if let id = toMarkRead {
            toMarkRead = nil
            _ = try? await api.markRead([id])
            arrivals += 1
        }
        let status = await UNUserNotificationCenter.current().notificationSettings().authorizationStatus
        if status == .authorized || status == .provisional {
            UIApplication.shared.registerForRemoteNotifications()
        }
    }

    /// After you say Going: ask for permission, the first time only.
    func askAfterGoing() async {
        let center = UNUserNotificationCenter.current()
        guard await center.notificationSettings().authorizationStatus == .notDetermined else { return }
        if (try? await center.requestAuthorization(options: [.alert, .badge, .sound])) == true {
            UIApplication.shared.registerForRemoteNotifications()
        }
    }

    /// iOS gave us this phone's token: tell the server.
    func gotToken(_ token: Data) async {
        guard let api else { return }
        let hex = token.map { String(format: "%02x", $0) }.joined()
        try? await api.registerDevice(token: hex, environment: Self.environment, appVersion: AppConfig.version)
    }

    func arrived() {
        arrivals += 1
    }

    /// A push was tapped: mark it read, and open what it's about.
    func open(
        id: String?, eventID: String?, spaceID: String?, kind: String?,
        taskID: String? = nil, taskListID: String? = nil,
        moduleID: String? = nil, postID: String? = nil, threadID: String? = nil, conversationID: String? = nil
    ) async {
        if let conversation = Self.conversation(kind: kind, conversationID: conversationID) {
            tappedConversation = conversation
        } else {
            tapped = NotificationTarget(
                eventID: eventID, spaceID: spaceID, kind: kind, taskID: taskID, taskListID: taskListID,
                moduleID: moduleID, postID: postID, threadID: threadID)
        }
        guard let id else { return }
        guard let api else {
            toMarkRead = id  // not signed in yet: signedIn() does it
            return
        }
        _ = try? await api.markRead([id])
        arrivals += 1
    }

    /// A message push (Cycle 14) opens its conversation, in the Messages tab.
    nonisolated static func conversation(kind: String?, conversationID: String?) -> String? {
        kind == "message" ? conversationID : nil
    }

    /// Which of Apple's servers this phone's token is for. Apps run from
    /// Xcode (and the Simulator) use the sandbox; TestFlight and the App
    /// Store use production. A development build carries its provisioning
    /// profile, which says so; TestFlight builds don't carry one.
    static let environment: String = {
        #if targetEnvironment(simulator)
        return "sandbox"
        #else
        guard let url = Bundle.main.url(forResource: "embedded", withExtension: "mobileprovision"),
              let data = try? Data(contentsOf: url)
        else { return "production" }
        let text = String(decoding: data, as: UTF8.self)
        let development = text.range(
            of: #"<key>aps-environment</key>\s*<string>development</string>"#, options: .regularExpression)
        return development == nil ? "production" : "sandbox"
        #endif
    }()
}

extension NotificationTarget {
    /// From a push's fields: an event, a task, (someone asking to join) the
    /// group's members, or (Cycle 17) an invitation to a group. Other pushes
    /// just open the app.
    init?(
        eventID: String?, spaceID: String?, kind: String?, taskID: String? = nil, taskListID: String? = nil,
        moduleID: String? = nil, postID: String? = nil, threadID: String? = nil
    ) {
        if let eventID {
            self = .event(eventID)
        } else if let taskID, let taskListID {
            self = .task(TaskPlace(taskID: taskID, listID: taskListID, spaceID: spaceID))
        } else if let moduleID, let spaceID {
            self = .board(BoardPlace(spaceID: spaceID, moduleID: moduleID, postID: postID, threadID: threadID))
        } else if kind == "join_requested", let spaceID {
            self = .members(spaceID)
        } else if kind == "group_invited", let spaceID {
            self = .invitation(spaceID)
        } else {
            return nil
        }
    }
}

/// Apple's callbacks for pushes: the token, and pushes shown or tapped.
final class AppDelegate: NSObject, UIApplicationDelegate, UNUserNotificationCenterDelegate {
    func application(
        _ application: UIApplication,
        didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]? = nil
    ) -> Bool {
        UNUserNotificationCenter.current().delegate = self
        return true
    }

    func application(_ application: UIApplication, didRegisterForRemoteNotificationsWithDeviceToken deviceToken: Data) {
        Task { await Push.shared.gotToken(deviceToken) }
    }

    func application(_ application: UIApplication, didFailToRegisterForRemoteNotificationsWithError error: Error) {
        print("No push token: \(error.localizedDescription)")
    }

    /// A push while the app is open: show it anyway, and update the bell.
    nonisolated func userNotificationCenter(
        _ center: UNUserNotificationCenter, willPresent notification: UNNotification
    ) async -> UNNotificationPresentationOptions {
        await Push.shared.arrived()
        return [.banner, .list, .sound]
    }

    /// A push was tapped.
    nonisolated func userNotificationCenter(
        _ center: UNUserNotificationCenter, didReceive response: UNNotificationResponse
    ) async {
        let info = response.notification.request.content.userInfo
        let id = info["id"] as? String
        let eventID = info["event_id"] as? String
        let spaceID = info["space_id"] as? String
        let kind = info["kind"] as? String
        let taskID = info["task_id"] as? String
        let taskListID = info["task_list_id"] as? String
        await Push.shared.open(
            id: id, eventID: eventID, spaceID: spaceID, kind: kind, taskID: taskID, taskListID: taskListID,
            moduleID: info["module_id"] as? String, postID: info["post_id"] as? String,
            threadID: info["thread_id"] as? String, conversationID: info["conversation_id"] as? String)
    }
}
