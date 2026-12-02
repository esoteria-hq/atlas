// Vendored from FluidInference/FluidAudio v0.17.1 (commit 5c51c5c), Apache-2.0 —
// see LICENSE in this directory. MODIFIED for Atlas: the streaming (audio-in) path
// only — `processComplete`, its feature loader, the VAD gate, the profiler and the
// logging are gone. FluidAudio documents and tests the streaming path as frame-exact
// with `processComplete`; Atlas uses it so an hour of audio never sits in memory.

import Accelerate
import Foundation

/// Streaming 8-speaker diarizer backed by NVIDIA's Nemotron 3 Diarization.
///
/// Processes audio in fixed 80 ms-frame chunks through the CoreML forward pass and applies
/// NeMo's async speaker-cache/FIFO update host-side. Output is per-frame speaker activity
/// probability at 10 ms resolution, speaker slots ordered by first arrival.
///
/// - Important: This class is **not** thread-safe.
public final class Nemotron3Diarizer {

    public let config: Nemotron3Config
    private let models: Nemotron3Models
    private let updater: Nemotron3StateUpdater
    private var state: Nemotron3StreamingState

    private var frontend: Nemotron3StreamingFrontend
    private var streamFinished = false
    /// 10 ms output frames emitted so far by the streaming path.
    public private(set) var streamedFrameCount = 0

    public init(config: Nemotron3Config, models: Nemotron3Models) {
        self.config = config
        self.models = models
        self.updater = Nemotron3StateUpdater(config: config, silenceEmbedding: models.silenceEmbedding)
        self.state = Nemotron3StreamingState(config: config)
        self.frontend = Nemotron3StreamingFrontend(config: config)
    }

    public func reset() {
        state = Nemotron3StreamingState(config: config)
        frontend.reset()
        streamFinished = false
        streamedFrameCount = 0
    }

    /// Buffer 16 kHz mono samples. Call `processBufferedAudio()` afterwards to run every
    /// chunk the buffered audio completes.
    public func appendAudio(_ samples: [Float]) {
        precondition(!streamFinished, "appendAudio after finishStream; call reset() first")
        frontend.append(samples)
    }

    /// Run every chunk the buffered audio completes and return their results in order.
    public func processBufferedAudio() throws -> [Nemotron3ChunkResult] {
        try runChunks(final: false)
    }

    /// Flush the tail: pads the stream like center-mode extraction, runs the remaining
    /// (possibly short) chunks, and trims the output to the audio's exact frame count.
    public func finishStream() throws -> [Nemotron3ChunkResult] {
        guard !streamFinished else { return [] }
        streamFinished = true
        return try runChunks(final: true)
    }

    private func runChunks(final: Bool) throws -> [Nemotron3ChunkResult] {
        var results: [Nemotron3ChunkResult] = []
        while let chunk = frontend.nextChunk(final: final) {
            // Each prediction allocates IOSurface-backed arrays; drain per chunk so long
            // ANE runs never exhaust the pool (FluidAudio issue #752).
            var result = try autoreleasepool {
                try step(
                    chunkFeatures: chunk.features, chunkMelLength: chunk.length,
                    leftOffsetMel: chunk.leftOffset, rightOffsetMel: chunk.rightOffset)
            }
            // Trim the tail chunk to the audio's exact 10 ms frame count.
            let remaining = frontend.melFramesComputed - streamedFrameCount
            if final, result.frameCount > remaining {
                let keep = max(remaining, 0)
                result = Nemotron3ChunkResult(
                    probabilities: Array(result.probabilities[0..<(keep * config.numSpeakers)]),
                    frameCount: keep, numSpeakers: config.numSpeakers)
            }
            streamedFrameCount += result.frameCount
            results.append(result)
        }
        return results
    }

    /// Run one streaming step from raw mel features.
    private func step(
        chunkFeatures: [Float],
        chunkMelLength: Int,
        leftOffsetMel: Int,
        rightOffsetMel: Int
    ) throws -> Nemotron3ChunkResult {
        let out = try models.runSplit(
            chunk: chunkFeatures, chunkLength: chunkMelLength, state: state, config: config)
        let sub = config.subsamplingFactor
        let lcEnc = (leftOffsetMel + sub / 2) / sub  // round()
        let rcEnc = (rightOffsetMel + sub - 1) / sub  // ceil()
        return try updater.update(
            state: &state,
            chunkEmbeddings: out.chunkEmbeddings,
            chunkEncLength: out.chunkLength,
            predictions: out.predictions,
            highResPredictions: out.highResPredictions,
            lc: lcEnc,
            rc: rcEnc
        )
    }

    /// Convert frame probabilities into arrival-ordered speaker segments.
    public static func segments(
        probabilities: [Float], frameCount: Int, numSpeakers: Int = 8,
        threshold: Float = 0.5, frameSeconds: Float = 0.01, minDurationSeconds: Float = 0.2
    ) -> [Nemotron3Segment] {
        var result: [Nemotron3Segment] = []
        for spk in 0..<numSpeakers {
            var start: Int? = nil
            for frame in 0...frameCount {
                let active = frame < frameCount && probabilities[frame * numSpeakers + spk] > threshold
                if active, start == nil {
                    start = frame
                } else if !active, let s0 = start {
                    let dur = Float(frame - s0) * frameSeconds
                    if dur >= minDurationSeconds {
                        result.append(
                            Nemotron3Segment(
                                speakerIndex: spk,
                                startSeconds: Float(s0) * frameSeconds,
                                endSeconds: Float(frame) * frameSeconds))
                    }
                    start = nil
                }
            }
        }
        return result.sorted { $0.startSeconds < $1.startSeconds }
    }
}

// MARK: - Streaming Frontend

/// Audio-in front end for the streaming path: incremental mel extraction that is
/// frame-exact with center-padded batch extraction, plus the chunk cadence of NeMo's
/// `streaming_feat_loader`.
struct Nemotron3StreamingFrontend {
    private let config: Nemotron3Config
    /// Pre-emphasis is applied here, before padding, so the extractor runs without it.
    private let mel = AudioMelSpectrogram(preemph: 0)
    private let preemph = AudioMelSpectrogram.defaultPreemph

    private var audio: [Float] = []
    /// Absolute sample index of `audio[0]`.
    private var audioStart = 0
    private var samplesReceived = 0

    private var melCache: [Float] = []
    /// Absolute mel-frame index of `melCache`'s first frame.
    private var melCacheStart = 0
    private(set) var melFramesComputed = 0
    private var nextCoreMel = 0

    init(config: Nemotron3Config) {
        self.config = config
    }

    mutating func reset() {
        audio.removeAll(keepingCapacity: true)
        audioStart = 0
        samplesReceived = 0
        melCache.removeAll(keepingCapacity: true)
        melCacheStart = 0
        melFramesComputed = 0
        nextCoreMel = 0
    }

    mutating func append(_ samples: [Float]) {
        audio.append(contentsOf: samples)
        samplesReceived += samples.count
    }

    /// The next chunk, or nil when the buffered audio does not complete one. With `final`,
    /// the stream is right-padded like center-mode extraction and the trailing (short)
    /// chunks are emitted.
    mutating func nextChunk(final: Bool) -> (features: [Float], length: Int, leftOffset: Int, rightOffset: Int)? {
        computeMel(final: final)
        let sub = config.subsamplingFactor
        let lcMel = config.chunkLeftContext * sub
        let rcMel = config.chunkRightContext * sub
        let coreMel = config.chunkLen * sub
        let total = melFramesComputed
        let coreStart = nextCoreMel
        if final {
            guard coreStart < total else { return nil }
        } else {
            guard coreStart + coreMel + rcMel <= total else { return nil }
        }
        let leftOffset = min(lcMel, coreStart)
        let endFeat = min(coreStart + coreMel, total)
        let rightOffset = min(rcMel, total - endFeat)
        let frames = endFeat + rightOffset - (coreStart - leftOffset)

        let lo = (coreStart - leftOffset - melCacheStart) * config.melFeatures
        var features = Array(melCache[lo..<(lo + frames * config.melFeatures)])
        let capacity = config.chunkMelFrames * config.melFeatures
        if features.count < capacity {
            features.append(contentsOf: repeatElement(0, count: capacity - features.count))
        }

        nextCoreMel = endFeat
        let drop = nextCoreMel - lcMel - melCacheStart
        if drop > 0 {
            melCache.removeFirst(drop * config.melFeatures)
            melCacheStart += drop
        }
        return (features, frames, leftOffset, rightOffset)
    }

    /// Extend the mel cache with every frame whose STFT window is fully available;
    /// `final` zero-pads the right edge exactly like center-mode extraction.
    private mutating func computeMel(final: Bool) {
        let hop = mel.hopLength
        let half = mel.nFFT / 2
        let received = samplesReceived
        let target: Int
        if final {
            // Center-padded frame count: 1 + (N + 2*half - win) / hop.
            target = received > 0 ? 1 + (received + 2 * half - mel.winLength) / hop : 0
        } else {
            target = received >= half ? (received - half) / hop + 1 : 0
        }
        let done = melFramesComputed
        guard target > done else { return }

        // Frame f is centered on sample f*hop; its window spans ±half around it. Like the
        // batch path, pre-emphasize the received samples only, so the zero padding on both
        // edges stays zero rather than picking up a -preemph * x[N-1] spike.
        let sliceStart = done * hop - half
        let sliceEnd = (target - 1) * hop + half
        var slice = [Float](repeating: 0, count: sliceEnd - sliceStart)
        let copyStart = max(sliceStart, 0)
        let copyEnd = min(sliceEnd, received)
        if copyEnd > copyStart {
            let count = copyEnd - copyStart
            let src = copyStart - audioStart
            slice.withUnsafeMutableBufferPointer { dst in
                audio.withUnsafeBufferPointer { buf in
                    let out = dst.baseAddress!.advanced(by: copyStart - sliceStart)
                    let input = buf.baseAddress!.advanced(by: src)
                    var negPreemph = -preemph
                    if src > 0 {
                        // y[n] = x[n] - preemph * x[n-1], seeded from the retained history sample.
                        vDSP_vsma(input - 1, 1, &negPreemph, input, 1, out, 1, vDSP_Length(count))
                    } else {
                        // Stream start: x[-1] is the zero pad.
                        out[0] = input[0]
                        if count > 1 {
                            vDSP_vsma(input, 1, &negPreemph, input + 1, 1, out + 1, 1, vDSP_Length(count - 1))
                        }
                    }
                }
            }
        }

        let (frames, _, _) = mel.computeFlatTransposed(
            audio: slice, paddingMode: .prePadded, expectedFrameCount: target - done)
        melCache.append(contentsOf: frames[0..<((target - done) * config.melFeatures)])
        melFramesComputed = target

        // Keep one sample of pre-emphasis history plus the half window behind the next frame.
        // In the final flush the last frames' windows extend past the received audio (right
        // zero-padding), so the trim point can exceed what is buffered: clamp to `received`.
        let keepFrom = min(max(0, target * hop - half - 1), received)
        if keepFrom > audioStart {
            audio.removeFirst(keepFrom - audioStart)
            audioStart = keepFrom
        }
    }
}
