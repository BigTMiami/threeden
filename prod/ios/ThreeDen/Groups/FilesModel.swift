import Foundation
import Observation
import UIKit
import UniformTypeIdentifiers

/// One Files module on the phone (Cycle 15): its folders and files, and
/// making folders, uploading, opening, renaming, moving and deleting.
///
/// Uploads and downloads go straight between the phone and storage (S3), with
/// short-lived links from the server, so `storage` is plain URLSession: it
/// never carries the app's sign-in token. The tests pass a fake.
@MainActor
@Observable
final class FilesModel {
    typealias Storage = @Sendable (URLRequest) async throws -> (Data, URLResponse)

    private(set) var listing: FilesListing?
    private(set) var error: String?
    /// Names being uploaded right now.
    private(set) var uploading: [String] = []

    let spaceID: String
    let moduleID: String
    private let api: EventsAPI
    private let storage: Storage
    private let onError: @MainActor (APIError) -> Void

    init(spaceID: String, moduleID: String, api: EventsAPI,
         storage: @escaping Storage = { request in try await URLSession.shared.data(for: request) },
         onError: @escaping @MainActor (APIError) -> Void = { _ in }) {
        self.spaceID = spaceID
        self.moduleID = moduleID
        self.api = api
        self.storage = storage
        self.onError = onError
    }

    var canAdd: Bool { listing?.allowed.add ?? false }
    /// False where the server has no storage yet.
    var isReady: Bool { listing?.ready ?? true }

    func folders(in parent: String?) -> [FileFolder] {
        (listing?.folders ?? []).filter { $0.parentId == parent }
            .sorted { $0.name.localizedStandardCompare($1.name) == .orderedAscending }
    }

    func files(in folder: String?) -> [StoredFile] {
        (listing?.files ?? []).filter { $0.folderId == folder }
            .sorted { $0.name.localizedStandardCompare($1.name) == .orderedAscending }
    }

    func folder(_ id: String?) -> FileFolder? { listing?.folders.first { $0.id == id } }

    /// Every folder, with how deep it is, for "Move to" (leaving out `moving`
    /// and what's inside it: a folder can't go inside itself).
    func folderTree(leavingOut moving: String? = nil) -> [(folder: FileFolder, depth: Int)] {
        var out: [(FileFolder, Int)] = []
        func walk(_ parent: String?, _ depth: Int) {
            for folder in folders(in: parent) where folder.id != moving {
                out.append((folder, depth))
                walk(folder.id, depth + 1)
            }
        }
        walk(nil, 0)
        return out
    }

    func load() async {
        do {
            listing = try await api.files(in: spaceID, module: moduleID)
            error = nil
        } catch {
            show(error)
        }
    }

    // MARK: Changes

    /// Returns why not, or nil when it's made.
    func makeFolder(_ name: String, in parent: String?) async -> String? {
        let name = name.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !name.isEmpty else { return "Give it a name first." }
        return await change { _ = try await self.api.makeFolder(name, in: parent, space: self.spaceID, module: self.moduleID) }
    }

    func rename(file: StoredFile, to name: String) async -> String? {
        let name = name.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !name.isEmpty, name != file.name else { return nil }
        return await change { _ = try await self.api.renameFile(file.id, to: name) }
    }

    func rename(folder: FileFolder, to name: String) async -> String? {
        let name = name.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !name.isEmpty, name != folder.name else { return nil }
        return await change { _ = try await self.api.renameFolder(folder.id, to: name) }
    }

    func move(file: StoredFile, to folder: String?) async -> String? {
        await change { _ = try await self.api.moveFile(file.id, to: folder) }
    }

    func move(folder: FileFolder, to parent: String?) async -> String? {
        await change { _ = try await self.api.moveFolder(folder.id, to: parent) }
    }

    func delete(file: StoredFile) async -> String? {
        await change { try await self.api.deleteFile(file.id) }
    }

    func delete(folder: FileFolder) async -> String? {
        await change { try await self.api.deleteFolder(folder.id) }
    }

    /// Do it, then load the module again (so what shows is what the server kept).
    private func change(_ work: @escaping () async throws -> Void) async -> String? {
        do {
            try await work()
            await load()
            return nil
        } catch let failure as APIError {
            show(failure)
            return failure.localizedDescription
        } catch {
            self.error = error.localizedDescription
            return error.localizedDescription
        }
    }

    // MARK: Uploading

    /// Upload one file: a link from the server, the file straight to
    /// storage, then "done". Returns why not, or nil when it's in.
    func upload(_ data: Data, name: String, type: String, into folder: String?) async -> String? {
        uploading.append(name)
        defer { uploading.removeAll { $0 == name } }
        do {
            let ticket = try await api.startUpload(
                name: name, size: data.count, type: type, into: folder, space: spaceID, module: moduleID)
            let request = Self.uploadRequest(
                to: ticket.url, fields: ticket.fields.additionalProperties, file: data, name: name, type: type)
            let (_, response) = try await storage(request)
            guard let status = (response as? HTTPURLResponse)?.statusCode, (200..<300).contains(status) else {
                let message = "“\(name)” wasn’t taken by storage. Try again."
                error = message
                return message
            }
            _ = try await api.finishUpload(ticket.file.id)
            await load()
            return nil
        } catch let failure as APIError {
            show(failure)
            return failure.localizedDescription
        } catch {
            let message = "“\(name)” couldn’t be sent. Check your connection and try again."
            self.error = message
            return message
        }
    }

    /// A photo from Photos, shrunk and saved as JPEG (which also drops where
    /// it was taken), then uploaded.
    func uploadPhoto(_ data: Data, into folder: String?, now: Date = .now) async -> String? {
        guard let jpeg = Self.shrunkPhoto(data) else { return "That photo couldn’t be read." }
        return await upload(jpeg, name: Self.photoName(now), type: "image/jpeg", into: folder)
    }

    /// A file from the Files app.
    func uploadFile(at url: URL, into folder: String?) async -> String? {
        let opened = url.startAccessingSecurityScopedResource()
        defer { if opened { url.stopAccessingSecurityScopedResource() } }
        guard let data = try? Data(contentsOf: url) else { return "“\(url.lastPathComponent)” couldn’t be read." }
        let type = UTType(filenameExtension: url.pathExtension)?.preferredMIMEType ?? "application/octet-stream"
        return await upload(data, name: url.lastPathComponent, type: type, into: folder)
    }

    // MARK: Opening

    /// Downloads the file (with a fresh link) into the app's own folder, for
    /// Quick Look. Nil if it couldn't.
    func open(_ file: StoredFile) async -> URL? {
        do {
            let link = try await api.link(for: file.id)
            let (data, response) = try await storage(URLRequest(url: link))
            guard (response as? HTTPURLResponse)?.statusCode == 200 else {
                error = "“\(file.name)” couldn’t be opened. Try again."
                return nil
            }
            let folder = FileManager.default.temporaryDirectory.appending(path: "Files/\(file.id)", directoryHint: .isDirectory)
            try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
            let saved = folder.appending(path: Self.safeName(file.name))
            try data.write(to: saved, options: .atomic)
            return saved
        } catch let failure as APIError {
            show(failure)
            return nil
        } catch {
            self.error = "“\(file.name)” couldn’t be opened. Check your connection and try again."
            return nil
        }
    }

    private func show(_ error: APIError) {
        self.error = error.localizedDescription
        onError(error)
    }

    // MARK: Helpers (no state; tested on their own)

    /// The form storage takes: every field, then the file, last.
    nonisolated static func uploadRequest(to url: String, fields: [String: String], file: Data, name: String,
                                          type: String, boundary: String = "3den-\(UUID().uuidString)") -> URLRequest {
        var request = URLRequest(url: URL(string: url)!)
        request.httpMethod = "POST"
        request.setValue("multipart/form-data; boundary=\(boundary)", forHTTPHeaderField: "Content-Type")
        var body = Data()
        func add(_ text: String) { body.append(Data(text.utf8)) }
        for key in fields.keys.sorted() {
            add("--\(boundary)\r\nContent-Disposition: form-data; name=\"\(key)\"\r\n\r\n\(fields[key]!)\r\n")
        }
        let quoted = name.replacingOccurrences(of: "\"", with: "'")
        add("--\(boundary)\r\nContent-Disposition: form-data; name=\"file\"; filename=\"\(quoted)\"\r\nContent-Type: \(type)\r\n\r\n")
        body.append(file)
        add("\r\n--\(boundary)--\r\n")
        request.httpBody = body
        return request
    }

    /// At most 2,560 pixels on the long side, as JPEG. Nil if it isn't a picture.
    nonisolated static func shrunkPhoto(_ data: Data, longestSide: CGFloat = 2560) -> Data? {
        guard let image = UIImage(data: data) else { return nil }
        let longest = max(image.size.width, image.size.height)
        let scale = min(1, longestSide / max(longest, 1))
        let size = CGSize(width: (image.size.width * scale).rounded(), height: (image.size.height * scale).rounded())
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        let drawn = UIGraphicsImageRenderer(size: size, format: format).image { _ in
            image.draw(in: CGRect(origin: .zero, size: size))
        }
        return drawn.jpegData(compressionQuality: 0.85)
    }

    /// "Photo 2026-12-08 at 16.20.05.jpg"
    nonisolated static func photoName(_ date: Date) -> String {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.dateFormat = "'Photo' yyyy-MM-dd 'at' HH.mm.ss'.jpg'"
        return formatter.string(from: date)
    }

    /// A name that's safe as a file name here (no slashes).
    nonisolated static func safeName(_ name: String) -> String {
        let cleaned = name.replacingOccurrences(of: "/", with: "-").replacingOccurrences(of: ":", with: "-")
        return cleaned.isEmpty ? "file" : cleaned
    }

    /// "2.1 MB"
    nonisolated static func sizeText(_ bytes: Int) -> String {
        ByteCountFormatter.string(fromByteCount: Int64(bytes), countStyle: .file)
    }

    /// The card on the group's page: "3 files", and the newest one.
    nonisolated static func cardLines(_ listing: FilesListing?) -> (String, String) {
        guard let listing, !listing.files.isEmpty else { return ("", "") }
        let count = listing.files.count == 1 ? "1 file" : "\(listing.files.count) files"
        let newest = listing.files.max { $0.updatedAt < $1.updatedAt }
        return (count, newest.map { "Newest: \($0.name)" } ?? "")
    }
}
