import Foundation
import UniformTypeIdentifiers

enum ShareInbox {
    static let maxBytes = 200 * 1024 * 1024
    static let typeKeys: Set<URLResourceKey> = [.isRegularFileKey, .isSymbolicLinkKey, .fileSizeKey]
    static let office = ["org.openxmlformats.wordprocessingml.document", "org.openxmlformats.spreadsheetml.sheet",
                         "org.openxmlformats.presentationml.presentation"].compactMap { UTType($0) }

    enum ImportError: Error {
        case unsupportedFile
        case cannotOpenInbox
        case invalidSize
    }

    static func supports(_ type: UTType) -> Bool {
        type.conforms(to: .image) || type.conforms(to: .pdf) || type.conforms(to: .html)
            || office.contains(where: type.conforms(to:))
    }

    /// An app can offer a document with an HTML copy of its text beside it: the document comes first.
    static func offered(by provider: NSItemProvider) -> UTType? {
        let types = provider.registeredTypeIdentifiers.compactMap { UTType($0) }.filter(supports)
        return types.first { !$0.conforms(to: .html) } ?? types.first
    }

    static func save(_ provider: NSItemProvider, to inbox: URL, completion: @escaping (Result<Void, Error>) -> Void) {
        if let type = offered(by: provider) {
            // The URL is borrowed for the duration of the callback.
            provider.loadFileRepresentation(forTypeIdentifier: type.identifier) { url, error in
                completion(Result {
                    guard let url else { throw error ?? ImportError.unsupportedFile }
                    try save(url, type: type, suggestedName: provider.suggestedName, inbox: inbox)
                })
            }
        } else if provider.hasItemConformingToTypeIdentifier(UTType.fileURL.identifier) {
            provider.loadItem(forTypeIdentifier: UTType.fileURL.identifier, options: nil) { item, error in
                completion(Result {
                    guard let url = item as? URL else { throw error ?? ImportError.unsupportedFile }
                    try save(url, type: nil, suggestedName: nil, inbox: inbox)
                })
            }
        } else {
            completion(.failure(ImportError.unsupportedFile))
        }
    }

    private static func save(_ source: URL, type: UTType?, suggestedName: String?, inbox: URL) throws {
        let manager = FileManager.default
        guard source.isFileURL else { throw ImportError.unsupportedFile }
        let access = source.startAccessingSecurityScopedResource()
        defer { if access { source.stopAccessingSecurityScopedResource() } }

        var coordinationError: NSError?
        var result: Result<Void, Error>?
        NSFileCoordinator().coordinate(readingItemAt: source, options: .withoutChanges,
                                       error: &coordinationError) { file in
            result = Result { try stage(file, type: type, suggestedName: suggestedName, inbox: inbox, manager: manager) }
        }
        if let coordinationError { throw coordinationError }
        guard let result else { throw ImportError.cannotOpenInbox }
        try result.get()
    }

    private static func stage(_ source: URL, type: UTType?, suggestedName: String?, inbox: URL, manager: FileManager) throws {
        let suffixType = UTType(filenameExtension: source.pathExtension)
        guard let kind = type ?? suffixType, supports(kind),
              let suffix = (kind == .image ? suffixType : kind)?.preferredFilenameExtension else {
            throw ImportError.unsupportedFile
        }
        let values = try source.resourceValues(forKeys: typeKeys)
        guard values.isRegularFile == true, values.isSymbolicLink == false,
              let size = values.fileSize, size > 0, size <= maxBytes else {
            throw ImportError.invalidSize
        }

        var inbox = inbox
        try manager.createDirectory(at: inbox, withIntermediateDirectories: true)
        var excluded = URLResourceValues()
        excluded.isExcludedFromBackup = true
        try inbox.setResourceValues(excluded)

        let key = UUID().uuidString.lowercased()
        let staged = inbox.appendingPathComponent(".\(key)", isDirectory: true)
        try manager.createDirectory(at: staged, withIntermediateDirectories: false)
        defer { try? manager.removeItem(at: staged) }

        let label = URL(fileURLWithPath: suggestedName ?? source.lastPathComponent).lastPathComponent
        let stem = String((label as NSString).deletingPathExtension.prefix(50))
        let filename = stem.isEmpty || stem.hasPrefix(".") ? "Document" : stem
        let target = staged.appendingPathComponent(filename).appendingPathExtension(suffix)
        try manager.copyItem(at: source, to: target)
        guard try target.resourceValues(forKeys: [.fileSizeKey]).fileSize == size else {
            throw ImportError.invalidSize
        }
        // The app only sees the completed directory after this same-volume rename.
        try manager.moveItem(at: staged, to: inbox.appendingPathComponent(key, isDirectory: true))
    }
}
