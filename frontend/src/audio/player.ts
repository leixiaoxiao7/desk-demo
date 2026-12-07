/**
 * Audio player for server TTS audio (kind=2 binary frames).
 * Maintains ordered playback queue per turn, handles barge-in interruption.
 */

import { ref } from "vue";
import { getWSClient, sendPlaybackDone, bargeIn, state, getState, onClearAudio } from "../state/session";
import { KIND_SERVER_AUDIO, FLAG_LAST_CHUNK } from "../protocol";
import audioCapture from "./capture";

/**
 * True while TTS audio is waiting on a suspended AudioContext. The browser
 * only lifts that suspension for a gesture in this tab, so the UI has to say
 * so — otherwise the screen shows "正在播放" and the speakers stay silent.
 */
export const audioBlocked = ref(false);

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
  private unsubscribeJson: (() => void) | null = null;
  private unsubscribeClear: (() => void) | null = null;
  private pendingDecodes = 0;
  private audioTurnNo: number | null = null;
  private endedTurns = new Set<number>();
  private playbackSettled = false;
  private suppressEnd = false;
  private discardedTurn: number | null = null;
  private hangoverTimer: ReturnType<typeof setTimeout> | null = null;
  private gapTimer: ReturnType<typeof setTimeout> | null = null;
  private gapTailTimer: ReturnType<typeof setTimeout> | null = null;
  private playGeneration = 0;
  private sessionId: string | null = null;

  async initialize(): Promise<void> {
    if (this.audioContext) return;

    this.audioContext = new AudioContext();
    console.log("[Player] Initialized, state:", this.audioContext.state);
    audioCapture.setPlaybackInterrupt(() => this.stop());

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
    this.unsubscribeClear?.();
    this.unsubscribeClear = onClearAudio(() => {
      this.clearQueue();
      audioCapture.onClearAudio();
    });
    this.unsubscribeJson?.();
    this.unsubscribeJson = getWSClient().onJson((envelope) => {
      if (envelope.type === "hello_ack") {
        const sid = envelope.payload?.session_id;
        if (typeof sid === "string" && sid) this.onSessionChange(sid);
        return;
      }
      if (envelope.type === "turn_end") {
        const turnNo =
          typeof envelope.turn_no === "number"
            ? envelope.turn_no
            : typeof envelope.payload?.turn_no === "number"
              ? envelope.payload.turn_no
              : null;
        this.onTurnEnd(turnNo);
      }
    });
  }

  /**
   * A new session restarts turn numbering from 0 on the server. Turn-scoped
   * markers from the previous session (discardedTurn, endedTurns, settle
   * flags) would otherwise collide with the low turn numbers of the new one
   * and silently mute its first replies — text renders, voice never plays.
   * Same-session reconnects keep the state: server turn numbers continue.
   */
  private onSessionChange(sessionId: string): void {
    if (sessionId === this.sessionId) return;
    console.log(`[Player] Session changed ${this.sessionId} → ${sessionId}; resetting turn tracking`);
    this.sessionId = sessionId;
    this.clearQueue();
    this.discardedTurn = null;
    this.endedTurns.clear();
    this.audioTurnNo = null;
    this.currentTurnNo = null;
    this.playbackSettled = false;
    this.suppressEnd = false;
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
          audioBlocked.value = false;
          if (!this.isPlaying) this.playNext();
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

    if (this.discardedTurn !== null && turnNo <= this.discardedTurn) {
      return;
    }
    if (this.playbackSettled && this.audioTurnNo === turnNo) {
      return;
    }

    // Discard audio from turns older than current
    if (this.currentTurnNo !== null && turnNo < this.currentTurnNo) {
      console.log(`[Player] Discard old turn ${turnNo} (current: ${this.currentTurnNo})`);
      return;
    }

    this.noteTurnAudio(turnNo);
    this.decodeAndEnqueue(turnNo, index, payload);
  }

  private async decodeAndEnqueue(
    turnNo: number,
    index: number,
    payload: ArrayBuffer
  ): Promise<void> {
    this.pendingDecodes++;
    try {
      if (!this.audioContext) {
        await this.initialize();
      }
      if (!this.audioContext) return;
      if (this.discardedTurn !== null && turnNo <= this.discardedTurn) return;

      const audioBuffer = await this.audioContext.decodeAudioData(payload.slice(0));
      if (this.discardedTurn !== null && turnNo <= this.discardedTurn) return;
      if (this.playbackSettled && this.audioTurnNo === turnNo) return;

      const key = `${turnNo}:${index}`;
      this.queue.set(key, { turnNo, index, buffer: audioBuffer });

      if (!this.isPlaying) {
        this.playNext();
      }
    } catch (err) {
      console.error(`[Player] Failed to decode audio turn:${turnNo} idx:${index}:`, err);
    } finally {
      this.pendingDecodes--;
      if (!this.isPlaying && this.queue.size === 0) {
        this.onQueueDrained();
      }
    }
  }

  private onPlaybackEnd(): void {
    if (this.playbackSettled || this.suppressEnd) return;
    this.playbackSettled = true;
    this.isPlaying = false;
    this.clearGapTimeout();

    const finishedTurnNo = this.currentTurnNo;

    if (finishedTurnNo !== null && this.playbackStartTime !== null) {
      const firstAudioMs = Date.now() - this.playbackStartTime;
      sendPlaybackDone(finishedTurnNo, firstAudioMs, this.interrupted);
      console.log(
        `[Player] playback_done turn:${finishedTurnNo} first:${firstAudioMs}ms interrupted:${this.interrupted}`
      );
      this.currentTurnNo = null;
      this.playbackStartTime = null;
      this.interrupted = false;
    }

    // Speaker cone is still moving. Hold the high threshold across that tail
    // so the open mic does not treat the end of the sentence as the user.
    this.armHangover();

    const session = getState();
    if (session.voiceMode === "streamline" && session.autoRestart) {
      console.log("[Player] Streamline mode: auto-restarting");
      const turnNo = session.currentTurn.turnNo ?? finishedTurnNo ?? 0;
      setTimeout(() => {
        void audioCapture.restart(turnNo + 1);
      }, 100);
    } else {
      console.log("[Player] Traditional mode: waiting for user action");
    }
  }

  private onQueueDrained(): void {
    if (this.suppressEnd || this.playbackSettled) return;
    if (this.pendingDecodes > 0 || this.isPlaying || this.queue.size > 0) return;
    if (this.audioTurnNo === null) return;

    const session = getState();
    const holdForGap = session.voiceMode === "streamline" && session.autoRestart;
    if (holdForGap && !this.endedTurns.has(this.audioTurnNo)) {
      this.checkQueueGap();
      return;
    }
    this.onPlaybackEnd();
  }

  /** Silence between sentences. The first 200 ms stays gated: that is tail, not a pause. */
  private checkQueueGap(): void {
    if (this.gapTailTimer !== null || this.gapTimer !== null) return;
    audioCapture.setPlaybackState(true, false);
    this.gapTailTimer = setTimeout(() => {
      this.gapTailTimer = null;
      if (this.isPlaying || this.playbackSettled || this.suppressEnd) return;
      if (this.queue.size > 0 || this.pendingDecodes > 0) return;
      audioCapture.setPlaybackState(true, true);
      console.log("[Player] Queue gap: listening between sentences");
      this.gapTimer = setTimeout(() => {
        this.gapTimer = null;
        if (this.audioTurnNo !== null) this.endedTurns.add(this.audioTurnNo);
        this.onQueueDrained();
      }, 12000);
    }, 200);
  }

  private onTurnEnd(turnNo: number | null): void {
    if (turnNo !== null) this.endedTurns.add(turnNo);
    if (!this.isPlaying && this.queue.size === 0 && this.pendingDecodes === 0) {
      this.onQueueDrained();
    }
  }

  private noteTurnAudio(turnNo: number): void {
    if (this.playbackSettled && this.audioTurnNo === turnNo) return;
    if (this.audioTurnNo === turnNo) return;
    this.clearHangover();
    this.clearGapTimeout();
    this.audioTurnNo = turnNo;
    this.playbackSettled = false;
    this.suppressEnd = false;
  }

  private clearHangover(): void {
    if (this.hangoverTimer !== null) {
      clearTimeout(this.hangoverTimer);
      this.hangoverTimer = null;
    }
  }

  private clearGapTimeout(): void {
    if (this.gapTimer !== null) {
      clearTimeout(this.gapTimer);
      this.gapTimer = null;
    }
    if (this.gapTailTimer !== null) {
      clearTimeout(this.gapTailTimer);
      this.gapTailTimer = null;
    }
  }

  private armHangover(): void {
    this.clearHangover();
    audioCapture.setPlaybackState(true, false);
    const ms = getState().helloAck.vadConfig?.playback_duration_ms ?? 300;
    this.hangoverTimer = setTimeout(() => {
      this.hangoverTimer = null;
      audioCapture.setPlaybackState(false, false);
    }, ms);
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
      this.currentSource = null;
      this.onQueueDrained();
      return;
    }

    const [key, audio] = entries[0];

    // A source started on a suspended context never fires `onended`, which
    // strands every later chunk behind it. Keep this one queued and wait for
    // the gesture that resumes the context.
    if (this.audioContext.state !== "running") {
      console.warn("[Player] AudioContext not running:", this.audioContext.state);
      this.isPlaying = false;
      audioBlocked.value = true;
      this.armResumeListener();
      void this.audioContext.resume();
      return;
    }

    audioBlocked.value = false;
    this.queue.delete(key);

    // Record first audio time (once per turn)
    if (this.currentTurnNo !== audio.turnNo) {
      this.currentTurnNo = audio.turnNo;
      this.playbackStartTime = Date.now();
      this.interrupted = false;
    }

    this.clearHangover();
    this.clearGapTimeout();
    // Audible audio is never a gap, even when this is the last queued chunk.
    audioCapture.setPlaybackState(true, false);

    const source = this.audioContext.createBufferSource();
    source.buffer = audio.buffer;
    source.connect(this.audioContext.destination);

    const generation = this.playGeneration;
    source.onended = () => {
      if (generation !== this.playGeneration) return;
      if (this.currentSource === source) this.currentSource = null;
      this.playNext();
    };

    this.currentSource = source;
    this.isPlaying = true;

    source.start();
    console.log(`[Player] Playing turn:${audio.turnNo} idx:${audio.index}`);
  }

  /** Resume playback from a user gesture (the audio-blocked banner). */
  async resumePlayback(): Promise<void> {
    if (!this.audioContext) await this.initialize();
    await this.audioContext?.resume();
    if (this.audioContext?.state !== "running") return;

    audioBlocked.value = false;
    if (!this.isPlaying) this.playNext();
  }

  /**
   * Drop queued TTS and stop the buffer that is sounding now.
   * Late chunks for this turn stay discarded via discardedTurn.
   */
  clearQueue(): void {
    const queueLength = this.queue.size;
    console.log(`[Player] Clearing queue (${queueLength} chunks) due to barge-in`);
    this.playGeneration++;
    this.suppressEnd = true;
    if (this.audioTurnNo !== null) this.discardedTurn = this.audioTurnNo;
    this.clearHangover();
    this.clearGapTimeout();
    audioBlocked.value = false;
    audioCapture.setPlaybackState(false, false);

    if (this.currentSource) {
      try {
        this.currentSource.stop();
      } catch (err) {
        // Already stopped
      }
      this.currentSource = null;
    }

    this.queue.clear();
    this.isPlaying = false;
    this.interrupted = true;
  }

  stop(): void {
    this.clearQueue();
  }

  /**
   * Mute the in-flight turn without cancelling it (streamline → traditional
   * switch mid-reply): sounding audio stops now and this turn's late chunks
   * are dropped, but the server turn runs to completion so the reply text
   * keeps streaming into the conversation.
   */
  muteActiveTurn(): void {
    this.clearQueue();
    // During "thinking" no chunk of this turn has arrived yet, so cover it
    // explicitly; during "speaking" clearQueue already discarded it.
    const inFlight = state.currentTurn.turnNo;
    if (
      inFlight !== null &&
      (this.discardedTurn === null || inFlight > this.discardedTurn)
    ) {
      this.discardedTurn = inFlight;
    }
  }

  /**
   * True while assistant audio is audible or still queued. Buffered playback
   * outlives the server turn: the server returns to "idle" as soon as it
   * finishes streaming, long before the last chunk finishes playing, so
   * state.phase alone cannot be trusted for barge-in decisions.
   */
  get isPlayingAudio(): boolean {
    return (
      this.isPlaying ||
      this.queue.size > 0 ||
      this.pendingDecodes > 0 ||
      (this.audioTurnNo !== null && !this.playbackSettled && !this.suppressEnd)
    );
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
    audioCapture.markBargeIn();
    bargeIn(state.currentTurn.turnNo ?? this.currentTurnNo ?? 0);
    console.log(`[Player] Interrupt (playing:${playing} phase:${state.phase})`);
    return true;
  }

  release(): void {
    this.stop();
    this.removeResumeListener();
    this.unsubscribeBinary?.();
    this.unsubscribeBinary = null;
    this.unsubscribeJson?.();
    this.unsubscribeJson = null;
    this.unsubscribeClear?.();
    this.unsubscribeClear = null;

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
