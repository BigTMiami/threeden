import Foundation
import Observation

/// A group's page on the phone (Cycle 12): its tabs, and each tab's modules
/// as cards. The events come from the group screen's GroupEventsModel; the
/// task lists are loaded here, for the Tasks cards.
@MainActor
@Observable
final class GroupPageModel {
    /// Nil until loaded, and on a server from before pages (the screen then
    /// shows the events list, as before).
    private(set) var page: GroupPage?
    private(set) var lists: [TaskList] = []
    /// Each Board and Forum on the page, by module id, for their cards (Cycle 13).
    private(set) var boards: [String: Board] = [:]
    private(set) var forums: [String: Forum] = [:]
    /// Each Files module's folders and files, for its card (Cycle 15).
    private(set) var files: [String: FilesListing] = [:]
    /// Each Chat module's conversation, for its card (Cycle 14).
    private(set) var chats: [String: Conversation] = [:]
    /// The tab being shown.
    var tabID = "home"

    let spaceID: String
    private let api: EventsAPI

    init(spaceID: String, api: EventsAPI) {
        self.spaceID = spaceID
        self.api = api
    }

    func load() async {
        if let page = try? await api.page(of: spaceID) { self.page = page }
        if page?.modules.contains(where: { $0._type == .todo }) == true,
           let lists = try? await api.taskLists(in: spaceID) {
            self.lists = lists
        }
        for module in page?.modules ?? [] {
            switch module._type {
            case .announcements:
                if let board = try? await api.board(in: spaceID, module: module.id) { boards[module.id] = board }
            case .forum:
                if let forum = try? await api.forum(in: spaceID, module: module.id) { forums[module.id] = forum }
            case .vault:
                if let listing = try? await api.files(in: spaceID, module: module.id) { files[module.id] = listing }
            case .chat:
                if let chat = try? await api.groupChat(in: spaceID, module: module.id) { chats[module.id] = chat }
            default:
                break
            }
        }
    }

    var tabs: [PageTab] { page?.tabs ?? [] }

    /// The tab shown: the one picked, if it's still there; otherwise the first.
    var currentTab: String { tabs.contains { $0.id == tabID } ? tabID : (tabs.first?.id ?? "home") }

    /// The shown tab's modules, in order.
    var modules: [PageModule] { page?.modules.filter { $0.tab == currentTab } ?? [] }

    func list(_ id: String?) -> TaskList? { lists.first { $0.id == id } }

    func module(_ id: String) -> PageModule? { page?.modules.first { $0.id == id } }

    // MARK: What each card says

    /// The next event from today on (Up next).
    nonisolated static func nextEvent(in events: [Event], now: Date = .now) -> Event? {
        let today = Calendar.current.startOfDay(for: now)
        return events.first { $0.startsAt >= today }
    }

    /// The events from today on (Upcoming events shows the first three).
    nonisolated static func upcoming(in events: [Event], now: Date = .now) -> [Event] {
        let today = Calendar.current.startOfDay(for: now)
        return events.filter { $0.startsAt >= today }
    }

    /// "4 events this month" (Calendar).
    nonisolated static func monthText(_ events: [Event], now: Date = .now) -> String {
        let calendar = Calendar.current
        let count = events.filter { calendar.isDate($0.startsAt, equalTo: now, toGranularity: .month) }.count
        return count == 0 ? "Nothing this month" : count == 1 ? "1 event this month" : "\(count) events this month"
    }

    /// "2 of 5 done" (Tasks).
    nonisolated static func doneText(_ list: TaskList?) -> String {
        guard let list else { return "" }
        if list.tasks.isEmpty { return "No tasks yet" }
        return "\(list.tasks.filter(\.done).count) of \(list.tasks.count) done"
    }
}
