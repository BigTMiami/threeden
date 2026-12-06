import Foundation
import Testing
@testable import ThreeDen

/// Live updates (Cycle 10): reading the server's messages, and where to connect.
@MainActor
struct LiveTests {
    @Test func readsTheServersMessages() {
        typealias M = LiveConnection.Message
        #expect(M(#"{"t":"hello"}"#) == .hello)
        #expect(M(#"{"t":"bye"}"#) == .bye)
        #expect(M(#"{"t":"bell"}"#) == .change(.bell))
        #expect(M(#"{"t":"space","space":"s1"}"#) == .change(.space("s1")))
        #expect(M(#"{"t":"event","event":"e1","space":"s1"}"#) == .change(.event(id: "e1", space: "s1")))
    }

    @Test func ignoresWhatItDoesntKnow() {
        typealias M = LiveConnection.Message
        #expect(M(#"{"t":"something new"}"#) == nil)
        #expect(M(#"{"t":"event"}"#) == nil)  // no ids
        #expect(M("not json") == nil)
    }

    @Test func connectsOverTheSameKindOfConnection() {
        #expect(LiveConnection.url(for: URL(string: "https://testing.threeden.com")!).absoluteString
            == "wss://testing.threeden.com/api/v1/live")
        #expect(LiveConnection.url(for: URL(string: "http://localhost:8080")!).absoluteString
            == "ws://localhost:8080/api/v1/live")
    }
}
