import SwiftUI

/// You: your profile (Edit profile, Cycle 19), your signed-in devices,
/// Sign out, and the server check.
struct MeView: View {
    let session: SessionModel
    let account: Account
    var hello: HelloModel?
    var notificationSettings: NotificationSettingsModel?
    /// For "My tasks", your own list (Cycle 11).
    var events: EventsAPI?
    @State private var serverVersion: String?
    @State private var showOtherDevices = false

    private var others: [DeviceSession] { session.devices.filter { !$0.current } }

    var body: some View {
        List {
            Section {
                HStack(spacing: 14) {
                    PersonFace(account: account, size: 64)
                    VStack(alignment: .leading, spacing: 2) {
                        Text(account.name).font(.headline)
                        Text("@\(account.username)").foregroundStyle(.secondary)
                        if let bio = account.bio, !bio.isEmpty {
                            Text(bio).font(.subheadline).padding(.top, 2)
                        }
                    }
                }
                .padding(.vertical, 4)
                NavigationLink("Edit profile") { EditProfileView(session: session, account: account) }
                LabeledContent("Email", value: account.email)
            }

            Section {
                if let error = session.devicesError {
                    Text(error).foregroundStyle(.red)
                }
                // This device first; the rest folded away (a long list of old
                // browsers otherwise pushes everything else down the screen).
                ForEach(session.devices.filter(\.current)) { device in
                    DeviceRow(device: device)
                }
                if !others.isEmpty {
                    DisclosureGroup(isExpanded: $showOtherDevices) {
                        ForEach(others) { device in
                            DeviceRow(device: device)
                                .swipeActions {
                                    Button("Sign out", role: .destructive) {
                                        Task { await session.signOutDevice(device) }
                                    }
                                }
                        }
                    } label: {
                        Text(others.count == 1 ? "1 other device" : "\(others.count) other devices")
                    }
                }
            } header: {
                Text("Your devices")
            } footer: {
                if !others.isEmpty {
                    Text(showOtherDevices ? "Swipe left on a device to sign it out." : "Tap to see your other signed-in devices.")
                }
            }

            if let events {
                Section {
                    NavigationLink {
                        MyTasksScreen(meID: account.id.uuidString, api: events, onError: { session.handle($0) })
                    } label: {
                        Label("My tasks", systemImage: "checklist")
                    }
                } footer: {
                    Text("Your own list. Only you see it.")
                }
            }

            if let notificationSettings {
                Section {
                    NavigationLink("Notifications") { NotificationSettingsView(model: notificationSettings) }
                }
            }

            Section {
                Button("Sign out", role: .destructive) {
                    Task { await session.signOut() }
                }
            } footer: {
                Text("Signs out this device only. Your other devices stay signed in.")
            }

            Section("This app") {
                LabeledContent("Version", value: "\(AppConfig.version) (\(AppConfig.build))")
                if let builtAt = AppConfig.builtAt {
                    LabeledContent("Built", value: builtAt.formatted(date: .abbreviated, time: .shortened))
                }
                LabeledContent("Server", value: serverVersion ?? "…")
                if let hello {
                    NavigationLink("Server check") { HelloView(model: hello) }
                }
            }
        }
        .task {
            // The server's version: if it differs from this app's, one of them is out of date.
            let host = session.api.baseURL.host() ?? ""
            if let health = try? await session.api.health() {
                serverVersion = "\(health.version ?? "before 0.4.1") at \(host)"
            } else {
                serverVersion = "not answering (\(host))"
            }
        }
        .navigationTitle("Me")
        .task { await session.loadDevices() }
        .refreshable { await session.loadDevices() }
    }
}

private struct DeviceRow: View {
    let device: DeviceSession

    var body: some View {
        VStack(alignment: .leading, spacing: 2) {
            HStack {
                Text(device.deviceName)
                if device.current {
                    Text("This device")
                        .font(.caption)
                        .padding(.horizontal, 6)
                        .padding(.vertical, 2)
                        .background(.tint.opacity(0.15), in: Capsule())
                }
            }
            Text("Last used \(device.lastUsedAt, format: .relative(presentation: .named))")
                .font(.caption)
                .foregroundStyle(.secondary)
        }
    }
}
