# Language & Interrupt Fixes - Quick Reference

## 🎯 Problem Summary
1. **Mandarin speech → Cantonese reply** (should be Mandarin → Mandarin)
2. **Interrupt button → "I didn't catch that"** (should be silent cancel)

---

## 🔧 Fix 1: Language Detection

### Before (Wrong ❌)
```
User speaks: "你好，我想预约" (Mandarin)
      ↓
Azure ASR: "zh-CN" → transcript: "你好，我想预约"
      ↓
detect_lang("你好，我想预约") → ambiguous → default "yue" ❌
      ↓
Reply in: Cantonese/Traditional Chinese ❌
```

### After (Correct ✅)
```
User speaks: "你好，我想预约" (Mandarin)
      ↓
Azure ASR: "zh-CN" → transcript: "你好，我想预约"
      ↓
detect_lang("你好，我想预约") → ambiguous → default "zh" ✅
decide_langs() → trust ASR "zh" ✅
      ↓
Reply in: Mandarin/Simplified Chinese ✅
```

### Code Change
```python
# backend/app/voice/language.py:77
# Before:
return "yue"  # HK context defaults to Cantonese

# After:
return "zh"   # Mandarin is more common, matches zh-CN ASR
```

### Decision Logic
```
1. Cantonese markers (嘅咗喺唔) → yue (highest priority)
2. Simplified-only chars (这说时) → zh
3. Traditional chars (這說時) → yue
4. Latin-heavy → en
5. Ambiguous Chinese → zh ← CHANGED
```

---

## 🔧 Fix 2: Interrupt Handling

### Before (Wrong ❌)
```
1. User clicks "Interrupt"
        ↓
2. bargeIn() → cancel current turn
        ↓
3. Frontend starts recording (audio_start)
        ↓
4. User releases immediately
        ↓
5. Frontend sends audio_end (empty buffer)
        ↓
6. Backend: start_turn(empty_audio) ❌
        ↓
7. ASR: empty transcript
        ↓
8. Response: "Sorry, I didn't catch that" ❌
```

### After (Correct ✅)
```
1. User clicks "Interrupt"
        ↓
2. bargeIn() → cancel + mark timestamp
        ↓
3. Frontend starts recording (audio_start)
        ↓
4. User releases immediately (< 300ms audio)
        ↓
5. Frontend sends audio_end
        ↓
6. Backend checks:
   - Within 500ms of barge-in? YES
   - Audio < 300ms? YES
   - Skip turn ✅
        ↓
7. Return to idle (no error message) ✅
```

### Code Change
```python
# backend/app/api/ws.py

# Track barge-in timing
last_barge_in_ts = None

# On barge-in
last_barge_in_ts = time.time()

# On audio_end
duration_ms = (sample_count / 16000) * 1000
is_post_bargein_short = (
    last_barge_in_ts is not None
    and (time.time() - last_barge_in_ts) < 0.5  # Within 500ms
    and duration_ms < 300  # Less than 300ms
)

if is_post_bargein_short:
    # Skip turn
    continue
```

### Thresholds
- **Time window:** 500ms (from barge-in to audio_end)
- **Duration:** 300ms (minimum audio length to process)

---

## 📊 Test Matrix

| Scenario | Input | Expected Output |
|----------|-------|-----------------|
| **Language Tests** |
| Mandarin speech | "你好，我想预约医生" | Simplified Chinese reply (zh) |
| Cantonese speech | "我想睇醫生呀" | Traditional Chinese reply (yue) |
| English speech | "Hello, I need help" | English reply (en) |
| **Interrupt Tests** |
| Quick interrupt | Click+release (<100ms) | No turn, return to idle |
| Interrupt+speak | Click+hold, speak 500ms | Process new speech |
| Normal short word | Say "好" (no interrupt) | Process normally |

---

## 🔍 Debugging Tips

### Check Language Detection
```bash
# Backend console
asr_reported: "zh"      # What Azure heard
heuristic: "zh"         # What heuristic detected
reply_lang: "zh"        # Final decision ← Should match Mandarin

# Trace panel
lang.asr_reported: "zh"
lang.reply_lang: "zh"
lang.conflict: false    # No disagreement
```

### Check Interrupt Handling
```bash
# Backend console
[WS] Skipping post-barge-in short audio (duration=50ms, samples=800)

# Should NOT see:
start_turn(AudioInput(wav=...))  # After quick interrupt
```

---

## 🚨 Rollback Commands

### Rollback Language Fix
```bash
cd backend
git diff app/voice/language.py

# Manual revert:
# Line 77: Change "zh" back to "yue"
# Lines 146-148: Remove ASR override logic
```

### Rollback Interrupt Fix
```bash
git diff app/api/ws.py

# Manual revert:
# Remove: last_barge_in_ts tracking
# Remove: is_post_bargein_short logic in audio_end handler
```

---

## 📁 Modified Files

```
backend/
├── app/
│   ├── voice/
│   │   └── language.py         ← Lang detection fix
│   └── api/
│       └── ws.py               ← Interrupt fix
└── tests/
    └── unit/
        ├── test_language.py    ← Updated expectations
        └── test_ws_interrupt.py ← New tests

docs/
├── LANGUAGE_INTERRUPT_FIX_PLAN.md      ← Analysis
├── IMPLEMENTATION_SUMMARY.md           ← Details
└── TESTING_CHECKLIST.md               ← Test guide
```

---

## ✅ Verification

Run tests:
```bash
cd backend
pytest tests/unit/test_language.py -v      # 25 passed
pytest tests/unit/test_ws_interrupt.py -v  # 8 passed
pytest tests/providers/test_tts_azure.py   # 13 passed
```

Manual test:
1. Start backend: `uvicorn app.main:app --port 8000`
2. Start frontend: `npm run dev` (in frontend/)
3. Open: http://localhost:5173/#/desk
4. Follow TESTING_CHECKLIST.md

---

## 📞 Support

If issues persist:
1. Check backend logs for ASR language detection
2. Check frontend console for audio capture errors
3. Review Trace panel for turn details
4. Compare with TESTING_CHECKLIST.md expected results

**Key metrics:**
- Language detection accuracy should be >95%
- Interrupt false positives (skipping valid speech) should be 0%
- Interrupt false negatives (processing empty audio) should be 0%
