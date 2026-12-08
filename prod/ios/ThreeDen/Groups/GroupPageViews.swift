import SwiftUI

/// Where a card on a group's page goes. Values, like the events, so the
/// Groups tab's path keeps every screen (a link to a view here would be
/// dropped when the next value is added; see TaskListScreen's rows).
enum GroupRoute: Hashable {
    case events
    case taskList(String)
    case document(String)
    case board(String)
    case forum(String)
    case files(String)
    case chat(String)
}

/// One module of a group's page, as a card:
///
///     UP NEXT
///     House meeting
///     Sat, Dec 12, 7:00 PM · Leo's porch                      ›
struct PageCard: View {
    let module: PageModule
    let events: [Event]
    let list: TaskList?
    var board: Board?
    var forum: Forum?
    var files: FilesListing?
    var chat: Conversation?
    var meID = ""

    var body: some View {
        switch module._type {
        case .upnext:
            if let next = GroupPageModel.nextEvent(in: events) {
                NavigationLink(value: next) { card { eventLine(next) } }
            } else {
                card { Text("Nothing coming up").foregroundStyle(.secondary) }
            }
        case .events:
            NavigationLink(value: GroupRoute.events) {
                card {
                    let upcoming = GroupPageModel.upcoming(in: events).prefix(3)
                    if upcoming.isEmpty {
                        Text("Nothing coming up").foregroundStyle(.secondary)
                    }
                    ForEach(Array(upcoming), id: \.id) { eventLine($0) }
                }
            }
        case .calendar:
            NavigationLink(value: GroupRoute.events) {
                card { Text(GroupPageModel.monthText(events)).foregroundStyle(.secondary) }
            }
        case .todo:
            NavigationLink(value: GroupRoute.taskList(module.listId ?? "")) {
                card { Text(GroupPageModel.doneText(list)).foregroundStyle(.secondary) }
            }
        case .announcements:
            NavigationLink(value: GroupRoute.board(module.id)) {
                card { summary(BoardModel.cardLines(board), empty: "No posts yet") }
            }
        case .forum:
            NavigationLink(value: GroupRoute.forum(module.id)) {
                card { summary(ForumModel.cardLines(forum), empty: "No threads yet") }
            }
        case .vault:
            NavigationLink(value: GroupRoute.files(module.id)) {
                card { summary(FilesModel.cardLines(files), empty: "No files yet") }
            }
        case .chat:
            NavigationLink(value: GroupRoute.chat(module.id)) {
                card { summary(ConversationsModel.cardLines(chat, meID: meID), empty: "No messages yet") }
            }
        case .note:
            NavigationLink(value: GroupRoute.document(module.id)) {
                card {
                    let words = DocumentText.preview(module.document?.html ?? "")
                    Text(words.isEmpty ? "Nothing written yet" : words)
                        .foregroundStyle(words.isEmpty ? .secondary : .primary)
                        .lineLimit(3)
                }
            }
        }
    }

    /// The module's name over its summary.
    private func card(@ViewBuilder _ content: () -> some View) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(title.uppercased())
                .font(.caption.weight(.semibold))
                .foregroundStyle(.secondary)
            content()
        }
        .padding(.vertical, 4)
        .accessibilityElement(children: .combine)
    }

    private var title: String {
        if module._type == .note, let named = module.document?.title, !named.isEmpty { return named }
        return module.title
    }

    /// A Board's or Forum's first line, and its detail ("Maya · 2 unread").
    @ViewBuilder
    private func summary(_ lines: (String, String), empty: String) -> some View {
        Text(lines.0.isEmpty ? empty : lines.0)
            .font(lines.0.isEmpty ? .body : .headline)
            .foregroundStyle(lines.0.isEmpty ? .secondary : .primary)
            .lineLimit(2)
        if !lines.1.isEmpty {
            Text(lines.1).font(.subheadline).foregroundStyle(.secondary)
        }
    }

    private func eventLine(_ event: Event) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(event.title).font(.headline)
            Text(event.location.isEmpty ? event.timeText : "\(event.timeText) · \(event.location)")
                .font(.subheadline)
                .foregroundStyle(.secondary)
        }
    }
}

/// A Document from a group's page, to read. Writing in it stays on the
/// website for now.
struct DocumentScreen: View {
    let module: PageModule

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 10) {
                let document = module.document
                if let title = document?.title, !title.isEmpty {
                    Text(title).font(.title2.bold())
                }
                let lines = DocumentText.lines(document?.html ?? "")
                if lines.isEmpty {
                    Text("Nothing written yet.").foregroundStyle(.secondary)
                }
                ForEach(lines) { line in lineView(line) }
                if let by = document?.editedBy, let at = document?.editedAt {
                    Text("Last changed by \(by.name), \(at.formatted(date: .abbreviated, time: .shortened))")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                        .padding(.top, 8)
                }
                Text("To change it, use the 3den website.")
                    .font(.footnote)
                    .foregroundStyle(.secondary)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding()
        }
        .navigationTitle(module.title)
        .navigationBarTitleDisplayMode(.inline)
    }

    @ViewBuilder
    private func lineView(_ line: DocumentText.Line) -> some View {
        switch line.kind {
        case .heading:
            Text(line.text).font(.headline).padding(.top, 6)
        case .paragraph:
            Text(line.text)
        case .bullet:
            Label { Text(line.text) } icon: { Text("•") }
        case .number(let n):
            Label { Text(line.text) } icon: { Text("\(n).") }
        case .check(let done):
            Label {
                Text(line.text).strikethrough(done).foregroundStyle(done ? .secondary : .primary)
            } icon: {
                Image(systemName: done ? "checkmark.square" : "square")
            }
            .accessibilityLabel(done ? "Done: \(line.text)" : line.text)
        }
    }
}

/// A group's events by day: the list the group screen showed before pages
/// (Cycle 12), now behind the Upcoming events and Calendar cards.
struct GroupEventsList: View {
    let model: GroupEventsModel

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
    }
}
