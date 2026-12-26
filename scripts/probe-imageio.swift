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
