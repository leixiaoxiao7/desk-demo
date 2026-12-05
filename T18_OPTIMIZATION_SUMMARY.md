# T18 Optimization Summary

## Changes Made (5 files, frontend-only)

### 1. session.ts - Optimistic User Messages
**Problem:** User text input didn't show as a bubble (placeholder backend doesn't emit `transcript_final` for `text_input`).

**Fix:** Optimistically append user message to `state.conversation` on `sendText()`.

```typescript
export function sendText(text: string): void {
  // Optimistically add user message
  state.conversation.push({
    role: "user",
    text: text,
  });
  wsClient.send("text_input", { text });
}
```

### 2. TraceInspector.vue - Always Show Turn Cards
**Problem:** Trace tab looked empty when `metrics={}` (placeholder backend sends empty objects).

**Fix:** 
- Always render a card per turn with turn_no, turn_id (8 chars), skill badge
- Show "placeholder" badge when skill is null
- Display "Metrics pending full pipeline (T16)" when metrics empty
- Never show blank cards

### 3. SourcesPanel.vue - Better Empty State + Label Fallback
**Problem:** Empty sources panel was confusing for testers.

**Fix:**
- Primary: Show `state.sources` when available (full RAG with T16)
- Fallback: Show [S#] labels collected from conversation messages
- Empty state: Clear message about T16 requirement

### 4. DeskView.vue - Tab Badges + Auto-Select Trace
**Problem:** Testers had to hunt for content in tabs.

**Fix:**
- Badge counts on tabs: Sources (n), Memory (n), Trace (n)
- Auto-select Trace tab when new `turn_summary` arrives
- Uses `watch()` on `state.traces.length`

### 5. StatusBar.vue - Phase Color Coding
**Problem:** Phase display not visually distinct.

**Fix:**
- thinking/speaking/transcribing → blue (active)
- idle → gray
- font-weight: 500 for visibility

## Build Output

```
npm run build
✓ 55 modules transformed
✓ built in 239ms
dist/assets/index-BfrTwMvd.css  13.24 kB │ gzip:  2.99 kB
dist/assets/index-CM98qIUl.js   90.89 kB │ gzip: 34.77 kB
```

## Manual Testing Checklist

With placeholder backend running:

✓ Send "旺角星期六开不开"
  - User bubble appears immediately
  - Assistant bubble appears with response
  
✓ Trace tab auto-selected after turn
  - Shows Turn N card with turn_id
  - Shows "placeholder" badge or skill name
  - Shows "Metrics pending..." when empty
  
✓ Sources panel helpful
  - Empty state explains T16 requirement
  - Falls back to [S#] labels if present
  
✓ Tab badges visible
  - Sources (0), Memory (0), Trace (1+)
  
✓ Phase color coded
  - Blue during thinking/speaking
  - Gray during idle

## What Was NOT Changed

- No backend modifications
- No WebSocket contract changes
- No new dependencies
- Layout CSS preserved (height/flex patterns)
- No Pinia, vue-router, UI libraries

## Ready For

- 15:00 manual testing with placeholder backend
- T16 backend integration (full pipeline)
- T19 audio integration
