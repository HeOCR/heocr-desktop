import Foundation
import UniformTypeIdentifiers

@main
struct ShareInboxSmoke {
    static func main() async throws {
        let image = URL(fileURLWithPath: CommandLine.arguments[1])
        let pdf = URL(fileURLWithPath: CommandLine.arguments[2])
        let inbox = URL(fileURLWithPath: CommandLine.arguments[3])
        let imageProvider = NSItemProvider()
        imageProvider.suggestedName = "garden-photo.png"
        imageProvider.registerFileRepresentation(forTypeIdentifier: UTType.png.identifier,
                                                  fileOptions: [], visibility: .all) { handler in
            handler(image, false, nil)
            return nil
        }
        let fileProvider = NSItemProvider()
        fileProvider.registerItem(forTypeIdentifier: UTType.fileURL.identifier) { handler, _, _ in
            handler?(pdf as NSURL, nil)
        }
        try await save(imageProvider, to: inbox)
        print("HEOCR_IOS_IMAGE_PROVIDER_OK")
        try await save(fileProvider, to: inbox)

        let folders = try FileManager.default.contentsOfDirectory(at: inbox, includingPropertiesForKeys: nil)
        precondition(folders.count == 2 && folders.allSatisfy { UUID(uuidString: $0.lastPathComponent) != nil })
        let files = try folders.flatMap {
            try FileManager.default.contentsOfDirectory(at: $0, includingPropertiesForKeys: nil)
        }
        let expected = [image, pdf]
        for source in expected {
            let result = files.filter { $0.pathExtension == source.pathExtension }
            precondition(result.count == 1)
            let received = try Data(contentsOf: result[0])
            precondition(received == (try? Data(contentsOf: source)))
        }
        print("HEOCR_IOS_SHARE_PROVIDERS_OK")
    }

    static func save(_ provider: NSItemProvider, to inbox: URL) async throws {
        try await withCheckedThrowingContinuation { continuation in
            ShareInbox.save(provider, to: inbox) { continuation.resume(with: $0) }
        }
    }
}
