/**
 * Audio capture module for recording user microphone input.
 * Downsamples to 16 kHz PCM16 and sends binary frames via WebSocket.
 */

import { getWSClient, getState } from "../state/session";
import { VadController } from "./vad";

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
  private vadAutoSendScheduled = false;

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
      this.vadAutoSendScheduled = false;

      // Initialize VAD controller
      this.vadController = new VadController({
        onSpeechStart: (preRoll) => {
          console.log("[Capture] VAD speech start");
          // Send audio_start with pre-roll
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
          // Auto-send audio_end after 700 ms silence
          if (this._isRecording && !this.vadAutoSendScheduled) {
            this.vadAutoSendScheduled = true;
            this.stopRecording();
          }
        },
        onBargeIn: () => {
          console.log("[Capture] VAD barge-in detected");
          const wsClient = getWSClient();
          wsClient.send("barge_in", { turn_no: this.turnNo });
        },
      });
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

      // VAD mode: process frame through VAD
      if (this.vadEnabled && this.vadController) {
        this.vadController.processFrame(pcm16Buffer);
      }

      // Always send frames to server (whether VAD or push-to-talk)
      this.sendFrame(pcm16Buffer);
      this.seq++;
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
    this._isRecording = false;
    this.teardownGraph();

    const wsClient = getWSClient();
    wsClient.send("audio_end", {});

    console.log(`[Capture] Recording stopped (${this.seq} frames sent)`);
  }

  cancelRecording(): void {
    if (!this._isRecording) {
      this.stopRequested = true;
      return;
    }

    this.stopRequested = false;
    this._isRecording = false;
    this.teardownGraph();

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
   * Update VAD playback state (called when assistant starts/stops speaking).
   */
  setPlaybackState(playing: boolean): void {
    if (this.vadController) {
      this.vadController.setPlaybackState(playing);
    }
  }
}

// Singleton instance
const audioCapture = new AudioCapture();

export default audioCapture;
export { audioCapture };
