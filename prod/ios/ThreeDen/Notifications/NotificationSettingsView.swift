import SwiftUI

/// Me → Notifications: the same settings as the website's Account settings.
///
///     BY EMAIL
///       As it happens                        ✓
///       No emails
///     ON THIS IPHONE
///       Only things that need me             ✓
///       Everything
struct NotificationSettingsView: View {
    let model: NotificationSettingsModel

    var body: some View {
        List {
            if let error = model.error {
                Label(error, systemImage: "exclamationmark.circle").foregroundStyle(.red)
            }
            if let settings = model.settings {
                Section {
                    choice("As it happens", chosen: settings.email == .on) { await model.set(email: .on) }
                    choice("No emails", chosen: settings.email == .off) { await model.set(email: .off) }
                } header: {
                    Text("By email")
                } footer: {
                    Text("One email for each thing that needs you: a new event in your group, an invitation, a change to an event you’re going to.")
                }
                Section {
                    choice("Only things that need me", chosen: settings.push == .needs) { await model.set(push: .needs) }
                    choice("Everything", chosen: settings.push == .all) { await model.set(push: .all) }
                } header: {
                    Text("On this iPhone")
                } footer: {
                    Text("“Everything” adds answers to your events. Either way, everything shows under the bell on Home.")
                }
            }
        }
        .overlay { if model.settings == nil && model.error == nil { ProgressView() } }
        .navigationTitle("Notifications")
        .task { await model.load() }
    }

    private func choice(_ title: String, chosen: Bool, pick: @escaping () async -> Void) -> some View {
        Button {
            Task { await pick() }
        } label: {
            HStack {
                Text(title).foregroundStyle(.primary)
                Spacer()
                if chosen { Image(systemName: "checkmark").foregroundStyle(.tint) }
            }
        }
        .disabled(model.saving)
        .accessibilityAddTraits(chosen ? .isSelected : [])
    }
}
