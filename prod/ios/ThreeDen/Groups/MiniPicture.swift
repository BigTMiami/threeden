import SwiftUI

/// Small pictures for lists that show more than one group (Cycle 18): Home,
/// the Messages list, and the notifications.
///
///     ┌────┐
///     │ 🏀 │   a task or a chat: the group's small picture
///     └────┘
///     ┌────┐
///     │ 📷 │   an event with a cover: its own picture, with the group's
///     └──◉─┘   on the corner
///
/// A group's small picture comes from its cover: the small square cut from
/// the photo (or the photo itself, for covers from before Cycle 18), the
/// ready-made design, or, with no cover, its initials on a colored square.
/// Your own items (My calendar, My list) show your photo, or your initials
/// (Cycle 19).
///
/// MainTabs puts `GroupPictures` in the environment; without it (previews,
/// tests) nothing is drawn.
struct MiniPicture: View {
    /// The group the item is from; nil for your own list.
    let space: SpaceBrief?
    /// The event's cover, for an event.
    var eventCover: EventCover?
    var size: CGFloat = 32

    @Environment(\.groupPictures) private var pictures

    var body: some View {
        if let pictures {
            let art = Self.art(space: space, cover: space.flatMap { pictures.cover(of: $0.id) }, myName: pictures.myName,
                               myPhotoID: pictures.myPhotoID)
            Group {
                if let eventPhoto = Self.eventPhoto(eventCover) {
                    Photo(image: pictures.covers.image(eventPhoto))
                        .frame(width: size, height: size)
                        .clipShape(RoundedRectangle(cornerRadius: size * 0.22))
                        .overlay(alignment: .bottomTrailing) {
                            let badge = size * 0.45
                            ArtFill(art: art, covers: pictures.covers, fontSize: badge * 0.42)
                                .frame(width: badge, height: badge)
                                .clipShape(Circle())
                                .overlay(Circle().stroke(.white, lineWidth: 1.5))
                                .offset(x: badge * 0.3, y: badge * 0.3)
                        }
                } else {
                    ArtFill(art: art, covers: pictures.covers, fontSize: size * 0.38)
                        .frame(width: size, height: size)
                        .clipShape(RoundedRectangle(cornerRadius: size * 0.22))
                }
            }
            .accessibilityHidden(true)
        }
    }

    // MARK: What it shows (no state; tested on its own)

    /// What a group's small picture shows.
    enum Art: Equatable {
        /// A picture, by its file id.
        case photo(String)
        /// One of the ready-made designs.
        case design(String)
        /// Initials, and which of the colors.
        case initials(String, color: Int)
        /// Your profile photo, by its id (Cycle 19).
        case profilePhoto(String)
    }

    /// The small square, else the photo, else the design, else initials.
    /// Your own space (or none) shows your photo, or your initials.
    nonisolated static func art(space: SpaceBrief?, cover: Cover?, myName: String, myPhotoID: String? = nil) -> Art {
        guard let space, space.kind != .personal else {
            if let myPhotoID { return .profilePhoto(myPhotoID) }
            return .initials(initials(myName), color: 0)
        }
        if let cover, cover.kind == .photo, let id = cover.smallFileId ?? cover.fileId {
            return .photo(id)
        }
        if let cover, cover.kind == .preset, let preset = cover.preset, CoverModel.design(preset) != nil {
            return .design(preset)
        }
        return .initials(initials(space.name), color: colorIndex(space.id))
    }

    /// An event's own picture: its small square, else its photo; nil with no cover.
    nonisolated static func eventPhoto(_ cover: EventCover?) -> String? {
        guard let cover, cover.kind == .photo else { return nil }
        return cover.smallFileId ?? cover.fileId
    }

    /// "Endless Tigers" → "ET", "PBallers" → "PB".
    nonisolated static func initials(_ name: String) -> String {
        let words = name.split(whereSeparator: { !$0.isLetter && !$0.isNumber })
        let letters = words.count >= 2 ? words.prefix(2).compactMap(\.first).map(String.init).joined()
                                       : String((words.first ?? "").prefix(2))
        return letters.isEmpty ? "?" : letters.uppercased()
    }

    /// The same color for a group every time (from its id), and the same
    /// one the website picks (web/js/ui/mini-picture.js, colorFor): the sum
    /// of the id's characters, lowercase, picks one of the colors.
    nonisolated static func colorIndex(_ id: String) -> Int {
        id.lowercased().unicodeScalars.reduce(0) { $0 + Int($1.value) } % colors.count
    }

    /// The website's accent colors (web/js/groups/appearance.js, ACCENTS),
    /// without its near-black.
    nonisolated static let colors: [Color] = [
        Color(red: 0x33 / 255, green: 0x66 / 255, blue: 0xCC / 255),  // #3366cc
        Color(red: 0x14 / 255, green: 0x86 / 255, blue: 0x6D / 255),  // #14866d
        Color(red: 0x7B / 255, green: 0x3F / 255, blue: 0xA0 / 255),  // #7b3fa0
        Color(red: 0xAC / 255, green: 0x66 / 255, blue: 0x00 / 255),  // #ac6600
        Color(red: 0xB3 / 255, green: 0x24 / 255, blue: 0x24 / 255),  // #b32424
        Color(red: 0x2F / 255, green: 0x5D / 255, blue: 0x8A / 255),  // #2f5d8a
        Color(red: 0xC2 / 255, green: 0x18 / 255, blue: 0x5B / 255),  // #c2185b
    ]
}

/// What lists need to draw small pictures: each group's cover, the photos,
/// and your name (for your own items). MainTabs makes it from the groups.
struct GroupPictures {
    let covers: CoverModel
    /// Each group's cover, by its id (lowercase).
    let coverByID: [String: Cover]
    let myName: String
    /// Your profile photo's id, if you have one (Cycle 19).
    var myPhotoID: String?

    func cover(of spaceID: String) -> Cover? { coverByID[spaceID.lowercased()] }
}

extension EnvironmentValues {
    @Entry var groupPictures: GroupPictures?
}

/// A group's small picture, filling its frame.
private struct ArtFill: View {
    let art: MiniPicture.Art
    let covers: CoverModel
    let fontSize: CGFloat
    @Environment(\.profilePhotos) private var photos

    var body: some View {
        switch art {
        case .photo(let id):
            Photo(image: covers.image(id))
        case .profilePhoto(let id):
            Photo(image: photos?.image(id))
        case .design(let id):
            if let design = CoverModel.design(id) {
                DesignFill(design: design)
            }
        case .initials(let letters, let color):
            Text(letters)
                .font(.system(size: fontSize, weight: .bold))
                .minimumScaleFactor(0.5)
                .foregroundStyle(.white)
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .background(MiniPicture.colors[color % MiniPicture.colors.count])
        }
    }
}

/// A downloaded picture, or gray while it downloads.
private struct Photo: View {
    let image: UIImage?

    var body: some View {
        if let image {
            Image(uiImage: image).resizable().scaledToFill()
        } else {
            Rectangle().fill(.quaternary)
        }
    }
}
