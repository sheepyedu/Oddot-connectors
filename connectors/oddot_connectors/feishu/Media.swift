// A short-lived local reader. The parent supplies a private, size-limited file,
// enforces a timeout and removes the working directory even on a decoder crash.
import AVFoundation
import ImageIO
import PDFKit
import Speech
import Vision

@main
enum OddotMedia {
    static func vision(_ image: CGImage) throws -> String {
        let ocr = VNRecognizeTextRequest()
        ocr.recognitionLanguages = ["zh-Hans", "en-US"]
        ocr.automaticallyDetectsLanguage = true
        let labels = VNClassifyImageRequest()
        let handler = VNImageRequestHandler(cgImage: image)
        try handler.perform([ocr])
        var lines = (ocr.results ?? []).prefix(100).compactMap { $0.topCandidates(1).first?.string }
        if (try? handler.perform([labels])) != nil {
            let tags = (labels.results ?? []).filter { $0.confidence >= 0.65 }.prefix(4).map(\.identifier)
            if !tags.isEmpty { lines.append("[视觉标签] " + tags.joined(separator: ", ")) }
        }
        return lines.joined(separator: "\n")
    }

    static func speech(_ asset: AVURLAsset, directory: URL) async throws -> String {
        guard SpeechTranscriber.isAvailable else { return "" }
        let installed = await SpeechTranscriber.installedLocales
        let preferred = Locale.preferredLanguages.map { Locale(identifier: $0).language.languageCode }
        guard let locale = preferred.lazy.compactMap({ language in
            installed.first { $0.language.languageCode == language }
        }).first ?? installed.first,
              try await !asset.loadTracks(withMediaType: .audio).isEmpty,
              let exporter = AVAssetExportSession(asset: asset, presetName: AVAssetExportPresetAppleM4A)
        else { return "" }
        let output = directory.appendingPathComponent("voice.m4a")
        exporter.timeRange = CMTimeRange(start: .zero, duration: CMTime(seconds: 120, preferredTimescale: 600))
        try await exporter.export(to: output, as: .m4a)
        let transcriber = SpeechTranscriber(locale: locale, preset: .transcription)
        let file = try AVAudioFile(forReading: output)
        let analyzer = try await SpeechAnalyzer(inputAudioFile: file, modules: [transcriber], finishAfterFile: true)
        defer { withExtendedLifetime(analyzer) {} }
        var fragments = [String]()
        for try await result in transcriber.results {
            fragments.append(String(result.text.characters))
        }
        return fragments.joined(separator: " ")
    }

    static func read(_ kind: String, _ url: URL) async throws -> String {
        let data = try Data(contentsOf: url, options: .mappedIfSafe)
        if kind == "image" {
            let options: [CFString: Any] = [
                kCGImageSourceCreateThumbnailFromImageAlways: true,
                kCGImageSourceCreateThumbnailWithTransform: true,
                kCGImageSourceThumbnailMaxPixelSize: 2048,
            ]
            guard let source = CGImageSourceCreateWithData(data as CFData, nil),
                  let image = CGImageSourceCreateThumbnailAtIndex(source, 0, options as CFDictionary)
            else { return "" }
            return try vision(image)
        }
        if kind == "file" {
            guard data.starts(with: "%PDF-".utf8), let pdf = PDFDocument(data: data), !pdf.isLocked else { return "" }
            return (0..<min(24, pdf.pageCount)).compactMap { pdf.page(at: $0)?.string.map { String($0.prefix(4000)) } }
                .joined(separator: "\n")
        }
        // Reject playlists, aliases and media referencing other files or hosts.
        guard data.dropFirst(4).starts(with: "ftyp".utf8) ||
                ["RIFF", "OggS", "ID3", "fLaC", "caff"].contains(where: { data.starts(with: $0.utf8) })
        else { return "" }
        let asset = AVURLAsset(url: url, options: [
            AVURLAssetReferenceRestrictionsKey: AVAssetReferenceRestrictions.forbidAll.rawValue
        ])
        var lines = [String]()
        if kind == "media" || kind == "video" {
            let duration = try await asset.load(.duration).seconds
            guard duration.isFinite, duration > 0 else { return "" }
            let frames = AVAssetImageGenerator(asset: asset)
            frames.appliesPreferredTrackTransform = true
            frames.requestedTimeToleranceBefore = .zero
            frames.requestedTimeToleranceAfter = CMTime(seconds: 0.25, preferredTimescale: 600)
            frames.maximumSize = CGSize(width: 1600, height: 1600)
            for fraction in [0.05, 0.5, 0.9] {
                let time = CMTime(seconds: duration * fraction, preferredTimescale: 600)
                if let frame = try? await frames.image(at: time) {
                    let text = ProcessInfo.processInfo.environment["ODDOT_FRAME_OCR"] == "1"
                        ? (try? vision(frame.image)) ?? "" : ""
                    lines.append(String(format: "[%.1fs] ", frame.actualTime.seconds) + (text.isEmpty ? "[关键帧]" : String(text.prefix(5100)).replacingOccurrences(of: "\n", with: "\n  ")))
                }
            }
        }
        if kind == "audio", let transcript = try? await speech(asset, directory: url.deletingLastPathComponent()), !transcript.isEmpty {
            lines.append("[语音转写] " + transcript)
        }
        return lines.joined(separator: "\n")
    }

    static func main() async {
        guard CommandLine.arguments.count == 3 else { return }
        if CommandLine.arguments[1] == "prepare" || CommandLine.arguments[1] == "check" {
            do {
                switch CommandLine.arguments[2] {
                case "transcribe":
                    guard SpeechTranscriber.isAvailable,
                          let locale = await SpeechTranscriber.supportedLocale(equivalentTo: Locale(identifier: Locale.preferredLanguages.first ?? "zh-CN")) else { exit(2) }
                    let transcriber = SpeechTranscriber(locale: locale, preset: .transcription)
                    if let task = try await AssetInventory.assetInstallationRequest(supporting: [transcriber]) {
                        guard CommandLine.arguments[1] == "prepare" else { exit(2) }
                        try await task.downloadAndInstall()
                    }
                    guard await SpeechTranscriber.installedLocales.contains(where: {
                        $0.language.languageCode == locale.language.languageCode
                    }) else { exit(2) }
                case "ocr":
                    guard try !VNRecognizeTextRequest().supportedRecognitionLanguages().isEmpty else { exit(2) }
                case "frames":
                    guard !AVURLAsset.audiovisualTypes().isEmpty else { exit(2) }
                case "document":
                    guard PDFDocument().pageCount == 0 else { exit(2) }
                default: exit(2)
                }
                print("ready")
            } catch { exit(2) }
            return
        }
        let url = URL(fileURLWithPath: CommandLine.arguments[2])
        if let text = try? await read(CommandLine.arguments[1], url) {
            print(text.prefix(16000))
        }
    }
}
