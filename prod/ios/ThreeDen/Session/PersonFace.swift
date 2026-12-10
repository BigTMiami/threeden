import Observation
import SwiftUI
import UIKit

/// Someone's face (Cycle 19): their profile photo, or their initials on
/// their color. Used wherever people show up with a face: members, chat,
/// Messages, guests, notifications, Home's group chats, and the Me tab.
///
///     ┌───┐        ┌───┐
///     │📷 │  or    │ ML│   (initials on their color, or one picked from their id)
///     └───┘        └───┘
///
/// The photo downloads once (ProfilePhotos) and is kept while the app runs.
/// While it downloads, the initials show.
struct PersonFace: View {
    let id: String
    let name: String
    var photoID: String?
    var color: String?
    var size: CGFloat = 32

    @Environment(\.profilePhotos) private var photos

    var body: some View {
        Group {
            if let photoID, let image = photos?.image(photoID) {
                Image(uiImage: image).resizable().scaledToFill()
            } else {
                Text(MiniPicture.initials(name))
                    .font(.system(size: size * 0.4, weight: .bold))
                    .minimumScaleFactor(0.5)
                    .foregroundStyle(.white)
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
                    .background(Self.fill(color: color, id: id))
            }
        }
        .frame(width: size, height: size)
        .clipShape(Circle())
        .accessibilityHidden(true)
    }

    // MARK: What it shows (no state; tested on its own)

    /// The website's avatar colors (web/js/state/accounts.js, AVATAR_COLORS).
    nonisolated static let colorChoices = [
        "#3366CC", "#7B3FA0", "#14866D", "#AC6600", "#B32424",
        "#2F5D8A", "#5C6BC0", "#00796B", "#8D6E63", "#C2185B",
    ]

    /// Their own color if they picked one, else one of the choices picked
    /// from their id (the same one every time).
    nonisolated static func colorHex(color: String?, id: String) -> String {
        if let color, rgb(color) != nil { return color.uppercased() }
        let sum = id.lowercased().unicodeScalars.reduce(0) { $0 + Int($1.value) }
        return colorChoices[sum % colorChoices.count]
    }

    nonisolated static func fill(color: String?, id: String) -> Color {
        let (red, green, blue) = rgb(colorHex(color: color, id: id)) ?? (0.2, 0.4, 0.8)
        return Color(red: red, green: green, blue: blue)
    }

    /// "#3366CC" → (0.2, 0.4, 0.8); nil if it isn't a color.
    nonisolated static func rgb(_ hex: String) -> (Double, Double, Double)? {
        guard hex.wholeMatch(of: /#[0-9A-Fa-f]{6}/) != nil, let value = Int(hex.dropFirst(), radix: 16) else { return nil }
        return (Double((value >> 16) & 0xff) / 255, Double((value >> 8) & 0xff) / 255, Double(value & 0xff) / 255)
    }
}

extension PersonFace {
    init(person: Person, size: CGFloat = 32) {
        self.init(id: person.id, name: person.name, photoID: person.photoId, color: person.color, size: size)
    }

    init(account: Account, size: CGFloat = 32) {
        self.init(id: account.id.uuidString, name: account.name, photoID: account.photoKey, color: account.color, size: size)
    }
}

/// A few faces, overlapping (guests at an event).
struct FaceStack: View {
    let people: [Person]
    var size: CGFloat = 24
    var limit = 5

    var body: some View {
        HStack(spacing: -size * 0.3) {
            ForEach(Array(people.prefix(limit).enumerated()), id: \.offset) { _, person in
                PersonFace(person: person, size: size)
                    .overlay(Circle().stroke(Color(.systemBackground), lineWidth: 1.5))
            }
        }
        .accessibilityHidden(true)
    }
}

/// Profile photos (Cycle 19): downloaded once and kept while the app runs
/// (in the same PictureStore as covers), and uploading your own.
@MainActor
@Observable
final class ProfilePhotos {
    typealias Storage = FilesModel.Storage

    let api: APIClient
    private let storage: Storage
    private let store: PictureStore

    init(api: APIClient, storage: @escaping Storage = { request in try await URLSession.shared.data(for: request) },
         store: PictureStore? = nil) {
        self.api = api
        self.storage = storage
        self.store = store ?? .shared
    }

    /// Someone's photo, downloading it the first time it's asked for. Nil while it downloads.
    func image(_ id: String) -> UIImage? {
        let key = Self.key(id)
        if let image = store.images[key] { return image }
        if !store.loading.contains(key) {
            store.loading.insert(key)
            Task { await download(id, key: key) }
        }
        return nil
    }

    private func download(_ id: String, key: String) async {
        defer { store.loading.remove(key) }
        guard let link = try? await api.photoLink(id),
              let (data, response) = try? await storage(URLRequest(url: link)),
              (response as? HTTPURLResponse)?.statusCode == 200,
              let image = UIImage(data: data) else { return }
        store.images[key] = image
    }

    /// Photo ids and file ids are both UUIDs, so photos get their own keys.
    nonisolated static func key(_ id: String) -> String { "photo:\(id.lowercased())" }

    /// Upload a photo (already cut square: `square(_:)`). Returns its id, to
    /// save with ProfileChanges. Throws ProfilePhotoError with what to show.
    func upload(_ jpeg: Data) async throws -> UUID {
        let ticket: PhotoUpload
        do {
            ticket = try await api.startPhotoUpload(size: jpeg.count)
        } catch {
            throw ProfilePhotoError(error.localizedDescription)
        }
        let request = FilesModel.uploadRequest(to: ticket.url, fields: ticket.fields, file: jpeg, name: "photo.jpg", type: "image/jpeg")
        let status: Int?
        do {
            status = (try await storage(request).1 as? HTTPURLResponse)?.statusCode
        } catch {
            throw ProfilePhotoError("The photo couldn’t be sent. Check your connection and try again.")
        }
        guard let status, (200..<300).contains(status) else { throw ProfilePhotoError("The photo wasn’t taken by storage. Try again.") }
        do {
            try await api.finishPhotoUpload(ticket.photoId)
        } catch {
            throw ProfilePhotoError(error.localizedDescription)
        }
        if let image = UIImage(data: jpeg) { store.images[Self.key(ticket.photoId.uuidString)] = image }
        return ticket.photoId
    }

    /// The middle of a picture, cut square and shrunk to 256 × 256, as JPEG
    /// (as the website does: web/js/ui/avatar.js, readAvatarPhoto).
    nonisolated static func square(_ data: Data) -> Data? {
        CoverModel.smallSquare(data, side: 256)
    }
}

/// Why a photo wasn't uploaded, ready to show.
struct ProfilePhotoError: Error {
    let message: String
    init(_ message: String) { self.message = message }
}

extension EnvironmentValues {
    /// Set by MainTabs; without it (previews, tests) faces show initials.
    @Entry var profilePhotos: ProfilePhotos?
}
