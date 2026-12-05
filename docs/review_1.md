# TECH_PLAN.md Review Report (Revised)

**Review date:** 2026-12-04  
**Reviewer:** Claude Opus 5.5  
**Scope:** Complete review of docs/TECH_PLAN.md for 2-day voice desk demo build

---

## Executive Summary

**Status:** Plan is feasible with specific fixes  
**Critical contract mismatches:** 1 (must fix before coding)  
**Concurrency issues requiring clarification:** 3  
**Missing specifications:** 5  
**Additional findings:** 3

**Immediate actions required:**
1. Fix field name mismatch: `family_relations` → `family` (§7.7)
2. Clarify concurrency patterns in §7.7 and §12.3
3. Add 5 missing method signatures and schemas
4. Document error-handling edge case in TurnPipeline

---

## 1. Contract Mismatch (Must Fix)

### 1.1 Field name mismatch in identify_patient return value
**Location:** §7.7 (line 1175), §8.2 (line 1494)  
**Problem:** §7.7 specifies `identify_patient` returns `{identified:true, preferred_call, family_relations:[...]}` but PatientContext model in §8.2 defines the field as `family: list[FamilyMember]`.  
**Impact:** Runtime KeyError when code tries to access `family_relations`.  
**Fix:** Change §7.7 line 1175 from:
```
{identified:true, preferred_call, family_relations:[...]}
```
to:
```
{identified:true, preferred_call, family:[...]}
```

---

## 2. Concurrency Issues Requiring Clarification

### 2.1 session.offered_slots concurrent modification during gather
**Location:** §7.7 (line 1192, line 1197)  
**Problem:** §7.7 states "读工具并发执行" via `asyncio.gather`, and `find_available_slots` writes to `session.offered_slots` (line 1174). The plan assumes "same thread = no race" but `asyncio.gather` can interleave writes if multiple `find_available_slots` calls run concurrently.  
**Impact:** `offered_slots` could contain partial results from one call when another call checks it.  
**Fix:** Add to §7.7 after line 1192:
```python
# dispatch_tools implementation detail:
read_results = await asyncio.gather(*(tool_calls that read))
# Merge offered_slots updates serially after gather completes:
for result in read_results:
    if result.tool == "find_available_slots" and result.ok:
        session.offered_slots.update(result.slots_dict)  # serial merge
```

### 2.2 Background memory write should use immutable snapshot
**Location:** §12.3 (line 2203), §8.4  
**Problem:** `spawn_background(write_memory(...))` might reference `turn.final_state.get("patient")` after the turn object moves on. While not a cross-patient leak, using a live reference risks reading partially updated state.  
**Fix:** §12.3 line 2203-2204, extract values before spawning:
```python
if turn.final_state and memory_write_allowed(turn.final_state, turn):
    # Extract immutable snapshot
    patient_id = turn.final_state["patient"].patient_id if turn.final_state.get("patient") else None
    user_text = turn.user_text
    assistant_text = turn.assistant_filtered
    self.session.spawn_background(
        write_memory(patient_id, user_text, assistant_text)
    )
```
Add to §8.4 write_memory signature:
```python
async def write_memory(patient_id: str | None, user_text: str, assistant_text: str) -> list[MemoryHit]:
    """Receives only immutable values; no live references to turn or state."""
```

### 2.3 ActionService transaction boundary with session binding
**Location:** §10.6 (line 2057)  
**Problem:** "成功后绑定 `session.patient_id`" doesn't specify if this happens inside or after the SQLite transaction.  
**Impact:** If inside, a rollback could leave session inconsistent.  
**Fix:** Add to §10.6 after line 2057:
```
profile_update 执行流程（confirm 方法内）：
1. BEGIN IMMEDIATE
2. 插入/更新 patients 和 family_members
3. 写入 action_log
4. COMMIT
5. 事务提交后（在同一个方法内但在事务外）：
   - 绑定 session.patient_id
   - 发送 patient_identified 事件
   - 发送 memory_updated 事件
回滚时 session 状态不变。
```

### 2.4 TurnPipeline error handling after TaskGroup cancellation
**Location:** §12.3 (line 2198-2199)  
**Problem:** The `except* (ProviderError, DomainError)` block calls `await self.say_error(eg)`, but if the TaskGroup containing `speech.worker()` has already been cancelled and exited, calling `say_error` will fail because the speech worker is no longer running.  
**Impact:** Exception during error handling; error message never reaches user.  
**Fix:** Add to §12.3 after line 2199:
```python
except* (ProviderError, DomainError) as eg:
    # Only say_error if turn wasn't cancelled (speech.worker still alive)
    if not turn.cancelled:
        await self.say_error(eg)
    # If cancelled, error will be in trace but not spoken
```

---

## 3. Missing Specifications

### 3.1 session.last_user_lang update location
**Location:** §6.5 (line 619)  
**Problem:** `session.last_user_lang` is used in §6.3 `choose_asr_lang` but never shown where it gets written.  
**Fix:** Add to §6.5 after line 619:
```python
# In TurnPipeline.run(), after decide_langs:
self.session.last_user_lang = user_lang
```

### 3.2 action_log.result_json schema
**Location:** §10.5 (line 1969), §10.6 (line 2049)  
**Problem:** `result_json TEXT NOT NULL` column exists but content format is undefined.  
**Fix:** Add to §10.6 after line 2049:
```python
# action_log.result_json stores a single ActionResult schema:
{
    "ok": bool,
    "kind": str,  # "book" | "reschedule" | "cancel" | "profile_update" | "forget"
    "data": {
        # For book/reschedule: {"ref": str, "start": str}
        # For profile_update: {"member_id": str | None}
        # For cancel/forget: {}
    } | None,
    "error_code": str | None
}
```

### 3.3 ProfileStore.get_context method signature
**Location:** §8.2 (line 1503)  
**Problem:** §7.4 load_context calls `profiles.get_context(patient_id)` but method is not defined.  
**Fix:** Add to §8.2 after line 1503:
```python
class ProfileStore:
    async def get_context(self, patient_id: str) -> PatientContext | None:
        """加载病人记录和家人列表，返回 PatientContext。
        不存在时返回 None。"""
```

### 3.4 SpeechOutput initialization with reply_lang
**Location:** §6.6, §12.3 (line 2171)  
**Problem:** §6.6 says "同一轮里所有句子都用 `reply_lang` 对应的音色" but `reply_lang` is not available when `SpeechOutput` is constructed (line 2171, before `decide_langs` runs at line 2184).  
**Fix:** 
§12.3 line 2171 - initialize with fallback:
```python
speech = SpeechOutput(turn, self.deps, reply_lang="yue")  # fallback
turn.speech = speech
```
§12.3 line 2184 - update after decide_langs:
```python
user_lang, reply_lang, conflict = decide_langs(...)
turn.speech.set_reply_lang(reply_lang)  # update voice selection
```
§6.6 - add to SpeechOutput:
```python
def set_reply_lang(self, lang: Lang) -> None:
    """更新回复语言和对应音色。在 decide_langs 之后、第一句合成之前调用。"""
    self.reply_lang = lang
    self.voice = self.settings[f"TTS_VOICE_{lang.upper()}"]
```

### 3.5 resolve_doctor ambiguous error format
**Location:** §10.3 (line 1856)  
**Problem:** "返回 `DOCTOR_AMBIGUOUS`" doesn't specify exception structure.  
**Fix:** Add to §10.3 after line 1856:
```python
def resolve_doctor(clinic, query: str) -> str:
    """返回 doctor_id。
    歧义时抛：
    DomainError(
        "DOCTOR_AMBIGUOUS",
        hint="Please specify which Dr Chan you mean.",
        candidates=[
            {"id": "dr_chan_tm", "name_yue": "陳大文醫生", 
             "name_en": "Dr Chan Tai Man", "name_zh": "陈大文医生", "branch": "central"},
            {"id": "dr_chen_wei", ...}
        ]
    )
    """
```
Note: `hint` is in English per §13.5's requirement that tool hints are written in English.

---

## 4. Additional Findings

### 4.1 session.pending state synchronization
**Location:** §12.2 action_confirm row  
**Add clarification:**
```
action_confirm 和 action_cancel 的完整流程：
1. ActionService.confirm() 或 .cancel() 更新动作状态
2. 更新 session.pending（执行后清空，或更新为新状态）
3. 发送 action_result 事件
4. 发送 state 事件（包含更新后的 pending）
```

### 4.2 ActionService.propose generates action_id
**Location:** §7.7 (line 1178-1183), §10.6  
**Add clarification to §7.7 after line 1183:**
```
propose_* 工具的实现：
1. 调用 ActionService.propose(session, kind, payload, view)
2. ActionService 内部生成 action_id（新动作）或沿用现有 action_id（修改内容时 version+1）
3. propose() 返回 {action_id, version}
4. 工具把这个返回值作为 tool result 交给模型
```

### 4.3 TTS SSML check location in spike
**Location:** §6.6 (line 684)  
**Problem:** Text says "spike 第 9 步" but spike only has 9 steps total, and SSML support should be checked during TTS testing.  
**Fix:** Change §6.6 line 684 from "spike 第 9 步" to "spike 第 4 步" (TTS testing step).

---

## Summary

**Changes Required:**

1. **§7.7 line 1175:** family_relations → family ✓
2. **§7.7 after line 1192:** Add offered_slots serial merge pattern
3. **§6.5 after line 619:** Document session.last_user_lang update
4. **§6.6:** Add SpeechOutput.set_reply_lang method
5. **§6.6 line 684:** Change spike step 9 → step 4
6. **§8.2 after line 1503:** Add ProfileStore.get_context signature
7. **§8.4:** Add write_memory signature with immutable params
8. **§10.3 after line 1856:** Add resolve_doctor exception format
9. **§10.6 after line 2049:** Add action_log.result_json schema
10. **§10.6 after line 2057:** Add transaction/session-binding sequence
11. **§12.2 action_confirm:** Add state synchronization flow
12. **§12.3 line 2171:** Initialize SpeechOutput with fallback lang
13. **§12.3 line 2184:** Add set_reply_lang call after decide_langs
14. **§12.3 line 2199:** Add cancellation check in error handler
15. **§12.3 line 2203:** Extract immutable values before spawn_background

**Assessment:** Core architecture remains sound. All identified issues are localized fixes that clarify existing design intent rather than requiring architectural changes.
