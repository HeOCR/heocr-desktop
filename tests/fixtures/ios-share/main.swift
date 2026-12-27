// Run by tests/test_ios_share_extension.py on a Mac: the share extension's own code and activation rule, without a simulator.
import Foundation
import UniformTypeIdentifiers
setbuf(stdout, nil)
let dir = URL(fileURLWithPath: CommandLine.arguments[1]), inbox = dir.appendingPathComponent("inbox")
let plist = NSDictionary(contentsOfFile: CommandLine.arguments[2])!
let rule = NSPredicate(format: ((plist["NSExtension"] as! NSDictionary)["NSExtensionAttributes"] as! NSDictionary)["NSExtensionActivationRule"] as! String)
func shown(_ types: [String], count: Int = 1) -> Bool {
    let provider: NSDictionary = ["registeredTypeIdentifiers": types]
    return rule.evaluate(with: ["extensionItems": [["attachments": Array(repeating: provider, count: count)]]] as NSDictionary)
}
let X = "org.openxmlformats.spreadsheetml.sheet", P = "org.openxmlformats.presentationml.presentation", W = "org.openxmlformats.wordprocessingml.document"
for t in [X, P, W, "public.html", "com.adobe.pdf", "public.jpeg", "public.file-url"] { precondition(shown([t]), t) }
for t in ["public.url", "public.plain-text", "public.mpeg-4", "public.zip-archive"] { precondition(!shown([t]), t) }
precondition(!shown([X], count: 2))
print("RULE_OK")
func save(_ p: NSItemProvider) async throws { try await withCheckedThrowingContinuation { c in ShareInbox.save(p, to: inbox) { c.resume(with: $0) } } }
/// macOS hands a file URL over as data. This provider answers as iOS does.
final class FileProvider: NSItemProvider, @unchecked Sendable {
    let url: URL; init(_ url: URL) { self.url = url; super.init() }
    override var registeredTypeIdentifiers: [String] { ["public.file-url"] }
    override func hasItemConformingToTypeIdentifier(_ t: String) -> Bool { t == "public.file-url" }
    override func loadItem(forTypeIdentifier t: String, options: [AnyHashable: Any]?, completionHandler h: NSItemProvider.CompletionHandler?) { h?(url as NSURL, nil) }
}
func provider(_ files: [(String, URL)]) -> NSItemProvider {
    let p = NSItemProvider(); p.suggestedName = "invented"
    for (t, u) in files { p.registerFileRepresentation(forTypeIdentifier: t, fileOptions: [], visibility: .all) { h in h(u, false, nil); return nil } }
    return p
}
var n = 0
for (t, ext) in [(X, "xlsx"), (P, "pptx"), (W, "docx"), ("public.html", "html")] {
    let u = dir.appendingPathComponent("in/a.\(ext)"); try Data("invented \(ext)".utf8).write(to: u)
    try await save(provider([(t, u)])); n += 1; print("data", ext)
    let f = FileProvider(u)
    try await save(f); n += 1
}
try await save(provider([("public.html", dir.appendingPathComponent("in/a.html")), (X, dir.appendingPathComponent("in/a.xlsx"))])); n += 1
let files = try FileManager.default.contentsOfDirectory(at: inbox, includingPropertiesForKeys: nil).flatMap { try FileManager.default.contentsOfDirectory(at: $0, includingPropertiesForKeys: nil) }
precondition(files.count == n)
for f in files { precondition(try! String(contentsOf: f, encoding: .utf8) == "invented \(f.pathExtension)", f.path) }
print(Dictionary(grouping: files, by: \.pathExtension).mapValues(\.count))
let zip = dir.appendingPathComponent("in/a.zip"); try Data("z".utf8).write(to: zip)
let z = FileProvider(zip)
do { try await save(z); fatalError("zip accepted") } catch { print("ZIP_REFUSED") }
