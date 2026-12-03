import Foundation

enum AppConfig {
    /// The server address, from API_BASE_URL in Config/*.xcconfig (via Info.plist).
    static let apiBaseURL: URL = {
        guard
            let value = Bundle.main.object(forInfoDictionaryKey: "APIBaseURL") as? String,
            let url = URL(string: value), url.scheme != nil, url.host() != nil
        else {
            fatalError("APIBaseURL is missing or invalid in Info.plist; check Config/*.xcconfig")
        }
        return url
    }()

    /// "0.4.1": prod/shared/version.json, via MARKETING_VERSION (`make ios`).
    static let version = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "?"

    /// "2": which upload of this version it is. Xcode sets it when uploading to
    /// TestFlight; a copy run from Xcode is always 1.
    static let build = Bundle.main.object(forInfoDictionaryKey: "CFBundleVersion") as? String ?? "?"

    /// When this copy of the app was built, so two builds of the same version
    /// can be told apart. Every build writes BuiltAt.txt (project.yml).
    static let builtAt: Date? = {
        guard
            let url = Bundle.main.url(forResource: "BuiltAt", withExtension: "txt"),
            let text = try? String(contentsOf: url, encoding: .utf8)
        else { return nil }
        return try? Date(text.trimmingCharacters(in: .whitespacesAndNewlines), strategy: .iso8601)
    }()

    /// "3den 0.4.1 · built Nov 26, 2026 at 12:40 PM"
    static var versionText: String {
        guard let builtAt else { return "3den \(version)" }
        return "3den \(version) · built \(builtAt.formatted(date: .abbreviated, time: .shortened))"
    }
}
