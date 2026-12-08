import Foundation

// The bell, notification settings, and muting a group (Cycle 9), through the
// same generated client as EventsAPI.
typealias NotificationLine = Components.Schemas.NotificationOut
typealias NotificationSettings = Components.Schemas.NotificationSettings
typealias EmailChoice = Components.Schemas.NotificationSettings.EmailPayload
typealias PushChoice = Components.Schemas.NotificationSettings.PushPayload
typealias MessagesChoice = Components.Schemas.NotificationSettings.MessagesPayload

extension EventsAPI {
    /// The bell's lines, newest first, 30 at a time. For more, pass the
    /// page's `next` as `until`.
    func notifications(until: Date? = nil) async throws(APIError) -> Components.Schemas.NotificationPage {
        try await call { try await client.readNotifications(query: .init(until: until)).ok.body.json }
    }

    /// Unread lines: the bell's number.
    func unreadCount() async throws(APIError) -> Int {
        try await call { try await client.unreadCount().ok.body.json.count }
    }

    /// Mark a line read (all its `ids`). Returns the new unread count.
    func markRead(_ ids: [String]) async throws(APIError) -> Int {
        try await call { try await client.markRead(body: .json(.init(ids: ids))).ok.body.json.count }
    }

    func markAllRead() async throws(APIError) {
        try await call { _ = try await client.markAllRead().ok }
    }

    func notificationSettings() async throws(APIError) -> NotificationSettings {
        try await call { try await client.readNotificationSettings().ok.body.json }
    }

    /// Change some of the settings. Returns all of them.
    func saveNotificationSettings(
        email: EmailChoice? = nil, push: PushChoice? = nil, messages: MessagesChoice? = nil
    ) async throws(APIError) -> NotificationSettings {
        try await call {
            try await client.updateNotificationSettings(
                body: .json(.init(
                    email: email.flatMap { .init(rawValue: $0.rawValue) },
                    push: push.flatMap { .init(rawValue: $0.rawValue) },
                    messages: messages.flatMap { .init(rawValue: $0.rawValue) }))
            ).ok.body.json
        }
    }

    /// Mute a group (for you): its new events don't notify you.
    func mute(_ spaceID: String, _ muted: Bool) async throws(APIError) {
        try await call {
            _ = try await client.muteSpace(path: .init(spaceId: spaceID), body: .json(.init(muted: muted))).ok
        }
    }

    /// This phone gets pushes: Apple's token for it (as hex), and which of
    /// Apple's servers the token is for ("sandbox" or "production").
    func registerDevice(token: String, environment: String, appVersion: String) async throws(APIError) {
        try await call {
            _ = try await client.registerDevice(
                body: .json(.init(
                    token: token, environment: environment, appVersion: String(appVersion.prefix(40))))
            ).noContent
        }
    }
}
