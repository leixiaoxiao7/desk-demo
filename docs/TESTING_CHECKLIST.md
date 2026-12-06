# Fix Verification Checklist

## Pre-Flight Checks ✅
- [x] Backend imports without errors
- [x] All language detection tests pass (25/25)
- [x] All interrupt logic tests pass (8/8)
- [x] TTS provider tests pass (13/13)
- [x] No syntax errors in modified files

## Manual Testing Required

### A. Language Detection Tests

#### A1. Mandarin Recognition (Primary Issue)
**Steps:**
1. Open VoiceDesk in browser: http://localhost:5173/#/desk
2. Click "New Call"
3. Set language mode dropdown to "Auto"
4. Click and hold "Push to Talk"
5. Say in Mandarin: "你好，我想预约医生" (nǐ hǎo, wǒ xiǎng yùyuē yīshēng)
6. Release button

**Expected Result:**
- ✅ System replies in **Simplified Chinese** (简体中文)
- ✅ Trace panel shows `reply_lang: "zh"`
- ✅ No Traditional Chinese characters in reply (avoid: 預約醫生)

**Failure Indicators:**
- ❌ System replies in Traditional Chinese (繁體中文)
- ❌ Trace shows `reply_lang: "yue"`
- ❌ Seeing: 預約, 醫生 instead of 预约, 医生

---

#### A2. Cantonese Recognition
**Steps:**
1. Click "New Call"
2. Set language mode to "Auto"
3. Say in Cantonese: "我想睇醫生呀" (I want to see a doctor - Cantonese particles)

**Expected Result:**
- ✅ System replies in **Traditional Chinese** (繁體中文)
- ✅ Trace shows `reply_lang: "yue"`
- ✅ Uses Cantonese phrasing

---

#### A3. English Recognition
**Steps:**
1. Click "New Call"
2. Set language mode to "Auto"
3. Say in English: "Hello, I want to book an appointment"

**Expected Result:**
- ✅ System replies in **English**
- ✅ Trace shows `reply_lang: "en"`

---

### B. Interrupt Tests

#### B1. Interrupt Quick Release (Primary Issue)
**Steps:**
1. Start a conversation (ask a question that gets a long response)
2. While AI is speaking, click the **"Interrupt"** button
3. **Immediately release** without saying anything (< 100ms)

**Expected Result:**
- ✅ AI speech **stops immediately**
- ✅ Returns to **idle** state (green "Connected" indicator)
- ✅ **NO** "Sorry, I didn't catch that" message
- ✅ **NO** new turn created in conversation history
- ✅ Console shows: `[WS] Skipping post-barge-in short audio`

**Failure Indicators:**
- ❌ System says "Sorry, I didn't catch that"
- ❌ Empty user message bubble appears
- ❌ New turn created in Trace panel

---

#### B2. Interrupt Then Speak
**Steps:**
1. Start a conversation
2. While AI is speaking, click and **hold** "Interrupt" button
3. Speak a full sentence: "我想改时间" (at least 500ms)
4. Release button

**Expected Result:**
- ✅ AI speech stops
- ✅ Your new speech is **processed correctly**
- ✅ AI responds to your new request
- ✅ Turn created with your transcript

**Failure Indicators:**
- ❌ Your speech is ignored
- ❌ System says "I didn't catch that" despite you speaking

---

#### B3. Normal Short Utterance (Regression Check)
**Steps:**
1. Start conversation (AI NOT speaking)
2. Click and hold "Push to Talk"
3. Say a short word: "好" or "OK" (< 300ms)
4. Release

**Expected Result:**
- ✅ System **processes** the short utterance
- ✅ AI responds appropriately
- ✅ **NOT skipped** as empty audio

**Failure Indicators:**
- ❌ Short utterances are skipped
- ❌ User must speak longer to be heard

---

### C. Edge Cases

#### C1. Multiple Rapid Interrupts
**Steps:**
1. Start conversation
2. Click "Interrupt" 3 times rapidly (within 1 second)
3. On 3rd click, hold and speak

**Expected:**
- ✅ Speech processed on 3rd attempt
- ✅ No crash or hanging state

---

#### C2. Language Switching
**Steps:**
1. Say in Mandarin: "你好" → System replies in zh
2. Say in Cantonese: "我想睇醫生" → System should switch to yue
3. Say in English: "Thank you" → System should switch to en

**Expected:**
- ✅ System adapts to language changes
- ✅ Each reply matches input language

---

### D. Console Verification

#### Check Browser Console for:
```javascript
// Good signs:
[Capture] VAD barge-in detected
[Capture] Recording stopped

// No errors:
❌ No "WebSocket error"
❌ No "Failed to process audio"
```

#### Check Backend Console for:
```python
# Good signs:
[WS] Skipping post-barge-in short audio (duration=50ms, samples=800)

# Check language detection:
asr_reported: "zh" → reply_lang: "zh" ✅
asr_reported: "yue" → reply_lang: "yue" ✅
```

---

## Trace Panel Verification

For each test, open the **Trace** tab and verify:

### Language Tests
- ✅ `lang.asr_reported` matches expected language
- ✅ `lang.reply_lang` matches expected language
- ✅ No unexpected `lang.conflict` flags

### Interrupt Tests
- ✅ Cancelled turns show `flags: ["cancelled"]`
- ✅ No turn created for quick-release interrupts
- ✅ Valid interrupts show proper transcript

---

## Success Criteria

### Must Pass (Critical)
- [ ] A1: Mandarin → Simplified Chinese reply
- [ ] A2: Cantonese → Traditional Chinese reply
- [ ] B1: Quick interrupt → No "I didn't catch that"
- [ ] B2: Interrupt + speak → Processes correctly
- [ ] B3: Normal short utterances work

### Should Pass (Important)
- [ ] A3: English recognition
- [ ] C1: Rapid interrupts handled
- [ ] C2: Language switching works

### Nice to Have
- [ ] No console errors
- [ ] Trace data looks correct
- [ ] Smooth user experience

---

## If Tests Fail

### Language Detection Failures
**Check:**
1. Backend logs: `asr_reported` value
2. Trace panel: `lang.heuristic` vs `lang.asr_reported`
3. Text encoding: Simplified vs Traditional characters

**Rollback:** Revert `backend/app/voice/language.py` lines 77, 146-148

### Interrupt Failures
**Check:**
1. Backend logs: "Skipping post-barge-in short audio"
2. Console: Timing between barge-in and audio_end
3. Audio duration calculation

**Rollback:** Revert `backend/app/api/ws.py` interrupt tracking code

---

## Sign-Off

Tested by: _______________  
Date: _______________  
Environment: Local / Staging / Production  

- [ ] All critical tests pass
- [ ] No regressions observed
- [ ] Ready for production deployment
