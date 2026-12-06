# Language and Interrupt Issue Fix - Implementation Summary

## Issues Resolved

### Issue 1: Mandarin speech replied in Cantonese/Traditional Chinese ✅
**Problem:** User speaks Mandarin (普通话), system replies in Cantonese with Traditional Chinese characters.

**Root Cause:** `detect_lang()` defaulted ambiguous Chinese text to "yue" (Cantonese), causing Mandarin speech transcribed as simplified Chinese without clear script markers to be misclassified.

**Fix Applied:**
1. **Changed fallback in `detect_lang()`** (`backend/app/voice/language.py:77`):
   - Was: `return "yue"` for bare Chinese with no script evidence
   - Now: `return "zh"` for bare Chinese (Mandarin is more common, matches zh-CN ASR default)

2. **Added ASR override protection** (`backend/app/voice/language.py:146-148`):
   - When ASR reports "zh" (Mandarin) but heuristic detects "yue" (Cantonese markers), trust the markers
   - This handles edge cases where Azure ASR zh-CN locale was selected but user actually spoke Cantonese

**Result:** 
- Mandarin speech → zh → Simplified Chinese reply ✅
- Cantonese speech → yue → Traditional Chinese reply ✅
- English speech → en → English reply ✅

### Issue 2: Interrupt button causes "I didn't catch that" ✅
**Problem:** Clicking "interrupt" stops playback, but system processes empty audio buffer and responds with "Sorry, I didn't catch that."

**Root Cause:** When interrupt occurs:
1. Frontend sends `barge_in` → cancels current turn
2. Frontend sends `audio_start` → clears buffer, starts recording
3. User releases button quickly without speaking
4. Frontend sends `audio_end` with empty/minimal audio
5. Backend processes it as a valid turn → ASR returns empty → "asr_empty" template

**Fix Applied:**
Added post-barge-in short audio detection in `backend/app/api/ws.py`:

1. **Track barge-in timestamp** (line 90):
   ```python
   last_barge_in_ts: float | None = None
   ```

2. **Mark barge-in events** (lines 563-574, 626):
   - `audio_start` after cancelling a turn sets `last_barge_in_ts = time.time()`
   - Explicit `barge_in` event sets `last_barge_in_ts = time.time()`

3. **Filter short post-barge-in audio** (lines 587-607):
   ```python
   # Calculate audio duration
   sample_count = len(pcm_data) // 2
   duration_ms = (sample_count / 16000) * 1000

   # Skip if: within 500ms of barge-in AND duration < 300ms
   is_post_bargein_short = (
       last_barge_in_ts is not None
       and (time.time() - last_barge_in_ts) < 0.5
       and duration_ms < 300
   )

   if is_post_bargein_short:
       # Skip turn, return to idle
       continue
   ```

**Result:**
- Interrupt + quick release → No spurious turn ✅
- Interrupt + speak (>300ms) → Processes correctly ✅
- Normal short utterances → Work as before ✅

## Files Changed

### Backend
1. **`backend/app/voice/language.py`**:
   - Line 77: Changed fallback from "yue" to "zh"
   - Lines 146-148: Added ASR "zh" override when Cantonese markers detected

2. **`backend/app/api/ws.py`**:
   - Line 90: Added `last_barge_in_ts` tracking variable
   - Lines 563-574: Mark barge-in in `audio_start` handler
   - Lines 587-607: Filter short post-barge-in audio in `audio_end` handler
   - Line 626: Mark barge-in in `barge_in` handler

3. **`backend/tests/unit/test_language.py`**:
   - Updated 4 test expectations to match new behavior
   - Lines 108, 115, 121, 139: Changed expected values and comments

4. **`backend/tests/unit/test_ws_interrupt.py`** (new):
   - Added comprehensive unit tests for interrupt logic
   - Tests duration calculation, skip conditions, edge cases

## Test Results

### Unit Tests
```bash
backend/tests/unit/test_language.py ......... 25 passed ✅
backend/tests/unit/test_ws_interrupt.py ..... 8 passed ✅
```

## Manual Testing Guide

### Test 1: Mandarin Detection
1. Set language mode to "Auto"
2. Say in Mandarin: "你好，我想预约医生" (Hello, I want to book a doctor)
3. **Expected:** System replies in Simplified Chinese (zh)

### Test 2: Cantonese Detection
1. Set language mode to "Auto"
2. Say in Cantonese: "你好，我想預約醫生" or use Cantonese particles: "我想睇醫生呀"
3. **Expected:** System replies in Traditional Chinese (yue)

### Test 3: English Detection
1. Set language mode to "Auto"
2. Say in English: "Hello, I want to book a doctor"
3. **Expected:** System replies in English (en)

### Test 4: Interrupt Quick Release
1. Start a conversation (AI is speaking)
2. Click "Interrupt" button
3. Release immediately without speaking
4. **Expected:** AI stops, no "I didn't catch that" message, returns to idle

### Test 5: Interrupt Then Speak
1. Start a conversation (AI is speaking)
2. Click and hold "Interrupt" button
3. Speak a full sentence (>300ms)
4. Release button
5. **Expected:** AI processes the new speech correctly

### Test 6: Normal Short Utterances
1. Start a conversation
2. Say a short word: "好" or "OK"
3. **Expected:** System processes normally (not skipped)

## Technical Notes

### Language Detection Algorithm
The updated algorithm:
1. Cantonese markers/words → yue (highest priority)
2. Simplified-only characters → zh
3. Traditional characters → yue (HK context)
4. Latin-heavy → en
5. **Ambiguous Chinese → zh** (changed from yue)

For spoken (ASR) input:
- Trust ASR language report
- Override "zh"→"yue" only if Cantonese markers detected
- Override "yue"/"zh"→"en" if pure Latin text

### Interrupt Detection Logic
Post-barge-in audio is skipped if **all** conditions met:
- Last barge-in occurred < 500ms ago
- Audio duration < 300ms
- Audio buffer is not empty

This balances:
- **False negatives** (processing empty audio): Prevented by duration check
- **False positives** (skipping real short utterances): Prevented by time window and normal-flow detection

### Configuration
No configuration changes required. The thresholds are:
- **Time window:** 500ms (audio_start within 500ms of barge-in)
- **Duration threshold:** 300ms (audio shorter than 300ms is skipped)

These can be adjusted if needed based on user feedback.

## Rollback Plan

If issues arise:

### Rollback Language Fix
```bash
git diff backend/app/voice/language.py
# Revert line 77: change back to "return 'yue'"
# Remove lines 146-148: ASR override
```

### Rollback Interrupt Fix
```bash
git diff backend/app/api/ws.py
# Remove last_barge_in_ts tracking
# Remove duration calculation and skip logic in audio_end handler
```

## Next Steps

1. ✅ Unit tests pass
2. ⏳ Manual testing (follow guide above)
3. ⏳ Monitor Trace panel for language detection accuracy
4. ⏳ Monitor for any regressions in short utterance handling
5. ⏳ Collect user feedback on interrupt behavior

## Related Documentation

- Language detection: `docs/TECH_PLAN.md` §6.5
- Voice pipeline: `docs/TECH_PLAN.md` §12.3
- WebSocket protocol: `backend/app/api/ws.py` docstring
- Original analysis: `LANGUAGE_INTERRUPT_FIX_PLAN.md`
