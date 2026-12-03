import Foundation
import Testing
@testable import ThreeDen

struct AppConfigTests {
    @Test func theBuildWritesItsTime() throws {
        // Built just before these tests ran, not some other date.
        let builtAt = try #require(AppConfig.builtAt)
        #expect(builtAt < .now)
        #expect(builtAt > .now.addingTimeInterval(-24 * 60 * 60))
    }

    @Test func hasAVersionAndABuildNumber() {
        #expect(AppConfig.version != "?")
        #expect(Int(AppConfig.build) != nil)
    }

    /// Apple refuses an iPad app that only works upright.
    @Test func isForIPhoneOnly() {
        let families = Bundle.main.object(forInfoDictionaryKey: "UIDeviceFamily") as? [Int]
        #expect(families == [1])
    }

    @Test func saysItsEncryptionIsExempt() {
        let answer = Bundle.main.object(forInfoDictionaryKey: "ITSAppUsesNonExemptEncryption") as? Bool
        #expect(answer == false)
    }
}
