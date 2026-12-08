import Foundation

/// Live updates (Cycle 10): while the app is open, one connection to the
/// server (a WebSocket to /api/v1/live), on which the server says what
/// changed, the moment it changes. The app then asks for that thing through
/// the usual API, which checks permission again.
///
///     {"t":"event","event":…,"space":…}   an event, its answers, hosts or guests
///     {"t":"space","space":…}             a group, its members or join requests
///     {"t":"bell"}                        your notifications
///     {"t":"tasks","list":…,"space":…}    a task list (space: null for your own)
///     {"t":"page","space":…}              a group's page: its tabs, modules or Documents
///     {"t":"board","space":…,"module":…}  a Board: a post, comment or like (also "forum",
///                                          and "files": a file or folder, Cycle 15)
///     {"t":"chat","conversation":…}        a conversation: a message, an edit, a reaction,
///                                          a rename, someone leaving, or your own "read" (Cycle 14)
///     {"t":"chats"}                       you blocked or unblocked someone: your conversations
///     {"t":"bye"}                         this sign-in was signed out
///
/// It closes when the app goes to the background and opens again when it
/// comes back. If it drops, it tries again after 1, 2, 5 and 10 seconds, then
/// every 30 seconds; once it's back, everything is loaded again once
/// (`.reconnected`), for whatever happened meanwhile.
@MainActor
final class LiveConnection {
    enum Change: Equatable {
        case event(id: String, space: String)
        case space(String)
        /// A task list changed: its id, and its group (nil for your own list).
        case tasks(list: String, space: String?)
        /// A group's page changed (Cycle 12).
        case page(String)
        /// A Board or Forum changed: its group and module (Cycle 13).
        case board(space: String, module: String)
        /// A conversation changed (Cycle 14).
        case chat(String)
        /// Your list of conversations changed (you blocked or unblocked someone).
        case chats
        case bell
        /// Connected again after a drop: load everything once.
        case reconnected
    }

    /// What the server sends, read from its JSON. Nil for anything else.
    enum Message: Equatable {
        case hello
        case change(Change)
        case bye

        init?(_ text: String) {
            guard let object = try? JSONSerialization.jsonObject(with: Data(text.utf8)) as? [String: Any],
                  let kind = object["t"] as? String
            else { return nil }
            switch kind {
            case "hello": self = .hello
            case "bye": self = .bye
            case "bell": self = .change(.bell)
            case "tasks":
                guard let list = object["list"] as? String else { return nil }
                self = .change(.tasks(list: list, space: object["space"] as? String))
            case "space":
                guard let space = object["space"] as? String else { return nil }
                self = .change(.space(space))
            case "page":
                guard let space = object["space"] as? String else { return nil }
                self = .change(.page(space))
            case "board", "forum", "files":
                guard let space = object["space"] as? String, let module = object["module"] as? String else { return nil }
                self = .change(.board(space: space, module: module))
            case "chat":
                guard let conversation = object["conversation"] as? String else { return nil }
                self = .change(.chat(conversation))
            case "chats": self = .change(.chats)
            case "event":
                guard let id = object["event"] as? String, let space = object["space"] as? String else { return nil }
                self = .change(.event(id: id, space: space))
            default: return nil
            }
        }
    }

    static let retryAfter: [Duration] = [.seconds(1), .seconds(2), .seconds(5), .seconds(10), .seconds(30)]

    private let api: APIClient
    private let onChange: @MainActor (Change) -> Void
    private let onSignedOut: @MainActor () -> Void
    private var loop: Task<Void, Never>?
    private var socket: URLSessionWebSocketTask?
    private var tries = 0
    private var connectedBefore = false

    init(
        api: APIClient,
        onChange: @escaping @MainActor (Change) -> Void,
        onSignedOut: @escaping @MainActor () -> Void
    ) {
        self.api = api
        self.onChange = onChange
        self.onSignedOut = onSignedOut
    }

    /// The app is in front: connect (once).
    func start() {
        guard loop == nil else { return }
        tries = 0
        loop = Task { await run() }
    }

    /// The app went to the background, or you signed out.
    func stop() {
        loop?.cancel()
        loop = nil
        socket?.cancel(with: .goingAway, reason: nil)
        socket = nil
    }

    /// Where to connect: the API's address with ws:// or wss://.
    static func url(for base: URL) -> URL {
        var parts = URLComponents(url: base.appending(path: "api/v1/live"), resolvingAgainstBaseURL: false)!
        parts.scheme = parts.scheme == "https" ? "wss" : "ws"
        return parts.url!
    }

    private func run() async {
        while !Task.isCancelled {
            guard let token = api.tokens.token else { return }
            var request = URLRequest(url: Self.url(for: api.baseURL))
            request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
            let socket = URLSession.shared.webSocketTask(with: request)
            self.socket = socket
            socket.resume()
            do {
                while !Task.isCancelled {
                    let received = try await socket.receive()
                    guard case .string(let text) = received, let message = Message(text) else { continue }
                    switch message {
                    case .hello:
                        tries = 0
                        if connectedBefore { onChange(.reconnected) }
                        connectedBefore = true
                    case .change(let change):
                        onChange(change)
                    case .bye:
                        socket.cancel(with: .normalClosure, reason: nil)
                        self.socket = nil
                        loop = nil
                        onSignedOut()
                        return
                    }
                }
            } catch {
                // Dropped (no network, the server restarting): try again below.
            }
            socket.cancel(with: .goingAway, reason: nil)
            if Task.isCancelled { return }
            let wait = Self.retryAfter[min(tries, Self.retryAfter.count - 1)]
            tries += 1
            try? await Task.sleep(for: wait)
        }
    }
}

extension Notification.Name {
    /// A live message said this event changed (`object` is its id): an open
    /// event page refreshes.
    static let liveEventChanged = Notification.Name("ThreeDen.liveEventChanged")
    /// A live message said this group (or one of its events) changed
    /// (`object` is its id): an open list of its events reloads.
    static let liveSpaceChanged = Notification.Name("ThreeDen.liveSpaceChanged")
}
