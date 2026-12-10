import PhotosUI
import SwiftUI

/// The cover across the top of a group's screen (Cycle 17). Nothing when
/// the group has no cover.
struct CoverBanner: View {
    let cover: Cover?
    let covers: CoverModel

    var body: some View {
        if let cover, cover.kind != CoverKind.none {
            CoverFill(cover: cover, covers: covers)
                .frame(height: cover.height == .tall ? 180 : 110)
                .frame(maxWidth: .infinity)
                .clipped()
                .accessibilityHidden(true)
        }
    }
}

/// An event's cover across the top of its screen (Cycle 18), framed as on
/// the website: `x` and `y` (0–100) pick which part shows, `zoom` how far
/// it's zoomed in.
struct EventCoverBanner: View {
    let cover: EventCover
    let covers: CoverModel
    var height: CGFloat = 180

    var body: some View {
        GeometryReader { frame in
            if let id = cover.fileId, let image = covers.image(id) {
                let box = frame.size
                let scale = max(box.width / max(image.size.width, 1), box.height / max(image.size.height, 1))
                    * max(1, cover.zoom ?? 1)
                let drawn = CGSize(width: image.size.width * scale, height: image.size.height * scale)
                Image(uiImage: image)
                    .resizable()
                    .frame(width: drawn.width, height: drawn.height)
                    .offset(x: -(drawn.width - box.width) * (cover.x ?? 50) / 100,
                            y: -(drawn.height - box.height) * (cover.y ?? 50) / 100)
            } else {
                Rectangle().fill(.quaternary)  // while it downloads
            }
        }
        .frame(height: height)
        .frame(maxWidth: .infinity)
        .clipped()
        .accessibilityHidden(true)
    }
}

/// A group's small picture in the Groups list: its cover, or its initials.
struct CoverThumb: View {
    let name: String
    let cover: Cover?
    let covers: CoverModel
    var size: CGFloat = 40

    var body: some View {
        Group {
            if let cover, cover.kind != CoverKind.none {
                CoverFill(cover: cover, covers: covers)
            } else {
                Text(String(name.prefix(2)).uppercased())
                    .font(.headline)
                    .foregroundStyle(.white)
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
                    .background(Color.threeDenAccent)
            }
        }
        .frame(width: size, height: size)
        .clipShape(RoundedRectangle(cornerRadius: 8))
        .accessibilityHidden(true)
    }
}

/// The photo or design itself, filling whatever frame it's given.
private struct CoverFill: View {
    let cover: Cover
    let covers: CoverModel

    var body: some View {
        if cover.kind == .photo {
            if let photo = covers.photo(for: cover) {
                Image(uiImage: photo).resizable().scaledToFill()
            } else {
                Rectangle().fill(.quaternary)  // while it downloads
            }
        } else if let design = CoverModel.design(cover.preset) {
            DesignFill(design: design)
        } else {
            Rectangle().fill(.quaternary)
        }
    }
}

struct DesignFill: View {
    let design: CoverModel.Design

    var body: some View {
        LinearGradient(colors: design.colors, startPoint: design.start, endPoint: design.end)
    }
}

/// A group's screen → Change cover: a photo, a ready-made design, or none.
/// Only offered to people who can change it.
struct CoverSheet: View {
    let space: Space
    let current: Cover?
    let covers: CoverModel
    /// The group, with its new cover.
    let onChanged: (Space) -> Void

    @Environment(\.dismiss) private var dismiss
    @State private var picked: PhotosPickerItem?
    @State private var working = false
    @State private var error: String?

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    PhotosPicker(selection: $picked, matching: .images) {
                        Label("Choose a photo", systemImage: "photo")
                    }
                } footer: {
                    Text("It goes across the top of the group’s page, on the website and in the app.")
                }
                Section("Or a design") {
                    LazyVGrid(columns: [GridItem(.adaptive(minimum: 88), spacing: 10)], spacing: 10) {
                        ForEach(CoverModel.designs) { design in
                            Button {
                                Task {
                                    working = true
                                    await finish(covers.setDesign(design.id, in: space.id, height: height))
                                }
                            } label: {
                                VStack(spacing: 4) {
                                    DesignFill(design: design)
                                        .frame(height: 44)
                                        .clipShape(RoundedRectangle(cornerRadius: 6))
                                        .overlay {
                                            if current?.kind == .preset && current?.preset == design.id {
                                                RoundedRectangle(cornerRadius: 6).stroke(Color.accentColor, lineWidth: 3)
                                            }
                                        }
                                    Text(design.label).font(.caption).foregroundStyle(.primary)
                                }
                            }
                            .buttonStyle(.plain)
                            .accessibilityLabel(design.label)
                        }
                    }
                    .padding(.vertical, 4)
                }
                if current?.kind != nil && current?.kind != CoverKind.none {
                    Section {
                        Button("No cover", role: .destructive) {
                            Task {
                                working = true
                                await finish(covers.setDesign(nil, in: space.id))
                            }
                        }
                    }
                }
                if let error {
                    Section { Text(error).foregroundStyle(.red) }
                }
            }
            .navigationTitle("Cover")
            .navigationBarTitleDisplayMode(.inline)
            .disabled(working)
            .overlay { if working { ProgressView("Saving…") } }
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
            }
            .onChange(of: picked) { _, item in
                guard let item else { return }
                Task {
                    working = true
                    guard let data = try? await item.loadTransferable(type: Data.self) else {
                        working = false
                        error = "That photo couldn’t be read."
                        return
                    }
                    await finish(covers.setPhoto(data, in: space.id, height: height))
                }
            }
        }
    }

    /// Keep the banner's height when changing what's in it.
    private var height: Components.Schemas.CoverHeight { current?.height ?? .short }

    private func finish(_ result: Result<Space, CoverError>) async {
        working = false
        switch result {
        case .success(let space):
            onChanged(space)
            dismiss()
        case .failure(let failure):
            error = failure.message
        }
    }
}
