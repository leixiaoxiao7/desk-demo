/**
 * Protocol types for WebSocket communication.
 * Must match backend/app/protocol/*.py exactly.
 */

// Language mode/code
export type Lang = "yue" | "en" | "zh";
export type LangMode = "auto" | "yue" | "en" | "zh";

// Voice interaction mode per session (voice_continuous_plan §7.1):
// traditional = push-to-talk, streamline = continuous VAD loop.
export type VoiceMode = "traditional" | "streamline";

// ====================
// Frame header (binary)
// ====================

export const HEADER_SIZE = 12;
export const VERSION = 1;
export const KIND_CLIENT_AUDIO = 1;
export const KIND_SERVER_AUDIO = 2;
export const FLAG_LAST_CHUNK = 0x0001;

export interface FrameHeader {
  version: number;
  kind: number;
  flags: number;
  turn_no: number;
  seq: number;
}

/**
 * Pack frame header (12 bytes, little-endian).
 */
export function packFrameHeader(
  kind: number,
  turn_no: number,
  seq: number,
  flags: number = 0
): ArrayBuffer {
  const buf = new ArrayBuffer(HEADER_SIZE);
  const view = new DataView(buf);
  view.setUint8(0, VERSION);
  view.setUint8(1, kind);
  view.setUint16(2, flags, true); // little-endian
  view.setUint32(4, turn_no, true);
  view.setUint32(8, seq, true);
  return buf;
}

/**
 * Unpack frame header.
 */
export function unpackFrameHeader(data: ArrayBuffer): FrameHeader {
  if (data.byteLength < HEADER_SIZE) {
    throw new Error(`Frame too short: ${data.byteLength} < ${HEADER_SIZE}`);
  }
  const view = new DataView(data);
  const version = view.getUint8(0);
  if (version !== VERSION) {
    throw new Error(`Unknown frame version: ${version}`);
  }
  return {
    version,
    kind: view.getUint8(1),
    flags: view.getUint16(2, true),
    turn_no: view.getUint32(4, true),
    seq: view.getUint32(8, true),
  };
}

// ====================
// Envelope
// ====================

export interface Envelope {
  type: string;
  id: string;
  ts: number; // millisecond timestamp
  turn_no: number | null;
  payload: Record<string, any>;
}

// ====================
// View models
// ====================

export interface SourceItem {
  label: string;
  doc_id: string;
  title: string;
  snippet: string;
  score: number;
}

export interface ActionLine {
  label: string;
  value: string;
}

export interface ActionView {
  action_id: string;
  version: number;
  kind: "book" | "reschedule" | "cancel" | "profile_update" | "forget";
  status: "pending" | "executed" | "cancelled" | "expired" | "failed";
  payload_hash: string;
  expires_at: string;
  title: string;
  lines: ActionLine[];
}

export interface ProfileView {
  patient_id: string | null;
  preferred_call: string | null;
  name: string | null;
  name_en: string | null;
  family: Array<{ relation: string; name: string }>;
  consent_memory: boolean;
  lang_pref: string | null;
}

export interface LiveSessionSummary {
  session_id: string;
  /** Human-readable call reference (会话编号, e.g. C042517). */
  ref?: string | null;
  status: "active" | "detached";
  patient_id: string | null;
  patient_name: string | null;
  preferred_call: string | null;
  phone_last4: string | null;
  lang_mode: LangMode;
  human_takeover: boolean;
  voice_mode?: VoiceMode;
  busy: boolean;
  has_pending: boolean;
  participants: number;
  monitors: number;
  started_at_ms: number;
  last_activity_ms: number;
}

export interface MemoryView {
  item_id: string;
  kind: "profile" | "family" | "soft";
  text: string;
  created_at: string | null;
}

export interface TurnSummary {
  turn_no: number;
  turn_id: string;
  skill: string | null;
  route_method: string | null;
  metrics: Record<string, number | null>;
  tokens: Record<string, number>;
  cost_usd_est: number | null;
  flags: string[];
  error_code: string | null;
}

// ====================
// Client events
// ====================

export interface HelloPayload {
  session_id?: string;
  lang_mode: LangMode;
  client: {
    ua: string;
    sample_rate: number;
  };
}

export interface SetLangModePayload {
  lang_mode: LangMode;
}

export interface SetVoiceModePayload {
  mode: VoiceMode;
}

export interface TextInputPayload {
  text: string;
}

export interface AudioStartPayload {
  format: "pcm16";
  sample_rate: number;
}

export interface AudioEndPayload {}

export interface AudioCancelPayload {}

export interface BargeInPayload {
  turn_no: number;
}

export interface ActionConfirmPayload {
  action_id: string;
  version: number;
  payload_hash: string;
}

export interface ActionCancelPayload {
  action_id: string;
}

export interface MemoryDeletePayload {
  item_id: string;
}

export interface PlaybackDonePayload {
  turn_no: number;
  first_audio_ms: number;
  interrupted: boolean;
}

export interface PingPayload {}

export interface EndSessionPayload {
  ended_by: "patient" | "staff";
}

// ====================
// Server events
// ====================

export interface HelloAckPayload {
  session_id: string;
  restored: boolean;
  server_version: string;
  providers: Record<string, string>;
  langgraph: boolean;
  session_ref?: string | null;
}

export interface StatePayload {
  phase: string;
  lang_mode: LangMode;
  reply_lang: Lang | null;
  patient: ProfileView | null;
  pending: ActionView | null;
  voice_mode?: VoiceMode;
}

export interface TranscriptPartialPayload {
  text: string;
}

export interface TranscriptFinalPayload {
  text: string;
  lang: Lang;
}

export interface RouteSelectedPayload {
  skill: string;
  method: string;
  score: number | null;
}

export interface AssistantSentencePayload {
  index: number;
  display_text: string;
  lang: Lang;
  source_labels: string[];
}

export interface SourcesPayload {
  items: SourceItem[];
}

export interface ToolStartedPayload {
  call_id: string;
  name: string;
}

export interface ToolFinishedPayload {
  call_id: string;
  name: string;
  ok: boolean;
  error_code: string | null;
  ms: number;
}

export interface ActionProposedPayload {
  action: ActionView;
}

export interface ActionUpdatedPayload {
  action: ActionView;
}

export interface ActionResultPayload {
  action_id: string;
  version: number;
  kind: string;
  ok: boolean;
  view: ActionView | null;
  error_code: string | null;
}

export interface PatientIdentifiedPayload {
  profile: ProfileView;
}

export interface MemoryUpdatedPayload {
  items: MemoryView[];
  profile: ProfileView | null;
}

export interface HandoffCreatedPayload {
  handoff_id: string;
  reason: string;
}

export interface TurnCancelledPayload {
  turn_no: number;
}

export interface ClearAudioPayload {}

export interface TurnSummaryPayload {
  summary: TurnSummary;
}

export interface ConversationMessage {
  role: "user" | "assistant";
  text: string;
  lang?: Lang;
  turnNo: number;
  index: number;
  sourceLabels?: string[];
  senderType?: "ai" | "human";
}

export interface ConversationSnapshotPayload {
  messages: ConversationMessage[];
}

export interface ErrorPayload {
  code: string;
  message: string;
  retryable: boolean;
  turn_no: number | null;
}

export interface PongPayload {}

export interface SessionEndedPayload {
  session_id: string;
  ended_by: "patient" | "staff";
  ended_at: string;
}

export type SpeakerAction = "log_only" | "warn_user" | "block";

export interface ResetSpeakerProfilePayload {}

export interface RequestHandoffPayload {
  reason: "user_request" | "speaker_mismatch" | "repeated_failure";
}

export interface SpeakerMismatchPayload {
  turn_no: number | null;
  similarity: number;
  action: SpeakerAction;
}

// ====================
// Event type constants
// ====================

export const CLIENT_EVENTS = new Set([
  "hello",
  "set_lang_mode",
  "set_voice_mode",
  "text_input",
  "audio_start",
  "audio_end",
  "audio_cancel",
  "barge_in",
  "action_confirm",
  "action_cancel",
  "memory_delete",
  "playback_done",
  "ping",
  "end_session",
  "reset_speaker_profile",
  "request_handoff",
]);

export const SERVER_EVENTS = new Set([
  "hello_ack",
  "state",
  "transcript_partial",
  "transcript_final",
  "route_selected",
  "assistant_sentence",
  "sources",
  "tool_started",
  "tool_finished",
  "action_proposed",
  "action_updated",
  "action_result",
  "patient_identified",
  "memory_updated",
  "handoff_created",
  "turn_cancelled",
  "turn_end",
  "clear_audio",
  "speaker_mismatch",
  "turn_summary",
  "conversation_snapshot",
  "error",
  "pong",
  "session_ended",
]);

// ====================
// Error codes
// ====================

export const ErrorCode = {
  // Session and protocol
  BAD_EVENT: "BAD_EVENT",
  UNKNOWN_EVENT_TYPE: "UNKNOWN_EVENT_TYPE",
  HELLO_REQUIRED: "HELLO_REQUIRED",
  SESSION_ENDED: "SESSION_ENDED",
  NOT_RECORDING: "NOT_RECORDING",
  AUDIO_TOO_LONG: "AUDIO_TOO_LONG",
  TEXT_TOO_LONG: "TEXT_TOO_LONG",
  RATE_LIMITED: "RATE_LIMITED",
  INTERNAL: "INTERNAL",

  // Providers
  ASR_FAILED: "ASR_FAILED",
  ASR_EMPTY: "ASR_EMPTY",
  LLM_TIMEOUT: "LLM_TIMEOUT",
  LLM_FAILED: "LLM_FAILED",
  TTS_FAILED: "TTS_FAILED",

  // Tools
  UNKNOWN_TOOL: "UNKNOWN_TOOL",
  TOOL_ARGS_INVALID: "TOOL_ARGS_INVALID",
  TOOL_FAILED: "TOOL_FAILED",
  ONE_ACTION_PER_TURN: "ONE_ACTION_PER_TURN",
  IDENTITY_REQUIRED: "IDENTITY_REQUIRED",
  SLOT_NOT_OFFERED: "SLOT_NOT_OFFERED",

  // Domain
  DOCTOR_NOT_FOUND: "DOCTOR_NOT_FOUND",
  DOCTOR_AMBIGUOUS: "DOCTOR_AMBIGUOUS",
  BRANCH_NOT_FOUND: "BRANCH_NOT_FOUND",
  SERVICE_NOT_OFFERED: "SERVICE_NOT_OFFERED",
  DATE_OUT_OF_RANGE: "DATE_OUT_OF_RANGE",
  CLINIC_CLOSED: "CLINIC_CLOSED",
  SLOT_NOT_AVAILABLE: "SLOT_NOT_AVAILABLE",
  SLOT_TAKEN: "SLOT_TAKEN",
  PHONE_INVALID: "PHONE_INVALID",
  REF_INVALID: "REF_INVALID",
  NAME_INVALID: "NAME_INVALID",
  NAME_SPELLING_UNCLEAR: "NAME_SPELLING_UNCLEAR",
  APPOINTMENT_NOT_FOUND: "APPOINTMENT_NOT_FOUND",
  CANCEL_TOO_LATE: "CANCEL_TOO_LATE",
  PATIENT_NOT_FOUND: "PATIENT_NOT_FOUND",
  FAMILY_MEMBER_NOT_FOUND: "FAMILY_MEMBER_NOT_FOUND",
  FAMILY_MEMBER_AMBIGUOUS: "FAMILY_MEMBER_AMBIGUOUS",
  CONSENT_REQUIRED: "CONSENT_REQUIRED",

  // Memory
  MEMORY_UNAVAILABLE: "MEMORY_UNAVAILABLE",
  MEMORY_NOT_FOUND: "MEMORY_NOT_FOUND",

  // Actions
  ACTION_NOT_FOUND: "ACTION_NOT_FOUND",
  ACTION_VERSION_STALE: "ACTION_VERSION_STALE",
  ACTION_EXPIRED: "ACTION_EXPIRED",
  ACTION_NOT_PENDING: "ACTION_NOT_PENDING",
} as const;
