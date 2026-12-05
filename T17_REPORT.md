# T17 Task Card Completion Report

## Changed Files

### New Files Created
1. **frontend/src/ws/client.ts** (241 lines)
   - WebSocket client with connection, reconnection, envelope framing
   - Session resume via sessionStorage
   - Binary frame support for T19

2. **frontend/src/state/session.ts** (350 lines)
   - Vue 3 reactive session store
   - Dispatches all 19 SERVER_EVENTS from §13.3
   - Methods: connectSession, resetCall, sendText, setLangMode, bargeIn, confirmAction, cancelAction, deleteMemory, etc.

### Modified Files
3. **frontend/src/vite-env.d.ts** (7 lines, +5 lines)
   - Added Vue module type declarations for TypeScript

## Acceptance Command Output

### 1. TypeScript Compilation
```bash
$ cd frontend && npx tsc --noEmit
(no output - compilation successful)
```

### 2. Build
```bash
$ npm run build
> voicedesk-frontend@0.0.0 build
> vue-tsc && vite build

vite v5.4.21 building for production...
transforming...
✓ 13 modules transformed.
rendering chunks...
computing gzip size...
dist/index.html                  0.46 kB │ gzip:  0.29 kB
dist/assets/index-BTsk6rjx.css   0.57 kB │ gzip:  0.37 kB
dist/assets/index-DneUWifs.js   65.45 kB │ gzip: 25.96 kB
✓ built in 197ms
```

## Implementation Details

### WebSocket Client (client.ts)
✓ Connects to `ws://${location.host}/ws` (proxied by Vite)
✓ Auto-reconnection with exponential backoff (1s base → 10s max, 1.5x)
✓ Session resume: reads session_id from sessionStorage, sends in hello
✓ Saves session_id from hello_ack to sessionStorage
✓ Envelope structure per §13.1: id (UUID), ts (Date.now()), turn_no
✓ Binary frames: sendBinary(), onBinary(), packFrameHeader/unpackFrameHeader
✓ First message is always hello with lang_mode and client info

### Session State (session.ts)
✓ Vue 3 reactive() for all state
✓ State fields: phase, lang_mode, reply_lang, patient, pending, conversation, sources, memory, currentTurn, traces, handoff, lastError, helloAck
✓ Dispatches all 19 server events:
  - hello_ack → saves session_id, updates helloAck state
  - state → updates phase, lang_mode, reply_lang, patient, pending
  - transcript_partial/final → updates conversation
  - route_selected → updates currentTurn.routeSelected
  - assistant_sentence → appends to conversation
  - sources → updates sources array
  - tool_started/finished → tracks tool calls
  - action_proposed/updated/result → updates pending action
  - patient_identified → updates patient
  - memory_updated → updates memory and patient
  - handoff_created → records handoff
  - turn_cancelled → resets current turn
  - turn_summary → adds to traces, resets current turn
  - error → records lastError
  - pong → acknowledged
✓ Methods match requirements:
  - connectSession(langMode): connect and send hello
  - resetCall(): clear session_id, disconnect, reconnect (for T18 NewCallButton)
  - sendText(text), setLangMode(langMode), bargeIn(turnNo)
  - confirmAction(), cancelAction(), deleteMemory(itemId)
  - sendPlaybackDone(), ping(), getWSClient() (for T19)

### Compliance with Specifications
✓ §0.2: Contract names exact match with protocol.ts
✓ §12.2: Client event dispatch - hello with session_id for resume
✓ §13.1: Envelope structure - id, ts, turn_no, payload
✓ §13.3: All SERVER_EVENTS handled
✓ DEV_STEPS T17: session_id in sessionStorage, hello includes it on reconnect, NewCallButton support via resetCall()

### Scope Limits Respected
✓ No changes to App.vue (that's T18)
✓ No npm dependencies added
✓ No git operations
✓ Contract names unchanged
✓ Binary frames implemented but not activated (for T19)

## What Is NOT Done (By Design)
- Full UI components (DeskView, ConversationPanel, etc.) → T18
- Audio recording/playback → T19
- Integration tests with backend → will test with backend in T18/T19

## Notes
- TypeScript compilation clean (npx tsc --noEmit)
- Build succeeds (npm run build)
- All types match protocol.ts exactly
- WebSocket client ready for T19 audio streaming (sendBinary, onBinary)
- Session state ready for T18 UI components to consume
