import PhotosUI
import SwiftUI

/// Edit profile (Cycle 19): your photo, name, username, a line about you,
/// and the color behind your initials. Saved on the server, so everyone
/// sees the change, on the website too.
///
///     (photo)  Choose a photo · Remove photo
///     Name      [Leo Lopez        ]
///     Username  [leo              ]
///     About you [Bikes everywhere.]  17/300
///     Color     ● ● ● ● ● ● ● ● ● ●
///                                   [Save]
struct EditProfileView: View {
    let session: SessionModel
    let account: Account

    @Environment(\.profilePhotos) private var photos
    @Environment(\.dismiss) private var dismiss
    @State private var draft: ProfileDraft
    @State private var picked: PhotosPickerItem?
    @State private var saving = false
    @State private var problem: String?

    init(session: SessionModel, account: Account) {
        self.session = session
        self.account = account
        _draft = State(initialValue: ProfileDraft(account: account))
    }

    var body: some View {
        Form {
            Section {
                HStack(spacing: 16) {
                    preview
                    VStack(alignment: .leading, spacing: 8) {
                        let label = draft.hasPhoto ? "Choose another photo" : "Choose a photo"
                        PhotosPicker(selection: $picked, matching: .images) { Text(label) }
                        if draft.hasPhoto {
                            Button("Remove photo", role: .destructive) { draft.removePhoto() }
                        }
                    }
                    .buttonStyle(.borderless)
                }
                .padding(.vertical, 4)
            } footer: {
                Text("Everyone in your groups sees your photo next to your name.")
            }

            Section("Name") {
                TextField("Your name", text: $draft.name)
                    .textContentType(.name)
            }
            Section {
                TextField("username", text: $draft.username)
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled()
                    .onChange(of: draft.username) { _, new in
                        let cleaned = new.lowercased().replacingOccurrences(of: "@", with: "")
                        if cleaned != new { draft.username = cleaned }
                    }
            } header: {
                Text("Username")
            } footer: {
                Text("People mention you with @\(draft.username.isEmpty ? "username" : draft.username).")
            }
            Section {
                TextField("A line about you, shown to people in your groups", text: $draft.bio, axis: .vertical)
                    .lineLimit(2...5)
            } header: {
                Text("About you")
            } footer: {
                Text("\(draft.bio.count)/\(AccountRules.maxBioLength)")
                    .foregroundStyle(draft.bio.count > AccountRules.maxBioLength ? .red : .secondary)
            }
            Section {
                colors
            } header: {
                Text("Color")
            } footer: {
                Text(draft.hasPhoto ? "Shows behind your photo while it loads." : "The color behind your initials.")
            }

            if let problem {
                Section { Text(problem).foregroundStyle(.red) }
            }
        }
        .navigationTitle("Edit profile")
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .confirmationAction) {
                if saving {
                    ProgressView()
                } else {
                    Button("Save") { Task { await save() } }
                        .disabled(!draft.changed(from: account))
                }
            }
        }
        .disabled(saving)
        .onChange(of: picked) { _, item in
            guard let item else { return }
            Task { await choose(item) }
        }
    }

    /// Your face as it will look: the new photo, the current one, or initials.
    @ViewBuilder private var preview: some View {
        if let data = draft.newPhoto, let image = UIImage(data: data) {
            Image(uiImage: image).resizable().scaledToFill()
                .frame(width: 72, height: 72).clipShape(Circle())
        } else {
            PersonFace(id: account.id.uuidString, name: draft.name.isEmpty ? account.name : draft.name,
                       photoID: draft.keepsPhoto ? account.photoKey : nil, color: draft.color, size: 72)
        }
    }

    private var colors: some View {
        LazyVGrid(columns: Array(repeating: GridItem(.flexible()), count: 5), spacing: 12) {
            ForEach(PersonFace.colorChoices, id: \.self) { hex in
                let chosen = draft.color?.uppercased() == hex
                Button {
                    draft.color = hex
                } label: {
                    Circle()
                        .fill(PersonFace.fill(color: hex, id: ""))
                        .frame(width: 34, height: 34)
                        .overlay(Circle().stroke(Color.primary, lineWidth: chosen ? 3 : 0).padding(-4))
                }
                .buttonStyle(.plain)
                .accessibilityLabel("Color \(hex)")
                .accessibilityAddTraits(chosen ? .isSelected : [])
            }
        }
        .padding(.vertical, 6)
    }

    private func choose(_ item: PhotosPickerItem) async {
        defer { picked = nil }
        guard let data = try? await item.loadTransferable(type: Data.self), let square = ProfilePhotos.square(data) else {
            problem = "That photo couldn’t be read."
            return
        }
        problem = nil
        draft.newPhoto = square
    }

    private func save() async {
        if let check = draft.problem {
            problem = check
            return
        }
        saving = true
        defer { saving = false }
        var photoID: UUID?
        if let jpeg = draft.newPhoto {
            guard let photos else { problem = "Photos can’t be sent from here."; return }
            do {
                photoID = try await photos.upload(jpeg)
            } catch let failure as ProfilePhotoError {
                problem = failure.message
                return
            } catch {
                problem = "The photo couldn’t be sent. Try again."
                return
            }
        }
        do {
            try await session.saveProfile(draft.changes(from: account, uploadedPhoto: photoID))
            dismiss()
        } catch {
            problem = error.localizedDescription
        }
    }
}

/// What Edit profile has so far (no state of its own; tested on its own).
struct ProfileDraft: Equatable {
    var name: String
    var username: String
    var bio: String
    var color: String?
    /// A new photo, cut square (ProfilePhotos.square), not yet uploaded.
    var newPhoto: Data?
    /// The current photo is to be removed.
    var photoRemoved = false
    private let hadPhoto: Bool

    init(account: Account) {
        name = account.name
        username = account.username
        bio = account.bio ?? ""
        color = account.color
        hadPhoto = account.photoId != nil
    }

    /// The photo already saved stays (nothing new, not removed).
    var keepsPhoto: Bool { hadPhoto && !photoRemoved && newPhoto == nil }
    var hasPhoto: Bool { newPhoto != nil || keepsPhoto }

    mutating func removePhoto() {
        newPhoto = nil
        photoRemoved = true
    }

    private var trimmedName: String { name.split(whereSeparator: \.isWhitespace).joined(separator: " ") }
    private var trimmedBio: String { bio.trimmingCharacters(in: .whitespacesAndNewlines) }

    /// What's wrong, checked before sending (the server checks too).
    var problem: String? {
        if let problem = AccountRules.nameProblem(trimmedName) { return "Name: \(problem)" }
        if let problem = AccountRules.usernameProblem(username) { return "Username: \(problem)" }
        if trimmedBio.count > AccountRules.maxBioLength {
            return "About you: Use at most \(AccountRules.maxBioLength) characters."
        }
        return nil
    }

    func changed(from account: Account) -> Bool {
        !changes(from: account, uploadedPhoto: newPhoto == nil ? nil : UUID()).isEmpty
    }

    /// Only what's different from `account`. `uploadedPhoto` is the new
    /// photo's id, once it's uploaded.
    func changes(from account: Account, uploadedPhoto: UUID?) -> ProfileChanges {
        var changes = ProfileChanges()
        if trimmedName != account.name { changes.name = trimmedName }
        if username != account.username { changes.username = username }
        if trimmedBio != (account.bio ?? "") { changes.bio = trimmedBio }
        if color != account.color { changes.color = .some(color) }
        if let uploadedPhoto {
            changes.photoId = .some(uploadedPhoto)
        } else if photoRemoved && hadPhoto {
            changes.photoId = .some(nil)
        }
        return changes
    }
}
