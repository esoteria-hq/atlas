// Dedicated child-process modes for meeting capture, microphone detection and local speakers.
import Foundation

func runMeetingCommand(_ args: [String]) -> Int32 {
    switch args[1] {
    case "record":
        guard args.count == 3 || args.count == 5 else { return usage("record <audioPath> [--microphones <json>]") }
        var microphones: [String?] = [nil]
        if args.count == 5 {
            guard args[3] == "--microphones", let order = AudioInputs.parse(args[4]) else { return usage("invalid microphone order") }
            microphones = order
        }
        if #available(macOS 14.2, *) {
            let recorder = MeetingRecorder(outputPath: args[2], microphones: microphones)
            recorder.start()
            // The recorder's callbacks retain it until it finalizes and exits.
            withExtendedLifetime(recorder) { dispatchMain() }
        } else { return usage("record requires macOS 14.2+") }
    case "diarize":
        guard args.count == 4 else { return usage("diarize <audioPath> <modelsDir>") }
        return runDiarize(audioPath: args[2], modelsDir: args[3])
    case "mic-holder":
        guard args.count == 2 else { return usage("mic-holder") }
        if #available(macOS 14.2, *) {
            print(micHolderBundleIDs().joined(separator: "\n"))
            return 0
        } else { return usage("mic-holder requires macOS 14.2+") }
    default: return usage("unknown command")
    }
}

private func usage(_ text: String) -> Int32 {
    FileHandle.standardError.write(Data((text + "\n").utf8))
    return 2
}
