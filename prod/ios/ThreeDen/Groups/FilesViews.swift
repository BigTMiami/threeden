import PhotosUI
import QuickLook
import SwiftUI

/// A group's Files (Cycle 15): folders first, then files, A–Z. Tap a folder
/// to go into it, a file to open it (Quick Look). + makes a folder or uploads
/// a photo or a file; a long press renames, moves or deletes.
///
///     ‹ House
///     📁 Bills                               2 items
///     📄 lease.pdf                           2.1 MB · Maya
struct FilesScreen: View {
    @State private var model: FilesModel
    /// The open folder (nil: the top level).
    @State private var folderID: String?
    @State private var preview: URL?
    @State private var opening: String?
    @State private var pickingPhotos: [PhotosPickerItem] = []
    @State private var showingPhotos = false
    @State private var importing = false
    @State private var naming: Naming?
    @State private var moving: Moving?
    @State private var deleting: Deleting?
    @State private var problem: String?

    let title: String

    init(spaceID: String, moduleID: String, title: String, api: EventsAPI,
         onError: @escaping @MainActor (APIError) -> Void) {
        _model = State(initialValue: FilesModel(spaceID: spaceID, moduleID: moduleID, api: api, onError: onError))
        self.title = title
    }

    var body: some View {
        List {
            if let error = model.error {
                Label(error, systemImage: "exclamationmark.circle").foregroundStyle(.red)
            }
            if !model.isReady {
                Label("Files isn’t set up on this server yet.", systemImage: "externaldrive.badge.xmark")
                    .foregroundStyle(.secondary)
            }
            if let folder = model.folder(folderID) {
                Button {
                    folderID = folder.parentId
                } label: {
                    Label("Back to \(model.folder(folder.parentId)?.name ?? title)", systemImage: "chevron.left")
                }
            }
            ForEach(model.uploading, id: \.self) { name in
                HStack {
                    Label(name, systemImage: "arrow.up.circle")
                    Spacer()
                    ProgressView()
                }
                .foregroundStyle(.secondary)
            }
            ForEach(model.folders(in: folderID), id: \.id) { folder in
                Button { folderID = folder.id } label: { FolderRow(folder: folder, count: count(in: folder)) }
                    .foregroundStyle(.primary)
                    .contextMenu { folderMenu(folder) }
            }
            ForEach(model.files(in: folderID), id: \.id) { file in
                Button { Task { await open(file) } } label: { FileRow(file: file, opening: opening == file.id) }
                    .foregroundStyle(.primary)
                    .contextMenu { fileMenu(file) }
            }
        }
        .overlay {
            if model.listing != nil && model.folders(in: folderID).isEmpty && model.files(in: folderID).isEmpty
                && model.uploading.isEmpty {
                ContentUnavailableView(
                    "Nothing here yet", systemImage: "folder",
                    description: Text(model.canAdd ? "Add a photo, a file or a folder with +." : "Files added here show up here."))
            }
        }
        .navigationTitle(model.folder(folderID)?.name ?? title)
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            if model.canAdd && model.isReady {
                ToolbarItem(placement: .primaryAction) {
                    Menu {
                        Button { naming = Naming(kind: .newFolder, start: "") } label: {
                            Label("New folder", systemImage: "folder.badge.plus")
                        }
                        Button { showingPhotos = true } label: { Label("Photo", systemImage: "photo") }
                        Button { importing = true } label: { Label("File", systemImage: "doc") }
                    } label: {
                        Label("Add", systemImage: "plus")
                    }
                }
            }
        }
        .photosPicker(isPresented: $showingPhotos, selection: $pickingPhotos, maxSelectionCount: 10, matching: .images)
        .onChange(of: pickingPhotos) { _, picked in
            guard !picked.isEmpty else { return }
            pickingPhotos = []
            let into = folderID
            Task {
                for item in picked {
                    guard let data = try? await item.loadTransferable(type: Data.self) else {
                        problem = "A photo couldn’t be read."
                        continue
                    }
                    if let why = await model.uploadPhoto(data, into: into) { problem = why }
                }
            }
        }
        .fileImporter(isPresented: $importing, allowedContentTypes: [.item], allowsMultipleSelection: true) { result in
            guard case .success(let urls) = result else { return }
            let into = folderID
            Task {
                for url in urls {
                    if let why = await model.uploadFile(at: url, into: into) { problem = why }
                }
            }
        }
        .quickLookPreview($preview)
        .alert(naming?.heading ?? "", isPresented: Binding(get: { naming != nil }, set: { if !$0 { naming = nil } })) {
            NameField(start: naming?.start ?? "") { name in
                guard let naming else { return }
                Task { await save(naming, name) }
            }
        }
        .sheet(item: $moving) { moving in
            MoveSheet(model: model, moving: moving) { target in
                Task { await move(moving, to: target) }
            }
        }
        .confirmationDialog(deleting?.heading ?? "", isPresented: Binding(get: { deleting != nil }, set: { if !$0 { deleting = nil } }),
                            titleVisibility: .visible) {
            Button("Delete", role: .destructive) {
                guard let deleting else { return }
                Task { await delete(deleting) }
            }
        } message: {
            Text(deleting?.message ?? "")
        }
        .alert("Not done", isPresented: Binding(get: { problem != nil }, set: { if !$0 { problem = nil } })) {
            Button("OK") { problem = nil }
        } message: {
            Text(problem ?? "")
        }
        .task { await model.load() }
        .refreshable { await model.load() }
        .onReceive(NotificationCenter.default.publisher(for: .liveBoardChanged)) { note in
            if note.object as? String == model.moduleID { Task { await model.load() } }
        }
        .onChange(of: model.listing?.folders.map(\.id)) { _, ids in
            // The open folder was deleted (here or by someone else): back to the top.
            if let folderID, let ids, !ids.contains(folderID) { self.folderID = nil }
        }
    }

    private func count(in folder: FileFolder) -> Int {
        model.folders(in: folder.id).count + model.files(in: folder.id).count
    }

    // MARK: Menus

    @ViewBuilder
    private func fileMenu(_ file: StoredFile) -> some View {
        if file.allowed.edit {
            Button { naming = Naming(kind: .file(file), start: file.name) } label: { Label("Rename", systemImage: "pencil") }
            Button { moving = Moving(kind: .file(file)) } label: { Label("Move", systemImage: "folder") }
        }
        if file.allowed.delete {
            Button(role: .destructive) { deleting = Deleting(kind: .file(file)) } label: { Label("Delete", systemImage: "trash") }
        }
    }

    @ViewBuilder
    private func folderMenu(_ folder: FileFolder) -> some View {
        if folder.allowed.edit {
            Button { naming = Naming(kind: .folder(folder), start: folder.name) } label: { Label("Rename", systemImage: "pencil") }
            Button { moving = Moving(kind: .folder(folder)) } label: { Label("Move", systemImage: "folder") }
        }
        if folder.allowed.delete {
            Button(role: .destructive) { deleting = Deleting(kind: .folder(folder)) } label: { Label("Delete", systemImage: "trash") }
        }
    }

    // MARK: Doing it

    private func open(_ file: StoredFile) async {
        opening = file.id
        defer { opening = nil }
        if let url = await model.open(file) { preview = url }
    }

    private func save(_ naming: Naming, _ name: String) async {
        let why: String? = switch naming.kind {
        case .newFolder: await model.makeFolder(name, in: folderID)
        case .file(let file): await model.rename(file: file, to: name)
        case .folder(let folder): await model.rename(folder: folder, to: name)
        }
        if let why { problem = why }
    }

    private func move(_ moving: Moving, to target: String?) async {
        let why: String? = switch moving.kind {
        case .file(let file): await model.move(file: file, to: target)
        case .folder(let folder): await model.move(folder: folder, to: target)
        }
        if let why { problem = why }
    }

    private func delete(_ deleting: Deleting) async {
        let why: String? = switch deleting.kind {
        case .file(let file): await model.delete(file: file)
        case .folder(let folder): await model.delete(folder: folder)
        }
        if let why { problem = why }
    }
}

// MARK: What's being named, moved or deleted

private enum Item {
    case file(StoredFile)
    case folder(FileFolder)

    var name: String {
        switch self {
        case .file(let file): file.name
        case .folder(let folder): folder.name
        }
    }
}

private struct Naming {
    enum Kind { case newFolder, file(StoredFile), folder(FileFolder) }
    let kind: Kind
    let start: String

    var heading: String {
        switch kind {
        case .newFolder: "New folder"
        case .file, .folder: "Rename"
        }
    }
}

struct Moving: Identifiable {
    fileprivate let kind: Item
    var id: String {
        switch kind {
        case .file(let file): file.id
        case .folder(let folder): folder.id
        }
    }
    var name: String { kind.name }
    /// Where it is now, and (for a folder) the folder itself, which it can't go into.
    var current: String? {
        switch kind {
        case .file(let file): file.folderId
        case .folder(let folder): folder.parentId
        }
    }
    var folderID: String? {
        if case .folder(let folder) = kind { return folder.id }
        return nil
    }
}

private struct Deleting {
    let kind: Item

    var heading: String { "Delete “\(kind.name)”?" }
    var message: String {
        switch kind {
        case .file: "It’s deleted for everyone in the group."
        case .folder: "It’s deleted for everyone in the group, with everything in it."
        }
    }
}

// MARK: Rows and sheets

private struct FolderRow: View {
    let folder: FileFolder
    let count: Int

    var body: some View {
        HStack {
            Label(folder.name, systemImage: "folder.fill")
            Spacer()
            Text(count == 1 ? "1 item" : "\(count) items").font(.subheadline).foregroundStyle(.secondary)
        }
    }
}

private struct FileRow: View {
    let file: StoredFile
    let opening: Bool

    var body: some View {
        HStack {
            Label {
                VStack(alignment: .leading, spacing: 2) {
                    Text(file.name).lineLimit(2)
                    Text([FilesModel.sizeText(file.size), file.uploadedBy?.name].compactMap { $0 }.joined(separator: " · "))
                        .font(.subheadline)
                        .foregroundStyle(.secondary)
                }
            } icon: {
                Image(systemName: Self.symbol(for: file._type))
            }
            Spacer()
            if opening { ProgressView() }
        }
        .accessibilityHint("Opens it")
    }

    static func symbol(for type: String) -> String {
        if type.hasPrefix("image/") { return "photo" }
        if type.hasPrefix("video/") { return "film" }
        if type.hasPrefix("audio/") { return "waveform" }
        if type == "application/pdf" { return "doc.richtext" }
        return "doc"
    }
}

/// The text box in the "New folder" and "Rename" alerts.
private struct NameField: View {
    let start: String
    let onSave: (String) -> Void
    @State private var name = ""

    var body: some View {
        TextField("Name", text: $name)
            .onAppear { name = start }
        Button("Cancel", role: .cancel) {}
        Button("Save") { onSave(name) }
    }
}

/// "Move ‘lease.pdf’ to": the top level, or a folder.
private struct MoveSheet: View {
    let model: FilesModel
    let moving: Moving
    let onPick: (String?) -> Void
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            List {
                row(nil, name: "Top level", depth: 0)
                ForEach(model.folderTree(leavingOut: moving.folderID), id: \.folder.id) { entry in
                    row(entry.folder.id, name: entry.folder.name, depth: entry.depth + 1)
                }
            }
            .navigationTitle("Move “\(moving.name)”")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
            }
        }
    }

    private func row(_ id: String?, name: String, depth: Int) -> some View {
        Button {
            dismiss()
            if id != moving.current { onPick(id) }
        } label: {
            HStack {
                Label(name, systemImage: id == nil ? "tray.full" : "folder")
                    .padding(.leading, CGFloat(depth) * 16)
                Spacer()
                if id == moving.current { Image(systemName: "checkmark").foregroundStyle(.tint) }
            }
        }
        .foregroundStyle(.primary)
    }
}
