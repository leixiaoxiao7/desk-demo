# T17 Implementation Summary

## Delivered Files

### 1. `frontend/src/ws/client.ts`
WebSocket client with:
- Connects to `ws://${location.host}/ws` (proxied by Vite to backend)
- Auto-reconnection with exponential backoff (1s → 10s max, 1.5x multiplier)
- Session resume: reads `session_id` from `sessionStorage`, includes in hello
- Saves `session_id` from `hello_ack` to `sessionStorage`
- Envelope framing: `id` = crypto.randomUUID(), `ts` = Date.now(), `turn_no` per §13.1
- Binary frame support (for T19): `sendBinary()`, `onBinary()`, frame packing/unpacking
- Methods: `connect()`, `disconnect()`, `send()`, `sendBinary()`, `onJson()`, `onBinary()`

### 2. `frontend/src/state/session.ts`
Vue 3 reactive session store with:
- State fields: `phase`, `lang_mode`, `reply_lang`, `patient`, `pending`, `conversation`, `sources`, `memory`, `currentTurn`, `traces`, `handoff`, `lastError`, `helloAck`
- Dispatches all 19 SERVER_EVENTS per §13.3:
  - hello_ack, state, transcript_partial, transcript_final
  - route_selected, assistant_sentence, sources
  - tool_started, tool_finished
  - action_proposed, action_updated, action_result
  - patient_identified, memory_updated, handoff_created
  - turn_cancelled, turn_summary, error, pong
- Methods:
  - `connectSession(langMode)`: connect and send hello
  - `resetCall()`: clear sessionStorage session_id, disconnect, reconnect (for NewCallButton in T18)
  - `sendText(text)`, `setLangMode(langMode)`, `bargeIn(turnNo)`
  - `confirmAction()`, `cancelAction()`, `deleteMemory(itemId)`
  - `sendPlaybackDone()`, `ping()`, `getWSClient()` (for T19)

### 3. `frontend/src/vite-env.d.ts`
Added Vue module type declarations to fix TypeScript compilation.

## Compliance with TECH_PLAN

### §13.1 Envelope Structure
✓ Client envelopes: `id` (UUID), `ts` (milliseconds), `turn_no` (null except barge_in/playback_done), `payload`
✓ First message is always `hello` with `lang_mode`, `client: {ua, sample_rate: 16000}`
✓ Includes `session_id` in hello if present in sessionStorage

### §12.2 Client Event Dispatch
✓ hello: sends first, includes session_id for resume
✓ Reconnect after disconnect: sends hello again with session_id
✓ State updates dispatched to Vue reactive state

### §13.3 Server Events
✓ All 19 server events handled and update reactive state
✓ hello_ack saves session_id to sessionStorage
✓ State updates propagate to Vue components via reactive state

## Scope Adherence
- No changes to App.vue (UI is T18)
- No new npm dependencies
- Contract names match protocol.ts exactly
- Binary frame support reserved for T19 (implemented but not used yet)

## TypeScript & Build
✓ `npx tsc --noEmit` passes
✓ `npm run build` succeeds
✓ All types match protocol.ts

## What's NOT Done (Intentional)
- Full UI components (T18)
- Audio recording/playback (T19)
- No integration tests in this card (those test the full stack)
