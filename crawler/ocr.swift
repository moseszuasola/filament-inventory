import Foundation
import Vision
import AppKit

let path = CommandLine.arguments[1]
guard let img = NSImage(contentsOfFile: path),
      let cg = img.cgImage(forProposedRect: nil, context: nil, hints: nil) else {
    FileHandle.standardError.write("ERR: cannot load image\n".data(using: .utf8)!)
    exit(1)
}

var out: [String: Any] = ["text": [], "barcodes": []]

let textReq = VNRecognizeTextRequest()
textReq.recognitionLevel = .accurate
textReq.recognitionLanguages = ["zh-Hans", "en-US"]
textReq.usesLanguageCorrection = true

let barcodeReq = VNDetectBarcodesRequest()
barcodeReq.symbologies = [.ean13, .ean8, .upce, .code128, .qr, .code39]

let handler = VNImageRequestHandler(cgImage: cg, options: [:])
try? handler.perform([textReq, barcodeReq])

var textItems: [[String: Any]] = []
for o in textReq.results ?? [] {
    if let t = o.topCandidates(1).first {
        let bb = o.boundingBox
        textItems.append([
            "y": Double(bb.origin.y),
            "x": Double(bb.origin.x),
            "text": t.string,
        ])
    }
}
out["text"] = textItems

var barcodeItems: [[String: Any]] = []
for o in barcodeReq.results ?? [] {
    if let payload = o.payloadStringValue {
        barcodeItems.append([
            "symbology": o.symbology.rawValue,
            "value": payload,
        ])
    }
}
out["barcodes"] = barcodeItems

let data = try JSONSerialization.data(withJSONObject: out, options: [.prettyPrinted, .sortedKeys])
FileHandle.standardOutput.write(data)
FileHandle.standardOutput.write("\n".data(using: .utf8)!)
