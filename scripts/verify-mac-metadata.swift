// Independent Apple ImageIO readback for verify-mac-iptc.py's disposable samples.
import Foundation
import ImageIO

enum VerificationError: Error {
    case unreadable(String)
    case mismatch(String)
}

func verify(_ metadata: CGImageMetadata, _ expected: [String: String]) throws {
    for (key, value) in expected {
        let actual = CGImageMetadataCopyStringValueWithPath(metadata, nil, key as CFString)
        guard actual as String? == value else { throw VerificationError.mismatch(key) }
    }
}

func packet(_ path: String) throws -> CGImageMetadata {
    let bytes = try Data(contentsOf: URL(fileURLWithPath: path))
    guard let metadata = CGImageMetadataCreateFromXMPData(bytes as CFData) else {
        throw VerificationError.unreadable(URL(fileURLWithPath: path).lastPathComponent)
    }
    return metadata
}

do {
    let args = CommandLine.arguments
    guard args.count == 4,
          let source = CGImageSourceCreateWithURL(URL(fileURLWithPath: args[1]) as CFURL, nil),
          let original = CGImageSourceCopyMetadataAtIndex(source, 0, nil) else {
        throw VerificationError.unreadable("embedded JPEG")
    }
    try verify(original, ["dc:title": "Les mariés", "dc:description": "Familia", "dc:rights": "Urheber"])
    print("Apple ImageIO read the embedded JPEG translations.")
    try verify(packet(args[2]), ["photoshop:City": "Lyon"])
    print("Apple ImageIO read the city sidecar.")
    try verify(packet(args[3]), ["dc:title": "Prior", "dc:description": "Café & Niños", "xmp:Rating": "5"])
    print("Apple ImageIO verified the original JPEG and both XMP packets.")
} catch {
    FileHandle.standardError.write(Data("ImageIO metadata check failed for \(error)\n".utf8))
    exit(1)
}
