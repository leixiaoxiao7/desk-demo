# Receptionist Message Type Differentiation

## Problem Statement
The receptionist workbench needs to:
1. Visually distinguish between:
   - **AI-generated responses** (AI前台) - green border
   - **Human receptionist responses** (医务前台) - blue border
2. When human takes over:
   - AI stops generating automatic responses
   - Human messages are clearly marked with different styling
   - **Human messages are spoken via TTS** (人工后台回复也会语音播报)
3. Patient hears the human receptionist's voice reply

## Solution Design

### Architecture Overview
```
Frontend (ReceptionistView)
    ↓ 1. Click "接管对话" → human_takeover event
Backend (SessionRuntime)
    ↓ 2. Set human_takeover=True in SessionState
    
When human types reply:
Frontend
    ↓ 3. text_input event with human message
Backend (ws.py)
    ↓ 4. Check human_takeover flag
    ├─ If True → session.send_human_message()
    │   ↓ 5. TurnPipeline.send_human_reply()
    │   ↓ 6. SpeechOutput with human_takeover=True
    │   ↓ 7. assistant_sentence event (sender_type="human")
    │   ↓ 8. TTS synthesis → audio frames
    │   ↓ 9. Patient hears human voice reply
    └─ If False → session.start_turn() (normal AI flow)
    
Frontend
    ↓ 10. Receives assistant_sentence with sender_type="human"
    ↓ 11. Renders with blue border + "医务前台" label
```

### Changes Made

#### 1. Protocol Layer (`backend/app/protocol/events.py`)
- Added `sender_type: str = "ai"` field to `AssistantSentencePayload`
- Added `HumanTakeoverPayload` class with `enabled: bool` field
- Added `"human_takeover"` to `CLIENT_EVENTS`
- Registered `HumanTakeoverPayload` in `PAYLOAD_MODELS`

#### 2. Session State (`backend/app/runtime/session.py`)
- Added `human_takeover: bool = False` to `SessionState` dataclass
- Added `set_human_takeover(enabled: bool)` method to `SessionRuntime`
- Added `send_human_message(text: str)` method to handle human replies
  - Cancels any active AI turn
  - Calls `pipeline.send_human_reply(text)` to bypass AI and go straight to TTS
- This flag persists across turns in the session

#### 3. Turn Pipeline (`backend/app/runtime/turn.py`)
- Modified `SpeechOutput` instantiation to pass `self.session.human_takeover` flag
- Now: `SpeechOutput(turn, speech_deps, fallback_lang, write_assistant_msg, self.session.human_takeover)`
- **Added `send_human_reply(text: str)` method**:
  - Creates a minimal turn context (no AI processing)
  - Initializes SpeechOutput with `human_takeover=True`
  - Directly enqueues the human message for TTS synthesis
  - Emits state changes: thinking → speaking → idle
  - Bypasses routing, agent graph, and all AI components
  - Only does: emit assistant_sentence + TTS synthesis

#### 4. Speech Synthesis (`backend/app/voice/speech.py`)
- Updated `__init__` to accept `human_takeover: bool = False` parameter
- Added `self._human_takeover` instance variable
- Updated sentence queue type from 5-tuple to 6-tuple: 
  - `(index, display_text, spoken_text, lang, cache_key, sender_type)`
- Modified `_enqueue_raw()` to set `sender_type = "human" if self._human_takeover else "ai"`
- Updated `_emit_sentence_event()` to accept and emit `sender_type` parameter
- Modified `worker()` method to unpack and pass `sender_type` to emit

#### 5. WebSocket Handler (`backend/app/api/ws.py`)
- Added handler for `"human_takeover"` event
  - Calls `session.set_human_takeover(payload.enabled)`
  - Logs takeover state changes
- **Modified `"text_input"` handler**:
  - Checks `session.state.human_takeover` flag
  - If `True`: calls `session.send_human_message(payload.text)` (direct TTS, no AI)
  - If `False`: calls `session.start_turn(TextInput(text=payload.text))` (normal AI flow)
  - This ensures human messages bypass AI and go straight to voice synthesis

#### 6. Frontend State (`frontend/src/state/session.ts`)
- Added `senderType?: "ai" | "human"` field to `Message` interface
- Updated `assistant_sentence` handler to extract and store `payload.sender_type`
- Updated `conversation_snapshot` handler to restore `senderType` from messages
- Added `setHumanTakeover(enabled: bool)` function to send `human_takeover` event

#### 7. Frontend UI (`frontend/src/views/ReceptionistView.vue`)
- Added `senderType` class to message rendering: `:class="['message', msg.role, msg.senderType]"`
- Added `getMessageLabel(msg)` helper function:
  - User messages: "VOICE"
  - AI messages: "AI前台"
  - Human messages: "医务前台"
- Updated `takeOver()` to call `setHumanTakeover(true)`
- **Updated `sendTakeoverMessage()`**:
  - Sends `text_input` to backend
  - Backend returns `assistant_sentence` with `sender_type="human"`
  - No optimistic UI update needed (backend handles it)
  - Backend also synthesizes TTS audio for the message
- Added CSS styles for `.message.assistant.human .bubble`:
  - Blue border (`#3b82f6`) instead of green
  - Light blue background (`#f8fbff`)

### Visual Design

#### AI Message (Default)
```
┌──────────────────────────────┐
│ [Green border #2bb49e]       │
│ 你好，我是后台人员            │
│                              │
└──────────────────────────────┘
Label: AI前台
Background: White
```

#### Human Message (After Takeover)
```
┌──────────────────────────────┐
│ [Blue border #3b82f6]        │
│ 请稍等，让我查一下            │
│                              │
└──────────────────────────────┘
Label: 医务前台
Background: Light blue tint (#f8fbff)
```

#### User Message
```
┌──────────────────────────────┐
│ [Teal background #0f766e]    │
│ 你好，我想预约               │
└──────────────────────────────┘
Label: VOICE
```

## Usage Flow

### 1. Normal AI Mode
1. Patient calls → AI responds automatically
2. All assistant messages have `sender_type: "ai"`
3. Frontend renders with green border and "AI前台" label

### 2. Human Takeover
1. Receptionist clicks "接管对话" button
2. Frontend calls `setHumanTakeover(true)`
3. Backend sets `session.human_takeover = True`
4. All subsequent messages have `sender_type: "human"`
5. Frontend renders with blue border and "医务前台" label
6. AI no longer generates automatic responses (human sends via text input)

### 3. Release Control
1. Receptionist can call `setHumanTakeover(false)` to release
2. Backend sets `session.human_takeover = False`
3. AI resumes automatic responses with `sender_type: "ai"`

## Testing Checklist

- [ ] Import tests pass (protocol, session, speech, ws)
- [ ] Backend starts without errors
- [ ] Frontend compiles without errors
- [ ] WebSocket connection establishes
- [ ] AI messages show green border + "AI前台" label
- [ ] Click "接管对话" sends `human_takeover` event
- [ ] Human messages show blue border + "医务前台" label
- [ ] Text input from receptionist creates human messages
- [ ] Session state persists across turns
- [ ] Message history restore preserves sender types

## Files Modified

### Backend (8 files)
1. `backend/app/protocol/events.py` - Protocol definitions
2. `backend/app/runtime/session.py` - Session state
3. `backend/app/runtime/turn.py` - Turn pipeline
4. `backend/app/voice/speech.py` - Speech synthesis
5. `backend/app/api/ws.py` - WebSocket handler

### Frontend (2 files)
1. `frontend/src/state/session.ts` - State management
2. `frontend/src/views/ReceptionistView.vue` - UI rendering

## Technical Notes

### Why Pass Through Session State?
- The `human_takeover` flag needs to persist across multiple turns
- Each turn creates a new `SpeechOutput` instance
- By storing in `SessionState`, the flag survives turn boundaries
- When receptionist takes over, all subsequent AI turns are marked as human

### Why Modify Queue Tuple?
- The sentence queue is processed asynchronously
- `sender_type` must be determined at enqueue time (not emit time)
- This ensures consistent sender type even if takeover changes mid-turn

### Message Deduplication
- The optimistic human message in `sendTakeoverMessage()` uses local state
- Backend doesn't re-emit it since it's text_input (not a turn with AI response)
- This prevents duplicate human messages in the UI

## Future Enhancements

1. **Takeover History**: Track who took over and when
2. **Partial Takeover**: Allow human to edit AI suggestions before sending
3. **Auto-Release**: Release takeover after N minutes of inactivity
4. **Multi-Agent**: Support multiple receptionists with different roles
5. **Audit Trail**: Log all takeover events for quality review
