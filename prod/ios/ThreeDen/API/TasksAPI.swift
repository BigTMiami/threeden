import Foundation

// Tasks (Cycle 11; docs/dev_plan_3.md): a group's lists, your own list, and
// their tasks. "TaskItem", not "Task", so it doesn't hide Swift's Task.
typealias TaskList = Components.Schemas.TaskListOut
typealias TaskItem = Components.Schemas.TaskOut
typealias HomeTask = Components.Schemas.HomeTask
typealias NewTask = Components.Schemas.TaskIn
typealias TaskChanges = Components.Schemas.TaskChanges
typealias Subtask = Components.Schemas.Subtask
typealias TaskPriority = Components.Schemas.Priority
typealias TaskRepeat = Components.Schemas.Repeat
typealias ReminderLead = Components.Schemas.Lead

extension EventsAPI {
    /// A group's lists, each with its tasks (members only).
    func taskLists(in spaceID: String) async throws(APIError) -> [TaskList] {
        try await call { try await client.spaceTaskLists(path: .init(spaceId: spaceID)).ok.body.json }
    }

    /// Your own list ("My tasks"), made the first time you ask.
    func myTaskList() async throws(APIError) -> TaskList {
        try await call { try await client.myTaskList().ok.body.json }
    }

    func createTaskList(named name: String, in spaceID: String) async throws(APIError) -> TaskList {
        try await call {
            try await client.createTaskList(path: .init(spaceId: spaceID), body: .json(.init(name: name)))
                .created.body.json
        }
    }

    func deleteTaskList(_ id: String) async throws(APIError) {
        try await call { _ = try await client.deleteTaskList(path: .init(listId: id)).noContent }
    }

    func createTask(_ task: NewTask, in listID: String) async throws(APIError) -> TaskItem {
        try await call {
            try await client.createTask(path: .init(listId: listID), body: .json(task)).created.body.json
        }
    }

    enum SavedTask: Sendable {
        case saved(TaskItem)
        /// Someone else changed (or deleted) it since `version`: the task as it is now.
        case conflict(TaskItem)
    }

    /// Change some fields; `changes.version` is the one you started from.
    func updateTask(_ id: String, _ changes: TaskChanges) async throws(APIError) -> SavedTask {
        try await call {
            switch try await client.updateTask(path: .init(taskId: id), body: .json(changes)) {
            case .ok(let ok): return .saved(try ok.body.json)
            case .conflict(let conflict): return .conflict(try conflict.body.json.task)
            default: throw APIError.invalidResponse
            }
        }
    }

    /// Tick it off (or back). A repeating task comes back with its next due date.
    func tick(_ id: String, done: Bool) async throws(APIError) -> TaskItem {
        let today = Date.now.formatted(.iso8601.year().month().day())
        return try await call {
            try await client.tickTask(path: .init(taskId: id), body: .json(.init(done: done, today: today)))
                .ok.body.json
        }
    }

    /// Yes: take it, or say yes to being asked. No: leave it, or say no.
    func answerTask(_ id: String, yes: Bool) async throws(APIError) -> TaskItem {
        try await call {
            try await client.answerTask(path: .init(taskId: id), body: .json(.init(answer: yes ? .yes : .no)))
                .ok.body.json
        }
    }

    /// Remind me (nil turns it off), in this phone's time zone.
    func remind(_ id: String, _ lead: ReminderLead?) async throws(APIError) -> TaskItem {
        try await call {
            try await client.setTaskReminder(
                path: .init(taskId: id),
                body: .json(.init(lead: lead, timeZone: TimeZone.current.identifier))
            ).ok.body.json
        }
    }

    func deleteTask(_ id: String) async throws(APIError) {
        try await call { _ = try await client.deleteTask(path: .init(taskId: id)).noContent }
    }

    func restoreTask(_ id: String) async throws(APIError) -> TaskItem {
        try await call { try await client.restoreTask(path: .init(taskId: id)).ok.body.json }
    }
}
