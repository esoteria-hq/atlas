// Mic samples (Float32, 16 kHz) → PCM16 little-endian chunks of 50 ms for the voice socket.

const FIFTY_MS_AT_16KHZ = 800;

export class Pcm16Chunker {
  private buffer: Int16Array<ArrayBuffer>;
  private offset = 0;

  constructor(
    private readonly onChunk: (chunk: ArrayBuffer) => void,
    private readonly samplesPerChunk = FIFTY_MS_AT_16KHZ,
  ) {
    this.buffer = new Int16Array(samplesPerChunk);
  }

  push(frame: Float32Array): void {
    const chunkLen = this.samplesPerChunk;
    let buf = this.buffer;
    let out = this.offset;
    for (let i = 0, len = frame.length; i < len; i++) {
      const clipped = Math.max(-1, Math.min(1, frame[i] ?? 0));
      buf[out++] = clipped < 0 ? clipped * 0x8000 : clipped * 0x7fff;
      if (out === chunkLen) {
        const ready = buf;
        buf = new Int16Array(chunkLen);
        this.buffer = buf;
        this.offset = 0;
        out = 0;
        this.onChunk(ready.buffer);
      }
    }
    this.offset = out;
  }

  flush(): void {
    if (this.offset === 0) return;
    const tail = this.buffer.slice(0, this.offset);
    this.offset = 0;
    this.onChunk(tail.buffer);
  }
}
