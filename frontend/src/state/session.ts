/**
 * Vue 3 reactive session state store.
 * Dispatches all SERVER_EVENTS from the WebSocket client.
 */

import { markRaw, reactive, ref } from "vue";
import {
  WSClient,
  type WSClientOptions,
  stripUrlSessionId,
  SESSION_ID_PREFIX,
} from "../ws/client";
import type {
  Envelope,
  ProfileView,
  ActionView,
  MemoryView,
  SourceItem,
  TurnSummary,
  Lang,
  LangMode,
  SpeakerAction,
  VoiceMode,
} from "../protocol";

export type { VoiceMode };
import { SERVER_EVENTS } from "../protocol";

// Conversation message
export interface Message {
  role: "user" | "assistant";
  text: string;
  lang?: Lang;
  sourceLabels?: string[];
  index?: number;
  /** Turn number from the envelope; sentence index restarts at 0 each turn,
   * so identity must be (turnNo, index), not index alone. */
  turnNo?: number | null; // -1 = optimistic human reply pending server ack
  /** Sender type: "ai" for AI agent, "human" for human receptionist, undefined for user/legacy */
  senderType?: "ai" | "human";
}

export interface SpeakerMismatch {
  turnNo: number | null;
  similarity: number;
  action: SpeakerAction;
}

export interface SessionEndInfo {
  sessionId: string;
  endedBy: "patient" | "staff" | "unknown";
  endedAt: string;
  messageCount: number;
}

export type SessionPhase =
  | "idle"
  | "listening"
  | "capturing"
  | "thinking"
  | "speaking"
  | "handoff"
  | "transcribing"
  | "processing";

export interface VadConfig {
  noise_floor_multiplier: number;
  speech_start_ms: number;
  speech_end_ms: number;
  barge_in_ms: number;
  playback_threshold_multiplier?: number;
  playback_duration_ms?: number;
}

// Session state
export interface SessionState {
  // Connection
  connected: boolean;
  helloAck: {
    sessionId: string | null;
    /** Human-readable call reference (会话编号) assigned by the server. */
    sessionRef: string | null;
    restored: boolean;
    serverVersion: string | null;
    providers: Record<string, string>;
    langgraph: boolean;
    capabilities: Record<string, boolean | undefined>;
    vadConfig: VadConfig | null;
  };

  voiceMode: VoiceMode;
  autoRestart: boolean;

  // Current state
  phase: SessionPhase;
  langMode: LangMode;
  replyLang: Lang | null;
  patient: ProfileView | null;
  pending: ActionView | null;

  // Conversation
  conversation: Message[];

  // Turn context
  sources: SourceItem[];
  memory: MemoryView[];
  currentTurn: {
    turnNo: number | null;
    transcriptPartial: string;
    routeSelected: { skill: string; method: string; score: number | null } | null;
    toolCalls: Array<{ callId: string; name: string; ok: boolean; errorCode: string | null; ms: number }>;
  };

  // Turn history (for Trace panel)
  traces: TurnSummary[];

  // Handoff
  handoff: { handoffId: string; reason: string } | null;

  // L4 speaker check. log_only records it; warn_user opens the confirm dialog.
  speakerMismatch: SpeakerMismatch | null;

  // Errors
  lastError: { code: string; message: string; retryable: boolean; turnNo: number | null } | null;

  ended: SessionEndInfo | null;
}

export const createEmptySessionState = (): SessionState => ({
  connected: false,
  helloAck: {
    sessionId: null,
    sessionRef: null,
    restored: false,
    serverVersion: null,
    providers: {},
    langgraph: false,
    capabilities: {},
    vadConfig: null,
  },
  voiceMode: "traditional",
  autoRestart: false,
  phase: "idle",
  langMode: "auto",
  replyLang: null,
  patient: null,
  pending: null,
  conversation: [],
  sources: [],
  memory: [],
  currentTurn: {
    turnNo: null,
    transcriptPartial: "",
    routeSelected: null,
    toolCalls: [],
  },
  traces: [],
  handoff: null,
  speakerMismatch: null,
  lastError: null,
  ended: null,
});

const initialState = createEmptySessionState;

const state = reactive<SessionState>(initialState());

export interface SessionHandle {
  state: SessionState;
  client: WSClient;
}

export function createSessionHandle(opts: WSClientOptions): SessionHandle {
  const client = markRaw(new WSClient(opts));
  const sessionState = reactive<SessionState>(initialState());
  client.onJson((envelope: Envelope) => {
    if (!SERVER_EVENTS.has(envelope.type)) {
      console.warn("[Session] Unknown server event:", envelope.type);
      return;
    }
    applyServerEvent(sessionState, envelope);
  });
  return { state: sessionState, client };
}

export const focusedForeignSessionId = ref<string | null>(null);

export const lastEndedNotice = ref<SessionEndInfo | null>(null);

let endingLocally = false;
let endFallbackTimer: number | null = null;
let pendingFollowSid: string | null = null;

const wsClient = new WSClient();

const clearAudioHandlers = new Set<() => void>();

/** Primary-session hook for clear_audio. Staff mirrors must not stop local playback. */
export function onClearAudio(handler: () => void): () => void {
  clearAudioHandlers.add(handler);
  return () => {
    clearAudioHandlers.delete(handler);
  };
}

// Subscribe to WebSocket events
wsClient.onJson((envelope: Envelope) => {
  if (!SERVER_EVENTS.has(envelope.type)) {
    console.warn("[Session] Unknown server event:", envelope.type);
    return;
  }

  dispatchServerEvent(envelope);
});

function dispatchServerEvent(envelope: Envelope): void {
  if (envelope.type === "clear_audio") {
    console.log("[Session] Received clear_audio event");
    for (const handler of clearAudioHandlers) handler();
  }
  applyServerEvent(state, envelope);
  if (
    envelope.type === "session_ended" &&
    envelope.payload.session_id === state.helloAck.sessionId
  ) {
    const endedBy =
      (envelope.payload.ended_by as SessionEndInfo["endedBy"]) || "unknown";
    const endedAt = envelope.payload.ended_at as string;
    if (endingLocally) {
      finishLocalEnd(endedBy, endedAt);
    } else {
      wsClient.disconnect();
      state.connected = false;
      if (pendingFollowSid) {
        followSession(pendingFollowSid);
      }
    }
  }
}

/**
 * Apply server events to a session state object (§12.2 and §13.3).
 */
export function applyServerEvent(target: SessionState, envelope: Envelope): void {
  const { type, payload, turn_no } = envelope;

  switch (type) {
    case "hello_ack": {
      const capabilities = payload.capabilities || {};
      target.helloAck = {
        sessionId: payload.session_id,
        sessionRef: payload.session_ref ?? null,
        restored: payload.restored,
        serverVersion: payload.server_version,
        providers: payload.providers || {},
        langgraph: payload.langgraph || false,
        capabilities,
        vadConfig: (payload.vad_config as VadConfig | undefined) ?? null,
      };
      target.connected = true;
      target.speakerMismatch = null;
      break;
    }

    case "state":
      target.phase = payload.phase as SessionPhase;
      target.langMode = payload.lang_mode;
      target.replyLang = payload.reply_lang;
      target.patient = payload.patient;
      target.pending = payload.pending;
      // Server-held voice mode: keeps participant UI after a resume and lets
      // monitor handles (前台 / 语音通话 chips) display the session's mode.
      if (payload.voice_mode === "traditional" || payload.voice_mode === "streamline") {
        target.voiceMode = payload.voice_mode;
        if (payload.voice_mode === "traditional") {
          target.autoRestart = false;
        }
      }
      break;

    case "transcript_partial":
      target.currentTurn.transcriptPartial = payload.text;
      break;

    case "transcript_final":
      if (payload.text?.trim()) {
        target.conversation.push({
          role: "user",
          text: payload.text,
          lang: payload.lang,
        });
      }
      if (
        lastEndedNotice.value &&
        lastEndedNotice.value.sessionId !== target.helloAck.sessionId
      ) {
        lastEndedNotice.value = null;
      }
      target.currentTurn.transcriptPartial = "";
      target.currentTurn.turnNo = turn_no;
      break;

    case "session_ended": {
      if (payload.session_id !== target.helloAck.sessionId) break;
      const endedBy =
        (payload.ended_by as SessionEndInfo["endedBy"]) || "unknown";
      const endedAt = payload.ended_at as string;
      const info: SessionEndInfo = {
        sessionId: payload.session_id,
        endedBy,
        endedAt,
        messageCount: target.conversation.length,
      };
      target.ended = info;
      lastEndedNotice.value = info;
      break;
    }

    case "route_selected":
      target.currentTurn.routeSelected = {
        skill: payload.skill,
        method: payload.method,
        score: payload.score,
      };
      break;

    case "assistant_sentence": {
      // Add or update assistant message. Sentence index restarts at 0
      // every turn, so match on (turn_no, index) — matching index alone
      // overwrote the previous turn's bubble instead of appending.
      const senderType = (payload.sender_type as "ai" | "human") || "ai";
      const provisionalIdx = target.conversation.findIndex(
        (m) =>
          m.role === "assistant" &&
          m.senderType === "human" &&
          m.turnNo === -1 &&
          m.text === payload.display_text
      );
      if (provisionalIdx >= 0) {
        const row = target.conversation[provisionalIdx];
        row.text = payload.display_text;
        row.lang = payload.lang;
        row.sourceLabels = payload.source_labels;
        row.index = payload.index;
        row.turnNo = turn_no ?? null;
        row.senderType = senderType;
        break;
      }
      const existingMsg = target.conversation.find(
        (m) =>
          m.role === "assistant" &&
          m.index === payload.index &&
          m.turnNo === (turn_no ?? null)
      );
      if (existingMsg) {
        existingMsg.text = payload.display_text;
        existingMsg.sourceLabels = payload.source_labels;
        existingMsg.senderType = senderType;
      } else {
        target.conversation.push({
          role: "assistant",
          text: payload.display_text,
          lang: payload.lang,
          sourceLabels: payload.source_labels,
          index: payload.index,
          turnNo: turn_no ?? null,
          senderType,
        });
      }
      break;
    }

    case "sources":
      target.sources = payload.items;
      break;

    case "tool_started":
      // Record tool call start
      const existingCall = target.currentTurn.toolCalls.find((c) => c.callId === payload.call_id);
      if (!existingCall) {
        target.currentTurn.toolCalls.push({
          callId: payload.call_id,
          name: payload.name,
          ok: false,
          errorCode: null,
          ms: 0,
        });
      }
      break;

    case "tool_finished":
      // Update tool call result
      const call = target.currentTurn.toolCalls.find((c) => c.callId === payload.call_id);
      if (call) {
        call.ok = payload.ok;
        call.errorCode = payload.error_code;
        call.ms = payload.ms;
      }
      break;

    case "action_proposed":
      target.pending = payload.action;
      break;

    case "action_updated":
      target.pending = payload.action;
      break;

    case "action_result":
      target.pending = payload.view;
      break;

    case "patient_identified":
      target.patient = payload.profile;
      break;

    case "memory_updated":
      target.memory = payload.items;
      if (payload.profile) {
        target.patient = payload.profile;
      }
      break;

    case "handoff_created":
      target.handoff = {
        handoffId: payload.handoff_id,
        reason: payload.reason,
      };
      break;

    case "turn_cancelled":
      target.currentTurn.transcriptPartial = "";
      target.currentTurn.routeSelected = null;
      target.currentTurn.toolCalls = [];
      break;

    case "turn_end":
      if (target.voiceMode === "streamline") {
        target.autoRestart = Boolean(payload.auto_restart);
      }
      if (turn_no != null) {
        target.currentTurn.turnNo = turn_no;
      }
      break;

    case "clear_audio":
      break;

    case "speaker_mismatch":
      target.speakerMismatch = {
        turnNo: (payload.turn_no ?? turn_no) as number | null,
        similarity: Number(payload.similarity),
        action: payload.action as SpeakerAction,
      };
      console.warn("[Session] Speaker mismatch detected:", payload);
      break;

    case "turn_summary":
      target.traces.push(payload.summary);
      target.currentTurn.turnNo = null;
      target.currentTurn.routeSelected = null;
      target.currentTurn.toolCalls = [];
      break;

    case "conversation_snapshot":
      target.conversation = payload.messages.map((msg: any) => ({
        role: msg.role,
        text: msg.text,
        lang: msg.lang,
        turnNo: msg.turnNo,
        index: msg.index,
        sourceLabels: msg.sourceLabels,
        senderType: msg.senderType || (msg.role === "assistant" ? "ai" : undefined),
      }));
      break;

    case "error":
      target.lastError = {
        code: payload.code,
        message: payload.message,
        retryable: payload.retryable,
        turnNo: payload.turn_no,
      };
      break;

    case "pong":
      // Pong response (not used in T17/T18 UI)
      break;

    default:
      console.warn("[Session] Unhandled server event:", type);
  }
}

/**
 * Connect to the server and send hello.
 * @param langMode Language mode: "auto" | "yue" | "en" | "zh"
 * @param patientId Signed-in patient, for views that know who the caller is.
 *   The server then loads that patient's profile and soft memories up front
 *   instead of waiting to identify them mid-conversation.
 */
export function connectSession(
  langMode: LangMode = "auto",
  patientId: string | null = null,
): void {
  const roleMismatch = focusedForeignSessionId.value !== null;
  const configMismatch = !wsClient.isConfiguredFor({ role: "participant", patientId });

  if (roleMismatch || configMismatch) {
    focusedForeignSessionId.value = null;
    wsClient.disconnect();
    Object.assign(state, initialState());
    wsClient.configure({
      role: "participant",
      patientId,
      sessionId: null,
      persist: true,
    });
  }

  state.langMode = langMode;
  wsClient.connect(langMode, patientId);
}

export function focusSession(sid: string): void {
  const langMode = state.langMode;
  focusedForeignSessionId.value = sid;
  wsClient.disconnect();
  Object.assign(state, initialState());
  state.langMode = langMode;
  wsClient.configure({
    role: "monitor",
    sessionId: sid,
    patientId: null,
    persist: false,
  });
  wsClient.connect(langMode);
}

export function focusOwnSession(): void {
  const langMode = state.langMode;
  const patientId = wsClient.getPatientId();
  focusedForeignSessionId.value = null;
  wsClient.disconnect();
  Object.assign(state, initialState());
  state.langMode = langMode;
  wsClient.configure({
    role: "participant",
    patientId,
    sessionId: null,
    persist: true,
  });
  wsClient.connect(langMode, patientId);
}

// Archived calls: "New Call" starts a fresh session, so the finished
// conversation is kept here to stay readable after the reset.
export interface ArchivedCall {
  sessionId: string | null;
  /** Human-readable call reference (会话编号) captured at archive time. */
  ref?: string | null;
  endedAt: number;
  messages: Message[];
  endedBy?: string;
}

const ARCHIVE_KEY = "voice_desk_call_archive";
const ARCHIVE_LIMIT = 20;

function loadArchive(): ArchivedCall[] {
  try {
    const raw = localStorage.getItem(ARCHIVE_KEY);
    const parsed = raw ? JSON.parse(raw) : [];
    return Array.isArray(parsed) ? parsed : [];
  } catch (err) {
    console.warn("[Session] Failed to read call archive:", err);
    return [];
  }
}

/** Newest first. */
export const archivedCalls = ref<ArchivedCall[]>(loadArchive());

window.addEventListener("storage", (e) => {
  if (e.key === ARCHIVE_KEY) archivedCalls.value = loadArchive();
  if (e.key?.startsWith(`${SESSION_ID_PREFIX}:`) && e.newValue) {
    if (e.key !== wsClient.storageKey()) return;
    if (state.ended || !state.helloAck.sessionId) followSession(e.newValue);
    else pendingFollowSid = e.newValue;
  }
});

function archiveCurrentCall(endedBy?: string): void {
  if (state.conversation.length === 0) return;

  const entry: ArchivedCall = {
    sessionId: state.helloAck.sessionId,
    ref: state.helloAck.sessionRef,
    endedAt: Date.now(),
    messages: state.conversation.map((m) => ({ ...m })),
    ...(endedBy ? { endedBy } : {}),
  };

  const archive = loadArchive().filter((c) => c.sessionId !== entry.sessionId);
  archive.unshift(entry);
  const trimmed = archive.slice(0, ARCHIVE_LIMIT);
  archivedCalls.value = trimmed;

  try {
    localStorage.setItem(ARCHIVE_KEY, JSON.stringify(trimmed));
  } catch (err) {
    console.warn("[Session] Failed to persist call archive:", err);
  }
}

function finishLocalEnd(
  endedBy: SessionEndInfo["endedBy"],
  _endedAt: string,
): void {
  if (endFallbackTimer !== null) {
    clearTimeout(endFallbackTimer);
    endFallbackTimer = null;
  }
  endingLocally = false;
  archiveCurrentCall(endedBy === "unknown" ? undefined : endedBy);
  wsClient.clearStoredSession();
  stripUrlSessionId();
  wsClient.disconnect();
  const langMode = state.langMode;
  Object.assign(state, initialState());
  state.langMode = langMode;
  setTimeout(() => wsClient.connect(langMode), 100);
}

function followSession(sid: string): void {
  if (sid === state.helloAck.sessionId) return;
  wsClient.disconnect();
  wsClient.rememberSession(sid);
  stripUrlSessionId();
  const langMode = state.langMode;
  Object.assign(state, initialState());
  state.langMode = langMode;
  wsClient.connect(langMode);
  pendingFollowSid = null;
}

export function endSession(endedBy: "patient" | "staff"): void {
  if (endingLocally || state.ended || !state.helloAck.sessionId) return;
  endingLocally = true;
  wsClient.send("end_session", { ended_by: endedBy });
  endFallbackTimer = window.setTimeout(
    () => finishLocalEnd(endedBy, new Date().toISOString()),
    2000,
  );
}

/**
 * Send text input. User bubbles come from server `transcript_final` echo.
 */
export function sendText(text: string): void {
  wsClient.send("text_input", { text });
}

/**
 * Send a human receptionist message (after takeover).
 * No optimistic push: the backend bypasses AI, emits assistant_sentence
 * with sender_type="human" (rendered on the agent side), and synthesizes TTS.
 */
export function sendHumanMessageTo(h: SessionHandle, text: string): void {
  const trimmed = text.trim();
  if (!trimmed) return;

  h.state.conversation.push({
    role: "assistant",
    text: trimmed,
    senderType: "human",
    turnNo: -1,
    index: Date.now(),
  });

  h.client.send("text_input", { text: trimmed });
}

export function sendHumanMessage(text: string): void {
  sendHumanMessageTo({ state, client: wsClient }, text);
}

/**
 * Set language mode.
 */
export function setLangMode(langMode: LangMode): void {
  state.langMode = langMode;
  wsClient.send("set_lang_mode", { lang_mode: langMode });
}

/**
 * Barge in (interrupt current turn).
 */
export function bargeIn(turnNo: number): void {
  wsClient.send("barge_in", { turn_no: turnNo }, turnNo);
}

/**
 * Confirm pending action.
 */
export function confirmActionOn(h: SessionHandle): void {
  if (!h.state.pending) {
    console.warn("[Session] No pending action to confirm");
    return;
  }
  h.client.send("action_confirm", {
    action_id: h.state.pending.action_id,
    version: h.state.pending.version,
    payload_hash: h.state.pending.payload_hash,
  });
}

export function confirmAction(): void {
  confirmActionOn({ state, client: wsClient });
}

export function cancelActionOn(h: SessionHandle): void {
  if (!h.state.pending) {
    console.warn("[Session] No pending action to cancel");
    return;
  }
  h.client.send("action_cancel", {
    action_id: h.state.pending.action_id,
  });
}

export function cancelAction(): void {
  cancelActionOn({ state, client: wsClient });
}

/**
 * Delete a memory item.
 */
export function deleteMemory(itemId: string): void {
  wsClient.send("memory_delete", { item_id: itemId });
}

/**
 * Get current session ID from state.
 */
export function getSessionId(): string | null {
  return state.helloAck?.sessionId || null;
}

/**
 * Determine current role based on route.
 */
export function getSessionRole(): 'patient' | 'receptionist' | 'debug' {
  const hash = window.location.hash;
  if (hash.includes('/patient')) return 'patient';
  if (hash.includes('/reception')) return 'receptionist';
  return 'debug';
}

/**
 * Send playback_done event (for T19 audio playback).
 */
export function sendPlaybackDone(turnNo: number, firstAudioMs: number, interrupted: boolean): void {
  wsClient.send("playback_done", {
    turn_no: turnNo,
    first_audio_ms: firstAudioMs,
    interrupted,
  }, turnNo);
}

/**
 * Ping the server.
 */
export function ping(): void {
  wsClient.send("ping", {});
}

/**
 * Set human takeover mode.
 */
export function setHumanTakeoverOn(h: SessionHandle, enabled: boolean): void {
  h.client.send("human_takeover", { enabled });
}

export function setHumanTakeover(enabled: boolean): void {
  setHumanTakeoverOn({ state, client: wsClient }, enabled);
}

/** Hide the speaker notice without changing the reference voice. */
export function dismissSpeakerMismatch(): void {
  state.speakerMismatch = null;
}

/** Patient confirmed identity. The next clip becomes the new reference. */
export function confirmSpeakerIdentity(): void {
  state.speakerMismatch = null;
  wsClient.send("reset_speaker_profile", {});
}

export function requestHandoff(
  reason: "user_request" | "speaker_mismatch" | "repeated_failure",
): void {
  state.speakerMismatch = null;
  wsClient.send("request_handoff", { reason });
}

export function resetCall(): void {
  archiveCurrentCall();
  wsClient.clearStoredSession();
  stripUrlSessionId();
  wsClient.disconnect();
  const langMode = state.langMode;
  const patientId = wsClient.getPatientId();
  Object.assign(state, initialState());
  state.langMode = langMode;
  setTimeout(() => connectSession(langMode, patientId), 100);
}

/**
 * Access to the WebSocket client for audio streaming (T19).
 */
export function getWSClient(): WSClient {
  return wsClient;
}

export function getState(): SessionState {
  return state;
}

/** User-selected UI: traditional push-to-talk vs streamline continuous listen. */
export function setVoiceMode(mode: VoiceMode): void {
  state.voiceMode = mode;
  state.autoRestart = mode === "streamline";
  // Only the participant owns the mode (server rejects monitors); while
  // monitoring a foreign session the toggle is hidden, so nothing is sent.
  if (focusedForeignSessionId.value === null && wsClient.getRole() === "participant") {
    wsClient.send("set_voice_mode", { mode });
  }
  console.log(`[Session] Voice mode: ${mode}, autoRestart: ${state.autoRestart}`);
}

export { state };

if (import.meta.env.DEV) {
  (window as unknown as { voicedesk: { state: SessionState; setVoiceMode: typeof setVoiceMode } }).voicedesk =
    { state, setVoiceMode };
}
