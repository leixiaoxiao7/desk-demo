/**
 * Vue 3 reactive session state store.
 * Dispatches all SERVER_EVENTS from the WebSocket client.
 */

import { reactive, ref } from "vue";
import {
  WSClient,
  clearStoredSessionId,
  rememberSessionId,
  stripUrlSessionId,
  SESSION_ID_KEY,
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
} from "../protocol";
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

export interface SessionEndInfo {
  sessionId: string;
  endedBy: "patient" | "staff" | "unknown";
  endedAt: string;
  messageCount: number;
}

// Session state
export interface SessionState {
  // Connection
  connected: boolean;
  helloAck: {
    sessionId: string | null;
    restored: boolean;
    serverVersion: string | null;
    providers: Record<string, string>;
    langgraph: boolean;
    capabilities: Record<string, boolean>;
  };

  // Current state
  phase: string;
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

  // Errors
  lastError: { code: string; message: string; retryable: boolean; turnNo: number | null } | null;

  ended: SessionEndInfo | null;
}

const initialState = (): SessionState => ({
  connected: false,
  helloAck: {
    sessionId: null,
    restored: false,
    serverVersion: null,
    providers: {},
    langgraph: false,
    capabilities: {},
  },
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
  lastError: null,
  ended: null,
});

const state = reactive<SessionState>(initialState());

export const lastEndedNotice = ref<SessionEndInfo | null>(null);

let endingLocally = false;
let endFallbackTimer: number | null = null;
let pendingFollowSid: string | null = null;

const wsClient = new WSClient();

// Subscribe to WebSocket events
wsClient.onJson((envelope: Envelope) => {
  if (!SERVER_EVENTS.has(envelope.type)) {
    console.warn("[Session] Unknown server event:", envelope.type);
    return;
  }

  dispatchServerEvent(envelope);
});

/**
 * Dispatch server events to update the state (§12.2 and §13.3).
 */
function dispatchServerEvent(envelope: Envelope): void {
  const { type, payload, turn_no } = envelope;

  switch (type) {
    case "hello_ack":
      state.helloAck = {
        sessionId: payload.session_id,
        restored: payload.restored,
        serverVersion: payload.server_version,
        providers: payload.providers || {},
        langgraph: payload.langgraph || false,
        capabilities: payload.capabilities || {},
      };
      state.connected = true;
      break;

    case "state":
      state.phase = payload.phase;
      state.langMode = payload.lang_mode;
      state.replyLang = payload.reply_lang;
      state.patient = payload.patient;
      state.pending = payload.pending;
      break;

    case "transcript_partial":
      state.currentTurn.transcriptPartial = payload.text;
      break;

    case "transcript_final":
      // A silent clip transcribes to nothing; an empty bubble is noise.
      if (payload.text?.trim()) {
        state.conversation.push({
          role: "user",
          text: payload.text,
          lang: payload.lang,
        });
      }
      if (
        lastEndedNotice.value &&
        lastEndedNotice.value.sessionId !== state.helloAck.sessionId
      ) {
        lastEndedNotice.value = null;
      }
      state.currentTurn.transcriptPartial = "";
      state.currentTurn.turnNo = turn_no;
      break;

    case "session_ended": {
      if (payload.session_id !== state.helloAck.sessionId) break;
      const endedBy =
        (payload.ended_by as SessionEndInfo["endedBy"]) || "unknown";
      const endedAt = payload.ended_at as string;
      const info: SessionEndInfo = {
        sessionId: payload.session_id,
        endedBy,
        endedAt,
        messageCount: state.conversation.length,
      };
      state.ended = info;
      lastEndedNotice.value = info;
      if (endingLocally) {
        finishLocalEnd(endedBy, endedAt);
      } else {
        wsClient.disconnect();
        state.connected = false;
        if (pendingFollowSid) {
          followSession(pendingFollowSid);
        }
      }
      break;
    }

    case "route_selected":
      state.currentTurn.routeSelected = {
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
      const provisionalIdx = state.conversation.findIndex(
        (m) =>
          m.role === "assistant" &&
          m.senderType === "human" &&
          m.turnNo === -1 &&
          m.text === payload.display_text
      );
      if (provisionalIdx >= 0) {
        const row = state.conversation[provisionalIdx];
        row.text = payload.display_text;
        row.lang = payload.lang;
        row.sourceLabels = payload.source_labels;
        row.index = payload.index;
        row.turnNo = turn_no ?? null;
        row.senderType = senderType;
        break;
      }
      const existingMsg = state.conversation.find(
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
        state.conversation.push({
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
      state.sources = payload.items;
      break;

    case "tool_started":
      // Record tool call start
      const existingCall = state.currentTurn.toolCalls.find((c) => c.callId === payload.call_id);
      if (!existingCall) {
        state.currentTurn.toolCalls.push({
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
      const call = state.currentTurn.toolCalls.find((c) => c.callId === payload.call_id);
      if (call) {
        call.ok = payload.ok;
        call.errorCode = payload.error_code;
        call.ms = payload.ms;
      }
      break;

    case "action_proposed":
      state.pending = payload.action;
      break;

    case "action_updated":
      state.pending = payload.action;
      break;

    case "action_result":
      // The action_result event provides the final view after execution
      state.pending = payload.view;
      break;

    case "patient_identified":
      state.patient = payload.profile;
      break;

    case "memory_updated":
      state.memory = payload.items;
      if (payload.profile) {
        state.patient = payload.profile;
      }
      break;

    case "handoff_created":
      state.handoff = {
        handoffId: payload.handoff_id,
        reason: payload.reason,
      };
      break;

    case "turn_cancelled":
      // Reset current turn state
      state.currentTurn.transcriptPartial = "";
      state.currentTurn.routeSelected = null;
      state.currentTurn.toolCalls = [];
      break;

    case "turn_summary":
      state.traces.push(payload.summary);
      // Reset current turn state after summary
      state.currentTurn.turnNo = null;
      state.currentTurn.routeSelected = null;
      state.currentTurn.toolCalls = [];
      break;

    case "conversation_snapshot":
      // Restore conversation history (on session resume)
      state.conversation = payload.messages.map((msg: any) => ({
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
      state.lastError = {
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
  state.langMode = langMode;
  wsClient.connect(langMode, patientId);
}

// Archived calls: "New Call" starts a fresh session, so the finished
// conversation is kept here to stay readable after the reset.
export interface ArchivedCall {
  sessionId: string | null;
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
  if (e.key === SESSION_ID_KEY && e.newValue) {
    if (state.ended || !state.helloAck.sessionId) followSession(e.newValue);
    else pendingFollowSid = e.newValue;
  }
});

function archiveCurrentCall(endedBy?: string): void {
  if (state.conversation.length === 0) return;

  const entry: ArchivedCall = {
    sessionId: state.helloAck.sessionId,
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
  clearStoredSessionId();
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
  rememberSessionId(sid);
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
 * Reset the call: archive the current conversation, clear session_id from
 * sessionStorage, disconnect, and reconnect. This is for the NewCallButton in T18.
 */
export function resetCall(): void {
  archiveCurrentCall();
  clearStoredSessionId();
  wsClient.disconnect();

  // Clear conversation and state
  Object.assign(state, initialState());

  // Reconnect after a short delay
  setTimeout(() => {
    wsClient.connect(state.langMode);
  }, 100);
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
export function sendHumanMessage(text: string): void {
  const trimmed = text.trim();
  if (!trimmed) return;

  // Optimistic left-side bubble; server echo replaces the provisional row.
  state.conversation.push({
    role: "assistant",
    text: trimmed,
    senderType: "human",
    turnNo: -1,
    index: Date.now(),
  });

  wsClient.send("text_input", { text: trimmed });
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
export function confirmAction(): void {
  if (!state.pending) {
    console.warn("[Session] No pending action to confirm");
    return;
  }
  wsClient.send("action_confirm", {
    action_id: state.pending.action_id,
    version: state.pending.version,
    payload_hash: state.pending.payload_hash,
  });
}

/**
 * Cancel pending action.
 */
export function cancelAction(): void {
  if (!state.pending) {
    console.warn("[Session] No pending action to cancel");
    return;
  }
  wsClient.send("action_cancel", {
    action_id: state.pending.action_id,
  });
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
export function setHumanTakeover(enabled: boolean): void {
  wsClient.send("human_takeover", { enabled });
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

export { state };
