// The Finder background uses the same artwork as the welcome tour and site.
// Only the prints, type and directional cue are drawn. Finder supplies both
// drag targets and their localized labels.
import AppKit

let welcome = URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true)
let output = URL(fileURLWithPath: CommandLine.arguments[2])
let art = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
let canvas = NSSize(width: 800, height: 560)
let ink = NSColor(srgbRed: 0.12, green: 0.11, blue: 0.10, alpha: 1)

func image(_ folder: URL, _ name: String) -> NSImage {
    guard let photo = NSImage(contentsOf: folder.appendingPathComponent(name)) else {
        fatalError("Missing installer resource: \(name)")
    }
    return photo
}

func printPhoto(_ photo: NSImage, x: CGFloat, bottom: CGFloat, angle: CGFloat,
                width: CGFloat, height: CGFloat, lift: CGFloat = 0) {
    NSGraphicsContext.saveGraphicsState()
    defer { NSGraphicsContext.restoreGraphicsState() }
    let paper = NSRect(x: -width/2, y: 0, width: width, height: height)
    let transform = NSAffineTransform()
    transform.translateX(by: x, yBy: canvas.height - bottom)
    transform.rotate(byDegrees: angle)
    transform.concat()
    for (radius, offset, opacity) in [(20.0, -8.0, 0.16), (3.0, -1.0, 0.17)] {
        let shadow = NSShadow()
        shadow.shadowColor = ink.withAlphaComponent(opacity)
        shadow.shadowBlurRadius = radius
        shadow.shadowOffset = NSSize(width: 1, height: offset)
        shadow.set()
        NSColor.white.setFill()
        paper.fill()
    }
    NSShadow().set()
    let bounds = paper.insetBy(dx: 7, dy: 7)
    let fit = max(bounds.width/photo.size.width, bounds.height/photo.size.height)
    let size = NSSize(width: photo.size.width*fit, height: photo.size.height*fit)
    NSBezierPath(rect: bounds).addClip()
    photo.draw(in: NSRect(x: -size.width/2, y: bounds.midY-size.height/2-lift,
                          width: size.width, height: size.height))
}

func compose() {
    NSGraphicsContext.current?.imageInterpolation = .high
    NSColor(srgbRed: 0.97, green: 0.964, blue: 0.95, alpha: 1).setFill()
    NSRect(origin: .zero, size: canvas).fill()
    printPhoto(image(art,"after.webp"), x: 30, bottom: 179, angle: 13, width: 202, height: 258)
    printPhoto(image(welcome,"shore.webp"), x: 770, bottom: 179, angle: -13, width: 284, height: 222)
    printPhoto(image(art,"moment.webp"), x: 200, bottom: 202, angle: 7, width: 218, height: 258, lift: 30)
    printPhoto(image(art,"mono.webp"), x: 600, bottom: 197, angle: -8, width: 215, height: 252, lift: 29)
    printPhoto(image(art,"portrait.webp"), x: 404, bottom: 222, angle: -2, width: 213, height: 263, lift: 7)

    let mark = image(welcome, "wordmark.png")
    let word = NSAttributedString(string: "Photo", attributes: [
        .font: NSFont(name: "Baskerville-Italic", size: 44) ?? NSFont.systemFont(ofSize: 39, weight: .light),
        .foregroundColor: ink, .kern: -1.5,
    ])
    let w: CGFloat = 187
    let h = w*mark.size.height/mark.size.width
    let x = (canvas.width - w - 13 - word.size().width)/2
    let center = canvas.height-282
    mark.draw(in: NSRect(x: x, y: center-h/2, width: w, height: h))
    word.draw(at: NSPoint(x: x+w+13, y: center-word.size().height/2+1))

    let y = canvas.height - 375
    let arrow = NSBezierPath()
    arrow.move(to: NSPoint(x: 352, y: y-4))
    arrow.curve(to: NSPoint(x: 447, y: y+2), controlPoint1: NSPoint(x: 383, y: y+15),
                controlPoint2: NSPoint(x: 415, y: y+12))
    arrow.move(to: NSPoint(x: 435, y: y+14))
    arrow.line(to: NSPoint(x: 448, y: y+2))
    arrow.line(to: NSPoint(x: 432, y: y-4))
    arrow.lineWidth = 2.1
    arrow.lineCapStyle = .round
    arrow.lineJoinStyle = .round
    ink.withAlphaComponent(0.7).setStroke()
    arrow.stroke()
    let guide = NSAttributedString(string: "Drag Studio—Y Photo to Applications.", attributes: [
        .font: NSFont.systemFont(ofSize: 15, weight: .regular), .foregroundColor: ink, .kern: -0.25,
    ])
    guide.draw(at: NSPoint(x: (canvas.width-guide.size().width)/2, y: canvas.height-474-guide.size().height/2))
}

var page = NSRect(origin: .zero, size: canvas)
let context = CGContext(output as CFURL, mediaBox: &page, nil)!
context.beginPDFPage(nil)
NSGraphicsContext.current = NSGraphicsContext(cgContext: context, flipped: false)
compose()
context.endPDFPage()
context.closePDF()
