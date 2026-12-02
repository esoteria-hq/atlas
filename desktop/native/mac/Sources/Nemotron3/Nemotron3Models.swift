// Vendored from FluidInference/FluidAudio v0.17.1 (commit 5c51c5c), Apache-2.0 —
// see LICENSE in this directory. MODIFIED for Atlas: split-graph path only (the
// monolithic `run`, the Hugging Face download and the stale-cache check are gone —
// the desktop app downloads and verifies the bundle itself); the packed input is a
// plain MLMultiArray instead of FluidAudio's page-aligned one; no logging.

@preconcurrency import CoreML
import Accelerate
import Foundation

/// The Nemotron 3 Diarization CoreML model (split graph) plus its two host-side assets:
/// the learned silence embedding and the 1024->512 feature-stacking projection.
public struct Nemotron3Models {
    public let model: MLModel
    /// Learned silence embedding, [512]. Used for disabled frames during cache compression.
    public let silenceEmbedding: [Float]
    /// FeatureStacking projection, [1024, 512] row-major (W^T).
    public let preEncodeProjection: [Float]

    private let packedArray: MLMultiArray
    private let attnBiasArray: MLMultiArray
    private let outputMaskArray: MLMultiArray

    /// Preallocated output backings (fp16, contiguous). Reusing them removes the per-call
    /// output IOSurface allocation — the root cause of pool exhaustion on long ANE runs.
    private let predsBacking: MLMultiArray
    private let hiresBacking: MLMultiArray
    private let predictionOptions: MLPredictionOptions

    public init(
        config: Nemotron3Config,
        model: MLModel,
        silenceEmbedding: [Float],
        preEncodeProjection: [Float]
    ) throws {
        self.model = model
        self.silenceEmbedding = silenceEmbedding
        self.preEncodeProjection = preEncodeProjection

        let t = config.packedFrames
        self.packedArray = try MLMultiArray(
            shape: [1, NSNumber(value: t), NSNumber(value: config.preEncoderDims)], dataType: .float32)
        self.attnBiasArray = try MLMultiArray(shape: [1, 1, 1, NSNumber(value: t)], dataType: .float32)
        self.outputMaskArray = try MLMultiArray(shape: [1, NSNumber(value: t), 1], dataType: .float32)

        // fp16 to match the model's native output precision (CoreML fills them without
        // conversion); plain MLMultiArrays are contiguous, which also simplifies readback.
        let up = config.upsampleFactor
        let s = config.numSpeakers
        self.predsBacking = try MLMultiArray(
            shape: [1, NSNumber(value: t), NSNumber(value: s)], dataType: .float16)
        self.hiresBacking = try MLMultiArray(
            shape: [1, NSNumber(value: t * up), NSNumber(value: s)], dataType: .float16)
        let options = MLPredictionOptions()
        options.outputBackings = [
            "speaker_preds": predsBacking,
            "speaker_preds_10ms": hiresBacking,
        ]
        self.predictionOptions = options
    }

    /// Load from a local directory holding `config.modelFileName`, `learnable_sil_emb.bin`
    /// (512 float32) and `pre_encode_proj_t.bin` ([1024, 512] float32).
    public static func load(
        config: Nemotron3Config,
        directory: URL,
        computeUnits: MLComputeUnits = .all
    ) throws -> Nemotron3Models {
        let modelURL = directory.appendingPathComponent(config.modelFileName)
        guard FileManager.default.fileExists(atPath: modelURL.path) else {
            throw Nemotron3Error.modelLoadFailed("\(config.modelFileName) not found in \(directory.path)")
        }
        let mlConfig = MLModelConfiguration()
        mlConfig.computeUnits = computeUnits
        let model = try MLModel(contentsOf: modelURL, configuration: mlConfig)

        let silURL = directory.appendingPathComponent("learnable_sil_emb.bin")
        guard let silData = try? Data(contentsOf: silURL),
            silData.count == config.preEncoderDims * MemoryLayout<Float>.size
        else {
            throw Nemotron3Error.modelLoadFailed("learnable_sil_emb.bin missing or not 512 floats")
        }
        let projURL = directory.appendingPathComponent("pre_encode_proj_t.bin")
        guard let projData = try? Data(contentsOf: projURL),
            projData.count == 1024 * config.preEncoderDims * MemoryLayout<Float>.size
        else {
            throw Nemotron3Error.modelLoadFailed("pre_encode_proj_t.bin missing or not [1024,512] floats")
        }
        return try Nemotron3Models(
            config: config, model: model,
            silenceEmbedding: silData.withUnsafeBytes { Array($0.bindMemory(to: Float.self)) },
            preEncodeProjection: projData.withUnsafeBytes { Array($0.bindMemory(to: Float.self)) })
    }

    // MARK: - Split-graph inference

    public struct Output {
        /// 80 ms packed predictions [spkcacheLen + fifoLen + chunkEncFrames, 8] flattened.
        public let predictions: [Float]
        /// 10 ms packed predictions [(spkcacheLen + fifoLen + chunkEncFrames) * 8, 8] flattened.
        public let highResPredictions: [Float]
        /// Chunk pre-encode embeddings [chunkEncFrames, 512] flattened.
        public let chunkEmbeddings: [Float]
        /// Valid encoder frames in `chunkEmbeddings`.
        public let chunkLength: Int
    }

    /// Run one streaming step through the split graph: the host does feature stacking, the
    /// 1024->512 projection, state packing, and mask construction; the model is the pure
    /// transformer+head.
    public func runSplit(
        chunk: [Float],
        chunkLength: Int,
        state: Nemotron3StreamingState,
        config: Nemotron3Config
    ) throws -> Output {
        let d = config.preEncoderDims
        let sub = config.subsamplingFactor
        let t = config.packedFrames
        let projection = preEncodeProjection

        // Feature stacking is a pure reshape of the zero-padded fixed-size mel buffer:
        // [mel, 128] row-major == [mel/8, 1024]. Project with one sgemm.
        let encCapacity = config.chunkMelFrames / sub
        var chunkEmbs = [Float](repeating: 0, count: encCapacity * d)
        chunk.withUnsafeBufferPointer { src in
            chunkEmbs.withUnsafeMutableBufferPointer { dst in
                projection.withUnsafeBufferPointer { proj in
                    cblas_sgemm(
                        CblasRowMajor, CblasNoTrans, CblasNoTrans,
                        Int32(encCapacity), Int32(d), Int32(1024),
                        1.0, src.baseAddress, Int32(1024),
                        proj.baseAddress, Int32(d),
                        0.0, dst.baseAddress, Int32(d))
                }
            }
        }
        let encLen = (chunkLength + sub - 1) / sub

        // Pack [spkcache | fifo | chunk] valid frames, zero-pad, build masks.
        let packedPtr = packedArray.dataPointer.bindMemory(to: Float.self, capacity: t * d)
        var pos = 0
        for (buffer, n) in [
            (state.spkcache, state.spkcacheLength), (state.fifo, state.fifoLength),
            (chunkEmbs, encLen),
        ] {
            buffer.withUnsafeBufferPointer { src in
                packedPtr.advanced(by: pos * d).update(from: src.baseAddress!, count: n * d)
            }
            pos += n
        }
        if pos < t {
            packedPtr.advanced(by: pos * d).update(repeating: 0, count: (t - pos) * d)
        }
        let biasPtr = attnBiasArray.dataPointer.bindMemory(to: Float.self, capacity: t)
        let maskPtr = outputMaskArray.dataPointer.bindMemory(to: Float.self, capacity: t)
        biasPtr.update(repeating: 0, count: pos)
        biasPtr.advanced(by: pos).update(repeating: -30000.0, count: t - pos)
        maskPtr.update(repeating: 1, count: pos)
        maskPtr.advanced(by: pos).update(repeating: 0, count: t - pos)

        let inputs = try MLDictionaryFeatureProvider(dictionary: [
            "packed": MLFeatureValue(multiArray: packedArray),
            "attn_bias": MLFeatureValue(multiArray: attnBiasArray),
            "output_mask": MLFeatureValue(multiArray: outputMaskArray),
        ])
        let output = try model.prediction(from: inputs, options: predictionOptions)

        let predsArray = output.featureValue(for: "speaker_preds")?.multiArrayValue ?? predsBacking
        let hiresArray = output.featureValue(for: "speaker_preds_10ms")?.multiArrayValue ?? hiresBacking
        return Output(
            predictions: Self.floats(from: predsArray),
            highResPredictions: Self.floats(from: hiresArray),
            chunkEmbeddings: chunkEmbs,
            chunkLength: encLen
        )
    }

    /// Direct-pointer MLMultiArray -> [Float] copy, honoring strides (reading a strided
    /// array through the contiguous fast path scrambles element order — FluidAudio #612).
    ///
    /// The model's outputs are fp16 with padded rows (e.g. shape [1, T, 8] with row
    /// stride 16), so this does one bulk fp16->fp32 conversion over the padded extent
    /// followed by a single `vDSP_mmov` 2D compaction.
    static func floats(from array: MLMultiArray) -> [Float] {
        let shape = array.shape.map(\.intValue)
        let strides = array.strides.map(\.intValue)
        let count = shape.reduce(1, *)

        // Collapse leading singleton dims to a rows x cols view with unit column stride.
        // All model outputs are [1, R, C]; also handle fully contiguous arrays as one row.
        var rows = 1
        var cols = count
        var rowStride = count
        if let last = strides.last, last == 1 {
            if shape.count >= 2, shape.dropLast(2).allSatisfy({ $0 == 1 }) {
                rows = shape[shape.count - 2]
                cols = shape[shape.count - 1]
                rowStride = strides[strides.count - 2]
            } else if strides == (0..<shape.count).map({ d in shape[(d + 1)...].reduce(1, *) }) {
                rows = 1
                cols = count
                rowStride = count
            } else {
                return floatsViaSubscript(array, count: count)
            }
        } else {
            return floatsViaSubscript(array, count: count)
        }

        let paddedCount = (rows - 1) * rowStride + cols
        var result = [Float](repeating: 0, count: count)

        switch array.dataType {
        case .float32:
            let src = array.dataPointer.bindMemory(to: Float.self, capacity: paddedCount)
            result.withUnsafeMutableBufferPointer { dst in
                vDSP_mmov(
                    src, dst.baseAddress!, vDSP_Length(cols), vDSP_Length(rows),
                    vDSP_Length(rowStride), vDSP_Length(cols))
            }
        #if arch(arm64)
        case .float16:
            let src = array.dataPointer.bindMemory(to: Float16.self, capacity: paddedCount)
            var scratch = [Float](repeating: 0, count: paddedCount)
            let srcBuffer = UnsafeBufferPointer(start: src, count: paddedCount)
            scratch.withUnsafeMutableBufferPointer { dst in
                vDSP.convertElements(of: srcBuffer, to: &dst)
            }
            scratch.withUnsafeBufferPointer { s in
                result.withUnsafeMutableBufferPointer { dst in
                    vDSP_mmov(
                        s.baseAddress!, dst.baseAddress!, vDSP_Length(cols), vDSP_Length(rows),
                        vDSP_Length(rowStride), vDSP_Length(cols))
                }
            }
        #endif
        default:
            return floatsViaSubscript(array, count: count)
        }
        return result
    }

    private static func floatsViaSubscript(_ array: MLMultiArray, count: Int) -> [Float] {
        var result = [Float](repeating: 0, count: count)
        for i in 0..<count {
            result[i] = array[i].floatValue
        }
        return result
    }
}
