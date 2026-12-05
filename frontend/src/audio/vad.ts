/**
 * Client-side VAD (Voice Activity Detection) per TECH_PLAN §6.8.
 *
 * Browser echo cancellation on Web Audio playback is unreliable — VAD barge-in
 * is a headphones-only feature (spike result: docs/spike_results.md).
 *
 * Thresholds:
 * - Noise floor: average RMS from first 500 ms
 * - Speech start: 60 ms sustained above threshold
 * - Barge-in: 200 ms sustained speech during playback
 * - Speech end: 700 ms silence
 * - Pre-roll: 200 ms audio buffer before speech start
 */

// VAD thresholds from TECH_PLAN §6.8
const NOISE_FLOOR_DURATION_MS = 500;
const SPEECH_START_MS = 60;
const BARGE_IN_MS = 200;
const SPEECH_END_MS = 700;
const PRE_ROLL_MS = 200;
const FRAME_SIZE_MS = 20;

/**
 * Compute RMS energy of a PCM16 mono frame.
 */
function computeRms(pcm16Frame: ArrayBuffer): number {
  const samples = new Int16Array(pcm16Frame);
  if (samples.length === 0) return 0;

  let sumSquares = 0;
  for (let i = 0; i < samples.length; i++) {
    sumSquares += samples[i] * samples[i];
  }

  return Math.sqrt(sumSquares / samples.length);
}

type VadState = "calibrating" | "idle" | "speaking";

export interface VadEvent {
  type: "speech_start" | "speech_end" | "barge_in";
  preRoll?: ArrayBuffer; // For speech_start: 200 ms pre-roll audio
}

export interface VadCallbacks {
  onSpeechStart: (preRoll: ArrayBuffer) => void;
  onSpeechEnd: () => void;
  onBargeIn: () => void;
}

/**
 * VAD controller implementing §6.8 state machine.
 */
export class VadController {
  private state: VadState = "calibrating";
  private noiseFloor = 0;
  private threshold = 0;

  // Calibration: collect RMS values for first 500 ms
  private calibrationFrames: number[] = [];

  // Pre-roll buffer: last 200 ms of audio (10 frames @ 20 ms each)
  private preRollFrames: ArrayBuffer[] = [];
  private maxPreRollFrames = PRE_ROLL_MS / FRAME_SIZE_MS; // 10

  // Speech detection counters (in frames)
  private sustainedSpeechFrames = 0;
  private silenceFrames = 0;

  // Playback state (set externally)
  private isPlaying = false;

  // Callbacks
  private callbacks: VadCallbacks;

  constructor(callbacks: VadCallbacks) {
    this.callbacks = callbacks;
  }

  /**
   * Process one audio frame (20 ms PCM16 @ 16 kHz).
   */
  processFrame(pcm16Frame: ArrayBuffer): void {
    const rms = computeRms(pcm16Frame);

    // Calibration phase: collect noise floor from first 500 ms
    if (this.state === "calibrating") {
      this.calibrationFrames.push(rms);
      this.preRollFrames.push(pcm16Frame);
      if (this.preRollFrames.length > this.maxPreRollFrames) {
        this.preRollFrames.shift();
      }

      // After 500 ms, compute noise floor and threshold
      const calibrationFrameCount = NOISE_FLOOR_DURATION_MS / FRAME_SIZE_MS; // 25
      if (this.calibrationFrames.length >= calibrationFrameCount) {
        this.noiseFloor =
          this.calibrationFrames.reduce((a, b) => a + b, 0) /
          this.calibrationFrames.length;
        this.threshold = this.noiseFloor * 3;
        this.state = "idle";
        console.log(
          `[VAD] Calibrated: noise=${this.noiseFloor.toFixed(1)}, threshold=${this.threshold.toFixed(1)}`
        );
      }

      return;
    }

    // Update pre-roll buffer
    this.preRollFrames.push(pcm16Frame);
    if (this.preRollFrames.length > this.maxPreRollFrames) {
      this.preRollFrames.shift();
    }

    const isSpeech = rms > this.threshold;

    // State transitions
    if (this.state === "idle") {
      if (isSpeech) {
        this.sustainedSpeechFrames++;
        // Speech start: 60 ms sustained (3 frames @ 20 ms)
        const speechStartFrames = SPEECH_START_MS / FRAME_SIZE_MS;
        if (this.sustainedSpeechFrames >= speechStartFrames) {
          this.state = "speaking";
          // Emit speech_start with pre-roll buffer
          const preRoll = this.mergePreRoll();
          this.callbacks.onSpeechStart(preRoll);
        }
      } else {
        this.sustainedSpeechFrames = 0;
      }
    } else if (this.state === "speaking") {
      if (isSpeech) {
        this.sustainedSpeechFrames++;
        this.silenceFrames = 0;

        // Barge-in: 200 ms sustained speech during playback (10 frames)
        const bargeInFrames = BARGE_IN_MS / FRAME_SIZE_MS;
        if (this.isPlaying && this.sustainedSpeechFrames === bargeInFrames) {
          // Emit barge-in once
          this.callbacks.onBargeIn();
        }
      } else {
        this.silenceFrames++;
        // Speech end: 700 ms silence (35 frames @ 20 ms)
        const speechEndFrames = SPEECH_END_MS / FRAME_SIZE_MS;
        if (this.silenceFrames >= speechEndFrames) {
          this.state = "idle";
          this.sustainedSpeechFrames = 0;
          this.silenceFrames = 0;
          this.callbacks.onSpeechEnd();
        }
      }
    }
  }

  /**
   * Update playback state for barge-in detection.
   */
  setPlaybackState(playing: boolean): void {
    this.isPlaying = playing;
  }

  /**
   * Reset state machine for a new recording session.
   */
  reset(): void {
    this.state = "calibrating";
    this.noiseFloor = 0;
    this.threshold = 0;
    this.calibrationFrames = [];
    this.preRollFrames = [];
    this.sustainedSpeechFrames = 0;
    this.silenceFrames = 0;
    this.isPlaying = false;
  }

  /**
   * Merge pre-roll frames into a single ArrayBuffer.
   */
  private mergePreRoll(): ArrayBuffer {
    const totalBytes = this.preRollFrames.reduce(
      (sum, frame) => sum + frame.byteLength,
      0
    );
    const merged = new Uint8Array(totalBytes);
    let offset = 0;
    for (const frame of this.preRollFrames) {
      merged.set(new Uint8Array(frame), offset);
      offset += frame.byteLength;
    }
    return merged.buffer;
  }
}
