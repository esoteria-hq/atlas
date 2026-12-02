// A bounded complete PCM16 take for failure recovery; overflow never becomes a partial replay.
export const TAKE_AUDIO_BYTES = 19_200_000;

export class TakeAudio {
  private chunks: ArrayBuffer[] | undefined = [];
  private bytes = 0;

  append(pcm: ArrayBuffer): void {
    if (!this.chunks || pcm.byteLength === 0) return;
    if (this.bytes + pcm.byteLength > TAKE_AUDIO_BYTES) {
      this.chunks = undefined;
      return;
    }
    this.chunks.push(pcm.slice(0));
    this.bytes += pcm.byteLength;
  }

  /** Transfers the complete take once; empty or over-limit recordings are unavailable. */
  release(): readonly ArrayBuffer[] | undefined {
    const chunks = this.chunks;
    this.chunks = undefined;
    return chunks?.length ? chunks : undefined;
  }
}
