/**
 * Audio capture module for recording user microphone input.
 * Downsamples to 16 kHz PCM16 and sends binary frames via WebSocket.
 */

import { getWSClient } from "../state/session";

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
    this._isRecording = true;

    // Tell the server before any frames, so they are not dropped as NOT_RECORDING
    const wsClient = getWSClient();
    wsClient.send("audio_start", {
      format: "pcm16",
      sample_rate: 16000,
    });

    this.workletNode = new AudioWorkletNode(
      this.audioContext,
      "pcm-capture-processor"
    );

    this.workletNode.port.onmessage = (event: MessageEvent) => {
      if (!this._isRecording) return;

      const pcm16Buffer = event.data as ArrayBuffer;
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

    console.log(`[Capture] Recording started (turn ${this.turnNo})`);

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
}

// Singleton instance
const audioCapture = new AudioCapture();

export default audioCapture;
export { audioCapture };
