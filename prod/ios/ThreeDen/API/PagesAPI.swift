import Foundation

// A group's page (Cycle 12; docs/dev_plan_3.md): its tabs and modules. The
// app shows it; changing it stays on the website for now.
typealias GroupPage = Components.Schemas.PageOut
typealias PageModule = Components.Schemas.ModuleOut
typealias PageTab = Components.Schemas.Tab

extension EventsAPI {
    /// The group's page (members only).
    func page(of spaceID: String) async throws(APIError) -> GroupPage {
        try await call { try await client.groupPage(path: .init(spaceId: spaceID)).ok.body.json }
    }
}
