/**
 * AudioWorkletProcessor for capturing and downsampling audio to 16 kHz PCM16.
 * Receives Float32 audio at device sample rate, downsamples to 16000 Hz,
 * converts to Int16, and sends 320-sample chunks (20 ms) to main thread.
 */

class PcmCaptureProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.sampleRate = sampleRate; // Device sample rate (usually 48000 or 44100)
    this.targetRate = 16000;
    this.chunkSize = 320; // 20 ms at 16 kHz

    this.buffer = [];
    this.phase = 0; // For non-integer resampling ratios
  }

  process(inputs, outputs, parameters) {
    const input = inputs[0];
    if (!input || !input[0]) {
      return true; // Keep processor alive
    }

    const channel = input[0]; // Mono (channel 0)
    const downsampled = this.downsample(channel);

    // Accumulate downsampled samples
    this.buffer.push(...downsampled);

    // Send chunks of 320 samples
    while (this.buffer.length >= this.chunkSize) {
      const chunk = this.buffer.splice(0, this.chunkSize);
      const pcm16 = this.float32ToInt16(chunk);
      this.port.postMessage(pcm16.buffer, [pcm16.buffer]);
    }

    return true; // Keep processor alive
  }

  downsample(samples) {
    const ratio = this.sampleRate / this.targetRate;

    // Integer ratio (e.g., 48000 / 16000 = 3): average every N samples
    if (Number.isInteger(ratio)) {
      const output = [];
      for (let i = 0; i < samples.length; i += ratio) {
        let sum = 0;
        for (let j = 0; j < ratio && i + j < samples.length; j++) {
          sum += samples[i + j];
        }
        output.push(sum / ratio);
      }
      return output;
    }

    // Non-integer ratio (e.g., 44100 / 16000 = 2.75625): linear interpolation
    const output = [];
    for (let i = 0; i < samples.length; i++) {
      this.phase += this.targetRate;

      while (this.phase >= this.sampleRate && i < samples.length) {
        // Interpolate between current and next sample
        const frac = (this.phase - this.sampleRate) / this.targetRate;
        const curr = samples[i];
        const next = i + 1 < samples.length ? samples[i + 1] : curr;
        output.push(curr + (next - curr) * frac);
        this.phase -= this.sampleRate;
      }
    }

    return output;
  }

  float32ToInt16(float32Array) {
    const int16Array = new Int16Array(float32Array.length);
    for (let i = 0; i < float32Array.length; i++) {
      // Clamp to [-1, 1] and convert to Int16
      const clamped = Math.max(-1, Math.min(1, float32Array[i]));
      int16Array[i] = clamped < 0 ? clamped * 0x8000 : clamped * 0x7FFF;
    }
    return int16Array;
  }
}

registerProcessor('pcm-capture-processor', PcmCaptureProcessor);
