import AVFoundation
import CoreMedia
import Foundation
import Speech

// shadow-apple-speech: a small native helper around macOS 26+ SpeechAnalyzer /
// SpeechTranscriber.  It transcribes one audio file on-device and prints the
// shared `shadow.transcript.v1` JSON contract on stdout.

struct OutWord: Encodable {
    let text: String
    let start_ms: Int
    let end_ms: Int
    let confidence: Double?
}

struct OutSegment: Encodable {
    let start_ms: Int
    let end_ms: Int
    let text: String
    let words: [OutWord]
}

struct OutTranscript: Encodable {
    let schema: String
    let backend: String
    let model: String
    let locale: String
    let audio_path: String
    let duration_ms: Int
    let segments: [OutSegment]
}

struct Options {
    var audioPath: String = ""
    var locale: String = "en-US"
    var installAssets: Bool = true
}

func fail(_ message: String, code: Int32 = 1) -> Never {
    FileHandle.standardError.write(Data((message + "\n").utf8))
    exit(code)
}

func parseOptions() -> Options {
    var options = Options()
    let args = Array(CommandLine.arguments.dropFirst())
    var i = 0
    while i < args.count {
        let arg = args[i]
        switch arg {
        case "--locale":
            i += 1
            guard i < args.count else { fail("--locale needs a value", code: 2) }
            options.locale = args[i]
        case "--no-install":
            options.installAssets = false
        case "-h", "--help":
            print("usage: shadow-apple-speech <audio> [--locale en-US] [--no-install]")
            exit(0)
        default:
            if arg.hasPrefix("-") {
                fail("unknown option \(arg)", code: 2)
            }
            if options.audioPath.isEmpty {
                options.audioPath = arg
            } else {
                fail("unexpected argument \(arg)", code: 2)
            }
        }
        i += 1
    }
    if options.audioPath.isEmpty {
        fail("missing audio path", code: 2)
    }
    return options
}

func ms(_ time: CMTime) -> Int {
    let seconds = CMTimeGetSeconds(time)
    guard seconds.isFinite, seconds > 0 else { return 0 }
    return Int((seconds * 1000.0).rounded())
}

func makeError(_ message: String, code: Int = 1) -> NSError {
    NSError(domain: "shadow.apple-speech", code: code, userInfo: [NSLocalizedDescriptionKey: message])
}

@main
struct AppleSpeechCLI {
    static func main() async {
        let options = parseOptions()
        do {
            let output = try await run(options: options)
            let encoder = JSONEncoder()
            encoder.outputFormatting = [.prettyPrinted, .sortedKeys, .withoutEscapingSlashes]
            let data = try encoder.encode(output)
            FileHandle.standardOutput.write(data)
            FileHandle.standardOutput.write(Data("\n".utf8))
        } catch {
            fail("apple speech failed: \(error.localizedDescription)")
        }
    }

    static func ensureAssets(transcriber: SpeechTranscriber, locale: Locale) async throws {
        var status = await AssetInventory.status(forModules: [transcriber])
        if status == .installed { return }
        if status == .unsupported {
            throw makeError("on-device speech asset is unsupported for \(locale.identifier)", code: 3)
        }
        let reserved = await AssetInventory.reservedLocales
        if !reserved.contains(where: { $0.identifier == locale.identifier }) {
            _ = try? await AssetInventory.reserve(locale: locale)
        }
        if let request = try await AssetInventory.assetInstallationRequest(supporting: [transcriber]) {
            FileHandle.standardError.write(
                Data("Installing on-device speech asset for \(locale.identifier)...\n".utf8)
            )
            try await request.downloadAndInstall()
        }
        status = await AssetInventory.status(forModules: [transcriber])
        guard status == .installed else {
            throw makeError(
                "speech asset for \(locale.identifier) is not installed after download (status \(status))",
                code: 4
            )
        }
    }

    static func run(options: Options) async throws -> OutTranscript {
        let audioURL = URL(fileURLWithPath: options.audioPath)
        guard FileManager.default.fileExists(atPath: audioURL.path) else {
            throw makeError("audio file not found: \(audioURL.path)", code: 2)
        }

        let requested = Locale(identifier: options.locale)
        guard let locale = await SpeechTranscriber.supportedLocale(equivalentTo: requested) else {
            let ids = await SpeechTranscriber.supportedLocales.map(\.identifier).sorted().joined(separator: ", ")
            throw makeError("unsupported locale \(options.locale); supported: \(ids)", code: 2)
        }

        let transcriber = SpeechTranscriber(
            locale: locale,
            transcriptionOptions: [],
            reportingOptions: [],
            attributeOptions: [.audioTimeRange, .transcriptionConfidence]
        )

        if options.installAssets {
            try await ensureAssets(transcriber: transcriber, locale: locale)
        } else {
            let status = await AssetInventory.status(forModules: [transcriber])
            guard status == .installed else {
                throw makeError(
                    "speech asset for \(locale.identifier) is not installed (status \(status)); "
                        + "rerun without --no-install",
                    code: 4
                )
            }
        }

        let file = try AVAudioFile(forReading: audioURL)
        let sampleRate = file.processingFormat.sampleRate
        let fileDurationMs = sampleRate > 0
            ? Int((Double(file.length) / sampleRate * 1000.0).rounded())
            : 0

        let analyzer = SpeechAnalyzer(modules: [transcriber])
        let collector = Task { () -> [OutSegment] in
            var segments: [OutSegment] = []
            for try await result in transcriber.results {
                let segmentStart = ms(result.range.start)
                let segmentEnd = ms(result.range.end)

                var words: [OutWord] = []
                for run in result.text.runs {
                    let raw = String(result.text[run.range].characters)
                    let text = raw.trimmingCharacters(in: .whitespacesAndNewlines)
                    if text.isEmpty { continue }
                    let timeRange = run.audioTimeRange
                    let start = timeRange.map { ms($0.start) } ?? segmentStart
                    let end = max(start, timeRange.map { ms($0.end) } ?? segmentEnd)
                    words.append(
                        OutWord(
                            text: text,
                            start_ms: start,
                            end_ms: end,
                            confidence: run.transcriptionConfidence
                        )
                    )
                }

                let fullText = String(result.text.characters)
                    .trimmingCharacters(in: .whitespacesAndNewlines)
                if fullText.isEmpty && words.isEmpty { continue }

                segments.append(
                    OutSegment(
                        start_ms: segmentStart,
                        end_ms: max(segmentEnd, words.last?.end_ms ?? segmentEnd),
                        text: fullText,
                        words: words
                    )
                )
            }
            return segments
        }

        _ = try await analyzer.analyzeSequence(from: file)
        try await analyzer.finalizeAndFinishThroughEndOfInput()
        let segments = try await collector.value
        let durationMs = max(fileDurationMs, segments.last?.end_ms ?? 0)

        return OutTranscript(
            schema: "shadow.transcript.v1",
            backend: "apple",
            model: "SpeechTranscriber",
            locale: locale.identifier,
            audio_path: audioURL.standardizedFileURL.path,
            duration_ms: durationMs,
            segments: segments
        )
    }
}
