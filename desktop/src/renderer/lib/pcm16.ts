// Mic samples (Float32, 16 kHz) → PCM16 little-endian chunks of 50 ms for the voice socket.

const FIFTY_MS_AT_16KHZ = 800;

export class Pcm16Chunker {
  private samples: number[] = [];

  constructor(
    private readonly onChunk: (chunk: ArrayBuffer) => void,
    private readonly samplesPerChunk = FIFTY_MS_AT_16KHZ,
  ) {}

  push(frame: Float32Array): void {
    for (const sample of frame) this.samples.push(sample);
    while (this.samples.length >= this.samplesPerChunk) {
      this.emit(this.samples.splice(0, this.samplesPerChunk));
    }
  }

  /** Sends what's left: the last words of a take live in this tail. */
  flush(): void {
    if (this.samples.length > 0) this.emit(this.samples.splice(0));
  }

  private emit(samples: number[]): void {
    const pcm = new Int16Array(samples.length);
    samples.forEach((sample, index) => {
      const clipped = Math.max(-1, Math.min(1, sample));
      pcm[index] = clipped < 0 ? clipped * 0x8000 : clipped * 0x7fff;
    });
    this.onChunk(pcm.buffer);
  }
}
