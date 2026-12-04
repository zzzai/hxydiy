export const SAMPLE_RATE = 16000;
const CHECKPOINT_SECONDS = 5;

export function wavBlob(payload: BlobPart[], samples: number) {
  const header = new ArrayBuffer(44);
  const view = new DataView(header);
  const tag = (at: number, value: string) => {
    for (let i = 0; i < value.length; i++) view.setUint8(at + i, value.charCodeAt(i));
  };
  tag(0, 'RIFF'); view.setUint32(4, 36 + samples * 2, true); tag(8, 'WAVE'); tag(12, 'fmt ');
  view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, 1, true);
  view.setUint32(24, SAMPLE_RATE, true); view.setUint32(28, SAMPLE_RATE * 2, true);
  view.setUint16(32, 2, true); view.setUint16(34, 16, true); tag(36, 'data'); view.setUint32(40, samples * 2, true);
  return new Blob([header, ...payload], { type: 'audio/wav' });
}

export function prepareMeetingAudio() {
  const Context = window.AudioContext || (window as typeof window & { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
  const context = new Context();
  // Resume in the original tap gesture before awaiting the store receipt or microphone permission.
  const ready = context.resume();
  void ready.catch(() => undefined);
  return {context, ready};
}

export class WavRecorder {
  private context?: AudioContext;
  private stream?: MediaStream;
  private processor?: ScriptProcessorNode;
  private source?: MediaStreamAudioSourceNode;
  private gain?: GainNode;
  private buffer = new Float32Array(0);
  private filled = 0;
  private closed = false;
  private checkpoint: (pcm: Blob) => void;
  private meter: (peak: number, seconds: number) => void;
  private interrupt: () => void;
  constructor(checkpoint: (pcm: Blob) => void, meter: (peak: number, seconds: number) => void, interrupt: () => void) {
    this.checkpoint = checkpoint; this.meter = meter; this.interrupt = interrupt;
  }

  async start(prepared = prepareMeetingAudio()) {
    const ctx = this.context = prepared.context;
    await prepared.ready;
    if (this.closed) return;
    const stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } });
    if (this.closed) { stream.getTracks().forEach(track => track.stop()); return; }
    this.stream = stream;

    this.buffer = new Float32Array(Math.round(ctx.sampleRate * CHECKPOINT_SECONDS));
    this.source = ctx.createMediaStreamSource(stream);
    const processor = this.processor = ctx.createScriptProcessor(4096, 1, 1);
    this.gain = ctx.createGain();
    this.gain.gain.value = 0;
    let frames = 0;
    processor.onaudioprocess = event => {
      if (this.closed) return;
      const data = event.inputBuffer.getChannelData(0);
      let peak = 0;
      for (let i = 0; i < data.length; i++) peak = Math.max(peak, Math.abs(data[i]));
      frames += data.length;
      let offset = 0;
      while (!this.closed && offset < data.length) {
        const count = Math.min(data.length - offset, this.buffer.length - this.filled);
        this.buffer.set(data.subarray(offset, offset + count), this.filled);
        this.filled += count; offset += count;
        if (this.filled === this.buffer.length) this.flush();
      }
      this.meter(peak, frames / ctx.sampleRate);
    };
    stream.getAudioTracks().forEach(track => { track.onended = this.interrupt; track.onmute = this.interrupt; });
    ctx.onstatechange = () => { if (!this.closed && ctx.state !== 'running') this.interrupt(); };
    this.source.connect(processor); processor.connect(this.gain); this.gain.connect(ctx.destination);
  }

  private flush() {
    if (!this.context || !this.filled) return;
    const ratio = this.context.sampleRate / SAMPLE_RATE;
    const length = Math.round(this.filled / ratio);
    const bytes = new ArrayBuffer(length * 2);
    const view = new DataView(bytes);
    for (let i = 0; i < length; i++) {
      const pos = i * ratio;
      const left = Math.min(this.filled - 1, Math.floor(pos));
      const first = this.buffer[left];
      const value = first + (this.buffer[Math.min(left + 1, this.filled - 1)] - first) * (pos - left);
      const sample = Math.min(1, Math.max(-1, value));
      view.setInt16(i * 2, sample * (sample < 0 ? 0x8000 : 0x7fff), true);
    }
    this.filled = 0;
    if (length) this.checkpoint(new Blob([bytes]));
  }

  stop() {
    if (this.closed) return;
    this.closed = true;
    this.flush();
    if (this.processor) { this.processor.onaudioprocess = null; this.processor.disconnect(); }
    this.source?.disconnect(); this.gain?.disconnect();
    this.stream?.getTracks().forEach(track => { track.onended = null; track.onmute = null; track.stop(); });
    if (this.context) { this.context.onstatechange = null; void this.context.close().catch(() => undefined); }
  }
}
