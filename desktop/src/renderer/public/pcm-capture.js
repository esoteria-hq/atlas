// AudioWorklet: hands each block of mic samples to the page; src/renderer/lib/pcm16.ts frames them.
/* global AudioWorkletProcessor, registerProcessor */
class PcmCapture extends AudioWorkletProcessor {
  constructor() {
    super();
    this.takeId = null;
    this.port.onmessage = ({ data }) => {
      if (data.kind === "start") this.takeId = data.takeId;
      else if (data.kind === "drain") {
        if (this.takeId === data.takeId) this.takeId = null;
        this.port.postMessage({ kind: "drained", takeId: data.takeId });
      }
    };
  }

  process(inputs) {
    const channel = inputs[0]?.[0];
    if (channel && this.takeId) {
      const pcm = channel.slice(0);
      this.port.postMessage({ kind: "audio", takeId: this.takeId, pcm }, [pcm.buffer]);
    }
    return true;
  }
}
registerProcessor("pcm-capture", PcmCapture);
