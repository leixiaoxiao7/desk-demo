/**
 * Client-side VAD.
 *
 * Speaker playback leaks into the microphone. While assistant audio is
 * audible the threshold is noise × playback multiplier and speech must hold
 * for playbackDurationMs before it counts as an interruption. A gap between
 * sentences uses the normal threshold so the user can cut in. The noise
 * floor is a 3-second 20th percentile, refreshed once a second.
 */

const NOISE_FLOOR_DURATION_MS = 500;
const SPEECH_START_MS = 60;
const SPEECH_END_MS = 700;
const PRE_ROLL_MS = 200;
const FRAME_SIZE_MS = 20;
const NOISE_WINDOW_FRAMES = 150;
const NOISE_UPDATE_FRAMES = 50;
const NOISE_FLOOR_MIN = 100;
const NOISE_FLOOR_MAX = 5000;

export function computeRms(pcm16Frame: ArrayBuffer): number {
  const samples = new Int16Array(pcm16Frame);
  if (samples.length === 0) return 0;

  let sumSquares = 0;
  for (let i = 0; i < samples.length; i++) {
    sumSquares += samples[i] * samples[i];
  }

  return Math.sqrt(sumSquares / samples.length);
}

type VadPhase = "calibrating" | "idle" | "speaking";
type PlaybackState = "idle" | "playing" | "gap";

export interface VadCallbacks {
  onSpeechStart: (preRoll: ArrayBuffer) => void;
  onSpeechEnd: () => void;
  onBargeIn: () => void;
}

export interface VadControllerOptions {
  noiseFloorMultiplier?: number;
  playbackThresholdMultiplier?: number;
  speechStartMs?: number;
  speechEndMs?: number;
  playbackDurationMs?: number;
}

function framesFor(ms: number): number {
  return Math.max(1, Math.round(ms / FRAME_SIZE_MS));
}

/**
 * VAD controller. Thresholds come from hello_ack.vad_config when the
 * capture layer has them; otherwise the defaults match the server.
 */
export class VadController {
  private state: VadPhase = "calibrating";
  private playbackState: PlaybackState = "idle";
  private noiseFloor = 0;
  private normalThreshold = 0;
  private playbackThreshold = 0;
  private currentThreshold = 0;

  private readonly normalMultiplier: number;
  private readonly playbackMultiplier: number;
  private readonly speechStartFrames: number;
  private readonly speechEndFrames: number;
  private readonly playbackDurationFrames: number;

  private calibrationFrames: number[] = [];
  private calibrationTicks = 0;
  private noiseWindow: number[] = [];
  private frameCount = 0;

  private preRollFrames: ArrayBuffer[] = [];
  private maxPreRollFrames = PRE_ROLL_MS / FRAME_SIZE_MS;

  private sustainedSpeechFrames = 0;
  private silenceFrames = 0;

  private callbacks: VadCallbacks;

  constructor(callbacks: VadCallbacks, options: VadControllerOptions = {}) {
    this.callbacks = callbacks;
    this.normalMultiplier = options.noiseFloorMultiplier ?? 3;
    this.playbackMultiplier = options.playbackThresholdMultiplier ?? 8;
    this.speechStartFrames = framesFor(options.speechStartMs ?? SPEECH_START_MS);
    this.speechEndFrames = framesFor(options.speechEndMs ?? SPEECH_END_MS);
    this.playbackDurationFrames = framesFor(options.playbackDurationMs ?? 300);
  }

  processFrame(pcm16Frame: ArrayBuffer): void {
    const rms = computeRms(pcm16Frame);

    this.preRollFrames.push(pcm16Frame);
    if (this.preRollFrames.length > this.maxPreRollFrames) {
      this.preRollFrames.shift();
    }

    if (this.state === "calibrating") {
      this.calibrationTicks++;
      // Echo is not the room. Skip it when building the first estimate.
      if (this.playbackState !== "playing") {
        this.calibrationFrames.push(rms);
        this.pushNoise(rms);
      }
      if (this.calibrationTicks >= NOISE_FLOOR_DURATION_MS / FRAME_SIZE_MS) {
        const ambient = this.calibrationFrames.length;
        const mean =
          ambient > 0
            ? this.calibrationFrames.reduce((a, b) => a + b, 0) / ambient
            : NOISE_FLOOR_MIN;
        // A calibration that only heard the speaker is not a noise floor.
        // Pin it high until a second of real room audio replaces it.
        this.noiseFloor =
          ambient >= 5
            ? Math.max(NOISE_FLOOR_MIN, Math.min(mean, NOISE_FLOOR_MAX))
            : NOISE_FLOOR_MAX;
        this.state = "idle";
        this.recomputeThreshold();
        console.log(
          `[VAD] noise_floor=${this.noiseFloor.toFixed(1)} threshold=${this.currentThreshold.toFixed(1)} playback=${this.playbackState}`
        );
      }
      return;
    }

    if (this.playbackState !== "playing") {
      this.pushNoise(rms);
      this.frameCount++;
      if (this.frameCount % NOISE_UPDATE_FRAMES === 0) {
        this.updateNoiseFloor();
      }
    }

    const isSpeech = rms > this.currentThreshold;
    const startFrames =
      this.playbackState === "playing"
        ? this.playbackDurationFrames
        : this.speechStartFrames;

    if (this.state === "idle") {
      if (isSpeech) {
        this.sustainedSpeechFrames++;
        if (this.sustainedSpeechFrames >= startFrames) {
          this.state = "speaking";
          this.silenceFrames = 0;
          if (this.playbackState !== "idle") {
            this.callbacks.onBargeIn();
          }
          this.callbacks.onSpeechStart(this.mergePreRoll());
        }
      } else {
        this.sustainedSpeechFrames = 0;
      }
      return;
    }

    if (isSpeech) {
      this.sustainedSpeechFrames++;
      this.silenceFrames = 0;
      return;
    }

    this.silenceFrames++;
    if (this.silenceFrames >= this.speechEndFrames) {
      this.state = "idle";
      this.sustainedSpeechFrames = 0;
      this.silenceFrames = 0;
      this.callbacks.onSpeechEnd();
    }
  }

  /**
   * playing + not gap: high threshold for as long as audio is audible.
   * playing + gap: normal threshold, short start, so a pause between
   * sentences is a place the user can cut in.
   */
  setPlaybackState(playing: boolean, isGap = false): void {
    if (playing) {
      this.playbackState = isGap ? "gap" : "playing";
    } else {
      this.playbackState = "idle";
    }
    this.recomputeThreshold();
    console.log(
      `[VAD] Playback state: ${this.playbackState}, threshold: ${this.currentThreshold.toFixed(1)}`
    );
  }

  /** Keep the noise floor; arm the detector for the next utterance. */
  completeUtterance(): void {
    if (this.state === "calibrating") return;
    this.state = "idle";
    this.sustainedSpeechFrames = 0;
    this.silenceFrames = 0;
  }

  reset(): void {
    this.state = "calibrating";
    this.playbackState = "idle";
    this.noiseFloor = 0;
    this.normalThreshold = 0;
    this.playbackThreshold = 0;
    this.currentThreshold = 0;
    this.calibrationFrames = [];
    this.calibrationTicks = 0;
    this.noiseWindow = [];
    this.frameCount = 0;
    this.preRollFrames = [];
    this.sustainedSpeechFrames = 0;
    this.silenceFrames = 0;
  }

  private pushNoise(rms: number): void {
    this.noiseWindow.push(rms);
    if (this.noiseWindow.length > NOISE_WINDOW_FRAMES) {
      this.noiseWindow.shift();
    }
  }

  private updateNoiseFloor(): void {
    if (this.noiseWindow.length < NOISE_UPDATE_FRAMES) return;
    const previous = this.noiseFloor;
    const sorted = [...this.noiseWindow].sort((a, b) => a - b);
    const percentile = sorted[Math.floor(sorted.length * 0.2)];
    const updated = Math.max(NOISE_FLOOR_MIN, Math.min(percentile, NOISE_FLOOR_MAX));
    this.noiseFloor = updated;
    this.recomputeThreshold();
    if (Math.abs(updated - previous) >= 1) {
      console.log(
        `[VAD] noise_floor=${this.noiseFloor.toFixed(1)} threshold=${this.currentThreshold.toFixed(1)} playback=${this.playbackState}`
      );
    }
  }

  private recomputeThreshold(): void {
    this.normalThreshold = this.noiseFloor * this.normalMultiplier;
    this.playbackThreshold = this.noiseFloor * this.playbackMultiplier;
    this.currentThreshold =
      this.playbackState === "playing" ? this.playbackThreshold : this.normalThreshold;
  }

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
