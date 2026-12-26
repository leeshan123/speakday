import AppKit
import Foundation

// Build an iconset from the same bubble and four beats as public/mark.svg.
private let rgb = CGColorSpace(name: CGColorSpace.sRGB)!

private func color(_ hex: UInt32, _ alpha: CGFloat = 1) -> CGColor {
    let channels = [16, 8, 0].map { CGFloat((hex >> $0) & 0xff) / 255 }
    return CGColor(colorSpace: rgb, components: channels + [alpha])!
}

private func icon(size: Int) -> Data {
    let scale = CGFloat(size) / 1024
    let small = size <= 32
    let context = CGContext(
        data: nil, width: size, height: size, bitsPerComponent: 8, bytesPerRow: 0,
        space: rgb, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
    )!
    context.translateBy(x: 0, y: CGFloat(size))
    context.scaleBy(x: scale, y: -scale)

    func shade(_ path: CGPath, _ colors: [CGColor], from: CGPoint, to: CGPoint) {
        context.saveGState()
        context.addPath(path)
        context.clip()
        let gradient = CGGradient(colorsSpace: rgb, colors: colors as CFArray, locations: nil)!
        context.drawLinearGradient(
            gradient, start: from, end: to, options: [.drawsBeforeStartLocation, .drawsAfterEndLocation]
        )
        context.restoreGState()
    }

    func shadow(_ path: CGPath, drop: CGFloat, blur: CGFloat, opacity: CGFloat) {
        context.saveGState()
        context.setShadow(
            offset: CGSize(width: 0, height: -drop * scale), blur: blur * scale,
            color: color(0x002F25, opacity)
        )
        context.addPath(path)
        context.setFillColor(color(0x067858))
        context.fillPath()
        context.restoreGState()
    }

    func rim(_ path: CGPath, width: CGFloat, opacity: CGFloat) {
        context.addPath(path)
        context.setLineWidth(width)
        context.setStrokeColor(color(0xFFFFFF, opacity))
        context.strokePath()
    }

    // The inset leaves the optical margin shared by icons in the Dock.
    let tile = CGMutablePath()
    tile.move(to: CGPoint(x: 512, y: 100))
    for i in 0..<4 {
        let quarter = CGAffineTransform(translationX: 512, y: 512)
            .rotated(by: .pi / 2 * CGFloat(i))
        tile.addLine(to: CGPoint(x: 154, y: -412).applying(quarter))
        tile.addCurve(
            to: CGPoint(x: 412, y: -154).applying(quarter),
            control1: CGPoint(x: 337, y: -412).applying(quarter),
            control2: CGPoint(x: 412, y: -337).applying(quarter)
        )
    }
    tile.closeSubpath()
    shadow(tile, drop: 16, blur: 30, opacity: 0.34)
    shade(tile, [color(0x45E1B0), color(0x0BAD80), color(0x00694F)],
          from: CGPoint(x: 270, y: 92), to: CGPoint(x: 736, y: 916))
    if !small { rim(tile, width: 4, opacity: 0.3) }

    let bubble = CGMutablePath()
    bubble.move(to: CGPoint(x: 4, y: 12))
    bubble.addQuadCurve(to: CGPoint(x: 14, y: 3), control: CGPoint(x: 4, y: 3))
    bubble.addLine(to: CGPoint(x: 26, y: 3))
    bubble.addQuadCurve(to: CGPoint(x: 37, y: 14), control: CGPoint(x: 37, y: 3))
    bubble.addLine(to: CGPoint(x: 37, y: 24))
    bubble.addQuadCurve(to: CGPoint(x: 26, y: 34), control: CGPoint(x: 37, y: 34))
    bubble.addLine(to: CGPoint(x: 17, y: 34))
    bubble.addLine(to: CGPoint(x: 10.5, y: 38.25))
    bubble.addQuadCurve(to: CGPoint(x: 9, y: 37.45), control: CGPoint(x: 9, y: 39.2))
    bubble.addLine(to: CGPoint(x: 9, y: 33))
    bubble.addQuadCurve(to: CGPoint(x: 4, y: 24), control: CGPoint(x: 4, y: 31))
    bubble.closeSubpath()
    let unit: CGFloat = small ? 19 : 17.7
    var placement = CGAffineTransform(translationX: 512 - 20.5 * unit, y: 479 - 18.5 * unit)
        .scaledBy(x: unit, y: unit)
    let badge = bubble.copy(using: &placement)!
    shadow(badge, drop: 16, blur: 27, opacity: 0.37)
    shade(badge, [color(0x11B986), color(0x07986A), color(0x00785F)],
          from: CGPoint(x: 500, y: 210), to: CGPoint(x: 550, y: 776))
    rim(badge, width: small ? 13 : 5, opacity: small ? 0.45 : 0.52)

    context.setLineCap(.round)
    context.setStrokeColor(color(0xFFFFFF))
    context.setLineWidth((small ? 3.75 : 3.4) * unit)
    if !small {
        context.setShadow(offset: CGSize(width: 0, height: -5 * scale), blur: 10 * scale,
                          color: color(0x00533F, 0.32))
    }
    let beats: [(CGFloat, CGFloat, CGFloat)] = [(11, 17, 21), (17, 11, 27), (23, 14, 24), (29, 16, 21)]
    for (x, start, end) in beats {
        context.move(to: CGPoint(x: x + 0.5, y: start - 0.5).applying(placement))
        context.addLine(to: CGPoint(x: x + 0.5, y: end - 0.5).applying(placement))
    }
    context.strokePath()
    let bitmap = NSBitmapImageRep(cgImage: context.makeImage()!)
    return bitmap.representation(using: .png, properties: [:])!
}

guard CommandLine.arguments.count == 2, CommandLine.arguments[1].hasSuffix(".iconset") else {
    FileHandle.standardError.write(Data("Usage: swift macos/AppIcon.swift OUTPUT_DIRECTORY.iconset\n".utf8))
    exit(2)
}
let folder = URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true)
try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
for points in [16, 32, 128, 256, 512] {
    for factor in [1, 2] {
        let suffix = factor == 2 ? "@2x" : ""
        let file = folder.appendingPathComponent("icon_\(points)x\(points)\(suffix).png")
        try icon(size: points * factor).write(to: file, options: .atomic)
    }
}
