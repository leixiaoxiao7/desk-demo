/**
 * Audio capture module for recording user microphone input.
 * Downsamples to 16 kHz PCM16 and sends binary frames via WebSocket.
 */

import { getWSClient, getState } from "../state/session";
import { VadController, computeRms } from "./vad";

class AudioCapture {
  private audioContext: AudioContext | null = null;
  private mediaStream: MediaStream | null = null;
  private sourceNode: MediaStreamAudioSourceNode | null = null;
  private workletNode: AudioWorkletNode | null = null;
  private silentGain: GainNode | null = null;
  private seq = 0;
  private turnNo = 0;
  private _isRecording = false;
  private stopRequested = false;

  // VAD controller (enabled when server capability is on)
  private vadController: VadController | null = null;
  private vadEnabled = false;
  // True only between speech_start and speech_end. The mic graph stays up
  // in streamline mode so playback gating can hear the room without streaming
  // every silence frame.
  private uttering = false;
  private playbackPlaying = false;
  private playbackGap = false;
  private interruptPlayback: (() => void) | null = null;
  private bargeInStartTime: number | null = null;

  /** UI hooks for the streamline voice panel. `onLevel` receives a smoothed
   * mic level (0..1) at ~12 Hz while the mic graph is up; `onSpeakingChange`
   * fires on VAD speech start/end (streamline mode) so the panel can tell
   * "listening" apart from "user is talking". Both are optional. */
  onLevel: ((level: number) => void) | null = null;
  onSpeakingChange: ((speaking: boolean) => void) | null = null;
  private smoothedLevel = 0;
  private levelFrameCount = 0;

  /** Start the client-side barge-in clock, just before the event is sent. */
  markBargeIn(): void {
    this.bargeInStartTime = performance.now();
  }

  /** clear_audio arrived: the server has told us to drop playback. */
  onClearAudio(): void {
    if (this.bargeInStartTime == null) return;
    const latency = performance.now() - this.bargeInStartTime;
    console.log(`[Capture] Barge-in client latency: ${latency.toFixed(0)}ms`);
    this.bargeInStartTime = null;
  }

  get isRecording(): boolean {
    return this._isRecording;
  }

  async initialize(): Promise<void> {
    if (this.audioContext) return;

    try {
      // Request microphone with echo cancellation, noise suppression, AGC
      this.mediaStream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
          channelCount: 1,
        },
      });

      // Create AudioContext with device sample rate
      this.audioContext = new AudioContext();

      // Load worklet module
      await this.audioContext.audioWorklet.addModule("/pcm-capture-worklet.js");

      console.log(
        `[Capture] Initialized (device: ${this.audioContext.sampleRate} Hz → 16000 Hz)`
      );
    } catch (err) {
      console.error("[Capture] Failed to initialize:", err);
      throw err;
    }
  }

  async restart(turnNo: number): Promise<void> {
    if (this._isRecording) {
      console.warn("[Capture] Already recording, skip restart");
      return;
    }
    await this.startRecording(turnNo);
  }

  async startRecording(turnNo: number = 0): Promise<void> {
    if (this._isRecording) {
      console.warn("[Capture] Already recording");
      return;
    }

    this.stopRequested = false;

    if (!this.audioContext || !this.mediaStream) {
      await this.initialize();
    }

    if (!this.audioContext || !this.mediaStream) {
      throw new Error("AudioContext not initialized");
    }

    // Resume context if suspended (needs the pointer gesture that started this call)
    if (this.audioContext.state === "suspended") {
      await this.audioContext.resume();
    }

    this.turnNo = turnNo;
    this.seq = 0;

    const state = getState();
    const serverSupportsVAD = Boolean(state.helloAck.capabilities?.continuous_mode);
    this.vadEnabled = serverSupportsVAD && state.voiceMode === "streamline";

    if (this.vadEnabled) {
      console.log("[Capture] Starting in VAD mode (streamline)");
      // VAD mode: start capturing but wait for speech detection
      this._isRecording = true;
      this.uttering = false;

      const vadConfig = state.helloAck.vadConfig;
      this.vadController = new VadController(
        {
          onSpeechStart: (preRoll) => {
            console.log("[Capture] VAD speech start");
            this.uttering = true;
            this.onSpeakingChange?.(true);
            this.seq = 0;
            const wsClient = getWSClient();
            const preRollB64 = this.arrayBufferToBase64(preRoll);
            wsClient.send("audio_start", {
              format: "pcm16",
              sample_rate: 16000,
              pre_roll_b64: preRollB64,
            });
          },
          onSpeechEnd: () => {
            console.log("[Capture] VAD speech end");
            this.endUtterance();
          },
          onBargeIn: () => {
            console.log("[Capture] VAD barge-in detected");
            this.interruptPlayback?.();
            this.markBargeIn();
            const wsClient = getWSClient();
            wsClient.send("barge_in", { turn_no: this.turnNo });
            console.log(`[Capture] Sent barge_in for turn ${this.turnNo}`);
          },
        },
        {
          noiseFloorMultiplier: vadConfig?.noise_floor_multiplier,
          playbackThresholdMultiplier: vadConfig?.playback_threshold_multiplier,
          speechStartMs: vadConfig?.speech_start_ms,
          speechEndMs: vadConfig?.speech_end_ms,
          playbackDurationMs: vadConfig?.playback_duration_ms,
        }
      );
      this.vadController.setPlaybackState(this.playbackPlaying, this.playbackGap);
    } else {
      console.log("[Capture] Starting in PTT mode (traditional)");
      this._isRecording = true;
      const wsClient = getWSClient();
      wsClient.send("audio_start", {
        format: "pcm16",
        sample_rate: 16000,
      });
    }

    this.workletNode = new AudioWorkletNode(
      this.audioContext,
      "pcm-capture-processor"
    );

    this.workletNode.port.onmessage = (event: MessageEvent) => {
      if (!this._isRecording) return;

      const pcm16Buffer = event.data as ArrayBuffer;

      // Feed the voice-panel waveform: EMA of per-frame RMS, emitted every
      // 4th frame (80 ms) so Vue re-renders stay cheap. int16 speech RMS
      // rarely exceeds ~3000 in normal conversation, so clamp there.
      if (this.onLevel) {
        const norm = Math.min(1, computeRms(pcm16Buffer) / 3000);
        this.smoothedLevel = this.smoothedLevel * 0.55 + norm * 0.45;
        this.levelFrameCount += 1;
        if (this.levelFrameCount % 4 === 0) {
          this.onLevel(this.smoothedLevel);
        }
      }

      if (this.vadEnabled && this.vadController) {
        this.vadController.processFrame(pcm16Buffer);
      }

      // Push-to-talk streams the whole hold. Streamline streams only the
      // utterance VAD has accepted, so speaker echo never becomes a turn.
      if (!this.vadEnabled || this.uttering) {
        this.sendFrame(pcm16Buffer);
        this.seq++;
      }
    };

    // Keep the graph pulled by the destination. A worklet with no path to
    // destination is not processed, so push-to-talk sends zero frames.
    this.sourceNode = this.audioContext.createMediaStreamSource(this.mediaStream);
    this.silentGain = this.audioContext.createGain();
    this.silentGain.gain.value = 0;
    this.sourceNode.connect(this.workletNode);
    this.workletNode.connect(this.silentGain);
    this.silentGain.connect(this.audioContext.destination);

    console.log(`[Capture] Recording started (turn ${this.turnNo}, VAD: ${this.vadEnabled})`);

    if (this.stopRequested) {
      this.stopRecording();
    }
  }

  stopRecording(): void {
    if (!this._isRecording) {
      this.stopRequested = true;
      return;
    }

    this.stopRequested = false;
    const wasUttering = this.uttering;
    this._isRecording = false;
    this.uttering = false;
    this.teardownGraph();
    this.resetVoiceHooks();

    if (!this.vadEnabled || wasUttering) {
      getWSClient().send("audio_end", {});
    }

    console.log(`[Capture] Recording stopped (${this.seq} frames sent)`);
  }

  cancelRecording(): void {
    if (!this._isRecording) {
      this.stopRequested = true;
      return;
    }

    this.stopRequested = false;
    this._isRecording = false;
    this.uttering = false;
    this.teardownGraph();
    this.resetVoiceHooks();

    // Reset VAD
    if (this.vadController) {
      this.vadController.reset();
      this.vadController = null;
    }

    const wsClient = getWSClient();
    wsClient.send("audio_cancel", {});

    console.log("[Capture] Recording cancelled");
  }

  private teardownGraph(): void {
    this.sourceNode?.disconnect();
    this.workletNode?.disconnect();
    this.silentGain?.disconnect();
    this.sourceNode = null;
    this.workletNode = null;
    this.silentGain = null;
  }

  release(): void {
    if (this._isRecording) {
      this.cancelRecording();
    }

    if (this.mediaStream) {
      this.mediaStream.getTracks().forEach((track) => track.stop());
      this.mediaStream = null;
    }

    if (this.audioContext) {
      this.audioContext.close();
      this.audioContext = null;
    }

    console.log("[Capture] Released");
  }

  private sendFrame(pcm16Buffer: ArrayBuffer): void {
    const wsClient = getWSClient();
    // Send binary frame: kind=1 (client audio), not last chunk
    wsClient.sendBinary(this.turnNo, this.seq, pcm16Buffer, false);
  }

  private arrayBufferToBase64(buffer: ArrayBuffer): string {
    const bytes = new Uint8Array(buffer);
    let binary = "";
    for (let i = 0; i < bytes.byteLength; i++) {
      binary += String.fromCharCode(bytes[i]);
    }
    return btoa(binary);
  }

  /**
   * Remember the latest playback gate even if the controller is created later.
   * isGap is the silence between TTS sentences, not the last buffered chunk:
   * that chunk is still coming out of the speaker.
   */
  setPlaybackState(playing: boolean, isGap = false): void {
    this.playbackPlaying = playing;
    this.playbackGap = playing && isGap;
    this.vadController?.setPlaybackState(playing, isGap);
  }

  /** Player registers this so a real interruption stops the speaker locally. */
  setPlaybackInterrupt(handler: () => void): void {
    this.interruptPlayback = handler;
  }

  private resetVoiceHooks(): void {
    this.smoothedLevel = 0;
    this.levelFrameCount = 0;
    this.onLevel?.(0);
    this.onSpeakingChange?.(false);
  }

  private endUtterance(): void {
    if (!this.uttering) return;
    this.uttering = false;
    this.onSpeakingChange?.(false);
    this.vadController?.completeUtterance();
    getWSClient().send("audio_end", {});
    console.log("[Capture] Utterance ended; mic stays open");
  }
}

// Singleton instance
const audioCapture = new AudioCapture();

export default audioCapture;
export { audioCapture };
