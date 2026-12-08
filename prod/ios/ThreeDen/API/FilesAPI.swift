import Foundation

// A group's Files (Cycle 15; docs/dev_plan_files.md). Each Files module on
// the group's page has its own folders and files. The files themselves go
// straight between the phone and storage (S3), with short-lived links from
// the server: see FilesModel.
typealias FilesListing = Components.Schemas.FilesOut
typealias StoredFile = Components.Schemas.FileOut
typealias FileFolder = Components.Schemas.FolderOut
typealias UploadTicket = Components.Schemas.UploadOut

extension EventsAPI {
    func files(in spaceID: String, module moduleID: String) async throws(APIError) -> FilesListing {
        try await call { try await client.files(path: .init(spaceId: spaceID, moduleId: moduleID)).ok.body.json }
    }

    /// The id is made here, so sending it twice makes one folder.
    func makeFolder(_ name: String, in parent: String?, space spaceID: String, module moduleID: String)
        async throws(APIError) -> FileFolder {
        let id = UUID().uuidString.lowercased()
        return try await call {
            try await client.createFolder(
                path: .init(spaceId: spaceID, moduleId: moduleID),
                body: .json(.init(id: id, name: name, parentId: parent))
            ).created.body.json
        }
    }

    func renameFolder(_ id: String, to name: String) async throws(APIError) -> FileFolder {
        try await call { try await client.updateFolder(path: .init(folderId: id), body: .json(.init(name: name))).ok.body.json }
    }

    /// Into another folder, or (nil) to the top level.
    func moveFolder(_ id: String, to parent: String?) async throws(APIError) -> FileFolder {
        try await call { try await client.moveFolder(path: .init(folderId: id), body: .json(.init(to: parent))).ok.body.json }
    }

    func deleteFolder(_ id: String) async throws(APIError) {
        _ = try await call { try await client.deleteFolder(path: .init(folderId: id)).noContent }
    }

    /// An upload link for one file. Others see it once it's finished.
    func startUpload(name: String, size: Int, type: String, into folder: String?,
                     space spaceID: String, module moduleID: String) async throws(APIError) -> UploadTicket {
        let id = UUID().uuidString.lowercased()
        return try await call {
            try await client.startUpload(
                path: .init(spaceId: spaceID, moduleId: moduleID),
                body: .json(.init(id: id, name: name, size: size, _type: type, folderId: folder))
            ).created.body.json
        }
    }

    /// The file is in storage: the server checks, then shows it to the group.
    func finishUpload(_ id: String) async throws(APIError) -> StoredFile {
        try await call { try await client.finishUpload(path: .init(fileId: id)).ok.body.json }
    }

    func renameFile(_ id: String, to name: String) async throws(APIError) -> StoredFile {
        try await call { try await client.updateFile(path: .init(fileId: id), body: .json(.init(name: name))).ok.body.json }
    }

    /// Into a folder, or (nil) to the top level.
    func moveFile(_ id: String, to folder: String?) async throws(APIError) -> StoredFile {
        try await call { try await client.moveFile(path: .init(fileId: id), body: .json(.init(to: folder))).ok.body.json }
    }

    func deleteFile(_ id: String) async throws(APIError) {
        _ = try await call { try await client.deleteFile(path: .init(fileId: id)).noContent }
    }

    /// A download link that works for 10 minutes.
    func link(for fileID: String) async throws(APIError) -> URL {
        let found = try await call { try await client.fileLink(path: .init(fileId: fileID)).ok.body.json }
        guard let url = URL(string: found.url) else { throw APIError.decoding("The download link didn’t look right.") }
        return url
    }
}
