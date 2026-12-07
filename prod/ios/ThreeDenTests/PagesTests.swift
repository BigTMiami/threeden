import Foundation
import Testing
@testable import ThreeDen

/// A group's page on the phone (Cycle 12): the page from the server, what
/// each card says, Documents as lines, and the live message.
@MainActor
struct PagesTests {
    nonisolated static let juniper = "f100fa1f-e31c-5ebe-a154-337c55391ad0"
    nonisolated static let chores = "01930000-0000-7000-8000-0000000000a2"

    nonisolated static let pageJSON = """
        {"space_id":"\(juniper)","version":4,"updated_by":null,"updated_at":"2026-12-07T15:00:00Z",
         "tabs":[{"id":"home","name":"Home"},{"id":"tab-house","name":"House"}],
         "cover":{"kind":"none","preset":"","height":"short"},
         "allowed":{"edit":true,"customize":true},
         "modules":[
          {"id":"\(juniper)--upnext","type":"upnext","title":"Up next","span":12,"rows":7,"tab":"home","list_id":null,"document":null},
          {"id":"tasks-\(chores)","type":"todo","title":"Chores","span":6,"rows":10,"tab":"home","list_id":"\(chores)","document":null},
          {"id":"mod-rules","type":"note","title":"Document","span":6,"rows":11,"tab":"tab-house","list_id":null,
           "document":{"title":"House rules","html":"<h3>Quiet</h3><p>After 10.</p>","preview":"Quiet\\nAfter 10.",
                       "version":2,"edited_by":null,"edited_at":null}}]}
        """

    nonisolated static let listsJSON = """
        [{"id":"\(chores)","space":null,"name":"Chores","board":{},"version":1,"created_at":"2026-12-07T15:00:00Z",
          "tasks":[],"allowed":{"add":true,"manage":true}}]
        """

    private func client() -> EventsAPI {
        let tokens = TokenStore(keychain: nil)
        tokens.set("good-token")
        let api = APIClient(baseURL: URL(string: "http://test.local:8080")!, tokens: tokens) { request in
            let path = request.url!.path()
            let (status, body): (Int, String) = switch path {
            case "/api/v1/spaces/\(Self.juniper)/page": (200, Self.pageJSON)
            case "/api/v1/spaces/\(Self.juniper)/task-lists": (200, Self.listsJSON)
            default: (404, #"{"detail":"Not found."}"#)
            }
            let response = HTTPURLResponse(
                url: request.url!, statusCode: status, httpVersion: nil,
                headerFields: ["Content-Type": "application/json"])!
            return (Data(body.utf8), response)
        }
        return EventsAPI(api: api)
    }

    @Test func thePageLoadsWithItsTabs() async {
        let model = GroupPageModel(spaceID: Self.juniper, api: client())
        await model.load()
        #expect(model.tabs.map(\.name) == ["Home", "House"])
        #expect(model.modules.map(\._type) == [.upnext, .todo])  // Home first
        model.tabID = "tab-house"
        #expect(model.modules.map(\.id) == ["mod-rules"])
        model.tabID = "gone"  // a tab someone removed: back to the first
        #expect(model.currentTab == "home")
    }

    @Test func aServerWithoutPagesShowsTheEventsAsBefore() async {
        let model = GroupPageModel(spaceID: "someone-else", api: client())
        await model.load()
        #expect(model.page == nil)
    }

    @Test func aDocumentAsLines() {
        let html = """
            <h3>House rules</h3><p>Quiet <b>after</b> 10 &amp; no shoes.</p>\
            <ul><li>Recycling on Tuesday</li></ul><ol><li>One</li><li>Two</li></ol>\
            <ul class="checklist"><li data-checked="true">Milk</li><li>Eggs</li></ul><p><br></p>
            """
        typealias L = DocumentText.Line
        #expect(DocumentText.lines(html) == [
            L(id: 0, kind: .heading, text: "House rules"),
            L(id: 1, kind: .paragraph, text: "Quiet after 10 & no shoes."),
            L(id: 2, kind: .bullet, text: "Recycling on Tuesday"),
            L(id: 3, kind: .number(1), text: "One"),
            L(id: 4, kind: .number(2), text: "Two"),
            L(id: 5, kind: .check(done: true), text: "Milk"),
            L(id: 6, kind: .check(done: false), text: "Eggs"),
        ])
        #expect(DocumentText.preview(html, lines: 2) == "House rules\nQuiet after 10 & no shoes.")
        #expect(DocumentText.lines("").isEmpty)
    }

    @Test func whatTheTasksCardSays() async {
        #expect(GroupPageModel.doneText(nil) == "")
        let model = GroupPageModel(spaceID: Self.juniper, api: client())
        await model.load()
        #expect(GroupPageModel.doneText(model.list(Self.chores)) == "No tasks yet")
    }

    @Test func livePageMessages() {
        typealias M = LiveConnection.Message
        #expect(M(#"{"t":"page","space":"s1"}"#) == .change(.page("s1")))
        #expect(M(#"{"t":"page"}"#) == nil)
    }
}
