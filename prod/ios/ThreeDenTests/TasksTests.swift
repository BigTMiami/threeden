import Foundation
import Testing
@testable import ThreeDen

/// A fake 3den server for tasks: Leo's own list with one task, a group list
/// with one task Maya asked Leo to do, and a log of what was asked.
private final class FakeTasksServer: @unchecked Sendable {
    private let lock = NSLock()
    private var _requests: [URLRequest] = []
    var requests: [URLRequest] { lock.withLock { _requests } }
    /// The next PATCH is refused as a conflict (someone else changed it).
    var conflict = false

    static let leo = "a0000000-0000-4000-8000-000000000001"
    static let maya = "a0000000-0000-4000-8000-000000000002"
    static let juniper = "f100fa1f-e31c-5ebe-a154-337c55391ad0"
    static let myList = "01930000-0000-7000-8000-0000000000a1"
    static let chores = "01930000-0000-7000-8000-0000000000a2"
    static let dentist = "01930000-0000-7000-8000-0000000000b1"
    static let porch = "01930000-0000-7000-8000-0000000000b2"

    func body(of request: URLRequest) -> [String: Any] {
        guard let data = request.httpBody else { return [:] }
        return (try? JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:]
    }

    func client() -> EventsAPI {
        let tokens = TokenStore(keychain: nil)
        tokens.set("good-token")
        let api = APIClient(baseURL: URL(string: "http://test.local:8080")!, tokens: tokens) { [self] request in
            let (status, body) = lock.withLock {
                _requests.append(request)
                return answer(request)
            }
            let response = HTTPURLResponse(
                url: request.url!, statusCode: status, httpVersion: nil,
                headerFields: ["Content-Type": "application/json"])!
            return (Data(body.utf8), response)
        }
        return EventsAPI(api: api)
    }

    static func person(_ id: String, _ name: String) -> String {
        #"{"id":"\#(id)","name":"\#(name)","username":"\#(name.lowercased())"}"#
    }

    static func task(
        _ id: String, list: String, text: String, done: Bool = false, due: String? = nil,
        assignees: String = "[]", version: Int = 1, updatedBy: String? = nil
    ) -> String {
        """
        {"id":"\(id)","list_id":"\(list)","text":"\(text)","done":\(done),"done_at":null,"done_by":null,
         "due":\(due.map { "\"\($0)\"" } ?? "null"),"priority":"","notes":"","subtasks":[],"repeat":"",
         "done_count":0,"last_done_due":null,"column_id":"","color":"","assignees":\(assignees),
         "my_reminder":null,"created_by":\(person(maya, "Maya")),"created_at":"2026-12-07T15:00:00Z",
         "updated_by":\(updatedBy ?? "null"),"updated_at":"2026-12-07T15:00:00Z","deleted_at":null,
         "version":\(version),"allowed":{"edit":true}}
        """
    }

    static let askedLeo = #"[{"account":\#(person(leo, "Leo")),"accepted":false,"assigned_by":"\#(maya)"}]"#
    static let leoSaidYes = #"[{"account":\#(person(leo, "Leo")),"accepted":true,"assigned_by":"\#(maya)"}]"#

    static func list(_ id: String, name: String, space: String?, tasks: [String]) -> String {
        let group = space.map {
            #"{"id":"\#($0)","slug":"juniper","kind":"group","name":"14 Juniper Lane","visibility":"private"}"#
        } ?? "null"
        return """
            {"id":"\(id)","space":\(group),"name":"\(name)","board":{},"version":1,
             "created_at":"2026-12-07T15:00:00Z","tasks":[\(tasks.joined(separator: ","))],
             "allowed":{"add":true,"manage":\(space == nil)}}
            """
    }

    private func answer(_ request: URLRequest) -> (Int, String) {
        let method = request.httpMethod ?? "GET"
        let path = request.url!.path()
        switch (method, path) {
        case ("GET", "/api/v1/me/task-list"):
            return (200, Self.list(Self.myList, name: "My tasks", space: nil,
                                   tasks: [Self.task(Self.dentist, list: Self.myList, text: "Call the dentist")]))
        case ("GET", "/api/v1/spaces/\(Self.juniper)/task-lists"):
            return (200, "[" + Self.list(Self.chores, name: "Chores", space: Self.juniper, tasks: [
                Self.task(Self.porch, list: Self.chores, text: "Fix the porch light", due: "2026-12-12",
                          assignees: Self.askedLeo),
            ]) + "]")
        case ("POST", "/api/v1/task-lists/\(Self.myList)/tasks"):
            let text = body(of: request)["text"] as? String ?? ""
            return (201, Self.task("01930000-0000-7000-8000-0000000000b9", list: Self.myList, text: text))
        case ("PUT", "/api/v1/tasks/\(Self.dentist)/done"):
            let done = body(of: request)["done"] as? Bool ?? false
            return (200, Self.task(Self.dentist, list: Self.myList, text: "Call the dentist", done: done))
        case ("PUT", "/api/v1/tasks/\(Self.porch)/me"):
            let yes = body(of: request)["answer"] as? String == "yes"
            return (200, Self.task(Self.porch, list: Self.chores, text: "Fix the porch light",
                                   assignees: yes ? Self.leoSaidYes : "[]"))
        case ("PATCH", "/api/v1/tasks/\(Self.dentist)"):
            if conflict {
                conflict = false
                let theirs = Self.task(Self.dentist, list: Self.myList, text: "Call Dr. Lee", version: 2,
                                       updatedBy: Self.person(Self.maya, "Maya"))
                return (409, #"{"detail":"Someone else changed this task while you were editing.","task":\#(theirs)}"#)
            }
            let text = body(of: request)["text"] as? String ?? "Call the dentist"
            return (200, Self.task(Self.dentist, list: Self.myList, text: text, version: 2))
        case ("DELETE", "/api/v1/tasks/\(Self.dentist)"):
            return (204, "")
        case ("POST", "/api/v1/tasks/\(Self.dentist)/restore"):
            return (200, Self.task(Self.dentist, list: Self.myList, text: "Call the dentist", version: 2))
        default:
            return (404, #"{"detail":"Not found."}"#)
        }
    }
}

@MainActor
struct TasksTests {
    private func myList(_ server: FakeTasksServer) async throws -> TaskListModel {
        let api = server.client()
        return TaskListModel(list: try await api.myTaskList(), api: api, meID: FakeTasksServer.leo)
    }

    @Test func yourOwnListLoads() async throws {
        let model = try await myList(FakeTasksServer())
        #expect(model.name == "My tasks" && model.spaceID == nil)
        #expect(model.open.map(\.text) == ["Call the dentist"])
    }

    @Test func addingATaskSendsItsWords() async throws {
        let server = FakeTasksServer()
        let model = try await myList(server)
        await model.add("  Buy stamps ")
        #expect(server.body(of: server.requests.last!)["text"] as? String == "Buy stamps")
        #expect(model.open.map(\.text) == ["Call the dentist", "Buy stamps"])
    }

    @Test func tickingOffAndDeletingWithUndo() async throws {
        let server = FakeTasksServer()
        let model = try await myList(server)
        let dentist = try #require(model.task(FakeTasksServer.dentist))
        await model.toggle(dentist)
        #expect(model.done.map(\.text) == ["Call the dentist"] && model.open.isEmpty)
        await model.delete(try #require(model.task(FakeTasksServer.dentist)))
        #expect(model.list.tasks.isEmpty && model.deleted?.id == FakeTasksServer.dentist)
        await model.undoDelete()
        #expect(model.list.tasks.map(\.id) == [FakeTasksServer.dentist] && model.deleted == nil)
    }

    @Test func savingSendsOnlyWhatChanged() async throws {
        let server = FakeTasksServer()
        let model = try await myList(server)
        let dentist = try #require(model.task(FakeTasksServer.dentist))
        var draft = TaskDraft(dentist)
        #expect(draft.changes(from: dentist) == nil)  // nothing yet
        draft.text = "Call the dentist back"
        draft.due = TaskListModel.date("2026-12-12")
        #expect(await model.save(draft, from: dentist) == nil)
        let sent = server.body(of: server.requests.last!)
        #expect(sent["version"] as? Int == 1 && sent["text"] as? String == "Call the dentist back")
        #expect(sent["due"] as? String == "2026-12-12" && sent["notes"] == nil)
        #expect(model.task(FakeTasksServer.dentist)?.text == "Call the dentist back")
    }

    @Test func clearingTheDueDateSaysSo() async throws {
        let lists = try await FakeTasksServer().client().taskLists(in: FakeTasksServer.juniper)
        let task = try #require(lists.first?.tasks.first)
        #expect(task.due == "2026-12-12")
        var draft = TaskDraft(task)
        draft.due = nil
        #expect(draft.changes(from: task)?.clear == [.due])
    }

    @Test func aConflictBringsBackTheirVersion() async throws {
        let server = FakeTasksServer()
        let model = try await myList(server)
        let dentist = try #require(model.task(FakeTasksServer.dentist))
        var draft = TaskDraft(dentist)
        draft.text = "Mine"
        server.conflict = true
        let theirs = await model.save(draft, from: dentist)
        #expect(theirs?.text == "Call Dr. Lee" && theirs?.updatedBy?.name == "Maya")
        #expect(model.task(FakeTasksServer.dentist)?.version == 2)  // the next save starts from theirs
    }

    @Test func sayingYesToATaskYouWereAsked() async throws {
        let server = FakeTasksServer()
        let api = server.client()
        let lists = try await api.taskLists(in: FakeTasksServer.juniper)
        let model = TaskListModel(list: try #require(lists.first), api: api, meID: FakeTasksServer.leo)
        let porch = try #require(model.task(FakeTasksServer.porch))
        #expect(porch.place(of: FakeTasksServer.leo) == .asked && porch.askedBy(FakeTasksServer.leo) == "Maya")
        await model.answer(porch, yes: true)
        #expect(server.body(of: server.requests.last!)["answer"] as? String == "yes")
        #expect(model.task(FakeTasksServer.porch)?.place(of: FakeTasksServer.leo) == .on)
    }

    @Test func aTaskNotificationOrPushOpensTheTask() {
        let place = NotificationTarget.TaskPlace(
            taskID: FakeTasksServer.porch, listID: FakeTasksServer.chores, spaceID: FakeTasksServer.juniper)
        #expect(NotificationTarget(eventID: nil, spaceID: FakeTasksServer.juniper, kind: "task_assigned",
                                   taskID: FakeTasksServer.porch, taskListID: FakeTasksServer.chores) == .task(place))
    }

    @Test func liveTaskMessages() {
        typealias M = LiveConnection.Message
        #expect(M(#"{"t":"tasks","list":"l1","space":"s1"}"#) == .change(.tasks(list: "l1", space: "s1")))
        #expect(M(#"{"t":"tasks","list":"l1","space":null}"#) == .change(.tasks(list: "l1", space: nil)))
        #expect(M(#"{"t":"tasks"}"#) == nil)
    }
}
