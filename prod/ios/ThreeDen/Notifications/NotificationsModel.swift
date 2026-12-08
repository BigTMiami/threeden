import Foundation
import Observation

/// The bell (Cycle 9): the server's notification lines, already grouped the
/// same way as on the website ("Maya and 3 others are going to …"), and the
/// unread count shown on Home's bell.
///
/// The count is checked when Home loads and when the app comes back to the
/// front; the list loads when you open it.
@MainActor
@Observable
final class NotificationsModel {
    private(set) var lines: [NotificationLine] = []
    private(set) var unread = 0
    private(set) var loaded = false
    private(set) var error: String?
    /// Where the next page starts; nil when there are no more.
    private(set) var next: Date?

    let api: EventsAPI
    let onError: @MainActor (APIError) -> Void

    init(api: EventsAPI, onError: @escaping @MainActor (APIError) -> Void = { _ in }) {
        self.api = api
        self.onError = onError
    }

    /// The unread count only: small, so it's fine to ask often.
    func refreshCount() async {
        do {
            unread = try await api.unreadCount()
        } catch {
            onError(error)  // a failed check keeps the last count
        }
    }

    /// The newest lines.
    func load() async {
        do {
            let page = try await api.notifications()
            lines = page.lines
            next = page.next
            unread = lines.filter { !$0.read }.count
            error = nil
        } catch {
            onError(error)
            self.error = error.localizedDescription
        }
        loaded = true
    }

    /// The next page, added below.
    func loadMore() async {
        guard let next else { return }
        do {
            let page = try await api.notifications(until: next)
            let shown = Set(lines.map(\.id))
            lines += page.lines.filter { !shown.contains($0.id) }
            self.next = page.next
        } catch {
            onError(error)
        }
    }

    /// Opening a line marks it read: shown at once, then saved.
    func open(_ line: NotificationLine) async {
        guard !line.read, let index = lines.firstIndex(where: { $0.id == line.id }) else { return }
        lines[index].read = true
        unread = max(0, unread - 1)
        do {
            unread = try await api.markRead(line.ids)
        } catch {
            onError(error)
        }
    }

    /// ✓ or ✕ on "Maya asked you to do …": answered on the server, and the
    /// line is marked read and stops asking.
    func answer(_ line: NotificationLine, yes: Bool) async {
        guard let taskID = line.taskId, let index = lines.firstIndex(where: { $0.id == line.id }) else { return }
        lines[index].waiting = false
        do {
            _ = try await api.answerTask(taskID, yes: yes)
        } catch {
            lines[index].waiting = true
            onError(error)
            return
        }
        await open(lines[index])
    }

    func markAllRead() async {
        for index in lines.indices { lines[index].read = true }
        unread = 0
        do {
            try await api.markAllRead()
        } catch {
            onError(error)
        }
    }
}

/// Your notification settings, for Me → Notifications.
@MainActor
@Observable
final class NotificationSettingsModel {
    private(set) var settings: NotificationSettings?
    private(set) var error: String?
    private(set) var saving = false

    let api: EventsAPI

    init(api: EventsAPI) {
        self.api = api
    }

    func load() async {
        do {
            settings = try await api.notificationSettings()
            error = nil
        } catch {
            self.error = error.localizedDescription
        }
    }

    /// Shown at once; put back if the server says no.
    func set(email: EmailChoice? = nil, push: PushChoice? = nil, messages: MessagesChoice? = nil) async {
        let before = settings
        if let email { settings?.email = email }
        if let push { settings?.push = push }
        if let messages { settings?.messages = messages }
        saving = true
        defer { saving = false }
        do {
            settings = try await api.saveNotificationSettings(email: email, push: push, messages: messages)
            error = nil
        } catch {
            settings = before
            self.error = error.localizedDescription
        }
    }
}
