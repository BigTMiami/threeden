import Foundation
import Testing
import UIKit
@testable import ThreeDen

/// Your profile and picture (Cycle 19): reading the new account fields,
/// what Edit profile sends, the square photo, and what a face shows.
@Suite("Profiles and faces")
@MainActor
struct ProfileTests {
    nonisolated static let leoID = "01a24d22-cbc7-7459-a95e-0104de9b0eff"
    nonisolated static let photoID = "01a24d22-0000-7000-8000-0000000000aa"

    nonisolated static func account(_ extra: String = "") -> Account {
        let json = """
        {"id": "\(leoID)", "username": "leo", "email": "leo@example.com", "name": "Leo L",
         "created_at": "2026-12-01T10:00:00Z"\(extra)}
        """
        return try! APIClient.decoder.decode(Account.self, from: Data(json.utf8))
    }

    /// What PATCH /me would send, as a dictionary (NSNull for null).
    nonisolated static func sent(_ changes: ProfileChanges) -> [String: Any] {
        let data = try! APIClient.encoder.encode(changes)
        return try! JSONSerialization.jsonObject(with: data) as! [String: Any]
    }

    @Test func accountsFromOlderServersStillRead() {
        let old = Self.account()
        #expect(old.bio == nil && old.color == nil && old.photoId == nil && old.photoKey == nil)
    }

    @Test func accountsReadTheirProfile() {
        let leo = Self.account(##", "bio": "Bikes everywhere.", "color": "#7B3FA0", "photo_id": "\##(Self.photoID)""##)
        #expect(leo.bio == "Bikes everywhere.")
        #expect(leo.color == "#7B3FA0")
        #expect(leo.photoKey == Self.photoID)
    }

    @Test func onlyWhatChangedIsSent() {
        #expect(Self.sent(ProfileChanges()).isEmpty)
        let some = Self.sent(ProfileChanges(name: "Leo Lopez", bio: ""))
        #expect(some.count == 2 && some["name"] as? String == "Leo Lopez" && some["bio"] as? String == "")
    }

    @Test func removingAPhotoAndAColorSendsNull() {
        let body = Self.sent(ProfileChanges(color: .some(nil), photoId: .some(nil)))
        #expect(body["color"] is NSNull)
        #expect(body["photo_id"] is NSNull)
        let photo = UUID(uuidString: Self.photoID)!
        #expect(Self.sent(ProfileChanges(photoId: .some(photo)))["photo_id"] as? String == Self.photoID)
    }

    @Test func theDraftSendsOnlyItsChanges() {
        let leo = Self.account(#", "bio": "Bikes.", "photo_id": "\#(Self.photoID)""#)
        var draft = ProfileDraft(account: leo)
        #expect(!draft.changed(from: leo))
        draft.name = "  Leo   Lopez "
        draft.color = "#14866D"
        let changes = draft.changes(from: leo, uploadedPhoto: nil)
        #expect(changes == ProfileChanges(name: "Leo Lopez", color: .some("#14866D")))
        draft.removePhoto()
        #expect(draft.changes(from: leo, uploadedPhoto: nil).photoId == .some(nil))
        #expect(!draft.hasPhoto)
    }

    @Test func theDraftChecksBeforeSending() {
        var draft = ProfileDraft(account: Self.account())
        draft.username = "x"
        #expect(draft.problem?.hasPrefix("Username:") == true)
        draft.username = "leo"
        draft.bio = String(repeating: "a", count: 301)
        #expect(draft.problem?.hasPrefix("About you:") == true)
        draft.bio = ""
        draft.name = "  "
        #expect(draft.problem == "Name: Add your name.")
    }

    @Test func photosAreCutTo256Square() throws {
        let wide = UIGraphicsImageRenderer(size: CGSize(width: 900, height: 400)).image { context in
            UIColor.orange.setFill()
            context.fill(CGRect(x: 0, y: 0, width: 900, height: 400))
        }
        let square = try #require(ProfilePhotos.square(wide.jpegData(compressionQuality: 0.9)!))
        let image = try #require(UIImage(data: square))
        #expect(image.size == CGSize(width: 256, height: 256))
    }

    @Test func facesUseTheirColorOrOnePickedFromTheirID() {
        #expect(PersonFace.colorHex(color: "#7b3fa0", id: Self.leoID) == "#7B3FA0")
        // No color, or one that isn't a color: the same pick every time, from the id.
        let picked = PersonFace.colorHex(color: nil, id: Self.leoID)
        #expect(PersonFace.colorChoices.contains(picked))
        #expect(PersonFace.colorHex(color: "blue", id: Self.leoID.uppercased()) == picked)
    }

    @Test func photoKeysDontClashWithFileIDs() {
        #expect(ProfilePhotos.key(Self.photoID.uppercased()) == "photo:\(Self.photoID)")
    }

    @Test func yourOwnItemsShowYourPhoto() {
        #expect(MiniPicture.art(space: nil, cover: nil, myName: "Leo L", myPhotoID: Self.photoID) == .profilePhoto(Self.photoID))
        #expect(MiniPicture.art(space: nil, cover: nil, myName: "Leo L") == .initials("LL", color: 0))
    }

    @Test func peopleComeWithTheirPhoto() throws {
        let json = ##"{"id": "\##(Self.leoID)", "name": "Leo L", "username": "leo", "photo_id": "\##(Self.photoID)", "color": "#3366CC"}"##
        let person = try JSONDecoder().decode(Person.self, from: Data(json.utf8))
        #expect(person.photoId == Self.photoID && person.color == "#3366CC")
        let old = try JSONDecoder().decode(Person.self, from: Data(#"{"id": "\#(Self.leoID)", "name": "Leo L", "username": "leo"}"#.utf8))
        #expect(old.photoId == nil && old.color == nil)
    }

    /// Edit profile's whole trip: upload link, storage, done, then saved.
    @Test func uploadingAPhoto() async throws {
        final class Log: @unchecked Sendable {
            let lock = NSLock()
            var paths: [String] = []
        }
        let log = Log()
        let tokens = TokenStore(keychain: nil)
        tokens.set("good-token")
        let api = APIClient(baseURL: URL(string: "http://test.local:8080")!, tokens: tokens) { request in
            let path = request.url!.path()
            log.lock.withLock { log.paths.append("\(request.httpMethod ?? "GET") \(path)") }
            let (status, body): (Int, String) = switch path {
            case "/api/v1/me/photo/uploads":
                (201, #"{"photo_id": "\#(Self.photoID)", "url": "https://storage.test/b", "fields": {"key": "k"}, "expires_at": "2026-12-10T10:00:00Z"}"#)
            default: (204, "")
            }
            return (Data(body.utf8), HTTPURLResponse(url: request.url!, statusCode: status, httpVersion: nil, headerFields: nil)!)
        }
        let photos = ProfilePhotos(api: api, storage: { request in
            log.lock.withLock { log.paths.append("STORE \(request.url!.absoluteString)") }
            return (Data(), HTTPURLResponse(url: request.url!, statusCode: 204, httpVersion: nil, headerFields: nil)!)
        }, store: PictureStore())
        let jpeg = try #require(ProfilePhotos.square(UIGraphicsImageRenderer(size: CGSize(width: 10, height: 10)).image { _ in }.pngData()!))
        let id = try await photos.upload(jpeg)
        #expect(id.uuidString.lowercased() == Self.photoID)
        #expect(log.paths == [
            "POST /api/v1/me/photo/uploads",
            "STORE https://storage.test/b",
            "POST /api/v1/me/photo/\(Self.photoID)/done",
        ])
    }
}
