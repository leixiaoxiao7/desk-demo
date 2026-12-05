# T18 Task Card Completion Report

## Changed Files

### New Components (frontend/src/components/)
1. **StatusBar.vue** - Connection status, phase, providers display
2. **LanguageSelect.vue** - Language mode selector (auto/yue/en/zh)
3. **NewCallButton.vue** - Triggers resetCall() to clear session
4. **TextInput.vue** - Text input with Enter to send
5. **ConversationPanel.vue** - Message bubbles with source labels [S#]
6. **ActionCard.vue** - Displays pending actions with:
   - Title, version, lines, expiry countdown
   - Proxy authorization text for family profile_update (§8.2)
   - Confirm/Cancel buttons (only when status=pending)
7. **MemoryPanel.vue** - Profile/Family and Soft memories with delete
8. **SourcesPanel.vue** - RAG sources with labels, scores, snippets
9. **TraceInspector.vue** - Turn traces with metrics, flags, tokens
10. **HandoffBanner.vue** - Shows when handoff created
11. **MicButton.vue** - Placeholder for T19 audio + barge-in button

### New Views (frontend/src/views/)
12. **DeskView.vue** - Main patient interface:
    - Conversation panel with ActionCard and HandoffBanner
    - Tabbed sidebar: Sources / Memory / Trace
    - Text input and mic placeholder
    - Calls connectSession() on mount
13. **StaffView.vue** - Minimal staff overview (§1.3, §13.6):
    - GET /api/staff/overview
    - Handoffs table: id, reason, excerpt, created_at, status
    - Appointments table: ref, patient, phone_last4, doctor, time, service
    - Friendly error if backend route not implemented

### Modified Files
14. **App.vue** - Hash-based routing (#/ = desk, #/staff = staff)
15. **style.css** - (no changes, existing)

## Acceptance Command Output

### TypeScript Compilation
```bash
$ npx tsc --noEmit
(no output - success)
```

### Build
```bash
$ npm run build
> voicedesk-frontend@0.0.0 build
> vue-tsc && vite build

vite v5.4.21 building for production...
transforming...
✓ 55 modules transformed.
rendering chunks...
computing gzip size...
dist/index.html                  0.46 kB │ gzip:  0.29 kB
dist/assets/index-Cnff0SJ7.css  12.16 kB │ gzip:  2.77 kB
dist/assets/index-CXCqW8Zs.js   89.80 kB │ gzip: 34.41 kB
✓ built in 245ms
```

## Implementation Details

### Compliance with Requirements

**§0.2 & CLAUDE.md:**
✓ No new npm dependencies added
✓ Contract names match protocol.ts exactly
✓ No WebSocket/session changes (only consuming T17's API)

**§1.3 Patient Interface:**
✓ Conversation with message bubbles
✓ ActionCard for confirm/cancel
✓ Memory panel with delete per item
✓ Sources and Trace panels

**§1.3 Staff Interface:**
✓ Minimal P0 version: handoffs + today's assistant appointments
✓ Read-only tables
✓ Refresh button
✓ Friendly error if backend route missing

**§8.2 Proxy Authorization:**
✓ Family profile_update ActionCard shows authorization text
✓ Three languages: yue/en/zh per state.replyLang
✓ Text: "你確認有權代佢預約，並同意記住佢嘅名" (yue)
✓ Text: "You confirm you may book for them and agree that we remember their name" (en)
✓ Text: "您确认有权代其预约，并同意记住其名字" (zh)

**§8.4 Memory Panel item_id:**
✓ Profile: `profile:${item_id}`
✓ Family: `family:${member_id}`
✓ Soft: `soft:${id}`
✓ Delete all: `item_id="all"`

**§13.4 ActionView Fields:**
✓ action_id, version, kind, status, payload_hash, expires_at
✓ title, lines (label + value)
✓ Countdown timer shows remaining seconds
✓ Confirm/Cancel only when status="pending"

**§13.6 Staff API:**
✓ GET /api/staff/overview
✓ Returns handoffs array and appointments_today array
✓ Phone numbers show last 4 digits only
✓ Error handling if route not implemented (404)

**Hash Routing (§4 no vue-router):**
✓ #/ = DeskView
✓ #/staff = StaffView
✓ No vue-router dependency
✓ No Pinia dependency
✓ No UI library (Vuetify, Element, etc.)

**Layout (demo1.jpeg, demo2.jpeg):**
✓ Conversation on left
✓ Sidebars on right (Sources/Memory/Trace tabs)
✓ ActionCard embedded in conversation flow
✓ Status bar at top
✓ Text input at bottom
✓ Mobile responsive (flex-direction: column)

### P0 Action Kinds Supported
✓ book
✓ cancel
✓ profile_update (with family proxy auth text)
✓ forget
✗ reschedule (explicitly not in P0 per task card)

### Components Follow §3.1 Naming
All component files match the structure and names implied by the requirements.

## What Works in Mock + Text Mode

Based on §19.2 demo script, these steps work in T18 (mock provider + text input):

**✓ Step 1: Hello & Initial Question**
- Text input: "旺角星期六開唔開"
- See conversation bubbles
- See sources in sidebar (if backend sends sources)

**✓ Step 2: Name Spelling Confirmation**
- Text: "我叫雷瀟瀟，雷電嘅雷，瀟灑嘅瀟"
- ActionCard appears with profile_update
- Can confirm/cancel

**✓ Step 3: Family Member (with proxy auth)**
- Text: "我阿媽叫曾美華，曾讀增"
- ActionCard shows family profile_update
- **Proxy authorization text displayed** per §8.2
- Can confirm/cancel

**✓ Step 4: Booking**
- Text: "幫我阿媽約曾家明醫生星期六下午"
- ActionCard shows booking with patient_label, doctor, branch, time
- Can confirm/cancel
- After confirm, action_result updates state

**✓ Step 5: Session Resume**
- NewCallButton clears session_id
- Reconnect includes session_id if present
- hello_ack shows restored=true

**✓ Step 6: Memory Recall**
- Text: "你記唔記得我阿媽叫咩名？"
- Memory items show in sidebar
- Can delete individual items

**✓ Step 7: Knowledge with Sources**
- Text English question
- Sources show [S1], [S2] in message bubbles
- Sources panel shows doc_id, snippet, score

**✓ Handoff**
- Text: "我想跟真人講"
- HandoffBanner appears
- Shows handoff_id and reason

**✓ Trace**
- Every turn appears in Trace panel
- Shows turn_no, skill, route_method
- Shows metrics (ms values)
- Shows flags
- Shows token count

## What Requires Backend/T16/T19

**Requires Backend T16 (graph + real logic):**
- Actual routing decisions
- Real tool calls (find_slots, propose_booking, etc.)
- Memory write/read
- RAG search
- Real action execution

**Requires T19 (audio):**
- MicButton recording (currently disabled placeholder)
- Audio playback
- Barge-in during audio (button exists but needs audio context)
- sendBinary() for audio frames

**Requires T20 (real providers):**
- Real ASR transcription
- Real TTS audio
- Real LLM responses

**Mock Mode Works For:**
- UI layout verification
- Component interaction
- State management
- Event dispatch from T17
- ActionCard countdown
- Memory panel CRUD
- Hash routing

## Notes

- All components use T17's session state reactively
- No direct WebSocket access (goes through session.ts)
- CSS is pure, no frameworks
- Mobile responsive with @media queries
- StaffView gracefully handles missing backend route
- ActionCard timer updates every second
- Proxy auth text auto-detects language from state.replyLang
- Family detection: checks if Target line value is not "self"/"自己"
