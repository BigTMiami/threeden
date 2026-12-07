import SwiftUI

/// A group's upcoming events, by day, like the prototype's Upcoming events on
/// a phone. Events open their page; calendar entries ("Rent due") are listed
/// but have no page or RSVPs. + makes one; Tasks opens its lists; Members
/// (top right) opens who's in it.
struct GroupEventsScreen: View {
    @State private var model: GroupEventsModel
    private let api: EventsAPI
    private let meID: String
    private let onError: @MainActor (APIError) -> Void
    private let onGone: () -> Void
    @State private var making = false

    init(
        space: Space, meID: String = "", api: EventsAPI, onError: @escaping @MainActor (APIError) -> Void,
        onGone: @escaping () -> Void = {}
    ) {
        _model = State(initialValue: GroupEventsModel(space: space, api: api, onError: onError))
        self.api = api
        self.meID = meID
        self.onError = onError
        self.onGone = onGone
    }

    var body: some View {
        List {
            if let error = model.error {
                Text(error).foregroundStyle(.red)
            }
            ForEach(model.days) { day in
                Section {
                    ForEach(day.events, id: \.id) { event in
                        if event.isEvent {
                            NavigationLink(value: event) { EventRow(event: event) }
                        } else {
                            EventRow(event: event)
                        }
                    }
                } header: {
                    Text(day.date.formatted(Date.FormatStyle(date: .complete, time: .omitted, timeZone: day.zone)))
                }
            }
        }
        .overlay {
            if model.loaded && model.events.isEmpty && model.error == nil {
                ContentUnavailableView(
                    "Nothing coming up", systemImage: "calendar",
                    description: Text("Events in \(model.space.name) for the next two months show up here."))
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
        .navigationDestination(for: Event.self) { event in
            EventScreen(
                event: event, meID: meID, api: api, onError: onError,
                onChange: { model.replace($0) }, onRemove: { model.remove($0) })
        }
        .sheet(isPresented: $making) {
            EventFormView(heading: "New event", draft: EventDraft()) { draft in await model.create(draft) }
        }
        .task { if !model.loaded { await model.load() } }
        .refreshable { await model.load() }
        .onReceive(NotificationCenter.default.publisher(for: .liveSpaceChanged)) { note in
            // This group, or one of its events, changed just now (a live update).
            if note.object as? String == model.space.id { Task { await model.load() } }
        }
    }
}

private struct EventRow: View {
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
