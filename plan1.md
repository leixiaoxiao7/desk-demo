# 结束会话（end-session）开发方案 — 前台 / 患者 / 语音通话三端联动

目标：在【患者】界面加「结束会话」按钮；结束后【前台】【语音通话】展示“患者已结束会话”；旧会话归档到患者端「消息」，新会话自动开启并被另外两端跟随。

本方案同时修复 7 处既有联动缺陷（G1–G7），其中 6 处即使加了按钮也会导致三端状态不同步。

## 进度总览

| 阶段 | 范围 | 终端 | 状态 |
|---|---|---|---|
| Phase 0 | 契约审批（事件名 / 错误码 / 产品选择） | 你 | ✅ 已批准（TECH_PLAN §13 文档同步仍待办） |
| Phase 1 | 后端 `backend/app/{api,protocol,runtime}` + 集成测试 | A | ✅ 已完成并提交 `c3f2269` |
| Phase 2 | 前端核心 `protocol.ts` / `ws/client.ts` / `state/session.ts` | C | ⬜ 待开始 |
| Phase 3 | 视图 `PatientView` / `ReceptionistView` / `DeskView` / 新组件 | C | ⬜ 待开始 |
| Phase 4 | 可选：前台侧结束会话 | C | ⬜ 待开始 |
| Phase 5 | 三端手工验收 | 你 | ⬜ 待开始 |

---

## 1. 现有联动机制

- **每个视图是独立浏览器标签页，各自持有一条 WebSocket。浏览器内没有共享状态。** 三端能进入同一个后端会话，是因为 `frontend/src/ws/client.ts` 把 `session_id` 镜像写入 `localStorage`，每个标签页在 `hello` 里带上它。
- **服务端**：带 `?sid=` 加入已有会话的标签页，其 socket 会被加入该会话的 outbox（`backend/app/api/ws.py` 约 382–391 行）。turn 管线发出的所有事件都走 `session.outbox`，因此所有标签页都能收到。
- **患者端原有的「新会话」按钮**调用 `resetCall()`：把对话存进 `localStorage`、清掉 session id、只重连患者这一个标签页。

```ts
// frontend/src/state/session.ts:385-397（Phase 2 之前）
export function resetCall(): void {
  archiveCurrentCall();
  clearStoredSessionId();
  wsClient.disconnect();

  // Clear conversation and state
  Object.assign(state, initialState());

  // Reconnect after a short delay
  setTimeout(() => {
    wsClient.connect(state.langMode);
  }, 100);
}
```

前台与语音通话端完全不知情：它们仍停留在旧会话，而旧会话从未被标记为 ended。

## 2. 既有联动缺陷

| # | 缺陷 | 位置 | 修复阶段 |
|---|---|---|---|
| G1 | 没有「结束」事件。其他标签页无从得知会话已结束，数据库 `status` 一直是 `active`（`update_session_status` 只有 staff API 调用）。 | `ws.py`、`session.ts` | 1–2 |
| G2 | `hello` 之后的处理分支回包用的是该标签页自己的 `outbox`，不是 `session.outbox`。只有创建会话的那个标签页才会广播。对后加入的标签页，`action_result`、`state`、`turn_cancelled`、`set_lang_mode`、`memory_updated` 只发给它自己。于是联动是否生效取决于谁先打开。 | `ws.py` 约 633–925 行 | 1 |
| G3 | 部分 `state` 负载有误。`set_lang_mode` 发 `patient: None`、`pending: None`，一旦广播会清空其他端的患者信息和待确认卡片。`action_confirm` / `action_cancel` 发的是 `PatientContext.model_dump()`，字段是 `name_zh`，与前端读取的 `ProfileView` 形状不符。 | `ws.py` 约 640、805、855 行 | 1 |
| G4 | 文字输入不回显。文本分支从不发 `transcript_final`，患者端只看到自己的乐观气泡；前台和语音通话端只看得到 AI 回复，看不到患者打的字。 | `turn.py` 约 425 行、`session.ts` 的 `sendText` | 1–2 |
| G5 | 若前台或语音通话端先打开，会话以匿名创建。患者端带 `?patient=P0002` 加入时，加入分支从不调用 `bind_patient`，患者身份永远绑不上。 | `ws.py` 加入分支 | 1 |
| G6 | `sendHello` 优先读 `sessionStorage` 而非 `localStorage`，刷新后的跟随端会连回自己那条过期的旧会话。服务端也会从内存或数据库恢复已结束的会话。 | `client.ts` 约 218–222 行、`ws.py` hello | 1–2 |
| G7 | 归档只有一个 `localStorage` 键，但每个标签页只在启动时读一次、保存时整体覆盖。标签页之间互相覆盖或产生重复，语音通话端的 History 永远不更新。 | `session.ts` 的 `loadArchive` / `archiveCurrentCall` | 2 |

另需注意：`state.connected` 只由 `hello_ack` 和 `initialState()` 设置，socket 关闭时没有任何地方把它置为 false。

## 3. 目标行为

1. 患者点击**结束会话**并确认，患者端发送 `end_session {ended_by:"patient"}`。
2. 服务端幂等处理：
   - 取消当前 turn，清空 pending 与 human takeover；
   - 写库 `status='ended'` 与 `ended_at`，并记一条 `session_events`；
   - 通过 **`session.outbox`** 向所有标签页广播 `session_ended`。
3. **患者端（发起方）**：把本次通话归档一次（按 `sessionId` 去重）、清掉存储的 id、重连。于是拿到新会话、新问候语，并重新绑定患者。提示 toast「会话已结束，已存档到「消息」」，并在「消息」tab 上点红点。
4. **前台端与语音通话端（跟随方）**：置 `state.ended`，展示「患者已结束会话」，停止音频、断开连接，旧转写保留可见。
5. 患者端新的 `hello_ack` 会把新 sid 写入 `localStorage`，触发其他标签页的 `storage` 事件，跟随方加入新 sid，并展示「上一通会话已由患者于 HH:MM 结束 · N 条 · 已存档 · 新会话已接入 [×]」。点 [×] 或新会话第一条用户消息到达时，提示消失。
6. 已结束会话的最后一条 socket 关闭后，registry 直接 remove，而不是留着等 resume。此后带该 sid 的 `hello` 会拿到全新会话。

**防止会话分裂的规则：** 只有执行结束操作的那个标签页负责创建下一个会话。其他标签页只有在自己的会话已结束时才跟随新 sid；过早到达的 sid 先存进 `pendingFollowSid`，等 `session_ended` 到达后再跟随。

---

## Phase 0 — 契约审批 ✅ 已批准

新增契约名（`CLAUDE.md` 规定契约名由 `docs/TECH_PLAN.md` 固定，需人工签字）：

- 客户端事件：`end_session`，负载 `{ended_by: "patient" | "staff"}`
- 服务端事件：`session_ended`，负载 `{session_id, ended_by, ended_at}`（ISO8601），`turn_no: null`
- 错误码：`SESSION_ENDED`，会话已结束后除 `ping`、`playback_done`、`end_session` 外的任何事件都返回它
- 行为变更：`text_input` 现在也会发出 `transcript_final`（修复 G4）

产品选择：

- **D1**：患者端「新会话」按钮替换为「结束会话」（结束后本来就会开启新会话）。
- **D2**：跟随端自动加入新会话并展示提示条。

**仍待办：** 把上述事件与错误码补进 TECH_PLAN §13.2、§13.3 及错误码表（按索引为 2364–2452 行）。

## Phase 1 — 后端 ✅ 已完成（提交 `c3f2269`）

归属终端 A：`backend/app/{api,protocol,runtime}`。

### 1.1 `backend/app/protocol/events.py`

```python
class EndSessionPayload(BaseModel):
    model_config = {"extra": "forbid"}

    ended_by: Literal["patient", "staff"] = "patient"


class SessionEndedPayload(BaseModel):
    model_config = {"extra": "forbid"}

    session_id: str
    ended_by: Literal["patient", "staff"]
    ended_at: str
```

`"end_session"` 加入 `CLIENT_EVENTS`，`"session_ended"` 加入 `SERVER_EVENTS`，两者都加入 `PAYLOAD_MODELS`。

### 1.2 `backend/app/protocol/errors.py`

在 session/protocol 分组加 `SESSION_ENDED = "SESSION_ENDED"`。

### 1.3 `backend/app/runtime/session.py`

- `SessionState` 增加 `ended: bool = False`。
- `SessionRuntime.__init__` 在 deps 解析完成后存 `self._deps = deps`。
- 新增方法。直接构造信封，因为 `_emit` 会把 `turn_no` 填成 `pipeline.turn_no`：

```python
async def end(self, ended_by: str) -> bool:
    """End the session for every attached client; False if already ended."""
    if self.state.ended:
        return False
    self.state.ended = True
    await self.cancel_current_turn()
    self.state.pending = None
    self.state.human_takeover = False

    import time
    import uuid

    from app import clock

    ended_at = clock.now().isoformat()
    sid = self.state.session_id
    await self._deps.session_repo.update_session_status(sid, "ended", ended_at)
    await self._deps.session_repo.write_event(
        sid, None, "session_ended", {"ended_by": ended_by}, ended_at
    )
    await self.outbox.send_json({
        "type": "session_ended",
        "id": str(uuid.uuid4()),
        "ts": int(time.time() * 1000),
        "turn_no": None,
        "payload": {"session_id": sid, "ended_by": ended_by, "ended_at": ended_at},
    })
    return True
```

### 1.4 `backend/app/api/ws.py`

**a) hello 守卫（G6）**

- 在 `existing = _registry.get(...) or _registry.get_detached(...)` 之后加 `if existing and existing.state.ended: existing = None`。
- 在数据库恢复分支的 `snapshot = await deps.session_repo.load_session(...)` 之后（约 438 行）加 `if snapshot and snapshot.status == "ended": snapshot = None`。
- 两者都会落到既有的新建会话路径。

**b) 加入时绑定患者（G5）** — 在 `if existing:` 分支里，`add_websocket` 之后把 `deps = get_deps()` 上移并加：

```python
if patient and not session.state.patient_id:
    if await bind_patient(session.state, deps, patient):
        await _send_patient_views(session.outbox, session.state, deps)
```

**c) 已结束会话守卫** — 紧跟 `HELLO_REQUIRED` 检查之后：

```python
if session.state.ended and event_type not in ("ping", "playback_done", "end_session"):
    await send_error(ErrorCode.SESSION_ENDED, "Session has ended")
    continue
```

**d) 处理分支**：`elif event_type == "end_session": await session.end(payload.ended_by)`

**e) 广播修复（G2）** — 把 `hello` 之后这些位置的 `outbox.send_json(...)` 改为 `session.outbox.send_json(...)`：

- `set_lang_mode` 的 `state`
- `audio_start` 与 `barge_in` 两处的 `turn_cancelled`
- `action_confirm` 里的 `action_result`、`state` 和 `_send_patient_views(...)`
- `action_cancel` 里的 `action_updated`、`state`
- `memory_delete` 里的 `memory_updated`

`hello_ack`、resume 回放、`send_error`、`pong` 保持使用该标签页自己的 `outbox`。

**f) 修正 `state` 负载（G3）** — `hello` 之后三处 `state` 负载统一用 `"patient": _build_patient_view(session.state.patient)`；`set_lang_mode` 的 `"pending"` 改为 `session.state.pending`。

> 实现补充：`action_confirm` / `action_cancel` 两处的 `reply_lang` 一并由硬编码 `None` 改为 `session.state.last_user_lang`；`set_lang_mode` 处的 `reply_lang` 保持 `None`。

**g) `finally` 块** — 当已无 socket 时：若 `session.state.ended` 则 `await _registry.remove(sid)`，否则维持原有 `detach(sid)`。

### 1.5 `backend/app/runtime/turn.py`（G4）

在约 425 行的 `if not inp.is_audio:` 块内、写库之前发出事件，与音频分支第 357 行一致：

```python
if not inp.is_audio:
    await turn.emit("transcript_final", {"text": text, "lang": user_lang})
    self._spawn_background_fn(
        self._write_user_message(turn, text, user_lang)
    )
```

### 1.6 新测试文件 `backend/tests/integration/test_ws_end_session.py`

- 使用 `TestClient(app)`，以及 `tests.integration.conftest` 的 `recv_json`、`recv_until`，并复制 `_hello()` 辅助函数。
- 绑定测试复用 `test_ws_patient_binding.py` 的 `seeded_patient` fixture 写法。
- 握手辅助函数必须**先 `send_json(_hello())` 再接收**，否则服务端不会产生任何帧。

每个用例两条 socket，第二条用 `/ws?sid=<sid>` 加入：

1. `test_end_session_broadcasts_to_every_client`：两条 socket 都收到 `session_ended`，`session_id` 相同且 `ended_by == "patient"`。
2. `test_events_after_end_are_rejected`：结束后 socket 2 发 `text_input`，收到 `error` 且 code 为 `SESSION_ENDED`。
3. `test_end_session_is_idempotent`：再发一次 `end_session`，然后 `ping`；`recv_until(ws, "pong")` 期间不应再见到 `session_ended`。
4. `test_hello_with_ended_sid_starts_new_session`：关闭两条 socket，用旧 sid 新开一条，期望 `restored is False` 且 `session_id` 不同。
5. `test_joiner_actions_broadcast`：socket 2 发 `set_lang_mode`，socket 1 收到带新 `lang_mode` 的 `state`（G2）。
6. `test_text_input_echoes_transcript_to_other_clients`：socket 1 发 `text_input`，socket 2 收到对应 `transcript_final`（G4）。
7. `test_patient_bound_when_joining_anonymous_session`：匿名创建后用 `?sid=..&patient=P0002` 加入，socket 1 收到 `patient_identified`（G5）。

### Phase 1 验收

```bash
cd backend && .venv/bin/pytest -q tests/integration/test_ws_end_session.py tests/integration/test_ws_patient_binding.py tests/integration/test_ws_hello_text_turn.py tests/integration/test_vad_auto_send.py
cd backend && .venv/bin/pytest -q
```

因为 `ws.py` 与 `turn.py` 影响所有 WebSocket 测试，必须跑全量。

**实际输出：** 定向 `17 passed, 6 warnings in 1.42s`；全量 `847 passed, 1 skipped, 22 warnings in 5.65s`。

## Phase 2 — 前端核心 ⬜

归属终端 C：`frontend/`。

### 2.1 `frontend/src/protocol.ts`

- `"end_session"` 加入 `CLIENT_EVENTS`，`"session_ended"` 加入 `SERVER_EVENTS`。后者是关键：`session.ts` 会丢弃任何不在 `SERVER_EVENTS` 里的类型。
- 新增 `SessionEndedPayload` / `EndSessionPayload` 接口，`ErrorCode` 增加 `SESSION_ENDED`。

### 2.2 `frontend/src/ws/client.ts`

- 导出 `SESSION_ID_KEY`。
- 新增并导出 `rememberSessionId(sid)`，同时写入两个 storage。
- 新增并导出 `stripUrlSessionId()`，用 `history.replaceState` 从 hash 中移除 `sid`。这很重要：URL 的 `?sid=` 在 `buildUrl` 和服务端都优先生效，否则标签页永远离不开旧会话。
- `sendHello` 改为读 `localStorage.getItem(KEY) || sessionStorage.getItem(KEY)`。优先级互换后，`localStorage` 成为共享的“当前通话”指针（G6）。

### 2.3 `frontend/src/state/session.ts`

```ts
export interface SessionEndInfo {
  sessionId: string;
  endedBy: "patient" | "staff" | "unknown";
  endedAt: string;
  messageCount: number;
}

// SessionState 增加: ended: SessionEndInfo | null   （initialState 为 null）
export const lastEndedNotice = ref<SessionEndInfo | null>(null); // 跨 reset 保留

let endingLocally = false;
let endFallbackTimer: number | null = null;
let pendingFollowSid: string | null = null;

export function endSession(endedBy: "patient" | "staff"): void {
  if (endingLocally || state.ended || !state.helloAck.sessionId) return;
  endingLocally = true;
  wsClient.send("end_session", { ended_by: endedBy });
  // Server unreachable: still give the user a fresh session.
  endFallbackTimer = window.setTimeout(
    () => finishLocalEnd(endedBy, new Date().toISOString()),
    2000,
  );
}
```

- **`case "session_ended"`：**
  - 若 `payload.session_id !== state.helloAck.sessionId` 则忽略。
  - 否则以 `messageCount = state.conversation.length` 构造信息，同时写入 `state.ended` 与 `lastEndedNotice`。
  - 若 `endingLocally`，调用 `finishLocalEnd(...)`。
  - 否则调用 `wsClient.disconnect()` 并置 `state.connected = false`；若已有待跟随 sid，再执行 `followSession(pendingFollowSid)`。
- **`finishLocalEnd(endedBy, endedAt)`：** 清定时器并复位 `endingLocally`，依次执行 `archiveCurrentCall(endedBy)`、`clearStoredSessionId()`、`stripUrlSessionId()`、`wsClient.disconnect()`。先保存 `langMode`，再 `Object.assign(state, initialState())`，然后恢复 `langMode`（现有 `resetCall` 会把它丢掉）。最后 `setTimeout(() => wsClient.connect(langMode), 100)`。`wsClient` 保留着 `patientId`，因此患者会被重新绑定。
- **`followSession(sid)`：**
  - 若 `sid === state.helloAck.sessionId` 直接返回。
  - 依次 `wsClient.disconnect()`、`rememberSessionId(sid)`、`stripUrlSessionId()`。
  - 用同样方式重置状态并保留 `langMode`。
  - 最后 `wsClient.connect(langMode)` 并置 `pendingFollowSid = null`。
- **全局 `storage` 监听：**

```ts
window.addEventListener("storage", (e) => {
  if (e.key === ARCHIVE_KEY) archivedCalls.value = loadArchive();
  if (e.key === SESSION_ID_KEY && e.newValue) {
    if (state.ended || !state.helloAck.sessionId) followSession(e.newValue);
    else pendingFollowSid = e.newValue;
  }
});
```

- **`archiveCurrentCall(endedBy?)`（G7）：** 以 `loadArchive()` 为基准而非内存中的 ref；移除同 `sessionId` 的旧条目，前插新条目，再裁剪并保存。`ArchivedCall` 增加可选字段 `endedBy?: string`。
- **`case "transcript_final"`：** 推入消息后，若 `lastEndedNotice` 存在且其 `sessionId` 不是当前会话，则清空它。
- **`sendText`：** 去掉乐观 `push`，Phase 1.5 的服务端回显成为唯一来源；同步更新 docstring。
- **`resetCall`：** 本阶段保持不变，仍被语音通话端的 `NewCallButton` 使用，见 Phase 4。

### Phase 2 验收

```bash
cd frontend && npm run build
```

该命令会跑 `vue-tsc`，必须通过。

## Phase 3 — 视图 ⬜

归属终端 C。

### 3.1 `frontend/src/views/PatientView.vue`

- 第 78 行的「新会话」按钮替换为：

```html
<button
  class="new-session-btn end"
  :disabled="!state.connected || !!state.ended"
  @click="onEndSession"
>结束会话</button>
```

- `onEndSession()`：
  - `window.confirm("结束本次会话？对话将存档到「消息」，并为您开启新会话。")`。
  - 取消正在进行的录音（沿用现有 `startNewSession` 的代码），并调用 `audioPlayer.stop()`。
  - 调用 `endSession("patient")`。
  - 删除 `startNewSession` 及已不再使用的 `resetCall` 导入。
- 监听 `() => state.helloAck.sessionId`：当它变为非空且 `lastEndedNotice.value?.sessionId` 存在并与之不同（已提示过的跳过）时，`showToast(n.endedBy === "staff" ? "前台已结束本次会话，已存档到「消息」" : "会话已结束，已存档到「消息」")`，并置 `hasNewArchive = true`。
- Tab 栏：`hasNewArchive` 时在 💬 上显示红点；`activeTab` 切到 `"messages"` 时清除。
- 监听 `state.ended` 并调用 `audioPlayer.stop()`（前台结束的情形需要）。
- 消息 tab 转写（第 201 行）：改为 `msg.role === "user" ? "您" : msg.senderType === "human" ? "前台" : "AI"`；依据 `call.endedBy` 加一个「您结束」/「前台结束」的 pill。

### 3.2 新组件 `frontend/src/components/SessionEndedBanner.vue`

供语音通话端与前台端共用。

- 若 `state.ended`，显示红色横幅：「患者已结束会话 · HH:MM · 等待新会话…」（`endedBy === "staff"` 时改为「前台已结束会话」）。
- 否则若 `lastEndedNotice` 存在，显示灰色提示：「上一通会话已由{患者|前台}于 HH:MM 结束 · N 条 · 已存档 · 新会话已接入」，带一个把 `lastEndedNotice.value` 置 null 的 [×] 按钮。

### 3.3 `frontend/src/views/ReceptionistView.vue`

- 在 `.conversation-box` 顶部（`.messages` 之上，约 140 行）放 `<SessionEndedBanner />`。
- 监听 `state.ended`：调用 `audioPlayer.stop()` 并置 `isTakenOver.value = false`。
- 监听 `state.helloAck.sessionId`：重置 `sessionDuration = 0`、`isTakenOver = false`、`takeoverMessage = ""`。
- `state.ended` 时禁用「写入档案」「取消」「接管对话」及两个「结束通话」按钮。
- 顶部状态点与底部文案：`state.ended` 时显示「会话已结束」而非「未连接」。

### 3.4 `frontend/src/views/DeskView.vue`

- 在 `<HandoffBanner />` 之后放 `<SessionEndedBanner />`。
- 监听 `state.ended` 并调用 `audioPlayer.stop()`。
- `MicButton` 与 `TextInput` 已在 `!state.connected` 时自行禁用。
- `CallHistoryPanel` 通过归档的 `storage` 同步自动更新。

不要改 `PatientVoiceView.vue` 与 `ReceptionistMonitorView.vue`：`App.vue` 已把这两条路由重定向走，它们不再被使用。

### Phase 3 验收

`cd frontend && npm run build`，外加下面 Phase 5 的手工清单。

## Phase 4（可选，约 15 分钟）— 前台侧结束会话 ⬜

机制与谁发起无关：

- `ReceptionistView.endCall()` 在现有 confirm 之后调用 `endSession("staff")`。
- 语音通话端 `NewCallButton` 改为调用 `endSession("staff")` 而非 `resetCall()`。

发起结束的标签页创建下一个会话，患者端跟随。Phase 1 的加入时绑定修复会重新绑上 `P0002`。此后 `resetCall` 再无调用方，可以删除。

## Phase 5 — 三端手工验收 ⬜

启动 `uvicorn app.main:app --port 8000` 与 `npm run dev`。在 DevTools 中清除 `voice_desk_session_id` 与 `voice_desk_call_archive`。

1. **先**开 `#/reception`，再开 `#/patient`，最后 `#/desk`。三端 SESSION 前缀相同，前台能显示患者姓名（G5）。
2. 患者输入「我想预约」。前台与语音通话端显示患者气泡一次及 AI 回复；患者端气泡只出现一次，不重复（G4）。
3. 前台点「接管对话」并发消息，患者端看到「Human Service」。
4. 患者在待确认卡片上确认预约，三端卡片同时消失（G2）。
5. 患者点「结束会话」：
   - 患者端：toast 出现，对话卡只剩新问候语，💬 有红点，归档条目里含「前台」那行。
   - 前台端：先红色横幅，后灰色提示；SESSION id 变化，计时器归零，接管状态复位。
   - 语音通话端：History 数量恰好 +1，无重复。
6. 患者发新消息，前台与语音通话端都能看到，提示条消失。
7. 刷新前台端，仍停留在新会话。
8. 打开 `#/patient?sid=<旧 sid>`，得到的是新会话而非已结束的那个。
9. 执行 `curl -s 'localhost:8000/api/staff/sessions?status=ended'`，旧 sid 应在列表中。

---

## 已知限制（记入 `docs/known_limits.md`，本方案不修）

- 跟随新会话依赖浏览器 `storage` 事件，只在同一浏览器 profile 内有效，手机与电脑之间无法互相跟随。现有的 `localStorage` session id 镜像本来就有这个限制。
- 数据库 `messages` 表没有 `sender_type`。resume 之后人工回复会显示为「Agent」。实时归档来自客户端内存，仍保留正确标签。
- 若多个标签页在任何 sid 写入之前同时打开，可能各自创建独立会话。这个竞态本来就存在。
- 会话结束时不会在 `action_service` 中取消待确认动作，它只会自然过期。

## 交给 Composer 的方式

每个阶段单开一轮对话，阶段之间 `/clear`。顺序：Phase 2 → Phase 3 →（可选）Phase 4。

提示词模板：

> Implement Phase N of the end-session plan below exactly. Only touch the listed files. Run the phase's acceptance command and paste the real output. Do not rename contracts. Stop and report if a listed line or symbol doesn't match.

附上该阶段章节，外加上面的第 2、3 节。

Phase 1 属于终端 A 的目录，Phase 2–3 属于终端 C。按目录所有权规则，它们不应在同一终端同时进行。
