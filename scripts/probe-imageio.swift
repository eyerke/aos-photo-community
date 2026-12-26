// Exercise a minimal city sidecar on each Mac runner before the long bundle build.
// These diagnostics supplement the mandatory checks on real packaged output.
import Foundation
import ImageIO

let x = "xmlns:x=\"adobe:ns:meta/\""
let rdf = "xmlns:rdf=\"http://www.w3.org/1999/02/22-rdf-syntax-ns#\""
let ps = "xmlns:photoshop=\"http://ns.adobe.com/photoshop/1.0/\""
for layout in ["root", "x-first", "rdf", "local"] {
    let outer = layout == "root" ? "\(ps) \(rdf) \(x)" : layout == "x-first" ? "\(x) \(rdf) \(ps)" : x
    let inner = layout == "rdf" ? " \(rdf) \(ps)" : layout == "local" ? " \(rdf)" : ""
    let desc = layout == "local" ? " \(ps)" : ""
    for compact in [false, true] {
        let city = compact ? " photoshop:City=\"Lyon\"/>" : "><photoshop:City>Lyon</photoshop:City></rdf:Description>"
        let xml = "<x:xmpmeta \(outer)><rdf:RDF\(inner)><rdf:Description rdf:about=\"\"\(desc)\(city)</rdf:RDF></x:xmpmeta>"
        for padding in [0, 2048] {
            let packet = "<?xpacket begin=\"\u{feff}\" id=\"W5M0MpCehiHzreSzNTczkc9d\"?>\n"
                + xml + "\n" + String(repeating: " ", count: padding) + "<?xpacket end=\"w\"?>\n"
            let metadata = CGImageMetadataCreateFromXMPData(Data(packet.utf8) as CFData)
            let value = metadata.flatMap { CGImageMetadataCopyStringValueWithPath($0, nil, "photoshop:City" as CFString) as String? }
            print("City probe layout=\(layout) compact=\(compact) padding=\(padding) result=\(value ?? "unreadable")")
        }
    }
}

// Distinguish a writer failure from an unavailable standalone packet reader.
func readback(_ name: String, _ data: Data) {
    guard let metadata = CGImageMetadataCreateFromXMPData(data as CFData) else {
        print("Readback \(name) rejected")
        return
    }
    let city = CGImageMetadataCopyStringValueWithPath(metadata, nil, "photoshop:City" as CFString)
    print("Readback \(name) parsed city=\(city as String? ?? "absent")")
}

let native = CGImageMetadataCreateMutable()
let added = CGImageMetadataSetValueWithPath(native, nil, "photoshop:City" as CFString, "Lyon" as CFString)
print("Native added city=\(added)")
if let blob = CGImageMetadataCreateXMPData(native, nil) {
    readback("native", blob as Data)
    print("Native packet " + String(decoding: blob as Data, as: UTF8.self).prefix(700))
}
let standard = "<x:xmpmeta \(x)><rdf:RDF \(rdf)><rdf:Description rdf:about=\"\" \(ps) photoshop:City=\"Lyon\"/></rdf:RDF></x:xmpmeta>"
let packet = "<?xpacket begin=\"\u{feff}\" id=\"W5M0MpCehiHzreSzNTczkc9d\"?>\n" + standard + "\n<?xpacket end=\"w\"?>"
readback("bare", Data(standard.utf8))
readback("packet", Data(packet.utf8))
readback("xml", Data(("<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n" + standard).utf8))
readback("terminated", Data((packet + "\0").utf8))
readback("jpeg-prefix", Data(("http://ns.adobe.com/xap/1.0/\0" + packet).utf8))
let withRating = standard.replacingOccurrences(of: " photoshop:City=", with: " xmlns:xmp=\"http://ns.adobe.com/xap/1.0/\" xmp:Rating=\"5\" photoshop:City=")
readback("with-rating", Data(withRating.utf8))
if let blob = CGImageMetadataCreateXMPData(native, nil) {
    readback("native-again", blob as Data)
}
