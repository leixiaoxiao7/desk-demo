# Language and Interrupt Issue Fix Plan

## Issues Found

### Issue 1: Mandarin replies in Cantonese + Traditional Chinese
**Current behavior:** User speaks Mandarin, system replies in Cantonese with Traditional Chinese characters.

**Root cause:** `backend/app/voice/language.py:77`
```python
# Bare Chinese with no script evidence: HK context defaults to Cantonese
return "yue"
```

The `detect_lang()` function defaults to "yue" (Cantonese) when it encounters Chinese text without clear script markers (simplified vs traditional). Mandarin speech transcribed by Azure ASR as simplified Chinese may not have enough SIMP_ONLY characters to trigger the `has_simp and not has_trad` condition, causing fallback to Cantonese.

**Expected behavior:** Auto mode should detect:
- Mandarin speech → zh → Simplified Chinese reply
- Cantonese speech → yue → Traditional Chinese reply  
- English speech → en → English reply

### Issue 2: Interrupt causes empty audio and "I didn't catch that" response
**Current behavior:** Clicking "interrupt" stops playback, but system processes an empty audio buffer and AI replies "Sorry, I didn't catch that."

**Root cause:** `backend/app/api/ws.py:562-583` (audio_start handler)
When interrupt/barge-in occurs:
1. `audio_start` event cancels current turn
2. Clears audio buffer
3. Starts recording fresh audio
4. User may not speak immediately after interrupt
5. When `audio_end` arrives with empty/minimal audio, system still processes it as a turn

**Flow:**
```
User clicks interrupt → bargeIn() → audio_start → cancel_current_turn() 
→ audio_buffer.clear() → is_recording=true
→ User releases button quickly → audio_end with empty buffer
→ start_turn(AudioInput(wav=empty)) → ASR returns empty/silence
→ Template: "asr_empty" → "Sorry, I didn't catch that"
```

## Fixes

### Fix 1: Improve Mandarin detection in auto mode

**Strategy:** When ASR reports zh-CN (Mandarin) in auto mode, trust the acoustic model over character heuristics. The Azure ASR zh-CN model is trained specifically for Mandarin pronunciation.

**Changes:**
1. `backend/app/runtime/turn.py:333-339` - Already has script_lang override for yue/zh detection, but only applies when both asr_reported and script_lang are in {yue, zh}. This is correct.

2. `backend/app/voice/language.py:38-78` - Improve `detect_lang()`:
   - Reduce aggressive "yue" fallback
   - Distinguish Mandarin (simplified Chinese with no Cantonese markers) from Cantonese
   - Default to "zh" when seeing simplified-only characters

3. `backend/app/voice/language.py:95-154` - In `decide_langs()`:
   - When ASR reports "zh" (Mandarin), trust it even if heuristic is uncertain
   - Only override ASR "zh"→"yue" if Cantonese markers are present

### Fix 2: Prevent empty audio submission after interrupt

**Strategy:** Track interrupt state and require minimum audio duration/frames before processing.

**Option A: Frontend - Don't send audio_end if too short**
- Track recording duration in `frontend/src/audio/capture.ts`
- If duration < 300ms after audio_start, send `audio_cancel` instead of `audio_end`
- Pros: Prevents spurious turns at source
- Cons: Breaks legitimate short utterances

**Option B: Backend - Detect interrupt-initiated empty audio**
- In `backend/app/api/ws.py`, track if audio_start was triggered by barge-in
- If audio buffer is empty or < 50ms after barge-in, send `audio_cancel` instead of `start_turn`
- Pros: Preserves legitimate short utterances, only filters post-interrupt empties
- Cons: Requires state tracking

**Option C: Frontend - Add explicit interrupt vs new recording states**
- Separate "interrupt" button from "start recording" action
- Interrupt button only calls `bargeIn()` and stops playback
- Require explicit push-to-talk or VAD speech detection to start new turn
- Pros: Clear UX, no ambiguity
- Cons: Changes interaction model (may require re-training users)

**Recommendation:** **Option B** - Backend filter for post-barge-in empty audio

## Implementation Plan

### Step 1: Fix Mandarin detection
1. Edit `backend/app/voice/language.py:detect_lang()`:
   - Change line 77 fallback from `return "yue"` to `return "zh"`
   - Add comment explaining: in ambiguous cases, default to Mandarin (more common, matches zh-CN ASR)

2. Edit `backend/app/voice/language.py:decide_langs()`:
   - When `asr_reported == "zh"`, only override to "yue" if `heuristic == "yue"` (Cantonese markers detected)
   - Otherwise trust ASR's Mandarin identification

### Step 2: Fix empty audio after interrupt
1. Edit `backend/app/api/ws.py`:
   - Add state variable `last_barge_in_turn: int | None = None`
   - In `barge_in` handler (line 609), set `last_barge_in_turn = payload.turn_no`
   - In `audio_end` handler (line 584):
     - Check if `last_barge_in_turn is not None` and audio_buffer has < 8000 samples (500ms at 16kHz)
     - If so, clear `last_barge_in_turn` and send no turn (just return to idle)
   - In `audio_start` handler (line 562):
     - If triggered by barge-in (after `cancel_current_turn`), mark this recording session
     - Alternative: check time delta from last barge-in (< 100ms = likely same gesture)

2. Add minimum audio duration check:
   - Only process audio buffer if duration > 200ms or frame count > ~3 frames

### Step 3: Testing
1. Test Mandarin detection:
   - Say "你好，我想预约" (Mandarin) → should reply in Simplified Chinese
   - Say "你好，我想預約" (Cantonese) → should reply in Traditional Chinese
   - Say "Hello, I want to book" → should reply in English

2. Test interrupt:
   - Start a conversation, interrupt mid-sentence → should cancel, not create empty turn
   - Interrupt and immediately speak → should process new audio correctly
   - Rapid interrupt and release → should not cause "I didn't catch that"

## Acceptance Criteria

✅ User speaks Mandarin → System replies in zh (Simplified Chinese)
✅ User speaks Cantonese → System replies in yue (Traditional Chinese)  
✅ User speaks English → System replies in en (English)
✅ Interrupt button stops playback without creating spurious empty turn
✅ Interrupt + new speech processes correctly
✅ No regression in normal audio recording flow
