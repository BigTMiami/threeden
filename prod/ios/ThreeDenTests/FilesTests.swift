import Foundation
import Testing
import UIKit
@testable import ThreeDen

/// A group's Files on the phone (Cycle 15): loading, folders, uploading
/// straight to storage, moving to the top level, shrinking photos, the card,
/// and the live message.
@MainActor
struct FilesTests {
    nonisolated static let juniper = "f100fa1f-e31c-5ebe-a154-337c55391ad0"
    nonisolated static let house = "01930000-0000-7000-8000-0000000000f1"
    nonisolated static let lease = "01930000-0000-7000-8000-0000000000a1"
    nonisolated static let photo = "01930000-0000-7000-8000-0000000000a2"

    nonisolated static func file(_ id: String, name: String, folder: String?, status: String = "ready",
                                 updated: String = "2026-12-08T15:00:00Z", size: Int = 2_100_000) -> String {
        let folderJSON = folder.map { "\"\($0)\"" } ?? "null"
        return """
        {"id":"\(id)","space_id":"\(juniper)","module_id":"mod-files","folder_id":\(folderJSON),"name":"\(name)",
         "type":"application/pdf","size":\(size),"status":"\(status)",
         "uploaded_by":{"id":"a0000000-0000-4000-8000-000000000002","name":"Maya","username":"maya"},
         "created_at":"\(updated)","updated_at":"\(updated)","allowed":{"edit":true,"delete":true}}
        """
    }

    nonisolated static func listing(files: [String]) -> String {
        """
        {"space_id":"\(juniper)","module_id":"mod-files",
         "folders":[{"id":"\(house)","parent_id":null,"name":"House","created_by":null,
                     "created_at":"2026-12-08T14:00:00Z","allowed":{"edit":true,"delete":true}}],
         "files":[\(files.joined(separator: ","))],
         "used":2100000,"limit":1073741824,"max_file":26214400,"ready":true,"allowed":{"add":true,"moderate":false}}
        """
    }

    /// A fake server (the API) and fake storage, with a log of what each was sent.
    final class Fakes: @unchecked Sendable {
        private let lock = NSLock()
        private var _sent: [(String, String, String)] = []
        private var _stored: [URLRequest] = []
        private var _uploaded = false
        var sent: [(String, String, String)] { lock.withLock { _sent } }
        var stored: [URLRequest] { lock.withLock { _stored } }

        func client() -> EventsAPI {
            let tokens = TokenStore(keychain: nil)
            tokens.set("good-token")
            let api = APIClient(baseURL: URL(string: "http://test.local:8080")!, tokens: tokens) { [self] request in
                let path = request.url!.path()
                let method = request.httpMethod ?? "GET"
                let body = request.httpBody.map { String(decoding: $0, as: UTF8.self) } ?? ""
                let uploaded = lock.withLock { () -> Bool in
                    _sent.append((method, path, body))
                    return _uploaded
                }
                let leaseHere = FilesTests.file(FilesTests.lease, name: "lease.pdf", folder: FilesTests.house)
                let (status, answer): (Int, String) = switch (method, path) {
                case ("GET", "/api/v1/spaces/\(FilesTests.juniper)/files/mod-files"):
                    (200, FilesTests.listing(files: uploaded
                        ? [leaseHere, FilesTests.file(FilesTests.photo, name: "porch.jpg", folder: nil, updated: "2026-12-08T16:00:00Z")]
                        : [leaseHere]))
                case ("POST", "/api/v1/spaces/\(FilesTests.juniper)/files/mod-files/uploads"):
                    (201, """
                    {"file":\(FilesTests.file(FilesTests.photo, name: "porch.jpg", folder: nil, status: "uploading")),
                     "url":"https://storage.test/bucket","fields":{"key":"testing/files/x","policy":"abc"},
                     "expires_at":"2026-12-08T16:15:00Z"}
                    """)
                case ("POST", "/api/v1/files/\(FilesTests.photo)/done"):
                    (200, FilesTests.file(FilesTests.photo, name: "porch.jpg", folder: nil))
                case ("PUT", "/api/v1/files/\(FilesTests.lease)/move"):
                    (200, FilesTests.file(FilesTests.lease, name: "lease.pdf", folder: nil))
                default:
                    (404, #"{"detail":"Not found."}"#)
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
                lock.withLock {
                    _stored.append(request)
                    _uploaded = true
                }
                return (Data(), HTTPURLResponse(url: request.url!, statusCode: 204, httpVersion: nil, headerFields: nil)!)
            }
        }
    }

    private func files(_ fakes: Fakes) async -> FilesModel {
        let model = FilesModel(spaceID: Self.juniper, moduleID: "mod-files", api: fakes.client(), storage: fakes.storage())
        await model.load()
        return model
    }

    @Test func loadingFoldersAndTheCard() async {
        let model = await files(Fakes())
        #expect(model.folders(in: nil).map(\.name) == ["House"])
        #expect(model.files(in: nil).isEmpty)
        #expect(model.files(in: Self.house).map(\.name) == ["lease.pdf"])
        #expect(model.canAdd && model.isReady)
        #expect(FilesModel.cardLines(model.listing) == ("1 file", "Newest: lease.pdf"))
        #expect(FilesModel.cardLines(nil) == ("", ""))
    }

    @Test func uploadingGoesStraightToStorage() async throws {
        let fakes = Fakes()
        let model = await files(fakes)
        let why = await model.upload(Data("photo".utf8), name: "porch.jpg", type: "image/jpeg", into: nil)
        #expect(why == nil)
        // The server: a link, then "done", then the module again; storage got the file.
        #expect(fakes.sent.map { "\($0.0) \($0.1.split(separator: "/").last!)" } == ["GET mod-files", "POST uploads", "POST done", "GET mod-files"])
        let sentToStorage = try #require(fakes.stored.first)
        #expect(sentToStorage.url?.absoluteString == "https://storage.test/bucket")
        #expect(sentToStorage.value(forHTTPHeaderField: "Authorization") == nil) // never our token
        let body = String(decoding: try #require(sentToStorage.httpBody), as: UTF8.self)
        let key = try #require(body.range(of: "name=\"key\""))
        let file = try #require(body.range(of: "name=\"file\"; filename=\"porch.jpg\""))
        #expect(key.lowerBound < file.lowerBound) // the fields first, the file last
        #expect(model.files(in: nil).map(\.name) == ["porch.jpg"])
        #expect(FilesModel.cardLines(model.listing).1 == "Newest: porch.jpg")
    }

    @Test func movingToTheTopLevelSendsNoFolder() async throws {
        let fakes = Fakes()
        let model = await files(fakes)
        let lease = try #require(model.files(in: Self.house).first)
        #expect(await model.move(file: lease, to: nil) == nil)
        let move = try #require(fakes.sent.first { $0.0 == "PUT" })
        #expect(!move.2.contains("\"to\""))
    }

    @Test func photosAreShrunk() throws {
        let big = UIGraphicsImageRenderer(size: CGSize(width: 4000, height: 3000), format: {
            let format = UIGraphicsImageRendererFormat()
            format.scale = 1
            return format
        }()).image { context in
            UIColor.systemGreen.setFill()
            context.fill(CGRect(x: 0, y: 0, width: 4000, height: 3000))
        }
        let jpeg = try #require(big.jpegData(compressionQuality: 1))
        let small = try #require(FilesModel.shrunkPhoto(jpeg))
        let shrunk = try #require(UIImage(data: small))
        #expect(shrunk.size.width == 2560 && shrunk.size.height == 1920)
        #expect(FilesModel.shrunkPhoto(Data("not a picture".utf8)) == nil)
    }

    @Test func namesAndSizes() {
        let date = ISO8601DateFormatter().date(from: "2026-12-08T16:20:05Z")!
        #expect(FilesModel.photoName(date).hasPrefix("Photo 2026-12-0"))
        #expect(FilesModel.photoName(date).hasSuffix(".jpg"))
        #expect(FilesModel.safeName("a/b:c.pdf") == "a-b-c.pdf")
        #expect(FilesModel.sizeText(2_100_000).contains("MB"))
    }

    @Test func liveFilesMessages() {
        typealias M = LiveConnection.Message
        #expect(M(#"{"t":"files","space":"s1","module":"m3"}"#) == .change(.board(space: "s1", module: "m3")))
    }
}
