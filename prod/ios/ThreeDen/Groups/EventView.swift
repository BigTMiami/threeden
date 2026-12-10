import SwiftUI

/// An event's page, after the prototype's: the title and when, "Are you
/// going?" with the three buttons, where, who's hosting, about, and guests.
/// Its hosts (and, for group events, the group) can Edit and Delete it.
struct EventScreen: View {
    @State private var model: EventModel
    private let meID: String

    init(
        event: Event, meID: String = "", api: EventsAPI, onError: @escaping @MainActor (APIError) -> Void,
        onChange: @escaping @MainActor (Event) -> Void, onRemove: @escaping @MainActor (String) -> Void = { _ in }
    ) {
        _model = State(initialValue: EventModel(event: event, api: api, onError: onError, onChange: onChange, onRemove: onRemove))
        self.meID = meID
    }

    var body: some View {
        EventView(model: model, meID: meID)
            .task { await model.refresh() }
            .refreshable { await model.refresh() }
            .onReceive(NotificationCenter.default.publisher(for: .liveEventChanged)) { note in
                // Changed by someone else just now (a live update).
                if note.object as? String == model.event.id { Task { await model.refresh() } }
            }
    }
}

struct EventView: View {
    @Bindable var model: EventModel
    var meID = ""
    @State private var editing: EventDraft?
    @State private var confirmingDelete = false
    @Environment(\.groupPictures) private var pictures
    private var event: Event { model.event }

    var body: some View {
        List {
            if model.deleted {
                Section {
                    HStack {
                        Label("Deleted", systemImage: "trash")
                        Spacer()
                        Button("Undo") { Task { await model.undoDelete() } }
                            .buttonStyle(.borderedProminent)
                    }
                } footer: {
                    Text("It’s gone for everyone. Undo puts it back.")
                }
            }

            if let pictures, event.cover.kind == .photo {
                // The cover across the top (Cycle 18).
                Section {
                    EventCoverBanner(cover: event.cover, covers: pictures.covers)
                        .listRowInsets(EdgeInsets())
                }
            }

            Section {
                VStack(alignment: .leading, spacing: 4) {
                    Text(event.title).font(.title2.bold())
                    Text(event.whenText).foregroundStyle(.secondary)
                }
                .padding(.vertical, 4)
            }

            Section("Are you going?") {
                RsvpButtons(event: event, place: event.waitlistPlace(of: meID), disabled: model.sending || model.deleted) { answer in
                    Task { await model.answer(answer) }
                }
                if let message = model.message {
                    Label(message, systemImage: "exclamationmark.circle")
                        .foregroundStyle(.red)
                        .font(.subheadline)
                }
            }

            Section {
                if !event.location.isEmpty {
                    Label(event.location, systemImage: "mappin.and.ellipse")
                }
                if let host = event.host {
                    let names = ([host] + event.cohosts).map(\.name)
                    Label("Hosted by \(ListFormatter.localizedString(byJoining: names))", systemImage: "person")
                }
                Label("From \(event.space.name)", systemImage: "calendar")
                Label(visibilityText, systemImage: event.visibility.rawValue == "public" ? "globe" : "lock")
            }

            if !event.notes.isEmpty {
                Section("About") { Text(event.notes) }
            }

            Section("Guests") {
                let rows = (Answer.buttons + [.waitlist]).map { ($0, event.people(answering: $0)) }.filter { !$0.1.isEmpty }
                if rows.isEmpty {
                    Text("No one has answered yet. Be the first!").foregroundStyle(.secondary)
                }
                ForEach(rows, id: \.0) { answer, people in
                    LabeledContent(answer == .no ? "Can’t go" : answer.label) {
                        HStack(spacing: 8) {
                            FaceStack(people: people)
                            Text(people.map { $0.name.split(separator: " ").first.map(String.init) ?? $0.name }
                                .joined(separator: ", "))
                        }
                    }
                }
            }

            if model.canEdit {
                Section {
                    Button("Delete \(event.isEvent ? "event" : "entry")", role: .destructive) { confirmingDelete = true }
                }
            }
        }
        .navigationTitle(event.title)
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            if model.canEdit {
                ToolbarItem(placement: .primaryAction) {
                    Button("Edit") { editing = EventDraft(event: event) }
                }
            }
        }
        .sheet(item: $editing) { base in
            EventFormView(heading: "Edit", draft: base) { mine in await model.save(mine, from: base) }
        }
        .confirmationDialog("Delete “\(event.title)”?", isPresented: $confirmingDelete, titleVisibility: .visible) {
            Button("Delete", role: .destructive) { Task { await model.delete() } }
        } message: {
            Text("It’s gone for everyone in \(event.space.name). You can undo it.")
        }
        .alert(
            model.conflict.map { $0.deleted ? "\($0.who) deleted this event" : "\($0.who) changed this event while you were editing" } ?? "",
            isPresented: Binding(get: { model.conflict != nil }, set: { if !$0 { model.conflict = nil } }),
            presenting: model.conflict
        ) { conflict in
            Button(conflict.deleted ? "Put it back with my changes" : "Use mine") { Task { await model.keepMine(conflict) } }
            Button(conflict.deleted ? "Leave it deleted" : "Use \(conflict.who)’s", role: .cancel) {
                Task { await model.keepTheirs(conflict) }
            }
        } message: { conflict in
            Text(conflict.message)
        }
    }

    private var visibilityText: String {
        switch event.visibility.rawValue {
        case "public": "Public: anyone can see it"
        case "invite": "Invite only"
        default: "\(event.space.name) members"
        }
    }
}

/// 👍 Going · 3   🤔 Maybe · 1   😢 Can’t go · 0. Your answer is filled in;
/// tapping it again takes it back. When it's full, Going becomes "Join the
/// waitlist" (or "On the waitlist · #2": tap to leave it).
struct RsvpButtons: View {
    let event: Event
    /// Your place on the waitlist, if you know it.
    var place: Int?
    var disabled = false
    let onAnswer: (Answer) -> Void

    var body: some View {
        HStack(spacing: 8) {
            ForEach(Answer.buttons, id: \.self) { button in
                let waitlist = button == .going && event.isFull && event.myAnswer != .going
                let answer: Answer = waitlist ? .waitlist : button
                let mine = event.myAnswer == answer
                Button {
                    onAnswer(answer)
                } label: {
                    Text(waitlist ? waitlistText(mine: mine) : "\(answer.emoji) \(answer.label) · \(event.count(answer))")
                        .font(.subheadline)
                        .lineLimit(1)
                        .minimumScaleFactor(0.7)
                        .frame(maxWidth: .infinity)
                }
                .buttonStyle(RsvpButtonStyle(mine: mine))
                .accessibilityAddTraits(mine ? .isSelected : [])
                .accessibilityHint(mine ? (waitlist ? "Tap to leave the waitlist" : "Tap again to take back your answer")
                    : waitlist ? "It’s full. You move up to Going if a spot opens." : "")
            }
        }
        .disabled(disabled)
        .padding(.vertical, 4)
    }

    private func waitlistText(mine: Bool) -> String {
        guard mine else { return "📋 Join the waitlist" }
        return place.map { "📋 On the waitlist · #\($0)" } ?? "📋 On the waitlist"
    }
}

private struct RsvpButtonStyle: ButtonStyle {
    let mine: Bool

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .padding(.vertical, 8)
            .padding(.horizontal, 6)
            .foregroundStyle(mine ? Color.white : Color.primary)
            .background(mine ? Color.threeDenAccent : Color.clear, in: Capsule())
            .overlay(Capsule().strokeBorder(mine ? Color.threeDenAccent : Color.secondary.opacity(0.4)))
            .opacity(configuration.isPressed ? 0.7 : 1)
    }
}

extension EventDraft: Identifiable {
    /// One edit at a time: the sheet's identity.
    var id: String { "edit" }
}
