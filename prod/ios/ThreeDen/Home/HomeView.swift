import SwiftUI

/// The Home tab (dev_plan_2.md, Cycle 7.5), after the web Dashboard:
///
///     Home                                          +
///     Monday, November 30
///     FOR YOU · 3
///       ┌DEC┐ Jam Blast · Sat · 8:00 PM · Tony Group!
///       └ 5 ┘ [👍 Going] [🤔 Maybe] [😢 Can't go]
///       👥 2 people want to join Tony Group!       ›
///     GROUP CHATS (Cycle 16: Home/GroupChatsViews.swift)
///       ● Maya in 14 Juniper Lane · 5 minutes ago      [Reply]
///     COMING UP
///       ┌DEC┐ House meeting · Wed · 7:00 PM       You're going
///       All events in your groups                  ›
///
/// Tapping an event opens its page; + makes an event in one of your groups.
struct HomeView: View {
    let model: HomeModel
    let upcoming: UpcomingModel
    /// The bell (top right) and its list.
    let notifications: NotificationsModel
    /// Group chats (Cycle 16): the newest messages from your groups' chats.
    let groupChats: GroupChatsModel
    /// Open a conversation in the Messages tab.
    let onOpenChat: (String) -> Void
    /// "See your groups", when there's nothing coming up.
    let onShowGroups: () -> Void

    @State private var path = NavigationPath()
    @State private var replying: HomeMessage?
    @State private var showAll = false
    @State private var making: NewEventIn?

    /// For you shows this many events, then "Show N more".
    private let firstFew = 3

    var body: some View {
        NavigationStack(path: $path) {
            List {
                Section {
                    Text(Date.now.formatted(.dateTime.weekday(.wide).month(.wide).day()))
                        .font(.subheadline)
                        .foregroundStyle(.secondary)
                        .listRowBackground(Color.clear)
                        .listRowInsets(EdgeInsets(top: 0, leading: 4, bottom: 0, trailing: 4))
                }
                if let error = model.error {
                    Section { Label(error, systemImage: "exclamationmark.circle").foregroundStyle(.red) }
                }
                if model.loaded {
                    forYou
                    GroupChatsSection(model: groupChats, onOpen: onOpenChat, replying: $replying)
                    yourTasks
                    comingUp
                }
            }
            .overlay { if !model.loaded && model.error == nil { ProgressView() } }
            .navigationTitle("Home")
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    BellButton(unread: notifications.unread) { path.append(HomeRoute.notifications) }
                }
                if !model.creatable.isEmpty {
                    ToolbarItem(placement: .primaryAction) {
                        Menu {
                            Section("New event in…") {
                                ForEach(model.creatable, id: \.id) { space in
                                    Button(space.name) { making = NewEventIn(space: space) }
                                }
                            }
                        } label: {
                            Label("New event", systemImage: "plus")
                        }
                    }
                }
            }
            .navigationDestination(for: Event.self) { event in
                EventScreen(
                    event: event, meID: model.meID, api: model.api, onError: model.onError,
                    onChange: { model.replace($0); upcoming.replace($0) },
                    onRemove: { model.remove($0); upcoming.remove($0) })
            }
            .navigationDestination(for: HomeRoute.self) { route in
                switch route {
                case .allEvents:
                    UpcomingList(model: upcoming) { path.append($0) }
                case .members(let space):
                    MembersScreen(space: space, meID: model.meID, api: model.api, onError: model.onError) {
                        path = NavigationPath()
                    }
                    // Back from accepting or declining: the counts change.
                    .onDisappear { Task { await model.load() } }
                case .groupChats:
                    GroupChatsScreen(model: groupChats, onOpen: onOpenChat)
                case .notifications:
                    NotificationsList(model: notifications) { path.append(HomeRoute.notification($0)) }
                case .task(let place):
                    NotificationDestination(
                        target: .task(place), meID: model.meID, api: model.api, onError: model.onError,
                        onChange: { Task { await model.load() } },
                        onDone: { path = NavigationPath() })
                case .notification(let target):
                    NotificationDestination(
                        target: target, meID: model.meID, api: model.api, onError: model.onError,
                        onChange: { Task { await model.load() } },
                        onDone: { path = NavigationPath() })
                }
            }
            .sheet(item: $replying) { message in
                GroupChatReplySheet(message: message, model: groupChats)
            }
            .sheet(item: $making) { place in
                EventFormView(heading: "New event in \(place.space.name)", draft: EventDraft()) { draft in
                    await model.create(draft, in: place.space.id)
                }
            }
            .task {
                if !model.loaded { await model.load() }
                await notifications.refreshCount()
            }
            .task { if !groupChats.loaded { await groupChats.load() } }
            .onChange(of: Push.shared.tapped, initial: true) { _, target in
                // A tapped push: open what it's about.
                guard let target else { return }
                Push.shared.tapped = nil
                path = NavigationPath()
                path.append(HomeRoute.notification(target))
            }
            .refreshable {
                await model.load()
                await notifications.refreshCount()
                await groupChats.load()
            }
        }
    }

    // MARK: For you

    @ViewBuilder
    private var forYou: some View {
        let events = showAll ? model.toAnswer : Array(model.toAnswer.prefix(firstFew))
        Section {
            if model.forYouCount == 0 {
                Label("You’re all caught up", systemImage: "checkmark.circle")
                    .foregroundStyle(.secondary)
            }
            ForEach(events, id: \.id) { event in
                answerRow(event)
            }
            if !showAll && model.toAnswer.count > firstFew {
                Button("Show \(model.toAnswer.count - firstFew) more") { showAll = true }
            }
            ForEach(model.joinRequests, id: \.space.id) { waiting in
                let words = waiting.count == 1 ? "1 person wants" : "\(waiting.count) people want"
                if let space = model.space(waiting.space.id) {
                    NavigationLink(value: HomeRoute.members(space)) {
                        Label { Text("\(words) to join \(waiting.space.name)") } icon: { MiniPicture(space: waiting.space, size: 26) }
                    }
                } else {
                    Label { Text("\(words) to join \(waiting.space.name)") } icon: { MiniPicture(space: waiting.space, size: 26) }
                }
            }
            ForEach(model.tasksToTake, id: \.task.id) { item in
                HStack(alignment: .top) {
                    MiniPicture(space: item.space)
                    VStack(alignment: .leading, spacing: 2) {
                        Text(item.task.text)
                        Text([item.space?.name ?? "", item.task.dueText].filter { !$0.isEmpty }.joined(separator: " · "))
                            .font(.caption).foregroundStyle(.secondary)
                    }
                    Spacer()
                    Button("Take it") { Task { await model.take(item) } }
                        .buttonStyle(.bordered)
                        .controlSize(.small)
                }
            }
            ForEach(model.myRequests, id: \.id) { space in
                Label("Waiting for \(space.name) to let you in", systemImage: "hourglass")
                    .foregroundStyle(.secondary)
            }
        } header: {
            Text(model.forYouCount == 0 ? "For you" : "For you · \(model.forYouCount)")
        }
    }

    private func answerRow(_ event: Event) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Button {
                path.append(event)
            } label: {
                HStack(alignment: .top, spacing: 12) {
                    DateTile(event: event)
                    MiniPicture(space: event.space, eventCover: event.cover)
                    VStack(alignment: .leading, spacing: 2) {
                        Text(event.title).font(.headline)
                        Text(details(event)).font(.subheadline).foregroundStyle(.secondary)
                        if event.invitees.contains(where: { $0.id.lowercased() == model.meID }) {
                            Text("You’re invited").font(.caption).foregroundStyle(Color.threeDenAccent)
                        }
                    }
                    Spacer(minLength: 0)
                    Image(systemName: "chevron.right").font(.caption).foregroundStyle(.tertiary)
                }
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)

            RsvpButtons(event: event, place: event.waitlistPlace(of: model.meID), disabled: model.sending.contains(event.id)) { answer in
                Task { await model.answer(event, answer) }
            }
            if let refused = model.refused, refused.eventID == event.id {
                Label(refused.message, systemImage: "exclamationmark.circle")
                    .font(.caption)
                    .foregroundStyle(.red)
            }
        }
        .padding(.vertical, 2)
    }

    // MARK: Your tasks

    @ViewBuilder
    private var yourTasks: some View {
        if !model.myTasks.isEmpty {
            Section("Your tasks · \(model.myTasks.count)") {
                ForEach(model.myTasks, id: \.task.id) { item in
                    TaskRow(task: item.task, meID: model.meID, list: item.space?.name ?? item.listName,
                            picture: .from(item.space)) {
                        Task { await model.tick(item) }
                    }
                    .background(NavigationLink("", value: HomeRoute.task(
                        NotificationTarget.TaskPlace(taskID: item.task.id, listID: item.listId, spaceID: item.space?.id))).opacity(0))
                }
            }
        }
    }

    // MARK: Coming up

    @ViewBuilder
    private var comingUp: some View {
        Section("Coming up") {
            if model.comingUpShown.isEmpty {
                VStack(alignment: .leading, spacing: 6) {
                    Text("Nothing in the next month.").foregroundStyle(.secondary)
                    Button("See your groups", action: onShowGroups)
                }
            }
            ForEach(model.comingUpShown, id: \.id) { event in
                if event.isEvent {
                    NavigationLink(value: event) { comingUpRow(event) }
                } else {
                    comingUpRow(event)
                }
            }
            NavigationLink(value: HomeRoute.allEvents) {
                Text("All events in your groups")
            }
        }
    }

    private func comingUpRow(_ event: Event) -> some View {
        HStack(alignment: .top, spacing: 12) {
            DateTile(event: event)
            MiniPicture(space: event.space, eventCover: event.cover)
            VStack(alignment: .leading, spacing: 2) {
                Text(event.title)
                    .font(event.isEvent ? .headline : .body)
                    .foregroundStyle(event.isEvent ? .primary : .secondary)
                Text(details(event)).font(.subheadline).foregroundStyle(.secondary)
                let role = model.role(of: event)
                if !role.isEmpty {
                    Text(role).font(.caption).foregroundStyle(.green)
                }
            }
        }
        .padding(.vertical, 2)
    }

    /// "Sat · 8:00 PM · Tony Group!"
    private func details(_ event: Event) -> String {
        let weekday = event.startsAt.formatted(Date.FormatStyle(timeZone: event.zone).weekday(.abbreviated))
        return [weekday, event.timeText, event.space.name].joined(separator: " · ")
    }
}

/// Where Home goes besides an event's page.
enum HomeRoute: Hashable {
    case allEvents
    case groupChats
    case members(Space)
    case notifications
    case notification(NotificationTarget)
    case task(NotificationTarget.TaskPlace)
}

/// The sheet for "New event in…".
struct NewEventIn: Identifiable {
    let space: Space
    var id: String { space.id }
}

/// ┌DEC┐
/// └ 5 ┘  the day it starts, where it happens.
struct DateTile: View {
    let event: Event

    var body: some View {
        let style = Date.FormatStyle(timeZone: event.zone)
        VStack(spacing: 0) {
            Text(event.startsAt.formatted(style.month(.abbreviated)).uppercased())
                .font(.caption2.bold())
                .foregroundStyle(Color.threeDenAccent)
            Text(event.startsAt.formatted(style.day()))
                .font(.title3.bold())
        }
        .frame(width: 44, height: 44)
        .background(Color.threeDenAccent.opacity(0.12), in: RoundedRectangle(cornerRadius: 8))
        .accessibilityHidden(true)
    }
}
