import Foundation
import Observation

/// One task list on the phone: its tasks, and everything you can do to them.
/// Changes show at once and are put back if the server says no.
@MainActor
@Observable
final class TaskListModel {
    private(set) var list: TaskList
    /// The group's members, for choosing who a task is for (empty for your own list).
    private(set) var members: [Person] = []
    private(set) var error: String?
    /// The last task deleted here, for Undo.
    private(set) var deleted: TaskItem?

    let api: EventsAPI
    let meID: String
    let onError: @MainActor (APIError) -> Void

    init(list: TaskList, api: EventsAPI, meID: String, onError: @escaping @MainActor (APIError) -> Void = { _ in }) {
        self.list = list
        self.api = api
        self.meID = meID.lowercased()
        self.onError = onError
    }

    var name: String { list.name }
    var spaceID: String? { list.space?.id }
    var open: [TaskItem] { list.tasks.filter { !$0.done } }
    var done: [TaskItem] { list.tasks.filter(\.done) }

    /// The list again, from the server (a live update, or pull to refresh).
    func reload() async {
        do {
            if let spaceID {
                if let found = try await api.taskLists(in: spaceID).first(where: { $0.id == list.id }) {
                    list = found
                }
            } else {
                list = try await api.myTaskList()
            }
            error = nil
        } catch {
            show(error)
        }
    }

    func loadMembers() async {
        guard let spaceID, members.isEmpty else { return }
        members = (try? await api.members(of: spaceID))?.map(\.account) ?? []
    }

    func task(_ id: String) -> TaskItem? { list.tasks.first { $0.id == id } }

    // MARK: Changing tasks

    func add(_ text: String, due: Date? = nil, people: [String] = []) async {
        let words = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !words.isEmpty else { return }
        do {
            let made = try await api.createTask(
                .init(text: words, due: due.map(Self.day), assignees: people), in: list.id)
            put(made)
        } catch {
            show(error)
        }
    }

    /// Tick it off, or back.
    func toggle(_ task: TaskItem) async {
        do {
            put(try await api.tick(task.id, done: !task.done))
        } catch {
            show(error)
        }
    }

    /// Yes (take it, or say yes) or no (leave it, or say no).
    func answer(_ task: TaskItem, yes: Bool) async {
        do {
            put(try await api.answerTask(task.id, yes: yes))
        } catch {
            show(error)
        }
    }

    func remind(_ task: TaskItem, _ lead: ReminderLead?) async {
        do {
            put(try await api.remind(task.id, lead))
        } catch {
            show(error)
        }
    }

    func delete(_ task: TaskItem) async {
        list.tasks.removeAll { $0.id == task.id }
        do {
            try await api.deleteTask(task.id)
            deleted = task
        } catch {
            put(task)
            show(error)
        }
    }

    func undoDelete() async {
        guard let task = deleted else { return }
        deleted = nil
        do {
            put(try await api.restoreTask(task.id))
        } catch {
            show(error)
        }
    }

    /// Save an edit. Returns nil when saved, or the task as someone else left
    /// it (a conflict: they changed it since you opened it).
    func save(_ draft: TaskDraft, from task: TaskItem) async -> TaskItem? {
        guard let changes = draft.changes(from: task) else { return nil }
        do {
            switch try await api.updateTask(task.id, changes) {
            case .saved(let saved):
                put(saved)
                return nil
            case .conflict(let now):
                put(now)
                return now
            }
        } catch {
            show(error)
            return nil
        }
    }

    // MARK: Helpers

    /// "2026-12-12", for a due date.
    nonisolated static func day(_ date: Date) -> String {
        date.formatted(.iso8601.year().month().day())
    }

    /// A due date ("2026-12-12") as a Date at noon here, for the date picker.
    nonisolated static func date(_ day: String?) -> Date? {
        guard let day else { return nil }
        var parts = DateComponents()
        let numbers = day.split(separator: "-").compactMap { Int($0) }
        guard numbers.count == 3 else { return nil }
        (parts.year, parts.month, parts.day, parts.hour) = (numbers[0], numbers[1], numbers[2], 12)
        return Calendar.current.date(from: parts)
    }

    private func put(_ task: TaskItem) {
        if let index = list.tasks.firstIndex(where: { $0.id == task.id }) {
            list.tasks[index] = task
        } else {
            list.tasks.append(task)
        }
        error = nil
    }

    private func show(_ error: APIError) {
        onError(error)
        self.error = error.localizedDescription
    }
}

/// What the task screen edits, compared with the task to make the changes.
struct TaskDraft: Equatable {
    var text: String
    var due: Date?
    var priority: TaskPriority
    var notes: String
    var subtasks: [Subtask]
    var repeats: TaskRepeat
    var people: [String]

    init(_ task: TaskItem) {
        text = task.text
        due = TaskListModel.date(task.due)
        priority = task.priority
        notes = task.notes
        subtasks = task.subtasks
        repeats = task._repeat
        people = task.assignees.map { $0.account.id.lowercased() }
    }

    /// The PATCH body: only what changed, and the version it started from; nil if nothing did.
    func changes(from task: TaskItem) -> TaskChanges? {
        let before = TaskDraft(task)
        guard self != before else { return nil }
        var changes = TaskChanges(version: task.version)
        if text != before.text { changes.text = text.trimmingCharacters(in: .whitespacesAndNewlines) }
        if due != before.due {
            if let due { changes.due = TaskListModel.day(due) } else { changes.clear = [.due] }
        }
        if priority != before.priority { changes.priority = priority }
        if notes != before.notes { changes.notes = notes }
        if subtasks != before.subtasks { changes.subtasks = subtasks }
        if repeats != before.repeats { changes._repeat = repeats }
        if Set(people) != Set(before.people) { changes.assignees = people }
        return changes
    }
}

extension TaskItem {
    /// Where you are on it: not on it, asked (not said yes yet), or on it.
    enum Place { case off, asked, on }

    func place(of meID: String) -> Place {
        guard let mine = assignees.first(where: { $0.account.id.lowercased() == meID.lowercased() }) else { return .off }
        return mine.accepted ? .on : .asked
    }

    /// Who asked you, while you haven't said yes yet.
    func askedBy(_ meID: String) -> String? {
        guard place(of: meID) == .asked else { return nil }
        return createdBy?.name ?? updatedBy?.name
    }

    /// "Due Fri, Dec 12"; "Due today"; "Overdue: Tue, Dec 1"; "" with no date.
    var dueText: String {
        guard let date = TaskListModel.date(due) else { return "" }
        let calendar = Calendar.current
        if calendar.isDateInToday(date) { return "Due today" }
        if calendar.isDateInTomorrow(date) { return "Due tomorrow" }
        let words = date.formatted(.dateTime.weekday(.abbreviated).month(.abbreviated).day())
        return date < .now && !done ? "Overdue: \(words)" : "Due \(words)"
    }

    /// "Leo, Maya" (and "waiting" for those asked who haven't said yes).
    var peopleText: String {
        assignees.map { $0.accepted ? first($0.account.name) : "\(first($0.account.name)) (asked)" }
            .joined(separator: ", ")
    }

    private func first(_ name: String) -> String { name.split(separator: " ").first.map(String.init) ?? name }
}
