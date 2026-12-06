# CRITICAL FIX: ASR Override Logic

## Root Cause Identified

The **real problem** was in `backend/app/runtime/turn.py` lines 332-339:

```python
# OLD CODE (WRONG):
if self.session.lang_mode == "auto" and text:
    script_lang = detect_lang(text)
    if (
        script_lang in ("yue", "zh")
        and asr_reported in ("yue", "zh")
    ):
        asr_reported = script_lang  # ← ALWAYS overrides ASR!
```

This code **unconditionally replaced ASR results with heuristic detection**, even when ASR was correct!

### Why It Broke Mandarin Recognition

1. User speaks Mandarin (普通话)
2. Azure ASR correctly identifies `zh-CN` → `asr_reported = "zh"` ✅
3. **But then**: `detect_lang(text)` runs on the transcript
4. If transcript contains Traditional Chinese characters (even without Cantonese markers):
   - `detect_lang()` returns `"yue"` (because line 74: Traditional chars → yue)
   - `asr_reported` gets overwritten to `"yue"` ❌
5. System replies in Cantonese/Traditional Chinese ❌

### Why Traditional Characters Appear in Mandarin Transcripts

Azure Speech may return Traditional Chinese even for Mandarin speech because:
- System locale is Hong Kong (zh-HK)
- Input method is Traditional Chinese
- Regional transcription settings

**The fix must trust ASR's acoustic model**, not blindly override based on character script.

## The Fix

Changed the override logic to **only override when there's STRONG evidence**:

```python
# NEW CODE (CORRECT):
if self.session.lang_mode == "auto" and text and asr_reported in ("yue", "zh"):
    script_lang = detect_lang(text)
    
    # Only override zh → yue if Cantonese MARKERS present (not just Traditional)
    if asr_reported == "zh" and script_lang == "yue":
        from app.voice.language import YUE_MARKERS, YUE_WORDS
        has_yue_markers = any(c in YUE_MARKERS for c in text)
        has_yue_words = any(w in text for w in YUE_WORDS)
        if has_yue_markers or has_yue_words:
            asr_reported = "yue"  # ← Override only with strong evidence
    
    # Only override yue → zh if simplified-only chars detected
    elif asr_reported == "yue" and script_lang == "zh":
        asr_reported = "zh"
```

### Decision Tree

```
ASR reports "zh" (Mandarin):
  ├─ Has Cantonese markers (嘅/咗/睇/呀...)? 
  │   ├─ YES → Override to "yue" (ASR probably wrong)
  │   └─ NO → Keep "zh" ✅ (even if Traditional chars)
  └─ Result: Trust ASR for Mandarin

ASR reports "yue" (Cantonese):
  ├─ Has simplified-only chars (这/说/时...)?
  │   ├─ YES → Override to "zh" (ASR probably wrong)
  │   └─ NO → Keep "yue" ✅
  └─ Result: Trust ASR for Cantonese

ASR reports "en" (English):
  └─ No override logic, keep "en" ✅
```

## Test Results

All tests pass with the new logic:
- ✅ 25 language detection tests
- ✅ 8 interrupt logic tests
- ✅ 8 ASR override tests (new)
- ✅ 13 TTS provider tests

## Real-World Validation Needed

**Test Case 1: Mandarin speaker, Traditional transcript**
```
Input: User says "你好，我想预约医生" (Mandarin pronunciation)
Azure returns: locale=zh-CN, text="你好，我想預約醫生" (Traditional chars)
Expected: reply_lang = "zh" (Simplified Chinese)
```

**Test Case 2: Cantonese speaker, clear markers**
```
Input: User says "我想睇醫生呀" (Cantonese pronunciation) 
Azure returns: locale=zh-HK, text="我想睇醫生呀"
Expected: reply_lang = "yue" (Traditional Chinese)
```

**Test Case 3: Mandarin speaker, no Cantonese particles**
```
Input: User says "请问可以预约吗" (Mandarin)
Azure returns: locale=zh-CN, text="請問可以預約嗎" (Traditional)
Expected: reply_lang = "zh" (Simplified Chinese)
Reason: No Cantonese markers (請問 is Mandarin, not 唔該)
```

## Why This Fix Works

1. **Respects ASR acoustic model**: Azure's speech recognition considers pronunciation, tone, and phonetics — far more reliable than text-only heuristics.

2. **Only overrides on clear errors**: ASR can make mistakes (e.g., user speaks Cantonese but zh-CN locale wins), but we only correct when we have strong evidence (Cantonese-specific characters/words).

3. **Traditional characters ≠ Cantonese**: Many Mandarin speakers use Traditional Chinese characters. Script alone doesn't determine spoken language.

## Files Changed

1. **`backend/app/runtime/turn.py:331-348`** - ASR override logic (CRITICAL FIX)
2. **`backend/tests/unit/test_asr_override.py`** - New comprehensive tests

Previous changes:
3. `backend/app/voice/language.py` - Fallback "zh" instead of "yue"
4. `backend/app/api/ws.py` - Interrupt empty audio fix
5. `backend/tests/unit/test_language.py` - Updated expectations
6. `backend/tests/unit/test_ws_interrupt.py` - Interrupt tests

## Action Required

**RESTART THE BACKEND** for changes to take effect:
```bash
# Stop current server (Ctrl+C)
cd backend
uvicorn app.main:app --port 8000 --reload
```

Then test with real Mandarin speech to verify the fix.
