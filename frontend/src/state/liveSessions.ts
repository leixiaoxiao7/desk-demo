/**
 * Staff-facing live session list: poll registry-backed summaries and mirror
 * each session with a monitor WebSocket handle.
 */

import { ref } from "vue";
import type { LiveSessionSummary } from "../protocol";
import {
  createSessionHandle,
  type SessionHandle,
} from "./session";

export interface LiveSession {
  summary: LiveSessionSummary;
  handle: SessionHandle;
  unread: number;
  ended: boolean;
}

export const liveSessions = ref<LiveSession[]>([]);
export const selectedLiveSessionId = ref<string | null>(null);

const POLL_MS = 2000;
let refCount = 0;
let pollTimer: number | null = null;

function attachMonitor(summary: LiveSessionSummary): SessionHandle {
  const handle = createSessionHandle({
    role: "monitor",
    sessionId: summary.session_id,
    persist: false,
  });

  handle.client.onJson((envelope) => {
    if (
      envelope.type !== "transcript_final" &&
      envelope.type !== "assistant_sentence"
    ) {
      return;
    }
    if (selectedLiveSessionId.value === summary.session_id) return;
    const row = liveSessions.value.find(
      (l) => l.summary.session_id === summary.session_id,
    );
    if (row) row.unread += 1;
  });

  handle.client.connect("auto");
  return handle;
}

function removeSession(sessionId: string): void {
  const idx = liveSessions.value.findIndex(
    (l) => l.summary.session_id === sessionId,
  );
  if (idx === -1) return;
  liveSessions.value[idx].handle.client.disconnect();
  liveSessions.value.splice(idx, 1);
}

async function refreshLiveSessions(): Promise<void> {
  try {
    const res = await fetch("/api/staff/live-sessions");
    if (!res.ok) return;
    const data = (await res.json()) as { sessions: LiveSessionSummary[] };
    const summaries = data.sessions ?? [];
    const incoming = new Set(summaries.map((s) => s.session_id));

    for (const live of [...liveSessions.value]) {
      if (!incoming.has(live.summary.session_id)) {
        removeSession(live.summary.session_id);
      }
    }

    const byId = new Map(
      liveSessions.value.map((l) => [l.summary.session_id, l]),
    );

    for (const summary of summaries) {
      const existing = byId.get(summary.session_id);
      if (existing) {
        existing.summary = summary;
      } else {
        liveSessions.value.push({
          summary,
          handle: attachMonitor(summary),
          unread: 0,
          ended: false,
        });
      }
    }

    liveSessions.value.sort(
      (a, b) => b.summary.started_at_ms - a.summary.started_at_ms,
    );

    if (
      selectedLiveSessionId.value &&
      !incoming.has(selectedLiveSessionId.value)
    ) {
      selectedLiveSessionId.value =
        liveSessions.value[0]?.summary.session_id ?? null;
    }
    if (!selectedLiveSessionId.value && liveSessions.value.length > 0) {
      selectedLiveSessionId.value = liveSessions.value[0].summary.session_id;
    }
  } catch {
    // Keep the current list on transient network errors.
  }
}

function startPolling(): void {
  if (pollTimer !== null) return;
  void refreshLiveSessions();
  pollTimer = window.setInterval(() => void refreshLiveSessions(), POLL_MS);
}

function stopPolling(): void {
  if (pollTimer !== null) {
    clearInterval(pollTimer);
    pollTimer = null;
  }
  for (const live of liveSessions.value) {
    live.handle.client.disconnect();
  }
  liveSessions.value = [];
  selectedLiveSessionId.value = null;
}

export function startLiveSessions(): void {
  refCount += 1;
  if (refCount === 1) {
    startPolling();
  }
}

export function stopLiveSessions(): void {
  refCount = Math.max(0, refCount - 1);
  if (refCount === 0) {
    stopPolling();
  }
}

export function markRead(sid: string): void {
  const row = liveSessions.value.find((l) => l.summary.session_id === sid);
  if (row) row.unread = 0;
}