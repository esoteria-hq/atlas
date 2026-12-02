// Native stereo meeting capture ported from old Atlas: Core Audio process tap and microphone.
import AVFoundation
import CoreAudio
import CoreMedia
import Foundation
@available(macOS 14.2, *)
final class MeetingRecorder: NSObject, @unchecked Sendable {
    private let microphones: [String?]
    private let outputPath: String
    private let canonicalFormat = AVAudioFormat(
        commonFormat: .pcmFormatFloat32, sampleRate: 16_000, channels: 1, interleaved: false)!
    private let outputFormat = AVAudioFormat(
        commonFormat: .pcmFormatFloat32, sampleRate: 16_000, channels: 2, interleaved: true)!
    /// At 96 kbps the codec's noise leaves room to cancel speaker bleed from the mic; a lower rate
    /// the encoder takes still records the meeting.
    private let preferredBitRate = 96_000
    private var bitRate = 0
    private var offeredBitRates: [Int] = []
    private var untriedBitRates: [Int] = []
    private var refusedBitRates: [String] = []
    private let windowSize = 800 // 50 ms @ 16 kHz
    private let windowMs: Int64 = 50
    private let fifoCap = 16_000 * 30
    private let maxWindowsPerTick: Int64 = 200
    private let audibleRmsFloor: Float = 0.005
    private var audibleWindows: Int64 = 0
    private var totalWindows: Int64 = 0
    private var sysAudibleWindows: Int64 = 0
    private var micAudibleWindows: Int64 = 0
    private var micPeak: Float = 0
    private let micDeadPeakFloor: Float = 0.0005 // ~-66 dBFS
    private let micDeadMinTotalWindows: Int64 = 1200 // 60 s recorded before judging
    private let micDeadMinSysAudibleWindows: Int64 = 100 // 5 s of far-end sound
    private var micSilentWarned = false
    private let stateQueue = DispatchQueue(label: "atlas.record.state")
    private let sampleQueue = DispatchQueue(label: "atlas.record.sample")
    private var tapID = AudioObjectID(kAudioObjectUnknown)
    private var aggregateID = AudioObjectID(kAudioObjectUnknown)
    private var ioProcID: AudioDeviceIOProcID?
    private var ioProcStarted = false
    private var micBufferIndex = 0
    private var tapBufferIndex = 1
    private var inputSampleRate: Double = 48_000
    private var writer: AVAssetWriter?
    private var audioInput: AVAssetWriterInput?
    private var systemFIFO: [Float] = []
    private var micFIFO: [Float] = []
    private var systemConverter: AVAudioConverter?
    private var systemInFormat: AVAudioFormat?
    private var micConverter: AVAudioConverter?
    private var micInFormat: AVAudioFormat?
    private var emittedFrames: Int64 = 0
    private var timelineStartNs: UInt64 = 0
    private var sessionStarted = false
    private var stopRequested = false
    private var finishing = false
    private var micFrameArrived = false // set true once any `.microphone` buffer is delivered
    private var timer: DispatchSourceTimer?
    private var signalSources: [DispatchSourceSignal] = []
    private var parentWatch: DispatchSourceProcess?
    private var lastSysInputNs: UInt64 = 0
    private var lastMicInputNs: UInt64 = 0
    private let stallAfterNs: UInt64 = 5_000_000_000
    private var stalled = false
    private var stallWarned = false
    private var stalledWindows: Int64 = 0
    private var stallSinceNs: UInt64 = 0
    private var stallRebuildAskedNs: UInt64 = 0
    private let stallWarnAfterNs: UInt64 = 15_000_000_000
    private let graphQueue = DispatchQueue(label: "atlas.record.graph")
    private var graphStopped = false
    private var rebuildScheduled = false
    private var rebuildFailures = 0
    private var graphBuilds = 0
    private var graphOutUID = ""
    private var graphMicUID = ""
    private var rateWatched: [AudioObjectID] = []
    private lazy var devicesListener: AudioObjectPropertyListenerBlock = { [weak self] _, _ in
        self?.devicesChanged()
    }
    private lazy var rateListener: AudioObjectPropertyListenerBlock = { [weak self] _, _ in
        self?.rateChanged()
    }
    init(outputPath: String, microphones: [String?] = [nil]) {
        self.microphones = microphones
        self.outputPath = outputPath
        super.init()
    }
    func start() {
        installSignalHandlers()
        installStdinWatcher()
        installParentWatch()
        Task { await self.setup() }
    }
    private func defaultOutputDeviceID() -> AudioObjectID {
        var id = AudioObjectID(kAudioObjectUnknown)
        var addr = AudioObjectPropertyAddress(
            mSelector: kAudioHardwarePropertyDefaultOutputDevice,
            mScope: kAudioObjectPropertyScopeGlobal,
            mElement: kAudioObjectPropertyElementMain)
        var size = UInt32(MemoryLayout<AudioObjectID>.size)
        _ = AudioObjectGetPropertyData(
            AudioObjectID(kAudioObjectSystemObject), &addr, 0, nil, &size, &id)
        return id
    }
    private func deviceUID(_ id: AudioObjectID) -> String? {
        guard id != AudioObjectID(kAudioObjectUnknown) else { return nil }
        var ref: CFString?
        var addr = AudioObjectPropertyAddress(
            mSelector: kAudioDevicePropertyDeviceUID,
            mScope: kAudioObjectPropertyScopeGlobal,
            mElement: kAudioObjectPropertyElementMain)
        var size = UInt32(MemoryLayout<CFString?>.size)
        let status = withUnsafeMutablePointer(to: &ref) {
            AudioObjectGetPropertyData(id, &addr, 0, nil, &size, $0)
        }
        guard status == noErr else { return nil }
        return ref as String?
    }
    private func ownAudioProcessObjects() -> [AudioObjectID] {
        var addr = AudioObjectPropertyAddress(
            mSelector: kAudioHardwarePropertyProcessObjectList,
            mScope: kAudioObjectPropertyScopeGlobal,
            mElement: kAudioObjectPropertyElementMain)
        var size: UInt32 = 0
        guard AudioObjectGetPropertyDataSize(
            AudioObjectID(kAudioObjectSystemObject), &addr, 0, nil, &size) == noErr,
            size > 0 else { return [] }
        var ids = [AudioObjectID](
            repeating: 0, count: Int(size) / MemoryLayout<AudioObjectID>.size)
        guard AudioObjectGetPropertyData(
            AudioObjectID(kAudioObjectSystemObject), &addr, 0, nil, &size, &ids) == noErr
        else { return [] }
        let me = getpid()
        var mine: [AudioObjectID] = []
        for id in ids {
            var pid: pid_t = 0
            var pidAddr = AudioObjectPropertyAddress(
                mSelector: kAudioProcessPropertyPID,
                mScope: kAudioObjectPropertyScopeGlobal,
                mElement: kAudioObjectPropertyElementMain)
            var pidSize = UInt32(MemoryLayout<pid_t>.size)
            guard AudioObjectGetPropertyData(id, &pidAddr, 0, nil, &pidSize, &pid) == noErr
            else { continue }
            if pid == me || pid == getppid() { mine.append(id) }
        }
        return mine
    }
    private func resolveBufferRoles(_ device: AudioObjectID, outUID: String, micUID: String) {
        let counts = inputChannelCounts(device)
        guard counts.count >= 2 else { return }
        let outBuffers = outUID == micUID ? 0 : deviceID(forUID: outUID).map(inputChannelCounts)?.count
        let micBuffers = deviceID(forUID: micUID).map(inputChannelCounts)?.count
        var how = "by position"
        if let outBuffers, let micBuffers, micBuffers >= 1,
           counts.count == outBuffers + micBuffers + 1 {
            micBufferIndex = outBuffers
            tapBufferIndex = outBuffers + micBuffers
        } else if let stereo = counts.firstIndex(where: { $0 >= 2 }) {
            how = "by channel count (positions did not add up)"
            tapBufferIndex = stereo
            micBufferIndex = counts.indices.first(where: { $0 != stereo }) ?? 0
        }
        var rate: Float64 = 0
        var rateAddr = AudioObjectPropertyAddress(
            mSelector: kAudioDevicePropertyNominalSampleRate,
            mScope: kAudioObjectPropertyScopeGlobal,
            mElement: kAudioObjectPropertyElementMain)
        var rateSize = UInt32(MemoryLayout<Float64>.size)
        if AudioObjectGetPropertyData(device, &rateAddr, 0, nil, &rateSize, &rate) == noErr,
           rate > 0 { inputSampleRate = rate }
        let detail = "record: aggregate inputs \(counts) at \(inputSampleRate) Hz — "
            + "mic=buffer \(micBufferIndex), system=buffer \(tapBufferIndex), \(how)\n"
        FileHandle.standardError.write(Data(detail.utf8))
    }
    private func useOnlyOurStreams(_ device: AudioObjectID, _ proc: AudioDeviceIOProcID) {
        let count = inputChannelCounts(device).count
        guard count > 0 else { return }
        let base = MemoryLayout<AudioHardwareIOProcStreamUsage>.size
        let size = base + max(0, count - 1) * MemoryLayout<UInt32>.size
        let raw = UnsafeMutableRawPointer.allocate(
            byteCount: size, alignment: MemoryLayout<AudioHardwareIOProcStreamUsage>.alignment)
        defer { raw.deallocate() }
        raw.initializeMemory(as: UInt8.self, repeating: 0, count: size)
        let usage = raw.assumingMemoryBound(to: AudioHardwareIOProcStreamUsage.self)
        usage.pointee.mIOProc = unsafeBitCast(proc, to: UnsafeMutableRawPointer.self)
        usage.pointee.mNumberStreams = UInt32(count)
        let flagsAt = MemoryLayout<AudioHardwareIOProcStreamUsage>.offset(of: \.mStreamIsOn) ?? 12
        let flags = (raw + flagsAt).assumingMemoryBound(to: UInt32.self)
        for i in 0 ..< count { flags[i] = (i == micBufferIndex || i == tapBufferIndex) ? 1 : 0 }
        var addr = AudioObjectPropertyAddress(
            mSelector: kAudioDevicePropertyIOProcStreamUsage,
            mScope: kAudioObjectPropertyScopeInput,
            mElement: kAudioObjectPropertyElementMain)
        let status = AudioObjectSetPropertyData(device, &addr, 0, nil, UInt32(size), raw)
        var readSize = UInt32(size)
        for i in 0 ..< count { flags[i] = 9 }
        let readStatus = AudioObjectGetPropertyData(device, &addr, 0, nil, &readSize, raw)
        let kept = readStatus == noErr ? (0 ..< count).map { String(flags[$0]) }.joined(separator: ",") : "?"
        FileHandle.standardError.write(Data(
            "record: input streams in use [\(kept)] (set status \(status))\n".utf8))
    }
    private func inputChannelCounts(_ device: AudioObjectID) -> [Int] {
        var addr = AudioObjectPropertyAddress(
            mSelector: kAudioDevicePropertyStreamConfiguration,
            mScope: kAudioObjectPropertyScopeInput,
            mElement: kAudioObjectPropertyElementMain)
        var size: UInt32 = 0
        guard AudioObjectGetPropertyDataSize(device, &addr, 0, nil, &size) == noErr, size > 0
        else { return [] }
        let list = AudioBufferList.allocate(
            maximumBuffers: max(1, Int(size) / MemoryLayout<AudioBuffer>.size))
        defer { free(list.unsafeMutablePointer) }
        guard AudioObjectGetPropertyData(
            device, &addr, 0, nil, &size, list.unsafeMutablePointer) == noErr else { return [] }
        return list.map { Int($0.mNumberChannels) }
    }
    private func deviceID(forUID uid: String) -> AudioObjectID? {
        var addr = AudioObjectPropertyAddress(
            mSelector: kAudioHardwarePropertyTranslateUIDToDevice,
            mScope: kAudioObjectPropertyScopeGlobal,
            mElement: kAudioObjectPropertyElementMain)
        var qualifier: CFString = uid as CFString
        var id = AudioObjectID(kAudioObjectUnknown)
        var size = UInt32(MemoryLayout<AudioObjectID>.size)
        let status = withUnsafeMutablePointer(to: &qualifier) {
            AudioObjectGetPropertyData(
                AudioObjectID(kAudioObjectSystemObject), &addr,
                UInt32(MemoryLayout<CFString>.size), $0, &size, &id)
        }
        return status == noErr && id != AudioObjectID(kAudioObjectUnknown) ? id : nil
    }
    private func setup() async {
        untriedBitRates = encoderBitRates()
        do { try setupWriter() } catch {
            fail("failed to open the output file: \(error.localizedDescription)")
            return
        }
        var failure: String?
        graphQueue.sync {
            guard !self.graphStopped else { return } // stopped before it began
            failure = self.buildGraph()
            if failure == nil { self.watchDevices() }
        }
        if let failure {
            fail(failure)
            return
        }
        stateQueue.async { self.beginTimeline() }
    }
    private func buildGraph() -> String? {
        var failure = "no audio devices available for capture"
        for uid in AudioInputs.candidates(microphones) {
            if let why = buildGraph(micUID: uid) { failure = why; teardownAudio() }
            else { return nil }
        }
        return failure
    }
    private func buildGraph(micUID: String) -> String? {
        guard let outUID = deviceUID(defaultOutputDeviceID())
        else { return "no audio devices available for capture" }
        let desc = CATapDescription(
            stereoGlobalTapButExcludeProcesses: ownAudioProcessObjects())
        desc.isPrivate = true
        desc.muteBehavior = CATapMuteBehavior.unmuted
        var tap = AudioObjectID(kAudioObjectUnknown)
        var status = AudioHardwareCreateProcessTap(desc, &tap)
        guard status == noErr, tap != AudioObjectID(kAudioObjectUnknown) else {
            return "could not tap system audio (status \(status)) — grant Audio Recording "
                + "and Microphone in System Settings > Privacy & Security"
        }
        tapID = tap
        graphBuilds += 1
        let config: [String: Any] = [
            kAudioAggregateDeviceNameKey as String: "Atlas Meeting Capture",
            kAudioAggregateDeviceUIDKey as String:
                "ai.esoteria.atlas.capture.\(getpid()).\(graphBuilds)",
            kAudioAggregateDeviceMainSubDeviceKey as String: outUID,
            kAudioAggregateDeviceIsPrivateKey as String: 1,
            kAudioAggregateDeviceIsStackedKey as String: 0,
            kAudioAggregateDeviceTapAutoStartKey as String: 1,
            kAudioAggregateDeviceSubDeviceListKey as String: [
                [kAudioSubDeviceUIDKey as String: outUID,
                 kAudioSubDeviceDriftCompensationKey as String: 1],
                [kAudioSubDeviceUIDKey as String: micUID,
                 kAudioSubDeviceDriftCompensationKey as String: 1],
            ],
            kAudioAggregateDeviceTapListKey as String: [[
                kAudioSubTapDriftCompensationKey as String: 1,
                kAudioSubTapUIDKey as String: desc.uuid.uuidString,
            ]],
        ]
        var agg = AudioObjectID(kAudioObjectUnknown)
        status = AudioHardwareCreateAggregateDevice(config as CFDictionary, &agg)
        guard status == noErr, agg != AudioObjectID(kAudioObjectUnknown) else {
            teardownAudio()
            return "could not build the capture device (status \(status))"
        }
        aggregateID = agg
        sampleQueue.sync { self.resolveBufferRoles(agg, outUID: outUID, micUID: micUID) }
        var proc: AudioDeviceIOProcID?
        status = AudioDeviceCreateIOProcIDWithBlock(&proc, agg, sampleQueue) {
            [weak self] _, inputData, _, _, _ in
            self?.handleInput(inputData)
        }
        guard status == noErr, let proc else {
            teardownAudio()
            return "could not install the audio callback (status \(status))"
        }
        ioProcID = proc
        useOnlyOurStreams(agg, proc)
        status = AudioDeviceStart(agg, proc)
        guard status == noErr else {
            teardownAudio()
            return "could not start audio capture (status \(status)) — grant Microphone in "
                + "System Settings > Privacy & Security"
        }
        ioProcStarted = true
        graphOutUID = outUID
        graphMicUID = micUID
        watchRate([agg, deviceID(forUID: outUID) ?? AudioObjectID(kAudioObjectUnknown)])
        return nil
    }
    private var watchedDeviceProperties: [AudioObjectPropertySelector] = []
    private func watchDevices() {
        guard watchedDeviceProperties.isEmpty else { return }
        for selector in [kAudioHardwarePropertyDevices, kAudioHardwarePropertyDefaultInputDevice, kAudioHardwarePropertyDefaultOutputDevice] {
            var addr = AudioObjectPropertyAddress(mSelector: selector, mScope: kAudioObjectPropertyScopeGlobal, mElement: kAudioObjectPropertyElementMain)
            if AudioObjectAddPropertyListenerBlock(AudioObjectID(kAudioObjectSystemObject), &addr, graphQueue, devicesListener) == noErr { watchedDeviceProperties.append(selector) }
        }
    }
    private func unwatchDevices() {
        for selector in watchedDeviceProperties {
            var addr = AudioObjectPropertyAddress(mSelector: selector, mScope: kAudioObjectPropertyScopeGlobal, mElement: kAudioObjectPropertyElementMain)
            AudioObjectRemovePropertyListenerBlock(AudioObjectID(kAudioObjectSystemObject), &addr, graphQueue, devicesListener)
        }
        watchedDeviceProperties = []
    }
    private func watchRate(_ devices: [AudioObjectID]) {
        var addr = AudioObjectPropertyAddress(
            mSelector: kAudioDevicePropertyNominalSampleRate,
            mScope: kAudioObjectPropertyScopeGlobal,
            mElement: kAudioObjectPropertyElementMain)
        for device in devices where device != AudioObjectID(kAudioObjectUnknown) {
            if AudioObjectAddPropertyListenerBlock(device, &addr, graphQueue, rateListener) == noErr {
                rateWatched.append(device)
            }
        }
    }
    private func unwatchRate() {
        var addr = AudioObjectPropertyAddress(
            mSelector: kAudioDevicePropertyNominalSampleRate,
            mScope: kAudioObjectPropertyScopeGlobal,
            mElement: kAudioObjectPropertyElementMain)
        for device in rateWatched {
            AudioObjectRemovePropertyListenerBlock(device, &addr, graphQueue, rateListener)
        }
        rateWatched = []
    }
    private func rateChanged() {
        guard !graphStopped, aggregateID != AudioObjectID(kAudioObjectUnknown) else { return }
        var rate: Float64 = 0
        var addr = AudioObjectPropertyAddress(
            mSelector: kAudioDevicePropertyNominalSampleRate,
            mScope: kAudioObjectPropertyScopeGlobal,
            mElement: kAudioObjectPropertyElementMain)
        var size = UInt32(MemoryLayout<Float64>.size)
        guard AudioObjectGetPropertyData(aggregateID, &addr, 0, nil, &size, &rate) == noErr,
              rate > 0 else {
            scheduleRebuild("the capture rate changed")
            return
        }
        var was: Double = 0
        sampleQueue.sync {
            was = self.inputSampleRate
            self.inputSampleRate = rate
        }
        if was != rate {
            FileHandle.standardError.write(Data(
                "record: the capture rate changed \(was) → \(rate) Hz; converters follow\n".utf8))
        }
    }
    private func devicesChanged() {
        guard !graphStopped, !graphOutUID.isEmpty else { return }
        if deviceUID(defaultOutputDeviceID()) != graphOutUID {
            scheduleRebuild("the output device went away")
        } else if deviceID(forUID: graphMicUID) == nil {
            scheduleRebuild("the microphone went away")
        } else if let next = AudioInputs.candidates(microphones).first, next != graphMicUID {
            scheduleRebuild("the preferred microphone changed")
        }
    }
    private func scheduleRebuild(_ reason: String) {
        graphQueue.async {
            guard !self.graphStopped, !self.rebuildScheduled else { return }
            self.rebuildScheduled = true
            self.graphQueue.asyncAfter(deadline: .now() + .milliseconds(500)) {
                self.rebuild(reason)
            }
        }
    }
    private func rebuild(_ reason: String) {
        rebuildScheduled = false
        guard !graphStopped else { return }
        teardownAudio()
        if let failure = buildGraph() {
            rebuildFailures += 1
            FileHandle.standardError.write(Data(
                "record: could not rebuild the capture graph (\(reason)): \(failure)\n".utf8))
            guard rebuildFailures < 15 else { return }
            rebuildScheduled = true
            graphQueue.asyncAfter(deadline: .now() + 2) { self.rebuild(reason) }
            return
        }
        rebuildFailures = 0
        FileHandle.standardError.write(Data("record: rebuilt the capture graph (\(reason))\n".utf8))
    }
    private func teardownAudio() {
        unwatchRate()
        if ioProcStarted, aggregateID != AudioObjectID(kAudioObjectUnknown), let p = ioProcID {
            AudioDeviceStop(aggregateID, p)
        }
        ioProcStarted = false
        if aggregateID != AudioObjectID(kAudioObjectUnknown), let p = ioProcID {
            AudioDeviceDestroyIOProcID(aggregateID, p)
        }
        ioProcID = nil
        if aggregateID != AudioObjectID(kAudioObjectUnknown) {
            AudioHardwareDestroyAggregateDevice(aggregateID)
            aggregateID = AudioObjectID(kAudioObjectUnknown)
        }
        if tapID != AudioObjectID(kAudioObjectUnknown) {
            AudioHardwareDestroyProcessTap(tapID)
            tapID = AudioObjectID(kAudioObjectUnknown)
        }
    }
    /// The rates to try, best first: the highest the AAC encoder reports it takes at or below
    /// `preferredBitRate` (else its highest), then 64 and 48 kbps below that in case the writer
    /// still refuses it.
    private func encoderBitRates() -> [Int] {
        let aacSettings: [String: Any] = [
            AVFormatIDKey: kAudioFormatMPEG4AAC,
            AVSampleRateKey: 16_000,
            AVNumberOfChannelsKey: 2,
        ]
        if let aac = AVAudioFormat(settings: aacSettings),
           let encoder = AVAudioConverter(from: outputFormat, to: aac),
           let rates = encoder.applicableEncodeBitRates {
            offeredBitRates = rates.map { $0.intValue }
        }
        let first = offeredBitRates.filter { $0 <= preferredBitRate }.max()
            ?? offeredBitRates.max() ?? 48_000
        return [first] + [64_000, 48_000].filter { $0 < first }
    }
    /// Opens the writer at the first of `untriedBitRates` it takes, noting why each one before it
    /// was refused.
    private func setupWriter() throws {
        let url = URL(fileURLWithPath: outputPath)
        try? FileManager.default.removeItem(at: url)
        while !untriedBitRates.isEmpty {
            let rate = untriedBitRates.removeFirst()
            let w = try AVAssetWriter(outputURL: url, fileType: .m4a)
            let settings: [String: Any] = [
                AVFormatIDKey: kAudioFormatMPEG4AAC,
                AVSampleRateKey: 16_000,
                AVNumberOfChannelsKey: 2,
                AVEncoderBitRateKey: rate,
            ]
            guard w.canApply(outputSettings: settings, forMediaType: .audio) else {
                refusedBitRates.append("\(rate) bps: the writer can't apply these AAC settings")
                continue
            }
            w.movieFragmentInterval = CMTime(seconds: 10, preferredTimescale: 600)
            let input = AVAssetWriterInput(mediaType: .audio, outputSettings: settings)
            input.expectsMediaDataInRealTime = true
            guard w.canAdd(input) else {
                refusedBitRates.append("\(rate) bps: the writer can't add the AAC input")
                continue
            }
            w.add(input)
            writer = w
            audioInput = input
            bitRate = rate
            return
        }
        throw NSError(domain: "atlas-capture", code: 1, userInfo: [
            NSLocalizedDescriptionKey: "cannot add AAC audio input ("
                + refusedBitRates.joined(separator: "; ") + ")",
        ])
    }
    private func beginTimeline() {
        // The AAC encoder may refuse a rate only here, once it is opened.
        while writer?.startWriting() == false {
            refusedBitRates.append(
                "\(bitRate) bps: startWriting failed: \(String(describing: writer?.error))")
            writer = nil
            audioInput = nil
            do { try setupWriter() } catch {
                fail("writer.startWriting failed: \(error.localizedDescription)")
                return
            }
        }
        guard let started = writer else { fail("writer missing"); return }
        var settled = "record: encoding AAC at \(bitRate) bps; the encoder offers \(offeredBitRates)"
        if !refusedBitRates.isEmpty {
            settled += "; refused " + refusedBitRates.joined(separator: "; ")
        }
        FileHandle.standardError.write(Data((settled + "\n").utf8))
        started.startSession(atSourceTime: .zero)
        timelineStartNs = DispatchTime.now().uptimeNanoseconds
        sessionStarted = true
        FileHandle.standardOutput.write(Data("ready\n".utf8))
        let t = DispatchSource.makeTimerSource(flags: .strict, queue: stateQueue)
        t.schedule(deadline: .now() + .milliseconds(50), repeating: .milliseconds(50))
        t.setEventHandler { [weak self] in self?.drain() }
        t.resume()
        timer = t
        stateQueue.asyncAfter(deadline: .now() + 5) { [weak self] in
            guard let self = self, self.sessionStarted, !self.finishing, !self.stopRequested
            else { return }
            if !self.micFrameArrived {
                let warning = "record: warning: no microphone audio after 5s — mic permission "
                    + "may be denied; recording far-end (system) audio only\n"
                FileHandle.standardError.write(Data(warning.utf8))
                FileHandle.standardOutput.write(Data("warning mic_silent\n".utf8))
            }
        }
    }
    private func handleInput(_ inputData: UnsafePointer<AudioBufferList>) {
        let buffers = UnsafeMutableAudioBufferListPointer(
            UnsafeMutablePointer(mutating: inputData))
        for (index, buffer) in buffers.enumerated() {
            let isMic = index == micBufferIndex
            guard isMic || index == tapBufferIndex else { continue }
            if isMic {
                stateQueue.async { self.micFrameArrived = true }
            }
            let samples = convert(buffer, isMic: isMic)
            if !samples.isEmpty {
                stateQueue.async { self.enqueue(samples, mic: isMic) }
            }
        }
    }
    private func convert(_ buffer: AudioBuffer, isMic: Bool) -> [Float] {
        let channels = Int(buffer.mNumberChannels)
        guard channels > 0, buffer.mDataByteSize > 0, buffer.mData != nil else { return [] }
        let frames = Int(buffer.mDataByteSize) / (4 * channels)
        guard frames > 0 else { return [] }
        guard let inFormat = AVAudioFormat(
            commonFormat: .pcmFormatFloat32, sampleRate: inputSampleRate,
            channels: AVAudioChannelCount(channels), interleaved: channels > 1)
        else { return [] }
        let conv: AVAudioConverter?
        if isMic {
            if micInFormat == nil || !micInFormat!.isEqual(inFormat) {
                micConverter = AVAudioConverter(from: inFormat, to: canonicalFormat)
                micInFormat = inFormat
            }
            conv = micConverter
        } else {
            if systemInFormat == nil || !systemInFormat!.isEqual(inFormat) {
                systemConverter = AVAudioConverter(from: inFormat, to: canonicalFormat)
                systemInFormat = inFormat
            }
            conv = systemConverter
        }
        guard let converter = conv else { return [] }
        var abl = AudioBufferList(mNumberBuffers: 1, mBuffers: buffer)
        guard let inBuf = AVAudioPCMBuffer(
            pcmFormat: inFormat, bufferListNoCopy: &abl, deallocator: nil) else { return [] }
        inBuf.frameLength = AVAudioFrameCount(frames)
        let ratio = canonicalFormat.sampleRate / inFormat.sampleRate
        let cap = AVAudioFrameCount(Double(frames) * ratio) + 64
        guard let outBuf = AVAudioPCMBuffer(
            pcmFormat: canonicalFormat, frameCapacity: max(cap, 64)) else { return [] }
        var provided = false
        var err: NSError?
        let status = converter.convert(to: outBuf, error: &err) { _, statusPtr in
            if provided {
                statusPtr.pointee = .noDataNow
                return nil
            }
            provided = true
            statusPtr.pointee = .haveData
            return inBuf
        }
        if status == .error { return [] }
        guard let ch = outBuf.floatChannelData, outBuf.frameLength > 0 else { return [] }
        return Array(UnsafeBufferPointer(start: ch[0], count: Int(outBuf.frameLength)))
    }
    private func enqueue(_ samples: [Float], mic: Bool) {
        let now = DispatchTime.now().uptimeNanoseconds
        if mic { lastMicInputNs = now } else { lastSysInputNs = now }
        if mic {
            micFIFO.append(contentsOf: samples)
            if micFIFO.count > fifoCap { micFIFO.removeFirst(micFIFO.count - fifoCap) }
        } else {
            systemFIFO.append(contentsOf: samples)
            if systemFIFO.count > fifoCap { systemFIFO.removeFirst(systemFIFO.count - fifoCap) }
        }
    }
    private func pull(_ fifo: inout [Float], _ n: Int) -> [Float] {
        if fifo.isEmpty { return [Float](repeating: 0, count: n) }
        let take = min(n, fifo.count)
        var out = Array(fifo[0 ..< take])
        fifo.removeFirst(take)
        if take < n { out.append(contentsOf: [Float](repeating: 0, count: n - take)) }
        return out
    }
    private func elapsedMs() -> Int64 {
        guard sessionStarted else { return 0 }
        return Int64((DispatchTime.now().uptimeNanoseconds &- timelineStartNs) / 1_000_000)
    }
    private func checkStall() {
        let isStalled = quiet(lastSysInputNs) || quiet(lastMicInputNs)
        let now = DispatchTime.now().uptimeNanoseconds
        if isStalled, !stalled {
            stalled = true
            stallSinceNs = now
            stallRebuildAskedNs = now
            if nothingArriving() {
                stalledWindows += Int64(stallAfterNs / 1_000_000) / windowMs
            }
            FileHandle.standardError.write(Data(
                "record: capture stalled (system quiet: \(quiet(lastSysInputNs)), mic quiet: \(quiet(lastMicInputNs))); rebuilding\n"
                    .utf8))
            scheduleRebuild("the capture stalled")
        } else if isStalled {
            if now &- stallRebuildAskedNs > 10_000_000_000 {
                stallRebuildAskedNs = now
                scheduleRebuild("the capture is still stalled")
            }
            if !stallWarned, now &- stallSinceNs > stallWarnAfterNs {
                stallWarned = true
                FileHandle.standardOutput.write(Data("warning capture_stalled\n".utf8))
            }
        } else if !isStalled, stalled {
            stalled = false
            FileHandle.standardError.write(Data("record: capture resumed\n".utf8))
        }
    }
    private func quiet(_ last: UInt64) -> Bool {
        let now = DispatchTime.now().uptimeNanoseconds
        return last > 0 && now > last && now - last > stallAfterNs
    }
    private func nothingArriving() -> Bool {
        (lastSysInputNs == 0 || quiet(lastSysInputNs)) && (lastMicInputNs == 0 || quiet(lastMicInputNs))
    }
    private func owedWindows() -> Int64 {
        return elapsedMs() / windowMs - totalWindows
    }
    private func drain() {
        guard sessionStarted, !finishing else { return }
        checkStall()
        var n: Int64 = 0
        while n < owedWindows(), n < maxWindowsPerTick {
            if !emitWindow() { break }
            n += 1
        }
    }
    @discardableResult
    private func emitWindow() -> Bool {
        guard let input = audioInput, input.isReadyForMoreMediaData else { return false }
        let sys = pull(&systemFIFO, windowSize)
        let mic = pull(&micFIFO, windowSize)
        var interleaved = [Float](repeating: 0, count: windowSize * 2)
        var sysEnergy: Float = 0
        var micEnergy: Float = 0
        for i in 0 ..< windowSize {
            let s = sys[i], m = mic[i]
            sysEnergy += s * s
            micEnergy += m * m
            let am = m < 0 ? -m : m
            if am > micPeak { micPeak = am }
            interleaved[i * 2] = s > 1 ? 1 : (s < -1 ? -1 : s)
            interleaved[i * 2 + 1] = m > 1 ? 1 : (m < -1 ? -1 : m)
        }
        totalWindows += 1
        if stalled && nothingArriving() { stalledWindows += 1 }
        let n = Float(windowSize)
        let sysAudible = sqrtf(sysEnergy / n) >= audibleRmsFloor
        let micAudible = sqrtf(micEnergy / n) >= audibleRmsFloor
        if sysAudible { sysAudibleWindows += 1 }
        if micAudible { micAudibleWindows += 1 }
        if sysAudible || micAudible { audibleWindows += 1 }
        maybeWarnMicSilent()
        if let sb = makeSampleBuffer(interleaved, frames: windowSize,
                                     pts: CMTime(value: emittedFrames, timescale: 16_000)) {
            input.append(sb)
            emittedFrames += Int64(windowSize)
        }
        return true
    }
    private func maybeWarnMicSilent() {
        guard !micSilentWarned,
              totalWindows >= micDeadMinTotalWindows,
              sysAudibleWindows >= micDeadMinSysAudibleWindows,
              micPeak < micDeadPeakFloor
        else { return }
        micSilentWarned = true
        FileHandle.standardOutput.write(Data("warning mic_silent\n".utf8))
    }
    private func makeSampleBuffer(_ samples: [Float], frames: Int, pts: CMTime)
        -> CMSampleBuffer?
    {
        let byteCount = samples.count * MemoryLayout<Float>.size
        var blockBuffer: CMBlockBuffer?
        guard CMBlockBufferCreateWithMemoryBlock(
            allocator: kCFAllocatorDefault, memoryBlock: nil, blockLength: byteCount,
            blockAllocator: kCFAllocatorDefault, customBlockSource: nil,
            offsetToData: 0, dataLength: byteCount,
            flags: kCMBlockBufferAssureMemoryNowFlag, blockBufferOut: &blockBuffer)
            == kCMBlockBufferNoErr, let bb = blockBuffer else { return nil }
        let copyStatus = samples.withUnsafeBytes { raw -> OSStatus in
            CMBlockBufferReplaceDataBytes(
                with: raw.baseAddress!, blockBuffer: bb, offsetIntoDestination: 0,
                dataLength: byteCount)
        }
        guard copyStatus == kCMBlockBufferNoErr else { return nil }
        var sampleBuffer: CMSampleBuffer?
        var timing = CMSampleTimingInfo(
            duration: CMTime(value: 1, timescale: 16_000),
            presentationTimeStamp: pts, decodeTimeStamp: .invalid)
        var sampleSize = MemoryLayout<Float>.size * 2
        let status = CMSampleBufferCreateReady(
            allocator: kCFAllocatorDefault, dataBuffer: bb,
            formatDescription: outputFormat.formatDescription,
            sampleCount: frames, sampleTimingEntryCount: 1, sampleTimingArray: &timing,
            sampleSizeEntryCount: 1, sampleSizeArray: &sampleSize, sampleBufferOut: &sampleBuffer)
        guard status == noErr else { return nil }
        return sampleBuffer
    }
    func stop() {
        stateQueue.async {
            guard !self.stopRequested else { return }
            self.stopRequested = true
            self.timer?.cancel()
        }
        graphQueue.sync {
            self.graphStopped = true
            self.unwatchDevices()
            self.teardownAudio()
        }
        stateQueue.async { [weak self] in self?.flushAndFinish() }
    }
    private func flushAndFinish() {
        guard !finishing else { return }
        finishing = true
        timer?.cancel()
        guard sessionStarted else {
            FileHandle.standardError.write(Data(
                "record: stopped before capture began; no file finalized\n".utf8))
            exit(2)
        }
        let stopElapsedMs = elapsedMs()
        var guardCount = 0
        while (owedWindows() > 0 || !systemFIFO.isEmpty || !micFIFO.isEmpty), guardCount < 10_000 {
            if let input = audioInput, input.isReadyForMoreMediaData {
                emitWindow()
            } else {
                usleep(1000)
            }
            guardCount += 1
        }
        audioInput?.markAsFinished()
        guard let writer = writer else { exit(1) }
        let audibleMs = audibleWindows * 50
        let totalMs = totalWindows * 50
        if totalMs + 2_000 < stopElapsedMs {
            FileHandle.standardError.write(Data(
                "record: warning: emitted \(totalMs) ms of a \(stopElapsedMs) ms take — the drain lost time\n"
                    .utf8))
        }
        let sysMs = sysAudibleWindows * 50
        let micMs = micAudibleWindows * 50
        let stalledMs = stalledWindows * 50
        FileHandle.standardOutput.write(
            Data("audible audible_ms=\(audibleMs) total_ms=\(totalMs) sys_ms=\(sysMs) mic_ms=\(micMs) elapsed_ms=\(stopElapsedMs) stalled_ms=\(stalledMs)\n"
                .utf8))
        writer.finishWriting { [weak self] in
            let status = self?.writer?.status ?? .failed
            if status != .completed {
                let detail = "record: writer finished with status \(status.rawValue): "
                    + "\(String(describing: self?.writer?.error))\n"
                FileHandle.standardError.write(Data(detail.utf8))
            }
            exit(status == .completed ? 0 : 1)
        }
    }
    private func fail(_ msg: String) {
        FileHandle.standardError.write(Data("record: \(msg)\n".utf8))
        exit(2)
    }
    private func installSignalHandlers() {
        for sig in [SIGTERM, SIGINT] {
            signal(sig, SIG_IGN)
            let src = DispatchSource.makeSignalSource(signal: sig, queue: stateQueue)
            src.setEventHandler { [weak self] in self?.stop() }
            src.resume()
            signalSources.append(src)
        }
    }
    private func installParentWatch() {
        let parent = getppid()
        guard parent > 1 else { return } // already adopted by launchd: no parent to watch
        let src = DispatchSource.makeProcessSource(
            identifier: parent, eventMask: .exit, queue: stateQueue)
        src.setEventHandler { [weak self] in
            FileHandle.standardError.write(Data("record: parent exited; finalizing the take\n".utf8))
            self?.stop()
        }
        src.resume()
        parentWatch = src
        if getppid() != parent { stop() }
    }
    private func installStdinWatcher() {
        Thread.detachNewThread { [weak self] in
            while let line = readLine(strippingNewline: true) {
                if line == "stop" {
                    self?.stop()
                    return
                }
            }
        }
    }
}
