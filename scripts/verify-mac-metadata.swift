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
    if args.count == 4 && args[1] == "--delivery" {
        for path in args.dropFirst(2) {
            guard let source = CGImageSourceCreateWithURL(URL(fileURLWithPath: path) as CFURL, nil),
                  let image = CGImageSourceCopyMetadataAtIndex(source, 0, nil) else {
                throw VerificationError.unreadable("delivered image")
            }
            try verify(image, ["dc:title": "Garden study", "dc:description": "Café & garden",
                               "dc:rights": "© Studio Y", "photoshop:City": "Lyon"])
        }
        print("Apple ImageIO read the embedded title, caption, copyright and city in JPEG and TIFF.")
        exit(0)
    }
    if args.count == 4 && args[1] == "--effects" {
        let expected = try JSONDecoder().decode([String: Int].self, from: Data(args[3].utf8))
        guard expected.count == 28 else { throw VerificationError.mismatch("effect count") }
        let raw = try packet(args[2])
        for (key, value) in expected {
            let actual = CGImageMetadataCopyStringValueWithPath(raw, nil, ("crs:" + key) as CFString)
            guard let text = actual as String?, Int(text) == value else {
                throw VerificationError.mismatch(key)
            }
        }
        print("Apple ImageIO independently read all 28 color and effect values.")
        exit(0)
    }
    guard args.count == 4 || (args.count == 5 && args[4] == "--adobe"),
          let source = CGImageSourceCreateWithURL(URL(fileURLWithPath: args[1]) as CFURL, nil),
          let original = CGImageSourceCopyMetadataAtIndex(source, 0, nil) else {
        throw VerificationError.unreadable("embedded JPEG")
    }
    try verify(original, ["dc:title": "Les mariés", "dc:description": "Familia", "dc:rights": "Urheber"])
    print("Apple ImageIO read the embedded JPEG translations.")
    try verify(packet(args[2]), ["photoshop:City": "Lyon"])
    print("Apple ImageIO read the city sidecar.")
    let raw = try packet(args[3])
    try verify(raw, ["dc:title": "Prior", "dc:description": "Café & Niños", "xmp:Rating": "5"])
    if args.count == 5 {
        try verify(raw, [
            "crs:Exposure2012": "0.73", "crs:HasCrop": "True", "crs:CropLeft": "0.125",
            "crs:CropRight": "1", "crs:CropTop": "0", "crs:CropBottom": "1",
            "crs:CropAngle": "-2", "crs:HueAdjustmentBlue": "-15",
            "crs:ParametricShadows": "-13",
            "crs:ParametricDarks": "6",
            "crs:ParametricLights": "8",
            "crs:ParametricHighlights": "-16",
            "crs:ParametricShadowSplit": "22",
            "crs:ParametricMidtoneSplit": "52",
            "crs:ParametricHighlightSplit": "81",
            "crs:CameraProfile": "Camera Portrait",
            "crs:CameraProfileDigest": "1234567890ABCDEF1234567890ABCDEF",
            "crs:ToneCurvePV2012Blue[0]": "0, 0", "crs:ToneCurvePV2012Blue[1]": "128, 134",
            "crs:ToneCurvePV2012Blue[2]": "255, 255",
            "crs:MaskGroupBasedCorrections[0].LocalExposure2012": "0.25"
        ])
        print("Apple ImageIO verified Adobe exposure, crop, blue hue, point and parametric curves, camera profile, digest and nested local exposure.")
    }
    print("Apple ImageIO verified the original JPEG and both XMP packets.")
} catch {
    FileHandle.standardError.write(Data("ImageIO metadata check failed for \(error)\n".utf8))
    exit(1)
}
