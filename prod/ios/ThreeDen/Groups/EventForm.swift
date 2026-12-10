import PhotosUI
import SwiftUI

/// An event's fields as New event and Edit show them, and what changed
/// between two copies (for sending only your changes, and for the "Maya
/// changed this event while you were editing" choice).
struct EventDraft: Equatable {
    /// What the form changes, in the groups people think of them in.
    enum Field: String, CaseIterable, Sendable {
        case kind, title, when, location, notes, visibility, limit, cover

        var label: String {
            switch self {
            case .kind: "Kind"
            case .title: "Name"
            case .when: "When"
            case .location: "Place"
            case .notes: "Notes"
            case .visibility: "Who can see it"
            case .limit: "Limit"
            case .cover: "Cover photo"
            }
        }
    }

    var isEvent = true
    var title = ""
    var allDay = false
    var start: Date
    var end: Date
    var location = ""
    var notes = ""
    var visibility = "group"  // group, invite, public
    var limit: Int?
    /// Where it happens: the form's dates and times are on its clocks.
    var timeZone: TimeZone
    /// The cover to send (Cycle 18): the event's own, or one just uploaded. Nil for none.
    var cover: EventCover?
    /// A photo picked in the form, not uploaded yet. Saving uploads it first
    /// (CoverModel.prepare), and it becomes `cover`.
    var coverPhoto: Data?

    /// A new event: the next whole hour, for an hour, where you are.
    init(now: Date = .now, timeZone: TimeZone = .current) {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = timeZone
        let hour = calendar.dateInterval(of: .hour, for: now)?.end ?? now
        self.start = hour
        self.end = hour.addingTimeInterval(3600)
        self.timeZone = timeZone
    }

    init(event: Event) {
        isEvent = event.isEvent
        title = event.title
        allDay = event.allDay
        start = event.startsAt
        // All day: the server's end is the midnight after the last day; the form shows the last day.
        let endsAt = event.endsAt ?? event.startsAt
        end = event.allDay ? max(event.startsAt, endsAt.addingTimeInterval(-1)) : endsAt
        location = event.location
        notes = event.notes
        visibility = event.visibility.rawValue
        limit = event.capacity
        timeZone = event.zone
        cover = event.cover.kind == .photo ? event.cover : nil
    }

    /// Whether it has a cover photo, uploaded or just picked.
    var hasCover: Bool { coverPhoto != nil || cover != nil }

    private var calendar: Calendar {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = timeZone
        return calendar
    }

    /// The start and end as the server keeps them (all day: midnight to the midnight after the last day).
    var serverTimes: (startsAt: Date, endsAt: Date) {
        guard allDay else { return (start, max(end, start)) }
        let first = calendar.startOfDay(for: start)
        let lastDay = calendar.startOfDay(for: max(end, start))
        return (first, calendar.date(byAdding: .day, value: 1, to: lastDay) ?? lastDay)
    }

    var trimmedTitle: String { title.trimmingCharacters(in: .whitespacesAndNewlines) }

    /// A field's value, comparable between copies.
    private func key(_ field: Field) -> String {
        switch field {
        case .kind: return isEvent ? "event" : "entry"
        case .title: return trimmedTitle
        case .when:
            let (s, e) = serverTimes
            return "\(allDay) \(s.timeIntervalSince1970) \(e.timeIntervalSince1970) \(timeZone.identifier)"
        case .location: return location.trimmingCharacters(in: .whitespacesAndNewlines)
        case .notes: return notes
        case .visibility: return isEvent ? visibility : "group"
        case .limit: return isEvent ? limit.map(String.init) ?? "" : ""
        case .cover:
            if let coverPhoto { return "picked \(coverPhoto.count) \(coverPhoto.hashValue)" }
            guard let cover else { return "none" }
            return "\(cover.fileId ?? "") \(cover.smallFileId ?? "") \(cover.x ?? 50) \(cover.y ?? 50) \(cover.zoom ?? 1)"
        }
    }

    func same(_ field: Field, as other: EventDraft) -> Bool { key(field) == other.key(field) }

    /// The fields that differ from `other`.
    func changed(from other: EventDraft) -> [Field] {
        Field.allCases.filter { !same($0, as: other) }
    }

    /// A field's value in words: "Maya's: Dec 3, 7:00 PM".
    func describe(_ field: Field) -> String {
        switch field {
        case .kind: return isEvent ? "Event" : "Calendar entry"
        case .title: return trimmedTitle
        case .when:
            let style = Date.FormatStyle(date: .abbreviated, time: allDay ? .omitted : .shortened, timeZone: timeZone)
            return allDay ? "\(start.formatted(style)), all day" : start.formatted(style)
        case .location: return location.isEmpty ? "No place" : location
        case .notes: return notes.isEmpty ? "No notes" : String(notes.prefix(80))
        case .visibility: return Self.visibilities.first { $0.id == visibility }?.label ?? visibility
        case .limit: return limit.map { "\($0) people" } ?? "No limit"
        case .cover: return hasCover ? "A cover photo" : "No cover"
        }
    }

    static let visibilities: [(id: String, label: String)] = [
        ("group", "Group members"), ("invite", "Invite only"), ("public", "Public"),
    ]

    private var kind: Components.Schemas.EventKind { isEvent ? .event : .entry }
    private var visibilityValue: Components.Schemas.EventVisibility {
        Components.Schemas.EventVisibility(rawValue: isEvent ? visibility : "group") ?? .group
    }

    /// For POST /spaces/{id}/events.
    func newEvent() -> NewEvent {
        let (startsAt, endsAt) = serverTimes
        return NewEvent(
            kind: kind, title: trimmedTitle, startsAt: startsAt, endsAt: endsAt, allDay: allDay,
            timeZone: timeZone.identifier, location: location.trimmingCharacters(in: .whitespacesAndNewlines),
            notes: notes, visibility: visibilityValue, capacity: isEvent ? limit : nil, cover: cover)
    }

    /// For PATCH /events/{id}: just these fields, on top of `version`.
    func changes(_ fields: [Field], version: Int) -> EventChanges {
        var changes = EventChanges(version: version)
        for field in fields {
            switch field {
            case .kind: changes.kind = kind
            case .title: changes.title = trimmedTitle
            case .when:
                let (startsAt, endsAt) = serverTimes
                changes.startsAt = startsAt
                changes.endsAt = endsAt
                changes.allDay = allDay
                changes.timeZone = timeZone.identifier
            case .location: changes.location = location.trimmingCharacters(in: .whitespacesAndNewlines)
            case .notes: changes.notes = notes
            case .visibility: changes.visibility = visibilityValue
            case .limit:
                if let limit, isEvent { changes.capacity = limit } else { changes.clear = [.capacity] }
            case .cover:
                changes.cover = cover ?? EventCover(kind: Components.Schemas.EventCoverKind.none)
            }
        }
        return changes
    }
}

/// New event, or Edit: name, all day, start and end, place, notes, and for
/// events who can see it and a limit. Save closes it once the server agrees.
struct EventFormView: View {
    let heading: String
    @State var draft: EventDraft
    /// Saves; returns why it couldn't, or nil when done.
    let onSave: (EventDraft) async -> String?

    @Environment(\.dismiss) private var dismiss
    @State private var saving = false
    @State private var problem: String?
    @State private var limitText = ""
    @State private var picked: PhotosPickerItem?
    @Environment(\.groupPictures) private var pictures

    init(heading: String, draft: EventDraft, onSave: @escaping (EventDraft) async -> String?) {
        self.heading = heading
        _draft = State(initialValue: draft)
        _limitText = State(initialValue: draft.limit.map(String.init) ?? "")
        self.onSave = onSave
    }

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    Picker("Kind", selection: $draft.isEvent) {
                        Text("Event").tag(true)
                        Text("Calendar entry").tag(false)
                    }
                    .pickerStyle(.segmented)
                    TextField(draft.isEvent ? "Event name" : "What to remember", text: $draft.title)
                }

                Section {
                    Toggle("All day", isOn: $draft.allDay)
                    DatePicker("Starts", selection: $draft.start,
                               displayedComponents: draft.allDay ? [.date] : [.date, .hourAndMinute])
                    DatePicker("Ends", selection: $draft.end, in: draft.start...,
                               displayedComponents: draft.allDay ? [.date] : [.date, .hourAndMinute])
                } footer: {
                    if draft.timeZone.identifier != TimeZone.current.identifier {
                        Text("Times are in \(draft.timeZone.localizedName(for: .generic, locale: .current) ?? draft.timeZone.identifier), where it happens.")
                    }
                }
                .environment(\.timeZone, draft.timeZone)
                .onChange(of: draft.start) { old, new in
                    // Moving the start moves the end with it, keeping the length.
                    draft.end = max(new, draft.end.addingTimeInterval(new.timeIntervalSince(old)))
                }

                Section {
                    TextField("Place", text: $draft.location)
                    TextField("Notes", text: $draft.notes, axis: .vertical).lineLimit(3...8)
                }

                if draft.isEvent {
                    coverSection
                }

                if draft.isEvent {
                    Section {
                        Picker("Who can see it", selection: $draft.visibility) {
                            ForEach(EventDraft.visibilities, id: \.id) { Text($0.label).tag($0.id) }
                        }
                        LabeledContent("Limit") {
                            TextField("No limit", text: $limitText)
                                .keyboardType(.numberPad)
                                .multilineTextAlignment(.trailing)
                                .onChange(of: limitText) { _, text in
                                    let digits = text.filter(\.isNumber)
                                    if digits != text { limitText = digits }
                                    draft.limit = Int(digits).map { max(1, $0) }
                                }
                        }
                    }
                }

                if let problem {
                    Section { Text(problem).foregroundStyle(.red) }
                }
            }
            .navigationTitle(heading)
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Cancel") { dismiss() }
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Save") { Task { await save() } }
                        .disabled(saving || draft.trimmedTitle.isEmpty)
                }
            }
            .interactiveDismissDisabled(saving)
            .onChange(of: picked) { _, item in
                guard let item else { return }
                Task {
                    guard let data = try? await item.loadTransferable(type: Data.self), UIImage(data: data) != nil else {
                        problem = "That photo couldn’t be read."
                        return
                    }
                    draft.coverPhoto = data
                }
            }
        }
    }

    /// The cover photo (Cycle 18): a preview, Add or Choose another, and Remove.
    @ViewBuilder private var coverSection: some View {
        Section {
            if let preview {
                Image(uiImage: preview)
                    .resizable()
                    .scaledToFill()
                    .frame(height: 120)
                    .frame(maxWidth: .infinity)
                    .clipped()
                    .listRowInsets(EdgeInsets())
                    .accessibilityLabel("The cover photo")
            }
            let pickText = draft.hasCover ? "Choose another photo" : "Add a cover photo"
            PhotosPicker(selection: $picked, matching: .images) {
                Label(pickText, systemImage: "photo")
            }
            if draft.hasCover {
                Button("Remove the photo", role: .destructive) {
                    picked = nil
                    draft.coverPhoto = nil
                    draft.cover = nil
                }
            }
        } header: {
            Text("Cover (optional)")
        } footer: {
            Text("Across the top of the event’s page, and small beside it in lists.")
        }
    }

    /// The photo just picked, or the event's cover.
    private var preview: UIImage? {
        if let data = draft.coverPhoto { return UIImage(data: data) }
        guard let id = draft.cover?.fileId, let pictures else { return nil }
        return pictures.covers.image(id)
    }

    private func save() async {
        saving = true
        defer { saving = false }
        problem = await onSave(draft)
        if problem == nil { dismiss() }
    }
}
