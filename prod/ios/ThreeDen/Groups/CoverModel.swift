import Foundation
import Observation
import SwiftUI
import UIKit

/// Covers on the phone (Cycle 17): the ready-made designs, the photos
/// (downloaded once and kept while the app runs), and changing a group's
/// cover. Cycle 18 adds event covers, and the small square cut from each
/// photo for lists.
///
/// The designs are the website's (web/js/groups/appearance.js,
/// COVER_PRESETS), drawn here as simple gradients.
@MainActor
@Observable
final class CoverModel {
    typealias Storage = FilesModel.Storage

    let api: EventsAPI
    private let storage: Storage
    /// Photos already downloaded, shared by every screen (Cycle 18).
    private let store: PictureStore

    init(api: EventsAPI, storage: @escaping Storage = { request in try await URLSession.shared.data(for: request) },
         store: PictureStore? = nil) {
        self.api = api
        self.storage = storage
        self.store = store ?? .shared
    }

    /// The photo for this cover, downloading it the first time it's asked for.
    func photo(for cover: Cover?) -> UIImage? {
        guard let id = cover?.fileId, cover?.kind == .photo else { return nil }
        return image(id)
    }

    /// A picture by its file id (a cover photo or a small square), downloading
    /// it the first time it's asked for. Nil while it downloads.
    func image(_ id: String) -> UIImage? {
        if let image = store.images[id] { return image }
        if !store.loading.contains(id) {
            store.loading.insert(id)
            Task { await download(id) }
        }
        return nil
    }

    private func download(_ id: String) async {
        defer { store.loading.remove(id) }
        guard let link = try? await api.link(for: id),
              let (data, response) = try? await storage(URLRequest(url: link)),
              (response as? HTTPURLResponse)?.statusCode == 200,
              let image = UIImage(data: data) else { return }
        store.images[id] = image
    }

    // MARK: Changing it

    /// Upload a photo from Photos (shrunk, as JPEG) and make it the cover,
    /// with a small square cut from it for lists (Cycle 18). If only the
    /// square fails, the cover is saved without it. Returns the group with
    /// its new cover, or why not.
    func setPhoto(_ data: Data, in spaceID: String, height: Components.Schemas.CoverHeight = .short) async -> Result<Space, CoverError> {
        guard let jpeg = FilesModel.shrunkPhoto(data, longestSide: 1600) else { return .failure(.init("That photo couldn’t be read.")) }
        do {
            let photoID = try await upload(jpeg) { size throws(APIError) in try await api.startCoverUpload(size: size, in: spaceID) }
            let smallID = await uploadSmall(jpeg) { size throws(APIError) in
                try await api.startCoverUpload(size: size, in: spaceID, name: "cover-small.jpg")
            }
            let cover = Cover(kind: .photo, fileId: photoID, smallFileId: smallID, height: height)
            return .success(try await api.setCover(cover, in: spaceID))
        } catch let failure as CoverError {
            return .failure(failure)
        } catch let failure as APIError {
            return .failure(.init(failure.localizedDescription))
        } catch {
            return .failure(.init("The photo couldn’t be sent. Check your connection and try again."))
        }
    }

    /// Upload a photo from Photos as an event's cover (Cycle 18), with its
    /// small square. It's framed in the middle. Returns the cover to send
    /// with the event, or why not.
    func eventCover(_ data: Data, in spaceID: String) async -> Result<EventCover, CoverError> {
        guard let jpeg = FilesModel.shrunkPhoto(data, longestSide: 1600), let image = UIImage(data: jpeg) else {
            return .failure(.init("That photo couldn’t be read."))
        }
        do {
            let photoID = try await upload(jpeg) { size throws(APIError) in
                try await api.startEventCoverUpload(size: size, in: spaceID)
            }
            let smallID = await uploadSmall(jpeg) { size throws(APIError) in
                try await api.startEventCoverUpload(size: size, in: spaceID, name: "cover-small.jpg")
            }
            return .success(EventCover(
                kind: .photo, fileId: photoID, smallFileId: smallID,
                width: Int(image.size.width), height: Int(image.size.height), x: 50, y: 50, zoom: 1))
        } catch let failure as CoverError {
            return .failure(failure)
        } catch let failure as APIError {
            return .failure(.init(failure.localizedDescription))
        } catch {
            return .failure(.init("The photo couldn’t be sent. Check your connection and try again."))
        }
    }

    /// Before an event is saved: upload the photo picked in its form, if any.
    /// Returns the draft to send (the photo is now its `cover`) and, if the
    /// photo didn't go, why. Then the cover stays as it was (`base`'s), so the
    /// rest of the event still saves.
    func prepare(_ draft: EventDraft, from base: EventDraft? = nil, in spaceID: String) async -> (EventDraft, String?) {
        guard let photo = draft.coverPhoto else { return (draft, nil) }
        var ready = draft
        ready.coverPhoto = nil
        switch await eventCover(photo, in: spaceID) {
        case .success(let cover):
            ready.cover = cover
            return (ready, nil)
        case .failure(let failure):
            ready.cover = base?.cover
            return (ready, "The event was saved, but its cover photo wasn’t: \(failure.message)")
        }
    }

    /// Get an upload link, send the picture to storage, and finish. Returns its file id.
    private func upload(_ jpeg: Data, start: (Int) async throws(APIError) -> UploadTicket) async throws -> String {
        let ticket = try await start(jpeg.count)
        let request = FilesModel.uploadRequest(
            to: ticket.url, fields: ticket.fields.additionalProperties, file: jpeg, name: "cover.jpg", type: "image/jpeg")
        let (_, response) = try await storage(request)
        guard let status = (response as? HTTPURLResponse)?.statusCode, (200..<300).contains(status) else {
            throw CoverError("The photo wasn’t taken by storage. Try again.")
        }
        _ = try await api.finishUpload(ticket.file.id)
        if let image = UIImage(data: jpeg) { store.images[ticket.file.id] = image }
        return ticket.file.id
    }

    /// The small square for lists: nil if it couldn't be made or sent (the
    /// lists then shrink the full photo).
    private func uploadSmall(_ jpeg: Data, start: (Int) async throws(APIError) -> UploadTicket) async -> String? {
        guard let square = Self.smallSquare(jpeg) else { return nil }
        return try? await upload(square, start: start)
    }

    /// The middle of the picture, cut square and shrunk to `side` pixels, as JPEG.
    nonisolated static func smallSquare(_ data: Data, side: CGFloat = 128) -> Data? {
        guard let image = UIImage(data: data), image.size.width > 0, image.size.height > 0 else { return nil }
        let scale = side / min(image.size.width, image.size.height)
        let drawn = CGSize(width: image.size.width * scale, height: image.size.height * scale)
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        let square = UIGraphicsImageRenderer(size: CGSize(width: side, height: side), format: format).image { _ in
            image.draw(in: CGRect(x: (side - drawn.width) / 2, y: (side - drawn.height) / 2,
                                  width: drawn.width, height: drawn.height))
        }
        return square.jpegData(compressionQuality: 0.85)
    }

    /// A ready-made design, or (nil) no cover.
    func setDesign(_ preset: String?, in spaceID: String, height: Components.Schemas.CoverHeight = .short) async -> Result<Space, CoverError> {
        let cover: Cover = preset.map { .init(kind: .preset, preset: $0, height: height) } ?? .init(kind: CoverKind.none)
        do {
            return .success(try await api.setCover(cover, in: spaceID))
        } catch {
            return .failure(.init(error.localizedDescription))
        }
    }

    // MARK: The designs

    struct Design: Identifiable {
        let id: String
        let label: String
        let colors: [Color]
        var start: UnitPoint = .top
        var end: UnitPoint = .bottom
    }

    nonisolated static let designs: [Design] = [
        Design(id: "meadow", label: "Meadow", colors: [hex(0xcfe8c4), hex(0x8cc084), hex(0x3f7f50)]),
        Design(id: "sunrise", label: "Sunrise", colors: [hex(0xffe0a8), hex(0xf7a086), hex(0xa66cb9)],
               start: .topLeading, end: .bottomTrailing),
        Design(id: "harbor", label: "Harbor", colors: [hex(0xb8dcf2), hex(0x4c8ec6), hex(0x1f4a78)]),
        Design(id: "brick", label: "Brick", colors: [hex(0xc4664c), hex(0xb4563c), hex(0x9c4630)]),
        Design(id: "blueprint", label: "Blueprint", colors: [hex(0x2b5f99), hex(0x23558f)]),
        Design(id: "night", label: "Night sky", colors: [hex(0x0d1b36), hex(0x2b3a66)]),
        Design(id: "sand", label: "Sand", colors: [hex(0xf6e7c8), hex(0xe2c48f), hex(0xc49a5a)],
               start: .topLeading, end: .bottomTrailing),
        Design(id: "stripes", label: "Stripes", colors: [hex(0xf2c94c), hex(0xf6d77a)],
               start: .topLeading, end: .bottomTrailing),
    ]

    nonisolated static func design(_ id: String?) -> Design? { designs.first { $0.id == id } }

    private nonisolated static func hex(_ value: Int) -> Color {
        Color(red: Double((value >> 16) & 0xff) / 255, green: Double((value >> 8) & 0xff) / 255, blue: Double(value & 0xff) / 255)
    }
}

typealias CoverKind = Components.Schemas.CoverKind

/// Pictures already downloaded, by file id: one store for the whole app, so
/// a group's picture loads once whichever screen shows it first (Cycle 18).
@MainActor
@Observable
final class PictureStore {
    static let shared = PictureStore()
    var images: [String: UIImage] = [:]
    var loading: Set<String> = []
}

/// Why a cover wasn't changed, ready to show.
struct CoverError: Error {
    let message: String
    init(_ message: String) { self.message = message }
}
