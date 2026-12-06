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

/** Read a query param from before the hash, or inside it (`#/patient?sid=demo001`). */
function readUrlParam(name: string): string | null {
  const fromSearch = new URLSearchParams(location.search).get(name);
  if (fromSearch) return fromSearch;
  const raw = location.hash.startsWith("#") ? location.hash.slice(1) : location.hash;
  const q = raw.indexOf("?");
  if (q === -1) return null;
  return new URLSearchParams(raw.slice(q + 1)).get(name);
}

function readUrlSessionId(): string | null {
  return readUrlParam("sid");
}

export const SESSION_ID_KEY = "voice_desk_session_id";

/**
 * Forget the resumable session id so the next hello starts a fresh session.
 * Both copies must go: the localStorage mirror would otherwise be picked up
 * by sendHello and the server would resume the call we just ended.
 */
export function clearStoredSessionId(): void {
  sessionStorage.removeItem(SESSION_ID_KEY);
  localStorage.removeItem(SESSION_ID_KEY);
}

/** Mirror session id into both storages so all tabs share the current call pointer. */
export function rememberSessionId(sid: string): void {
  sessionStorage.setItem(SESSION_ID_KEY, sid);
  localStorage.setItem(SESSION_ID_KEY, sid);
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

export class WSClient {
  private ws: WebSocket | null = null;
  private reconnectAttempt = 0;
  private reconnectTimer: number | null = null;
  private shouldReconnect = false;
  private jsonListeners = new Set<JsonCallback>();
  private binaryListeners = new Set<BinaryCallback>();
  private connected = false;
  private patientId: string | null = null;

  /**
   * Build the socket URL. `sid` shares one session across clients; `patient`
   * tells the server which signed-in patient's profile and memories to load.
   */
  private buildUrl(): string {
    const protocol = location.protocol === "https:" ? "wss:" : "ws:";
    const params = new URLSearchParams();

    const urlSessionId = readUrlSessionId();
    if (urlSessionId) {
      params.set("sid", urlSessionId);
      console.log("[WSClient] Using session from URL:", urlSessionId);
    }

    const patientId = this.patientId ?? readUrlParam("patient");
    if (patientId) {
      params.set("patient", patientId);
    }

    const query = params.toString();
    return `${protocol}//${location.host}/ws${query ? `?${query}` : ""}`;
  }

  /**
   * Connect to the server and send hello as the first message.
   * @param langMode Language mode: "auto" | "yue" | "en" | "zh"
   * @param patientId Signed-in patient id, for clients that know the caller
   */
  connect(langMode: string = "auto", patientId: string | null = null): void {
    if (this.ws && (this.ws.readyState === WebSocket.CONNECTING || this.ws.readyState === WebSocket.OPEN)) {
      return; // Already connected or connecting
    }

    if (patientId) {
      this.patientId = patientId;
    }

    this.shouldReconnect = true;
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

    this.ws.onclose = () => {
      console.log("[WSClient] Closed");
      this.connected = false;
      if (this.shouldReconnect) {
        this.scheduleReconnect(langMode);
      }
    };
  }

  /**
   * Disconnect from the server and stop auto-reconnect.
   */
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

  /**
   * Check if currently connected.
   */
  isConnected(): boolean {
    return this.connected && this.ws?.readyState === WebSocket.OPEN;
  }

  /**
   * Subscribe to JSON events from the server.
   */
  onJson(callback: JsonCallback): () => void {
    this.jsonListeners.add(callback);
    return () => this.jsonListeners.delete(callback);
  }

  /**
   * Subscribe to binary frames from the server.
   */
  onBinary(callback: BinaryCallback): () => void {
    this.binaryListeners.add(callback);
    return () => this.binaryListeners.delete(callback);
  }

  /**
   * Send a JSON envelope to the server.
   * Automatically sets id, ts, and turn_no (null for client events except barge_in/playback_done).
   */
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

  /**
   * Send binary audio frame (for T19, not used in T17 but reserved).
   * @param turnNo Current turn number
   * @param seq Frame sequence number
   * @param payload Audio data (PCM16)
   * @param isLast Whether this is the last chunk
   */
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

  // ==================== Private methods ====================

  /**
   * Send hello as the first message after connection.
   * Includes session_id from URL parameter (priority) or localStorage for session resume.
   */
  private sendHello(langMode: string): void {
    // Priority: URL parameter > localStorage (shared across tabs) > sessionStorage
    const urlSessionId = readUrlSessionId();
    const storedSessionId =
      localStorage.getItem(SESSION_ID_KEY) || sessionStorage.getItem(SESSION_ID_KEY);
    const sessionId = urlSessionId || storedSessionId;

    const payload: Record<string, any> = {
      lang_mode: langMode,
      client: {
        ua: navigator.userAgent,
        sample_rate: 16000,
      },
    };

    if (sessionId) {
      payload.session_id = sessionId;
    }

    this.send("hello", payload);
  }

  private handleJsonMessage(data: string): void {
    try {
      const envelope: Envelope = JSON.parse(data);

      // Save session_id from hello_ack
      if (envelope.type === "hello_ack" && envelope.payload.session_id) {
        const sid = envelope.payload.session_id as string;
        sessionStorage.setItem(SESSION_ID_KEY, sid);
        // Same-origin tabs do not share sessionStorage; mirror for patient/reception sync.
        localStorage.setItem(SESSION_ID_KEY, sid);
      }

      // Dispatch to all listeners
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

  private scheduleReconnect(langMode: string): void {
    if (this.reconnectTimer !== null) {
      return; // Already scheduled
    }

    const delay = Math.min(
      RECONNECT_BASE_MS * Math.pow(RECONNECT_BACKOFF, this.reconnectAttempt),
      RECONNECT_MAX_MS
    );

    this.reconnectAttempt++;
    console.log(`[WSClient] Reconnecting in ${Math.round(delay)}ms (attempt ${this.reconnectAttempt})`);

    this.reconnectTimer = window.setTimeout(() => {
      this.reconnectTimer = null;
      this.connect(langMode, this.patientId);
    }, delay);
  }
}
