import Foundation
import Observation
import SwiftUI
import UIKit

/// A group's cover on the phone (Cycle 17): the ready-made designs, the
/// photos (downloaded once and kept while the app runs), and changing it.
///
/// The designs are the website's (web/js/groups/appearance.js,
/// COVER_PRESETS), drawn here as simple gradients.
@MainActor
@Observable
final class CoverModel {
    typealias Storage = FilesModel.Storage

    /// Photos already downloaded, by file id.
    private(set) var photos: [String: UIImage] = [:]
    private var loading: Set<String> = []

    let api: EventsAPI
    private let storage: Storage

    init(api: EventsAPI, storage: @escaping Storage = { request in try await URLSession.shared.data(for: request) }) {
        self.api = api
        self.storage = storage
    }

    /// The photo for this cover, downloading it the first time it's asked for.
    func photo(for cover: Cover?) -> UIImage? {
        guard let id = cover?.fileId, cover?.kind == .photo else { return nil }
        if let photo = photos[id] { return photo }
        if !loading.contains(id) {
            loading.insert(id)
            Task { await download(id) }
        }
        return nil
    }

    private func download(_ id: String) async {
        defer { loading.remove(id) }
        guard let link = try? await api.link(for: id),
              let (data, response) = try? await storage(URLRequest(url: link)),
              (response as? HTTPURLResponse)?.statusCode == 200,
              let image = UIImage(data: data) else { return }
        photos[id] = image
    }

    // MARK: Changing it

    /// Upload a photo from Photos (shrunk, as JPEG) and make it the cover.
    /// Returns the group with its new cover, or why not.
    func setPhoto(_ data: Data, in spaceID: String, height: Components.Schemas.CoverHeight = .short) async -> Result<Space, CoverError> {
        guard let jpeg = FilesModel.shrunkPhoto(data, longestSide: 1600) else { return .failure(.init("That photo couldn’t be read.")) }
        do {
            let ticket = try await api.startCoverUpload(size: jpeg.count, in: spaceID)
            let request = FilesModel.uploadRequest(
                to: ticket.url, fields: ticket.fields.additionalProperties, file: jpeg, name: "cover.jpg", type: "image/jpeg")
            let (_, response) = try await storage(request)
            guard let status = (response as? HTTPURLResponse)?.statusCode, (200..<300).contains(status) else {
                return .failure(.init("The photo wasn’t taken by storage. Try again."))
            }
            _ = try await api.finishUpload(ticket.file.id)
            if let image = UIImage(data: jpeg) { photos[ticket.file.id] = image }
            let space = try await api.setCover(.init(kind: .photo, fileId: ticket.file.id, height: height), in: spaceID)
            return .success(space)
        } catch let failure as APIError {
            return .failure(.init(failure.localizedDescription))
        } catch {
            return .failure(.init("The photo couldn’t be sent. Check your connection and try again."))
        }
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

/// Why a cover wasn't changed, ready to show.
struct CoverError: Error {
    let message: String
    init(_ message: String) { self.message = message }
}
