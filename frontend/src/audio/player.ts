/**
 * Audio player for server TTS audio (kind=2 binary frames).
 * Maintains ordered playback queue per turn, handles barge-in interruption.
 */

import { getWSClient, sendPlaybackDone, bargeIn, state } from "../state/session";
import type { WSClient } from "../ws/client";
import { KIND_SERVER_AUDIO, FLAG_LAST_CHUNK } from "../protocol";
import audioCapture from "./capture";

interface QueuedAudio {
  turnNo: number;
  index: number;
  buffer: AudioBuffer;
}

class AudioPlayer {
  private audioContext: AudioContext | null = null;
  private queue: Map<string, QueuedAudio> = new Map();
  private currentSource: AudioBufferSourceNode | null = null;
  private currentTurnNo: number | null = null;
  private playbackStartTime: number | null = null;
  private isPlaying = false;
  private interrupted = false;
  private resumeHandler: (() => void) | null = null;
  // Views call initialize() on mount and release() on unmount; a leaked
  // subscription decodes every frame twice and replays the first chunk.
  private unsubscribeBinary: (() => void) | null = null;
  // Staff views feed audio from a per-session monitor client (selected live
  // session) instead of the singleton participant socket.
  private unsubscribeExternal: (() => void) | null = null;

  async initialize(): Promise<void> {
    if (this.audioContext) return;

    this.audioContext = new AudioContext();
    console.log("[Player] Initialized, state:", this.audioContext.state);

    // Autoplay policy: an AudioContext created without a user gesture
    // starts suspended and plays silence. initialize() runs on mount
    // (no gesture), so resume on the first interaction.
    this.armResumeListener();

    // Subscribe to binary frames from server
    this.unsubscribeBinary?.();
    this.unsubscribeBinary = getWSClient().onBinary((header, payload) => {
      if (header.kind === KIND_SERVER_AUDIO) {
        this.handleServerAudio(header.turn_no, header.seq, payload, header.flags);
      }
    });
  }

  /**
   * Play TTS audio from a specific session client (staff monitor view).
   *
   * Reception monitors several sessions through per-session monitor
   * clients; this binds playback to the selected one. Rebinding drops the
   * previous subscription and clears turn tracking — turn numbers restart
   * per session, so a stale currentTurnNo would discard every new frame.
   * Returns an unsubscribe function (call on unmount).
   */
  bindClient(client: WSClient): () => void {
    this.unsubscribeExternal?.();
    this.stop();
    this.currentTurnNo = null;
    this.playbackStartTime = null;
    this.interrupted = false;

    const unsubscribe = client.onBinary((header, payload) => {
      if (header.kind === KIND_SERVER_AUDIO) {
        this.handleServerAudio(header.turn_no, header.seq, payload, header.flags);
      }
    });
    this.unsubscribeExternal = unsubscribe;
    return unsubscribe;
  }

  /**
   * Arm a one-shot gesture listener that resumes a suspended AudioContext.
   * The handler removes itself after a successful resume, so it must be
   * re-armed whenever playback finds the context suspended again (Chrome
   * can re-suspend contexts in long-lived/backgrounded tabs).
   */
  private armResumeListener(): void {
    if (this.resumeHandler) return;
    this.resumeHandler = () => {
      if (!this.audioContext || this.audioContext.state === "running") {
        this.removeResumeListener();
        return;
      }
      this.audioContext.resume().then(() => {
        console.log("[Player] AudioContext resumed, state:", this.audioContext?.state);
        if (this.audioContext?.state === "running") {
          this.removeResumeListener();
        }
      });
    };
    document.addEventListener("pointerdown", this.resumeHandler);
    document.addEventListener("keydown", this.resumeHandler);
  }

  private removeResumeListener(): void {
    if (this.resumeHandler) {
      document.removeEventListener("pointerdown", this.resumeHandler);
      document.removeEventListener("keydown", this.resumeHandler);
      this.resumeHandler = null;
    }
  }

  private handleServerAudio(
    turnNo: number,
    index: number,
    payload: ArrayBuffer,
    flags: number
  ): void {
    console.log(
      `[Player] enqueue turn:${turnNo} idx:${index} bytes:${payload.byteLength}${
        flags & FLAG_LAST_CHUNK ? " LAST" : ""
      }`
    );

    // Discard audio from turns older than current
    if (this.currentTurnNo !== null && turnNo < this.currentTurnNo) {
      console.log(`[Player] Discard old turn ${turnNo} (current: ${this.currentTurnNo})`);
      return;
    }

    // Decode audio (server sends WAV or MP3)
    this.decodeAndEnqueue(turnNo, index, payload);
  }

  private async decodeAndEnqueue(
    turnNo: number,
    index: number,
    payload: ArrayBuffer
  ): Promise<void> {
    if (!this.audioContext) {
      await this.initialize();
    }

    if (!this.audioContext) return;

    try {
      const audioBuffer = await this.audioContext.decodeAudioData(payload.slice(0));
      const key = `${turnNo}:${index}`;
      this.queue.set(key, { turnNo, index, buffer: audioBuffer });

      // Start playback if not already playing
      if (!this.isPlaying) {
        this.playNext();
      }
    } catch (err) {
      console.error(`[Player] Failed to decode audio turn:${turnNo} idx:${index}:`, err);
    }
  }

  private playNext(): void {
    if (!this.audioContext) return;

    // Find next audio to play (lowest turnNo, then lowest index)
    const entries = Array.from(this.queue.entries()).sort((a, b) => {
      const audioA = a[1];
      const audioB = b[1];
      if (audioA.turnNo !== audioB.turnNo) {
        return audioA.turnNo - audioB.turnNo;
      }
      return audioA.index - audioB.index;
    });

    if (entries.length === 0) {
      this.isPlaying = false;

      // Notify VAD: playback stopped
      audioCapture.setPlaybackState(false);

      // Send playback_done if we finished a turn
      if (this.currentTurnNo !== null && this.playbackStartTime !== null) {
        const firstAudioMs = Date.now() - this.playbackStartTime;
        sendPlaybackDone(this.currentTurnNo, firstAudioMs, this.interrupted);
        console.log(
          `[Player] playback_done turn:${this.currentTurnNo} first:${firstAudioMs}ms interrupted:${this.interrupted}`
        );
        this.currentTurnNo = null;
        this.playbackStartTime = null;
        this.interrupted = false;
      }
      return;
    }

    const [key, audio] = entries[0];
    this.queue.delete(key);

    // Record first audio time (once per turn)
    if (this.currentTurnNo !== audio.turnNo) {
      this.currentTurnNo = audio.turnNo;
      this.playbackStartTime = Date.now();
      this.interrupted = false;

      // Notify VAD: playback started
      audioCapture.setPlaybackState(true);
    }

    // Belt and braces: if the context is suspended (no gesture yet, or
    // Chrome re-suspended a long-lived tab), nudge it and re-arm the
    // gesture listener — without this the tab stays silent forever.
    if (this.audioContext.state !== "running") {
      console.warn("[Player] AudioContext not running:", this.audioContext.state);
      this.audioContext.resume();
      this.armResumeListener();
    }

    // Create and play audio source
    const source = this.audioContext.createBufferSource();
    source.buffer = audio.buffer;
    source.connect(this.audioContext.destination);

    source.onended = () => {
      this.currentSource = null;
      this.playNext(); // Play next chunk
    };

    this.currentSource = source;
    this.isPlaying = true;

    source.start();
    console.log(`[Player] Playing turn:${audio.turnNo} idx:${audio.index}`);
  }

  stop(): void {
    console.log("[Player] Stop (barge-in)");

    // Notify VAD: playback stopped
    audioCapture.setPlaybackState(false);

    // Stop current playback
    if (this.currentSource) {
      try {
        this.currentSource.stop();
      } catch (err) {
        // Already stopped
      }
      this.currentSource = null;
    }

    // Clear queue
    this.queue.clear();
    this.isPlaying = false;
    this.interrupted = true;

    // Don't send playback_done here - barge_in event handles turn cancellation
  }

  /**
   * True while assistant audio is audible or still queued. Buffered playback
   * outlives the server turn: the server returns to "idle" as soon as it
   * finishes streaming, long before the last chunk finishes playing, so
   * state.phase alone cannot be trusted for barge-in decisions.
   */
  get isPlayingAudio(): boolean {
    return this.isPlaying || this.queue.size > 0;
  }

  /**
   * Barge in from any user input (push-to-talk or text). Stops buffered
   * playback locally and asks the server to cancel the in-flight turn so no
   * further audio streams in. Safe when idle: sends nothing, returns false.
   */
  interrupt(): boolean {
    const playing = this.isPlayingAudio;
    const inFlight = state.phase !== "idle";
    if (!playing && !inFlight) return false;

    if (playing) {
      this.stop();
    }
    // turn_no is advisory: the server cancels whatever turn is active.
    bargeIn(state.currentTurn.turnNo ?? this.currentTurnNo ?? 0);
    console.log(`[Player] Interrupt (playing:${playing} phase:${state.phase})`);
    return true;
  }

  release(): void {
    this.stop();
    this.removeResumeListener();
    this.unsubscribeBinary?.();
    this.unsubscribeBinary = null;
    this.unsubscribeExternal?.();
    this.unsubscribeExternal = null;

    if (this.audioContext) {
      this.audioContext.close();
      this.audioContext = null;
    }

    console.log("[Player] Released");
  }
}

// Singleton instance
const audioPlayer = new AudioPlayer();

export default audioPlayer;
export { audioPlayer };
