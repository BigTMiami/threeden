import Foundation
import Testing
import UIKit
@testable import ThreeDen

/// Small pictures and event covers (Cycle 18): the small square sent with a
/// group's cover, an event's cover sent when it's made or changed (and not
/// when it isn't), and which small picture a list shows.
@Suite("Covers and small pictures")
@MainActor
struct CoversTests {
    nonisolated static let juniper = "f100fa1f-e31c-5ebe-a154-337c55391ad0"
    nonisolated static let meeting = "0193a1b2-0000-7000-8000-0000000000e1"

    /// A fake server and fake storage. Each upload link gets the next file
    /// id; `failStorage` makes storage refuse the uploads with those numbers
    /// (1 is the first).
    final class Fakes: @unchecked Sendable {
        private let lock = NSLock()
        private var _sent: [(method: String, path: String, body: [String: Any]?)] = []
        private var uploads = 0
        private var stores = 0
        var failStorage: Set<Int> = []
        var sent: [(method: String, path: String, body: [String: Any]?)] { lock.withLock { _sent } }

        static func fileID(_ n: Int) -> String { String(format: "01930000-0000-7000-8000-%012d", n) }

        func client() -> EventsAPI {
            let tokens = TokenStore(keychain: nil)
            tokens.set("good-token")
            let api = APIClient(baseURL: URL(string: "http://test.local:8080")!, tokens: tokens) { [self] request in
                let (status, answer) = lock.withLock { () -> (Int, String) in
                    let json = request.httpBody.flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] }
                    _sent.append((request.httpMethod ?? "GET", request.url!.path(), json))
                    return reply(request.httpMethod ?? "GET", request.url!.path(), json)
                }
                let response = HTTPURLResponse(
                    url: request.url!, statusCode: status, httpVersion: nil,
                    headerFields: ["Content-Type": "application/json"])!
                return (Data(answer.utf8), response)
            }
            return EventsAPI(api: api)
        }

        func storage() -> FilesModel.Storage {
            { [self] request in
                let fail = lock.withLock { () -> Bool in
                    stores += 1
                    return failStorage.contains(stores)
                }
                return (Data(), HTTPURLResponse(url: request.url!, statusCode: fail ? 500 : 204, httpVersion: nil, headerFields: nil)!)
            }
        }

        private func reply(_ method: String, _ path: String, _ body: [String: Any]?) -> (Int, String) {
            let group = "/api/v1/spaces/\(CoversTests.juniper)"
            switch (method, path) {
            case ("POST", "\(group)/cover/uploads"), ("POST", "\(group)/event-covers/uploads"):
                uploads += 1
                return (201, """
                    {"file":\(file(Self.fileID(uploads), status: "uploading")),
                     "url":"https://storage.test/bucket","fields":{"key":"k","policy":"p"},
                     "expires_at":"2026-12-10T16:15:00Z"}
                    """)
            case ("POST", _) where path.hasPrefix("/api/v1/files/") && path.hasSuffix("/done"):
                let id = path.split(separator: "/")[3]
                return (200, file(String(id), status: "ready"))
            case ("PUT", "\(group)/cover"):
                return (200, space(cover: json(body)))
            case ("POST", "\(group)/events"):
                return (201, event(cover: json(body?["cover"] as? [String: Any] ?? ["kind": "none"])))
            case ("PATCH", "/api/v1/events/\(CoversTests.meeting)"):
                return (200, event(cover: json(body?["cover"] as? [String: Any] ?? ["kind": "none"]), version: 2))
            default:
                return (404, #"{"detail":"Not found."}"#)
            }
        }

        private func json(_ value: [String: Any]?) -> String {
            guard let value, let data = try? JSONSerialization.data(withJSONObject: value) else { return "{}" }
            return String(decoding: data, as: UTF8.self)
        }

        private func file(_ id: String, status: String) -> String {
            """
            {"id":"\(id)","space_id":"\(CoversTests.juniper)","module_id":null,"folder_id":null,"name":"cover.jpg",
             "type":"image/jpeg","size":1000,"status":"\(status)","uploaded_by":null,
             "created_at":"2026-12-10T15:00:00Z","updated_at":"2026-12-10T15:00:00Z","allowed":{"edit":true,"delete":true}}
            """
        }

        private func space(cover: String) -> String {
            """
            {"id":"\(CoversTests.juniper)","slug":null,"kind":"group","name":"14 Juniper Lane","visibility":"private",
             "description":"","role":"owner","member_count":2,"joining":"invite","invite_expiry":"30d",
             "permissions":{},"version":1,"requested":false,
             "allowed":{"edit_details":true,"manage_members":true,"manage_roles":true,"share_invite":true,
                        "create_events":true,"customize_appearance":true,"delete":true},
             "cover":\(cover)}
            """
        }

        func event(cover: String, version: Int = 1) -> String {
            """
            {"id":"\(CoversTests.meeting)","space":{"id":"\(CoversTests.juniper)","slug":"juniper","kind":"group",
              "name":"14 Juniper Lane","visibility":"private"},"kind":"event","title":"House meeting",
             "starts_at":"2026-12-12T00:00:00Z","ends_at":"2026-12-12T01:00:00Z","all_day":false,
             "time_zone":"America/New_York","location":"","notes":"","color":"blue","visibility":"group",
             "capacity":null,"cover":\(cover),"host":null,"cohosts":[],"version":\(version),"updated_by":null,
             "updated_at":"2026-12-10T10:00:00Z","deleted_at":null,"counts":{"going":0,"maybe":0,"no":0,"waitlist":0},
             "my_answer":null,"rsvps":[],"waitlist":[],"invitees":[],"allowed":{"edit":true,"delete":true}}
            """
        }
    }

    /// A real picture, 400 × 300.
    static func photo() -> Data {
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        return UIGraphicsImageRenderer(size: CGSize(width: 400, height: 300), format: format).image { context in
            UIColor.orange.setFill()
            context.fill(CGRect(x: 0, y: 0, width: 400, height: 300))
        }.jpegData(compressionQuality: 0.8)!
    }

    private func models(_ fakes: Fakes) -> (EventsAPI, CoverModel) {
        let api = fakes.client()
        return (api, CoverModel(api: api, storage: fakes.storage(), store: PictureStore()))
    }

    // MARK: A group's cover

    @Test func aGroupPhotoGoesWithItsSmallSquare() async throws {
        let fakes = Fakes()
        let (_, covers) = models(fakes)
        let result = await covers.setPhoto(Self.photo(), in: Self.juniper)
        guard case .success(let space) = result else { Issue.record("not saved: \(result)"); return }
        #expect(fakes.sent.filter { $0.path.hasSuffix("/cover/uploads") }.count == 2)
        let put = try #require(fakes.sent.last { $0.method == "PUT" })
        #expect(put.body?["file_id"] as? String == Fakes.fileID(1))
        #expect(put.body?["small_file_id"] as? String == Fakes.fileID(2))
        #expect(space.cover?.smallFileId == Fakes.fileID(2))
    }

    @Test func aGroupPhotoIsSavedEvenIfItsSquareFails() async throws {
        let fakes = Fakes()
        fakes.failStorage = [2]
        let (_, covers) = models(fakes)
        guard case .success = await covers.setPhoto(Self.photo(), in: Self.juniper) else { Issue.record("not saved"); return }
        let put = try #require(fakes.sent.last { $0.method == "PUT" })
        #expect(put.body?["file_id"] as? String == Fakes.fileID(1))
        #expect(put.body?["small_file_id"] == nil)
    }

    @Test func theSmallSquareIsSquare() throws {
        let square = try #require(CoverModel.smallSquare(Self.photo()))
        let image = try #require(UIImage(data: square))
        #expect(image.size == CGSize(width: 128, height: 128))
    }

    // MARK: An event's cover

    @Test func aNewEventSendsItsCover() async throws {
        let fakes = Fakes()
        let (api, covers) = models(fakes)
        let home = HomeModel(api: api, covers: covers)
        var draft = EventDraft()
        draft.title = "House meeting"
        draft.coverPhoto = Self.photo()
        let problem = await home.create(draft, in: Self.juniper)
        #expect(problem == nil)
        #expect(home.error == nil)
        #expect(fakes.sent.filter { $0.path.hasSuffix("/event-covers/uploads") }.count == 2)
        let made = try #require(fakes.sent.last { $0.path.hasSuffix("/events") })
        let cover = try #require(made.body?["cover"] as? [String: Any])
        #expect(cover["kind"] as? String == "photo")
        #expect(cover["file_id"] as? String == Fakes.fileID(1))
        #expect(cover["small_file_id"] as? String == Fakes.fileID(2))
        #expect(cover["width"] as? Int == 400)
        #expect(cover["height"] as? Int == 300)
        #expect(cover["x"] as? Double == 50)
        #expect(cover["zoom"] as? Double == 1)
        #expect(home.comingUp.first?.cover.fileId == Fakes.fileID(1))
    }

    @Test func aPhotoThatFailsStillMakesTheEvent() async throws {
        let fakes = Fakes()
        fakes.failStorage = [1]
        let (api, covers) = models(fakes)
        let home = HomeModel(api: api, covers: covers)
        var draft = EventDraft()
        draft.title = "House meeting"
        draft.coverPhoto = Self.photo()
        #expect(await home.create(draft, in: Self.juniper) == nil)
        let made = try #require(fakes.sent.last { $0.path.hasSuffix("/events") })
        #expect(made.body?["cover"] == nil)
        #expect(home.error?.hasPrefix("The event was saved, but its cover photo wasn’t") == true)
    }

    @Test func editingSendsTheCoverOnlyWhenItChanged() async throws {
        let fakes = Fakes()
        let (api, covers) = models(fakes)
        let withCover = fakes.event(cover: #"{"kind":"photo","file_id":"\#(Fakes.fileID(7))","x":30,"y":50,"zoom":1}"#)
        let event = try JSONDecoder.forTests.decode(Event.self, from: Data(withCover.utf8))
        let model = EventModel(event: event, api: api, covers: covers)
        let base = EventDraft(event: event)
        #expect(base.cover?.fileId == Fakes.fileID(7))

        var renamed = base
        renamed.title = "Porch meeting"
        #expect(await model.save(renamed, from: base) == nil)
        let first = try #require(fakes.sent.last { $0.method == "PATCH" })
        #expect(first.body?["title"] as? String == "Porch meeting")
        #expect(first.body?["cover"] == nil)

        var removed = base
        removed.cover = nil
        _ = await model.save(removed, from: base)
        let second = try #require(fakes.sent.last { $0.method == "PATCH" })
        #expect((second.body?["cover"] as? [String: Any])?["kind"] as? String == "none")
    }

    // MARK: Which small picture

    private func space(_ kind: String = "group", name: String = "Endless Tigers") throws -> SpaceBrief {
        let json = #"{"id":"\#(Self.juniper)","slug":null,"kind":"\#(kind)","name":"\#(name)","visibility":"private"}"#
        return try JSONDecoder().decode(SpaceBrief.self, from: Data(json.utf8))
    }

    @Test func initialsGetTheSameColorAsOnTheWebsite() {
        // The website's colorFor gives this id color 1 (#14866d), in any case.
        #expect(MiniPicture.colorIndex("01a24d22-cbc7-7459-a95e-0104de9b0eff") == 1)
        #expect(MiniPicture.colorIndex("01A24D22-CBC7-7459-A95E-0104DE9B0EFF") == 1)
    }

    @Test func theGroupsSmallPicture() throws {
        let group = try space()
        let color = MiniPicture.colorIndex(Self.juniper)
        // The small square first, then the photo, then the design, then initials.
        let both = Cover(kind: .photo, fileId: "big", smallFileId: "small")
        #expect(MiniPicture.art(space: group, cover: both, myName: "Leo") == .photo("small"))
        let older = Cover(kind: .photo, fileId: "big")
        #expect(MiniPicture.art(space: group, cover: older, myName: "Leo") == .photo("big"))
        let design = Cover(kind: .preset, preset: "harbor")
        #expect(MiniPicture.art(space: group, cover: design, myName: "Leo") == .design("harbor"))
        let unknown = Cover(kind: .preset, preset: "nope")
        #expect(MiniPicture.art(space: group, cover: unknown, myName: "Leo") == .initials("ET", color: color))
        #expect(MiniPicture.art(space: group, cover: nil, myName: "Leo") == .initials("ET", color: color))
        // Your own list or calendar: your initials.
        #expect(MiniPicture.art(space: try space("personal"), cover: nil, myName: "Leo Lopez") == .initials("LL", color: 0))
        #expect(MiniPicture.art(space: nil, cover: nil, myName: "Leo Lopez") == .initials("LL", color: 0))
    }

    @Test func anEventsOwnPicture() {
        #expect(MiniPicture.eventPhoto(EventCover(kind: .photo, fileId: "big", smallFileId: "small")) == "small")
        #expect(MiniPicture.eventPhoto(EventCover(kind: .photo, fileId: "big")) == "big")
        #expect(MiniPicture.eventPhoto(EventCover(kind: Components.Schemas.EventCoverKind.none)) == nil)
        #expect(MiniPicture.eventPhoto(nil) == nil)
    }

    @Test func initials() {
        #expect(MiniPicture.initials("Endless Tigers") == "ET")
        #expect(MiniPicture.initials("PBallers") == "PB")
        #expect(MiniPicture.initials("14 Juniper Lane") == "1J")
        #expect(MiniPicture.initials("") == "?")
    }
}

extension JSONDecoder {
    /// Reads the server's JSON as the app does (snake_case keys, ISO 8601 dates).
    static var forTests: JSONDecoder {
        let decoder = JSONDecoder()
        decoder.dateDecodingStrategy = .custom { decoder in
            let text = try decoder.singleValueContainer().decode(String.self)
            guard let date = APIClient.parseISO8601(text) else {
                throw DecodingError.dataCorrupted(.init(codingPath: decoder.codingPath, debugDescription: text))
            }
            return date
        }
        return decoder
    }
}
