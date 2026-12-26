// Reads cropped answer boxes only. The caller owns ordering and confirmation.
import Foundation
import Vision

func recognize(_ url: URL) throws -> String {
    let request = VNRecognizeTextRequest()
    request.recognitionLevel = .accurate
    request.recognitionLanguages = ["en-US"]
    request.usesLanguageCorrection = false
    try VNImageRequestHandler(url: url).perform([request])

    // Vision uses normalized coordinates with the origin in the lower left.
    var lines: [[VNRecognizedTextObservation]] = []
    for box in (request.results ?? []).sorted(by: { $0.boundingBox.midY > $1.boundingBox.midY }) {
        let rect = box.boundingBox
        if let last = lines.last?.first?.boundingBox,
           abs(last.midY - rect.midY) < max(last.height, rect.height) * 0.48 {
            lines[lines.count - 1].append(box)
        } else {
            lines.append([box])
        }
    }
    return lines.map { line in
        line.sorted { $0.boundingBox.minX < $1.boundingBox.minX }
            .compactMap { $0.topCandidates(1).first?.string }
            .joined(separator: " ")
    }.joined(separator: "\n")
}

do {
    var answers: [String] = []
    for path in CommandLine.arguments.dropFirst() {
        let result = try autoreleasepool { try recognize(URL(fileURLWithPath: path)) }
        answers.append(result)
    }
    FileHandle.standardOutput.write(try JSONEncoder().encode(answers))
} catch {
    FileHandle.standardError.write(Data("Apple Vision unavailable\n".utf8))
    exit(1)
}
