// `diarize <audioPath> <modelsDir>`: who spoke when on the far end of a finished take (channel 0;
// the owner is channel 1), through the vendored FluidAudio port (Sources/Nemotron3). Prints one JSON
// line, {"turns":[{"start","end","speaker"}]} in seconds, exit 0; any failure goes to stderr, exit 1.

import AVFoundation
import Foundation
import Nemotron3

func runDiarize(audioPath: String, modelsDir: String) -> Int32 {
    do {
        let config = Nemotron3Config.c128SplitW8A8
        let models = try Nemotron3Models.load(config: config, directory: URL(fileURLWithPath: modelsDir))
        let diarizer = Nemotron3Diarizer(config: config, models: models)
        let file = try AVAudioFile(forReading: URL(fileURLWithPath: audioPath))
        let format = file.processingFormat
        // The recorder writes 16 kHz; any other rate is refused, not resampled.
        guard format.sampleRate == Double(config.sampleRate) else {
            throw Nemotron3Error.invalidState("audio is \(Int(format.sampleRate)) Hz, expected \(config.sampleRate)")
        }
        guard let block = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: AVAudioFrameCount(config.sampleRate * 10))
        else { throw Nemotron3Error.invalidState("could not allocate the read buffer") }

        var probabilities: [Float] = []
        while file.framePosition < file.length {
            try file.read(into: block)
            guard block.frameLength > 0, let channel0 = block.floatChannelData?[0] else { break }
            diarizer.appendAudio(Array(UnsafeBufferPointer(start: channel0, count: Int(block.frameLength))))
            for chunk in try diarizer.processBufferedAudio() { probabilities += chunk.probabilities }
        }
        for chunk in try diarizer.finishStream() { probabilities += chunk.probabilities }

        let segments = Nemotron3Diarizer.segments(
            probabilities: probabilities, frameCount: probabilities.count / config.numSpeakers)
        // Written by hand: JSONSerialization prints 28.26 as 28.260000000000002.
        let turns = segments.map {
            String(format: "{\"start\":%.2f,\"end\":%.2f,\"speaker\":%d}", $0.startSeconds, $0.endSeconds, $0.speakerIndex)
        }
        FileHandle.standardOutput.write(Data("{\"turns\":[\(turns.joined(separator: ","))]}\n".utf8))
        return 0
    } catch {
        FileHandle.standardError.write(Data("diarize: \(error.localizedDescription)\n".utf8))
        return 1
    }
}
