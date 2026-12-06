/**
 * WebSocket client for voice-desk.
 * Handles connection, reconnection, envelope framing, and binary frames.
 */

import {
  type Envelope,
  type FrameHeader,
  packFrameHeader,
  unpackFrameHeader,
  HEADER_SIZE,
  KIND_CLIENT_AUDIO,
  KIND_SERVER_AUDIO,
  FLAG_LAST_CHUNK,
} from "../protocol";

type JsonCallback = (envelope: Envelope) => void;
type BinaryCallback = (header: FrameHeader, payload: ArrayBuffer) => void;

const RECONNECT_BASE_MS = 1000;
const RECONNECT_MAX_MS = 10000;
const RECONNECT_BACKOFF = 1.5;

export const SESSION_ID_PREFIX = "voice_desk_session_id";

/** @deprecated Use per-patient keys via WSClient.storageKey() */
export const SESSION_ID_KEY = SESSION_ID_PREFIX;

/** Read a query param from before the hash, or inside it (`#/patient?sid=demo001`). */
export function readUrlParam(name: string): string | null {
  const fromSearch = new URLSearchParams(location.search).get(name);
  if (fromSearch) return fromSearch;
  const raw = location.hash.startsWith("#") ? location.hash.slice(1) : location.hash;
  const q = raw.indexOf("?");
  if (q === -1) return null;
  return new URLSearchParams(raw.slice(q + 1)).get(name);
}

export function storageKeyForPatient(patientId: string | null): string {
  return `${SESSION_ID_PREFIX}:${patientId ?? "anon"}`;
}

function readUrlSessionId(): string | null {
  return readUrlParam("sid");
}

/** Drop `sid` from the URL so buildUrl/sendHello cannot re-attach to a stale session. */
export function stripUrlSessionId(): void {
  const search = new URLSearchParams(location.search);
  if (search.has("sid")) {
    search.delete("sid");
    const qs = search.toString();
    history.replaceState(
      null,
      "",
      `${location.pathname}${qs ? `?${qs}` : ""}${location.hash}`,
    );
  }

  const raw = location.hash.startsWith("#") ? location.hash.slice(1) : location.hash;
  const q = raw.indexOf("?");
  if (q === -1) return;

  const pathPart = raw.slice(0, q);
  const hashParams = new URLSearchParams(raw.slice(q + 1));
  if (!hashParams.has("sid")) return;

  hashParams.delete("sid");
  const newQuery = hashParams.toString();
  const newHash = `#${pathPart}${newQuery ? `?${newQuery}` : ""}`;
  history.replaceState(null, "", `${location.pathname}${location.search}${newHash}`);
}

export type ClientRole = "participant" | "monitor";

export interface WSClientOptions {
  sessionId?: string | null;
  patientId?: string | null;
  role?: ClientRole;
  persist?: boolean;
}

export class WSClient {
  private ws: WebSocket | null = null;
  private reconnectAttempt = 0;
  private reconnectTimer: number | null = null;
  private shouldReconnect = false;
  private jsonListeners = new Set<JsonCallback>();
  private binaryListeners = new Set<BinaryCallback>();
  private connected = false;
  private opts: WSClientOptions = { role: "participant", persist: true };
  private lastLangMode = "auto";

  constructor(options: WSClientOptions = {}) {
    this.configure(options);
  }

  configure(options: WSClientOptions): void {
    this.opts = {
      role: options.role ?? this.opts.role ?? "participant",
      persist: options.persist ?? this.opts.persist ?? true,
      patientId: options.patientId !== undefined ? options.patientId : this.opts.patientId,
      sessionId: options.sessionId !== undefined ? options.sessionId : this.opts.sessionId,
    };
  }

  storageKey(): string {
    return storageKeyForPatient(this.opts.patientId ?? null);
  }

  getRole(): ClientRole {
    return this.opts.role ?? "participant";
  }

  getPatientId(): string | null {
    return this.opts.patientId ?? null;
  }

  isConfiguredFor(expected: {
    role?: ClientRole;
    patientId?: string | null;
  }): boolean {
    const role = expected.role ?? "participant";
    if (this.getRole() !== role) return false;
    if (expected.patientId !== undefined && this.getPatientId() !== expected.patientId) {
      return false;
    }
    return true;
  }

  clearStoredSession(): void {
    const key = this.storageKey();
    sessionStorage.removeItem(key);
    localStorage.removeItem(key);
  }

  rememberSession(sid: string): void {
    if (this.getRole() === "monitor" || this.opts.persist === false) return;
    const key = this.storageKey();
    sessionStorage.setItem(key, sid);
    localStorage.setItem(key, sid);
  }

  private buildUrl(): string {
    const protocol = location.protocol === "https:" ? "wss:" : "ws:";
    const params = new URLSearchParams();

    if (this.getRole() === "monitor") {
      const sid = this.opts.sessionId;
      if (sid) params.set("sid", sid);
      params.set("role", "monitor");
      const query = params.toString();
      return `${protocol}//${location.host}/ws${query ? `?${query}` : ""}`;
    }

    const urlSessionId = readUrlSessionId();
    if (urlSessionId) {
      params.set("sid", urlSessionId);
      console.log("[WSClient] Using session from URL:", urlSessionId);
    } else if (this.opts.sessionId) {
      params.set("sid", this.opts.sessionId);
    }

    const patientId =
      this.opts.patientId ??
      (this.getRole() === "participant" ? readUrlParam("patient") : null);
    if (patientId) {
      params.set("patient", patientId);
    }

    const query = params.toString();
    return `${protocol}//${location.host}/ws${query ? `?${query}` : ""}`;
  }

  connect(langMode: string = "auto", patientId: string | null = null): void {
    if (
      this.ws &&
      (this.ws.readyState === WebSocket.CONNECTING || this.ws.readyState === WebSocket.OPEN)
    ) {
      return;
    }

    this.lastLangMode = langMode;
    if (patientId !== null && this.getRole() === "participant") {
      this.opts.patientId = patientId;
    }

    this.shouldReconnect = this.getRole() === "participant";
    this.ws = new WebSocket(this.buildUrl());
    this.ws.binaryType = "arraybuffer";

    this.ws.onopen = () => {
      console.log("[WSClient] Connected");
      this.connected = true;
      this.reconnectAttempt = 0;
      this.sendHello(langMode);
    };

    this.ws.onmessage = (event) => {
      if (typeof event.data === "string") {
        this.handleJsonMessage(event.data);
      } else if (event.data instanceof ArrayBuffer) {
        this.handleBinaryMessage(event.data);
      }
    };

    this.ws.onerror = (err) => {
      console.error("[WSClient] Error:", err);
    };

    this.ws.onclose = (ev) => {
      console.log("[WSClient] Closed", ev.code);
      this.connected = false;
      if (ev.code === 4404) {
        this.shouldReconnect = false;
        return;
      }
      if (this.shouldReconnect) {
        this.scheduleReconnect();
      }
    };
  }

  disconnect(): void {
    this.shouldReconnect = false;
    if (this.reconnectTimer !== null) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    if (this.ws) {
      this.ws.close();
      this.ws = null;
    }
    this.connected = false;
  }

  isConnected(): boolean {
    return this.connected && this.ws?.readyState === WebSocket.OPEN;
  }

  onJson(callback: JsonCallback): () => void {
    this.jsonListeners.add(callback);
    return () => this.jsonListeners.delete(callback);
  }

  onBinary(callback: BinaryCallback): () => void {
    this.binaryListeners.add(callback);
    return () => this.binaryListeners.delete(callback);
  }

  send(type: string, payload: Record<string, any>, turnNo: number | null = null): void {
    if (!this.isConnected()) {
      console.warn("[WSClient] Not connected, cannot send:", type);
      return;
    }

    const envelope: Envelope = {
      type,
      id: crypto.randomUUID(),
      ts: Date.now(),
      turn_no: turnNo,
      payload,
    };

    this.ws!.send(JSON.stringify(envelope));
  }

  sendBinary(turnNo: number, seq: number, payload: ArrayBuffer, isLast: boolean): void {
    if (!this.isConnected()) {
      console.warn("[WSClient] Not connected, cannot send binary");
      return;
    }

    const flags = isLast ? FLAG_LAST_CHUNK : 0;
    const header = packFrameHeader(KIND_CLIENT_AUDIO, turnNo, seq, flags);
    const frame = new Uint8Array(header.byteLength + payload.byteLength);
    frame.set(new Uint8Array(header), 0);
    frame.set(new Uint8Array(payload), header.byteLength);

    this.ws!.send(frame.buffer);
  }

  private sendHello(langMode: string): void {
    const payload: Record<string, any> = {
      lang_mode: langMode,
      client: {
        ua: navigator.userAgent,
        sample_rate: 16000,
      },
    };

    if (this.getRole() === "monitor") {
      const sessionId = this.opts.sessionId;
      if (sessionId) {
        payload.session_id = sessionId;
      }
      this.send("hello", payload);
      return;
    }

    const urlSessionId = readUrlSessionId();
    const key = this.storageKey();
    const storedSessionId =
      localStorage.getItem(key) || sessionStorage.getItem(key);
    const sessionId = urlSessionId || this.opts.sessionId || storedSessionId;

    if (sessionId) {
      payload.session_id = sessionId;
    }

    this.send("hello", payload);
  }

  private handleJsonMessage(data: string): void {
    try {
      const envelope: Envelope = JSON.parse(data);

      if (envelope.type === "hello_ack" && envelope.payload.session_id) {
        const sid = envelope.payload.session_id as string;
        this.rememberSession(sid);
      }

      this.jsonListeners.forEach((cb) => {
        try {
          cb(envelope);
        } catch (err) {
          console.error("[WSClient] Listener error:", err);
        }
      });
    } catch (err) {
      console.error("[WSClient] Failed to parse JSON:", err, data);
    }
  }

  private handleBinaryMessage(data: ArrayBuffer): void {
    try {
      if (data.byteLength < HEADER_SIZE) {
        console.error("[WSClient] Binary message too short:", data.byteLength);
        return;
      }

      const header = unpackFrameHeader(data);
      const payload = data.slice(HEADER_SIZE);

      if (header.kind === KIND_SERVER_AUDIO) {
        this.binaryListeners.forEach((cb) => {
          try {
            cb(header, payload);
          } catch (err) {
            console.error("[WSClient] Binary listener error:", err);
          }
        });
      } else {
        console.warn("[WSClient] Unknown binary frame kind:", header.kind);
      }
    } catch (err) {
      console.error("[WSClient] Failed to parse binary frame:", err);
    }
  }

  private scheduleReconnect(): void {
    if (this.reconnectTimer !== null) {
      return;
    }

    const delay = Math.min(
      RECONNECT_BASE_MS * Math.pow(RECONNECT_BACKOFF, this.reconnectAttempt),
      RECONNECT_MAX_MS,
    );

    this.reconnectAttempt++;
    console.log(
      `[WSClient] Reconnecting in ${Math.round(delay)}ms (attempt ${this.reconnectAttempt})`,
    );

    this.reconnectTimer = window.setTimeout(() => {
      this.reconnectTimer = null;
      this.connect(this.lastLangMode, this.opts.patientId ?? null);
    }, delay);
  }
}