// Vendored from FluidInference/FluidAudio v0.17.1 (commit 5c51c5c), Apache-2.0 —
// see LICENSE in this directory. MODIFIED for Atlas: the preset list is cut to the
// one bundle Atlas ships (`c128SplitW8A8`); the struct, state and result types are
// unchanged.

import Foundation

// MARK: - Configuration

/// Configuration for Nemotron 3 Diarization streaming inference (8-speaker streaming Sortformer).
///
/// Mirrors NeMo `SortformerModules` parameters for `nvidia/Nemotron-3-Diarization`.
/// Latency = (chunkLen + chunkRightContext) * 80 ms.
public struct Nemotron3Config: Sendable {

    // MARK: Architecture (fixed by the checkpoint)

    public let numSpeakers: Int = 8
    public let preEncoderDims: Int = 512
    public let subsamplingFactor: Int = 8
    public let melFeatures: Int = 128
    public let sampleRate: Int = 16000

    /// High-resolution output upsample factor (80 ms encoder frame -> 10 ms output frames).
    public let upsampleFactor: Int = 8

    // MARK: Streaming parameters (must match the converted model's fixed shapes)

    public var chunkLen: Int
    public var chunkLeftContext: Int
    public var chunkRightContext: Int
    public var fifoLen: Int
    public var spkcacheLen: Int
    public var spkcacheUpdatePeriod: Int

    // MARK: Compression constants (NeMo model_config.yaml)

    public var silenceThreshold: Float = 0.2
    public var predScoreThreshold: Float = 0.25
    public var scoresBoostLatest: Float = 0.05
    public var strongBoostRate: Float = 0.75
    public var weakBoostRate: Float = 1.5
    public var minPosScoresRate: Float = 0.5
    public var spkcacheSilFramesPerSpk: Int = 1
    public let maxIndex: Int = 99999

    public var debugMode: Bool = false

    /// Model file name inside the models directory.
    public var modelFileName: String

    /// Split-graph mode: the model contains only the pure-fp transformer+head
    /// (inputs `packed`/`attn_bias`/`output_mask`); feature stacking, the 1024->512
    /// projection, state packing, and mask construction run host-side. Requires
    /// `pre_encode_proj_t.bin` next to the model. Runs 100% ANE-resident.
    public var splitGraph: Bool = false

    // MARK: Derived

    /// Mel frames the CoreML `chunk` input expects: (lc + chunk + rc) * 8.
    public var chunkMelFrames: Int {
        (chunkLeftContext + chunkLen + chunkRightContext) * subsamplingFactor
    }

    /// Encoder frames of the chunk region (physical capacity incl. contexts).
    public var chunkEncFrames: Int {
        chunkLeftContext + chunkLen + chunkRightContext
    }

    /// Packed sequence length of the model output: spkcache + fifo + chunk regions.
    public var packedFrames: Int {
        spkcacheLen + fifoLen + chunkEncFrames
    }

    /// Output frame duration for high-resolution predictions (10 ms).
    public var outputFrameSeconds: Float { 0.01 }

    /// Seconds of audio consumed per streaming step (the chunk core).
    public var chunkSeconds: Double {
        Double(chunkLen * subsamplingFactor) * 0.01
    }

    /// Input-buffer latency in seconds: core + right context.
    public var latencySeconds: Double {
        Double((chunkLen + chunkRightContext) * subsamplingFactor) * 0.01
    }

    /// 10.56 s latency, 10.24 s of audio per call, W8A8-quantized split graph (95 MB,
    /// Neural Engine only). FluidAudio's `c128-split-w8a8`; the one bundle Atlas ships
    /// (ADR-1423 — measured on AMI within 0.3 points of the full-precision model).
    public static let c128SplitW8A8 = Nemotron3Config(
        chunkLen: 128, chunkRightContext: 4, fifoLen: 40, spkcacheUpdatePeriod: 40,
        modelFileName: "Nemotron3Diarizer_c128_split_w8a8.mlmodelc", splitGraph: true)

    public init(
        chunkLen: Int,
        chunkLeftContext: Int = 0,
        chunkRightContext: Int,
        fifoLen: Int,
        spkcacheLen: Int = 264,
        spkcacheUpdatePeriod: Int,
        modelFileName: String,
        splitGraph: Bool = false
    ) {
        self.chunkLen = chunkLen
        self.chunkLeftContext = chunkLeftContext
        self.chunkRightContext = chunkRightContext
        self.fifoLen = fifoLen
        self.spkcacheLen = spkcacheLen
        self.spkcacheUpdatePeriod = spkcacheUpdatePeriod
        self.modelFileName = modelFileName
        self.splitGraph = splitGraph
    }
}

// MARK: - Streaming State

/// Fixed-capacity streaming state, mirroring NeMo's async `StreamingSortformerState` at batch 1.
///
/// `spkcache`/`fifo` are always full physical capacity (zero-padded past the valid length),
/// matching the CoreML model's fixed input shapes.
public struct Nemotron3StreamingState: Sendable {
    /// [spkcacheLen, 512] flattened, valid frames left-packed.
    public var spkcache: [Float]
    public var spkcacheLength: Int
    /// [spkcacheLen, 8] flattened. Meaningful only from the first compression onward.
    public var spkcachePreds: [Float]
    public var spkcacheCompressed: Bool

    /// [fifoLen, 512] flattened, valid frames left-packed.
    public var fifo: [Float]
    public var fifoLength: Int
    /// [fifoLen, 8] flattened.
    public var fifoPreds: [Float]

    public init(config: Nemotron3Config) {
        let d = config.preEncoderDims
        let s = config.numSpeakers
        self.spkcache = [Float](repeating: 0, count: config.spkcacheLen * d)
        self.spkcachePreds = [Float](repeating: 0, count: config.spkcacheLen * s)
        self.spkcacheLength = 0
        self.spkcacheCompressed = false
        self.fifo = [Float](repeating: 0, count: config.fifoLen * d)
        self.fifoPreds = [Float](repeating: 0, count: config.fifoLen * s)
        self.fifoLength = 0
    }
}

// MARK: - Results

/// Per-chunk streaming result at 10 ms resolution.
public struct Nemotron3ChunkResult: Sendable {
    /// Speaker activity probabilities for this chunk's core frames, [frames * 8] flattened,
    /// 10 ms per frame.
    public let probabilities: [Float]
    public let frameCount: Int
    public let numSpeakers: Int
}

/// A contiguous speech segment attributed to one speaker slot (arrival-ordered).
public struct Nemotron3Segment: Sendable {
    public let speakerIndex: Int
    public let startSeconds: Float
    public let endSeconds: Float
}

// MARK: - Errors

public enum Nemotron3Error: Error, LocalizedError {
    case modelLoadFailed(String)
    case inferenceFailed(String)
    case invalidState(String)

    public var errorDescription: String? {
        switch self {
        case .modelLoadFailed(let m): return "Failed to load Nemotron 3 diarization model: \(m)"
        case .inferenceFailed(let m): return "Nemotron 3 diarization inference failed: \(m)"
        case .invalidState(let m): return "Invalid Nemotron 3 diarization state: \(m)"
        }
    }
}
