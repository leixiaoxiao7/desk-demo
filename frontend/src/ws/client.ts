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

/** `?sid=` before the hash, or inside it (`#/patient/voice?sid=demo001`). */
function readUrlSessionId(): string | null {
  const fromSearch = new URLSearchParams(location.search).get("sid");
  if (fromSearch) return fromSearch;
  const raw = location.hash.startsWith("#") ? location.hash.slice(1) : location.hash;
  const q = raw.indexOf("?");
  if (q === -1) return null;
  return new URLSearchParams(raw.slice(q + 1)).get("sid");
}

export class WSClient {
  private ws: WebSocket | null = null;
  private url: string;
  private reconnectAttempt = 0;
  private reconnectTimer: number | null = null;
  private shouldReconnect = false;
  private jsonListeners = new Set<JsonCallback>();
  private binaryListeners = new Set<BinaryCallback>();
  private connected = false;

  constructor() {
    // Connect to /ws, proxied by Vite to ws://localhost:8000/ws
    const protocol = location.protocol === "https:" ? "wss:" : "ws:";

    const urlSessionId = readUrlSessionId();

    if (urlSessionId) {
      // Add sid parameter to WebSocket URL for multi-client sharing
      this.url = `${protocol}//${location.host}/ws?sid=${encodeURIComponent(urlSessionId)}`;
      console.log('[WSClient] Using session from URL:', urlSessionId);
    } else {
      this.url = `${protocol}//${location.host}/ws`;
    }
  }

  /**
   * Connect to the server and send hello as the first message.
   * @param langMode Language mode: "auto" | "yue" | "en" | "zh"
   */
  connect(langMode: string = "auto"): void {
    if (this.ws && (this.ws.readyState === WebSocket.CONNECTING || this.ws.readyState === WebSocket.OPEN)) {
      return; // Already connected or connecting
    }

    this.shouldReconnect = true;
    this.ws = new WebSocket(this.url);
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
   * Includes session_id from URL parameter (priority) or sessionStorage for session resume.
   */
  private sendHello(langMode: string): void {
    // Priority: URL parameter > sessionStorage
    const urlSessionId = readUrlSessionId();
    const storedSessionId = sessionStorage.getItem("voice_desk_session_id");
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
        sessionStorage.setItem("voice_desk_session_id", envelope.payload.session_id);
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
      this.connect(langMode);
    }, delay);
  }
}
