# 多患者会话标识与并发接入开发方案 — 前台 / 患者 / 语音通话三端联动

目标：
1. **【前台】与【语音通话】界面为每个会话标记患者姓名与编号**（档案号 + 电话尾号），未识别来电显式标记为「未识别来电」。
2. **【前台】与【语音通话】能同时接纳不同患者实时注入的会话信息**：多个患者各自独立会话，互不串线；前台一屏监看全部，语音通话可切换查看任一会话。

本方案同时修复 6 处会导致「标记不出来 / 串线」的根因（R1–R6），其中 4 处即使只加 UI 标签也无法正确显示。

## 进度总览

| 阶段 | 范围 | 终端 | 状态 |
|---|---|---|---|
| Phase 0 | 契约审批（`ProfileView.patient_id` / `?role=monitor` / `/api/staff/live-sessions` / 行为变更） | 你 | ✅ 已批准（`docs/TECH_PLAN.md` §12.1 / §13.4 / §13.6 / §13.8 已同步） |
| Phase 1 | 后端：统一 profile 构建器 + 患者编号下发 | A | ✅ 已完成 |
| Phase 2 | 后端：监看 socket、患者隔离、实时会话列表 | A | ✅ 已完成 |
| Phase 3 | 前端核心：`protocol.ts` / `ws/client.ts` / `state/session.ts` / `state/liveSessions.ts` | C | ✅ 已完成 |
| Phase 4 | 视图：`PatientTag.vue` / `ReceptionistView` / `DeskView` | C | ✅ 已完成 |
| Phase 5 | 四标签页手工验收 | 你 | ✅ 已完成（自动验收见下） |

**执行约定**：按阶段顺序执行，每阶段跑完验收命令再进入下一阶段；git 只读；不新增任何依赖；同一阶段验收连续失败两次即停止并汇报。

---

## 0. 前置依赖（必须先处理）

当前工作区存在**另一个会话未提交的后端改动**（end-session 特性，即 `plan1.md`），与本方案改同一批文件：

```
 M backend/app/api/ws.py
 M backend/app/protocol/errors.py
 M backend/app/protocol/events.py
 M backend/app/runtime/session.py
 M backend/app/runtime/turn.py
?? backend/tests/integration/test_ws_end_session.py
```

**要求**：

1. **等 `plan1.md` 的后端改动提交后再启动 Phase 1。** 否则两边同时改 `ws.py` 的 hello 分支必然冲突。
2. 该会话新增了「文字输入回显 `transcript_final`」（`turn.py` 约 426 行），而前端 `sendText` 仍会乐观插入一条用户气泡 —— **发送方标签页会出现重复气泡**。这属于 `plan1` 的 Phase 2 范围，需由其修复后，本方案 Phase 5 的第 2 步验收才能判定通过。
3. **目录归属**：本方案跨 `backend/app/{api,protocol,runtime,agent}`（终端 A）与 `frontend/`（终端 C）。若按多终端规则作业，请把整个方案交给同一个执行者，不要拆分到两个终端。

---

## 1. 现有联动机制（必须先理解）

- **一个标签页 = 一条 WebSocket = 一份会话 store。** 三个界面都从 `frontend/src/state/session.ts` 导入同一个单例 `state` 与同一个 `WSClient`。
- **「共享 session id」是联动的全部机制。** 每次 `hello_ack` 都把 session id 写进一个**浏览器全局**的键：

```243:249:frontend/src/ws/client.ts
      // Save session_id from hello_ack
      if (envelope.type === "hello_ack" && envelope.payload.session_id) {
        const sid = envelope.payload.session_id as string;
        sessionStorage.setItem(SESSION_ID_KEY, sid);
        // Same-origin tabs do not share sessionStorage; mirror for patient/reception sync.
        localStorage.setItem(SESSION_ID_KEY, sid);
      }
```

  后开的标签页在 `hello` 里带上这个 id，服务端把它的 socket 加入该会话的 `Outbox`（`backend/app/api/ws.py` 约 382–391 行），turn 管线产生的所有事件都通过 `session.outbox` 广播给所有已连 socket。

- **结论**：前台 / 患者 / 语音通话三端镜像的**永远是同一个会话** —— 本浏览器里最后创建的那一个。这正是「无法区分患者」「无法并发」的结构性原因。

- **Outbox 当前是无差别广播**，JSON 与二进制 TTS 帧都发给每一个 socket：

```66:84:backend/app/runtime/outbox.py
    async def _worker(self) -> None:
        """Worker loop: dequeue and broadcast messages to all clients."""
        try:
            while not self._closed:
                try:
                    msg = await asyncio.wait_for(self._queue.get(), timeout=1.0)
                except asyncio.TimeoutError:
                    continue

                dead_sockets = []
                for ws in self._websockets:
                    try:
                        if isinstance(msg, bytes):
                            await ws.send_bytes(msg)
                        else:
                            await ws.send_text(msg)
```

---

## 2. 根因分析（R1–R6）

| # | 缺陷 | 位置 | 修复阶段 |
|---|---|---|---|
| R1 | **患者之间不隔离。** 第二个患者标签页会读到浏览器共享的 session id 键，直接加入第一个患者的会话；服务端在 resume 分支完全忽略 `?patient=`。 | `client.ts` 的 `SESSION_ID_KEY`、`ws.py` hello 分支 | 2–3 |
| R2 | **`?patient=` 实际无效。** `PatientView` 硬编码 `SIGNED_IN_PATIENT_ID = "P0002"` 并直接传给 `connectSession`，而 `client.buildUrl()` 中 `this.patientId ?? readUrlParam("patient")` 让硬编码值永远胜出 —— 与注释「`?patient=<id>` 覆盖它」矛盾。 | `PatientView.vue:329,586`、`client.ts:74` | 3 |
| R3 | **前台没有真实会话列表。** 来电队列来自 `frontend/src/demo/store.ts` 的演示数据，`isCurrentSession()` 硬编码返回 `_callId === "Q-001"`；已有的 `/api/staff/sessions` 读的是数据库历史，不是在线会话。 | `ReceptionistView.vue:331-373` | 2–4 |
| R4 | **姓名与编号根本下发不到前端。**<br>① `ProfileView` 没有 `patient_id` 字段；<br>② `turn.py` 的 `_build_state` 直接发 `PatientContext.model_dump()`，字段是 `name_zh` 而非 `name`，所以**第一轮对话之后 `state.patient.name` 变成 undefined**，并且把完整手机号发给了浏览器；<br>③ 语音识别身份（`identify_patient`）只设置了 `session.patient_id`，既不加载 profile、不落库、也不发事件，姓名永远不会出现。 | `protocol/views.py:39`、`turn.py:669`、`agent/tools.py:714` | 1 |
| R5 | **任何多余 socket 都会吊住会话生命周期。** 服务端仅在 socket 数归零时 detach；前台监看 N 个会话会让它们永不 detach，且监看端连入会把已 detach 的会话重新标记为 active。 | `ws.py:965`、`registry.register` | 2 |
| R6 | **前台也在播放 TTS 音频**（`ReceptionistView.onMounted` 调用 `audioPlayer.initialize()`），同一段语音在两个标签页同时响。 | `ReceptionistView.vue:423` | 2、4 |

补充：`_build_patient_view` 目前在 `ws.py` 与 `staff.py` 里有 **4 份手写副本**（`ws.py:73`、`staff.py:139/322/364`），字段各不相同，是 R4 的温床。

---

## 3. Phase 0 — 契约审批 ✅ 已批准

批准时间：2026-12-06。下列契约与行为变更已写入 `docs/TECH_PLAN.md`（§12.1 监看/detach、§13.4 `ProfileView`、§13.6 `live-sessions`、§13.8 WS 查询参数与 4404、§1.4 产品行为）。**Phase 1 起方可改代码。**

`CLAUDE.md` 第 3 条要求的变更清单（签字备份）：

| 代号 | 变更 | 说明 |
|---|---|---|
| (a) | `ProfileView` 新增可选字段 `patient_id` | 后端 `protocol/views.py` + 前端 `protocol.ts` 同步；默认 `None`，向后兼容 |
| (b) | 新增 WS 查询参数 `/ws?role=monitor` | 监看态连接；目标会话不在线时服务端以 **4404** 关闭 socket |
| (c) | 新增 HTTP 端点 `GET /api/staff/live-sessions` | 返回内存中在线/可恢复会话的摘要 |
| (d) | 监看 socket 不接收二进制音频帧 | `Outbox` 对 monitor 跳过 `bytes` 消息。**⚠️ 2026-12-06 修订**：见下方「事后修订」 |

**行为变更（同样需要确认）**：

| 代号 | 变更 | 影响 |
|---|---|---|
| (e) | **前台不再播放 TTS 音频** | 消除双重播放；前台仍可看到「正在播放」状态。**⚠️ 2026-12-06 修订**：见下方「事后修订」 |
| (f) | **升级后旧标签页会新开一次会话** | session 存储键改为按患者隔离，旧键不再被读取，仅发生一次 |
| (g) | **【语音通话】默认只连自己的会话**，不再自动跟随患者端 | 需点击患者 chip 才查看该患者会话；「我的通话」可切回 |

**产品行为（与上表 (e)–(g) 对应，已记入 TECH_PLAN §1.4）：**

- **P2-D1**：前台（Receptionist）监看多个会话时不初始化/播放 TTS，仅同步 JSON 状态与转写。（**已由 2026-12-06 修订作废**，见下）

**事后修订（2026-12-06，用户批准）**：撤销 (d)/(e) 中「monitor 不收音频 / 前台不播 TTS」两条 ——
1. `Outbox` 不再对 monitor 过滤二进制 TTS 帧；
2. 前台 `ReceptionistView` 重新初始化 `audioPlayer`，并对**当前选中**的会话播放声音（`audioPlayer.bindClient` 按选中项重绑）；
3. 副作用（用户已接受）：患者端与前台在同一浏览器同时打开选中会话时会听到双声；`DeskView` 只读查看他人会话时也会播放该会话音频；
4. 测试同步：`test_monitor_receives_json_and_tts_audio`（monitor 收到音频）、`test_human_takeover_reaches_only_target_participant`（staff 收到人工消息音频）。
- **P2-D2**：浏览器 `session_id` 存储键按 `patient` 隔离；升级后旧全局键不再读取（一次性新会话）。
- **P2-D3**：Desk 默认 participant 连接本控制台会话；查看其他患者须经 chip 切换为 `role=monitor`。

---

## 4. Phase 1 — 后端：统一 profile 构建器，把患者编号发下去

### 1.1 `backend/app/protocol/views.py`

- `ProfileView` 新增 `patient_id: str | None = None`（放在 `preferred_call` 之前）。
- 新增模块级函数：

```python
def profile_view_from_context(ctx) -> dict | None:
    """Client-facing profile for a PatientContext. Never includes the phone."""
    if not ctx:
        return None
    return {
        "patient_id": getattr(ctx, "patient_id", None),
        "preferred_call": ctx.preferred_call,
        "name": ctx.name_zh,
        "name_en": ctx.name_en,
        "family": [
            {"relation": m.relation, "name": m.name_zh or m.name_en or ""}
            for m in ctx.family
        ],
        "consent_memory": ctx.consent_memory,
        "lang_pref": ctx.lang_pref,
    }
```

**约束**：该函数**绝不**输出 `phone` 字段（当前 `turn.py` 的 `model_dump()` 会泄漏完整手机号）。

### 1.2 `backend/app/api/ws.py`

- `_build_patient_view`（第 73 行）改为直接 `return profile_view_from_context(patient)`，函数体其余删除，保留调用点不变。

### 1.3 `backend/app/runtime/turn.py`

- `_build_state`（第 663–671 行）把 `"patient"` 从 `self.session.patient.model_dump() if ... else None` 改为 `profile_view_from_context(self.session.patient)`。
- 这一处同时修复 R4② 的两个问题：字段形状错误 + 手机号泄漏。

### 1.4 `backend/app/api/staff.py`

- 用 `profile_view_from_context` 替换三处手写 profile 字典：`get_session_detail`（139 行）、`update_patient`（322 行）、`_push_patient_update_to_sessions`（364 行）。
- 不改这三个端点的返回结构（只是多了 `patient_id` 字段）。

### 1.5 `backend/app/agent/tools.py` — `_identify_patient`

在 `turn.session.patient_id = patient["patient_id"]`（第 714 行）之后补齐三件事：

```python
try:
    ctx = await deps.profile_store.get_context(patient["patient_id"])
    if ctx:
        turn.session.patient = ctx
        await deps.session_repo.update_session_patient(
            turn.session.session_id, patient["patient_id"]
        )
        await turn.emit(
            "patient_identified", {"profile": profile_view_from_context(ctx)}
        )
except Exception:
    logger.warning("Failed to publish identified patient", exc_info=True)
```

**约束**：
- 必须 try/except 包裹并只记 warning —— **这段逻辑失败绝不能让工具调用失败**。
- **先确认此处 `turn` 是 `TurnContext` 且 `emit_fn` 已接线**（`turn.py:141-145` 的 `TurnContext.emit`，由 pipeline 注入）。若实际传入的不是 `TurnContext`，**停止并汇报**，不要自行猜测替代方案。

### 1.6 测试

`backend/tests/integration/test_ws_patient_binding.py` 的 `test_signed_in_patient_is_bound_at_connect` 追加断言：

```python
assert state["payload"]["patient"]["patient_id"] == "P0002"
assert "phone" not in state["payload"]["patient"]
```

### 1.7 验收命令

```bash
cd backend && .venv/bin/pytest -q tests/integration/test_ws_patient_binding.py tests/api
```

---

## 5. Phase 2 — 后端：监看 socket、患者隔离、实时会话列表

### 2.1 `backend/app/runtime/outbox.py`

- 新增 `self._monitors: set[WebSocket]`。
- `add_websocket(self, ws, *, monitor: bool = False)`：`monitor=True` 时同时加入 `_monitors`。**保持默认参数**，现有调用点不改。
- `remove_websocket` 同时从 `_monitors` 移除。
- 新增 `participant_count() -> int`（`len(self._websockets) - len(self._monitors)`）与 `monitor_count() -> int`。
- `_worker` 内：`if isinstance(msg, bytes) and ws in self._monitors: continue`（监看端不收音频，对应契约 (d)）。
- 新增 `self.last_activity_ms`：构造时赋值，`send_json` 每次更新。

### 2.2 `backend/app/runtime/session.py`

- `SessionRuntime.__init__` 增加 `self.started_at_ms = int(time.time() * 1000)`。

### 2.3 `backend/app/runtime/registry.py`

新增方法：

```python
def live(self) -> list[tuple["SessionRuntime", bool]]:
    """Active sessions (False) plus detached sessions still inside the
    resume window (True). Ended sessions are excluded."""
```

- 遍历 `self._sessions` 与 `self._detached`；`_detached` 需按 `self._resume_timeout_s` 过滤过期项。
- 跳过 `getattr(s.state, "ended", False)` 为真的会话（与 `plan1` 的 `ended` 字段协同）。
- **只读方法**：不得触发 detach/register/close 等副作用。

### 2.4 `backend/app/api/ws.py`

**(1) 新增查询参数**

```python
role: str | None = Query(None, description="monitor = read-only observer"),
```
`is_monitor = role == "monitor"`

**(2) 监看分支** —— 置于 `hello` 处理的**最前面**，先于一切 resume 逻辑：

- 目标 sid = `sid or payload.session_id`；用 `_registry.get(...) or _registry.get_detached(...)` 查找。
- 会话不存在或 `state.ended`：`await outbox.close()` → `await websocket.close(code=4404)` → `return`。
- 否则：
  - `session.outbox.add_websocket(websocket, monitor=True)`
  - **不得调用 `_registry.register`**（会把已 detach 的会话误标为 active，R5）
  - **不得调用 `bind_patient`**，**不得发送问候语**
  - 发送 `hello_ack`（`restored: True`，与内存 resume 分支同形状）
  - 调用 `_send_resume_views(...)` 回放 state / patient / memory / conversation
  - `continue`

**(3) 患者隔离** —— 在算出 `requested_session_id` 之后立即插入：

```python
if patient and requested_session_id:
    owner = await _session_owner(requested_session_id)
    if owner and owner != patient:
        logger.info(
            "Patient %s refused session %s owned by %s; starting a new one",
            patient, requested_session_id, owner,
        )
        requested_session_id = None   # falls through to new-session branch
```

新增辅助函数 `_session_owner(sid)`：先查 `_registry.get(sid) / get_detached(sid)` 的 `state.patient_id`，查不到再 `await deps.session_repo.load_session(sid)` 取 `patient_id`；异常时返回 `None`。

**(4) `finally` 块**

把 `if len(session.outbox._websockets) == 0:` 改为 `if session.outbox.participant_count() == 0:`，保留 `plan1` 已有的「ended → `remove`，否则 → `detach`」两个分支。

### 2.5 `backend/app/api/staff.py` — 新端点

```python
@router.get("/api/staff/live-sessions")
async def list_live_sessions() -> dict[str, Any]:
```

- 遍历 `get_registry().live()`；profile 取 `state.patient`，为空时 `await deps.profile_store.get_context(state.patient_id)`（try/except 包裹，失败按匿名处理）。
- 按 `started_at_ms` 倒序返回 `{"sessions": [...]}`，每项字段：

| 字段 | 取值 |
|---|---|
| `session_id` | 会话 id |
| `status` | `"active"` / `"detached"` |
| `patient_id` | 患者档案号，未识别为 `null` |
| `patient_name` | `name_zh`，回退 `name_en` |
| `preferred_call` | 称呼 |
| `phone_last4` | 手机号后四位（**只给后四位**） |
| `lang_mode` | 语言模式 |
| `human_takeover` | 是否已人工接管 |
| `busy` | `session.active_turn_no() is not None` |
| `has_pending` | 是否有待确认卡片 |
| `participants` / `monitors` | socket 计数 |
| `started_at_ms` / `last_activity_ms` | 时间戳 |

### 2.6 新测试 `backend/tests/integration/test_ws_multi_patient.py`

参照 `test_ws_patient_binding.py` 的 monkeypatch 写法 seed **P0002 与 P0005** 两位患者。用例：

1. `/ws?patient=P0002` 与 `/ws?patient=P0005` 得到**不同的 session id**；`GET /api/staff/live-sessions` 同时返回两条，且档案号、姓名、电话尾号正确。
2. P0005 携带 P0002 的 session id 发 `hello` → 得到**新会话**（`restored` 为 `False`，session id 不同）。
3. 监看端先收到 `conversation_snapshot`，随后收到参与端 `text_input` 触发的 `transcript_final` 与 `assistant_sentence`；在 `turn_summary` 之前**没有任何二进制帧**。
4. 参与端断开后，会话在 `live-sessions` 中显示为 `detached`（即使仍有监看端连着）。
5. 监看端接入**不会**把 `detached` 会话重新变成 `active`。
6. 监看端请求不存在的 sid → socket 以 **4404** 断开。

### 2.7 验收命令

```bash
cd backend && .venv/bin/pytest -q tests/integration tests/api tests/unit
```

（该命令会同时跑到 `plan1` 的 `test_ws_end_session.py`，两套功能必须同时绿。）

---

## 6. Phase 3 — 前端核心：连接层与状态层

### 3.1 `frontend/src/protocol.ts`

- `ProfileView` 新增 `patient_id: string | null`。
- 新增 `LiveSessionSummary` 接口，字段与 2.5 表格一一对应。

### 3.2 `frontend/src/ws/client.ts`

- 导出 `readUrlParam`（供 view 读取 `?patient=`）。
- 新增类型与选项：

```ts
export type ClientRole = "participant" | "monitor";
export interface WSClientOptions {
  sessionId?: string | null;
  patientId?: string | null;
  role?: ClientRole;
  persist?: boolean;
}
```

构造函数接受 `WSClientOptions`，并新增 `configure(opts: WSClientOptions)` 方法。

- **存储键按患者隔离**（修复 R1）：`voice_desk_session_id:<patientId ?? "anon">`。patientId 来自选项；**仅 participant** 角色允许回退到 URL 的 `patient` 参数。
- **monitor 连接**：URL 只带 `?sid=<id>&role=monitor`；**不读 URL、不读存储、不写存储**。
- **participant 连接**：保持现有优先级规则，只是换成按患者隔离的键。
- 把导出的 `clearStoredSessionId()` 改为实例方法 `clearStoredSession()`（同步修改 `state/session.ts` 的引用）。
- `onclose` 中：`if (ev.code === 4404) { this.shouldReconnect = false; return; }` —— 会话已不在线，不要无限重连。

### 3.3 `frontend/src/state/session.ts`

- 把 `dispatchServerEvent` 重构为 `applyServerEvent(target: SessionState, envelope: Envelope)`（纯函数，只改传入的 target）。
- 新增：

```ts
export interface SessionHandle { state: SessionState; client: WSClient }
export function createSessionHandle(opts: WSClientOptions): SessionHandle
export function createEmptySessionState(): SessionState   // = initialState()
```

> ⚠️ **必须用 `markRaw()` 包裹 `WSClient` 实例**。把 WebSocket 放进 Vue reactive proxy 会在运行时抛 `Illegal invocation`。

- **默认 handle 保留全部现有导出与签名**（`state`、`connectSession`、`sendText`、`sendHumanMessage`、`setLangMode`、`bargeIn`、`confirmAction`、`cancelAction`、`deleteMemory`、`getWSClient`、`getSessionId`、`resetCall`、`archivedCalls`…）。**`PatientView` 与全部 components 保持零改动。**
- 新增按 handle 操作的动作：`sendHumanMessageTo(h, text)`、`setHumanTakeoverOn(h, enabled)`、`confirmActionOn(h)`、`cancelActionOn(h)`；原单例函数改为调用它们。
- `connectSession(langMode, patientId)`：当当前连接的 patient 或 role 与请求不同时，执行「断开 → 重置 state → reconfigure → connect」；否则维持原样（幂等）。**这修复同一标签页在视图间切换的场景。**
- 新增聚焦控制：

```ts
export const focusedForeignSessionId = ref<string | null>(null);
export function focusSession(sid: string): void   // disconnect → reset → monitor(persist:false) → connect
export function focusOwnSession(): void           // reset → participant → connect
```

- `resetCall` 改用 `clearStoredSession()`。

### 3.4 新文件 `frontend/src/state/liveSessions.ts`

```ts
export interface LiveSession {
  summary: LiveSessionSummary;
  handle: SessionHandle;
  unread: number;
  ended: boolean;
}
export const liveSessions = ref<LiveSession[]>([]);
export const selectedLiveSessionId = ref<string | null>(null);
export function startLiveSessions(): void;  // 引用计数
export function stopLiveSessions(): void;   // 引用计数归零才真正停
export function markRead(sid: string): void;
```

- **轮询**：每 **2 秒** `fetch('/api/staff/live-sessions')`。
- 新增会话：创建 monitor handle → connect → 注册**一个** `onJson` 监听器，在 `transcript_final` / `assistant_sentence` 且该会话非选中时 `unread++`。
- 消失的会话：disconnect → 从列表移除；若它是当前选中项，自动选中剩余的第一条。
- fetch 失败：**保留当前列表**，不清空（避免网络抖动导致界面闪烁）。

### 3.5 验收命令

```bash
cd frontend && npm run build
```

---

## 7. Phase 4 — 前端视图

### 4.1 新组件 `frontend/src/components/PatientTag.vue`

Props：`profile: ProfileView | null`、`summary?: LiveSessionSummary | null`、`size?: "sm" | "md"`。

渲染规则：

- **已识别**：**姓名**（称呼） · `档案号 P0002` · `尾号 5678`
- **未识别**：**未识别来电**，并附标签 `待核验身份`

取值优先级：

| 字段 | 优先级 |
|---|---|
| 姓名 | `profile.name` → `profile.name_en` → `summary.patient_name` |
| 档案号 | `profile.patient_id` → `summary.patient_id` |
| 电话尾号 | **仅** `summary.phone_last4` |

### 4.2 `frontend/src/views/ReceptionistView.vue`（前台）

**数据层**

- 停止使用单例 `state`；**移除 `audioPlayer` 的 import 与 `initialize()` / `release()` 调用**（修复 R6）。
- `current` = `liveSessions` 中 `selectedLiveSessionId` 对应项；`cur` = `current.handle.state`，无选中时用 `createEmptySessionState()`。
- 模板中**所有 `state.` 改为 `cur.`**。
- 无选中时自动选中第一条。

**左侧栏**

- 用 `liveSessions` 替换演示「响铃」分组，标题改为「实时会话」。
- 每项展示：`PatientTag`；状态 pill（AI 接听中 / 人工处理中 / 患者离线 / 待确认）；phase 指示点；未读数；已进行时长。
- 点击 → 设置 `selectedLiveSessionId` 并 `markRead(sid)`。
- 空态文案：「暂无进行中的会话」。
- 保留演示用的「保持」「排队」两组；**删除 `isCurrentSession`、`ringingCalls` 及因此空置的 import**。

**对话区**

- 对话框 header 放 `PatientTag` + 短 session id。
- 顶栏 SESSION 与计时器改为取当前选中会话（时长由 `started_at_ms` 配合 1 秒 tick 计算）。
- `.messages` 加 `:key="selectedLiveSessionId"`，切换会话时强制重建，避免滚动位置与气泡残留。

**接管与操作**

- 接管状态**按会话维度**：`summary.human_takeover`，叠加本地乐观态 `Set<string>`。
- 发送接管消息 / 确认 / 取消 一律走 `sendHumanMessageTo` / `confirmActionOn` / `cancelActionOn`。
- 无选中会话时禁用上述按钮。

**生命周期与页脚**

- `onMounted` → `startLiveSessions()`；`onUnmounted` → `stopLiveSessions()`。
- 页脚文案改为：`实时监控 N 个会话`。
- **`endCall` 保持原样不动** —— `end_session` 归 `plan1` 管辖。

### 4.3 `frontend/src/views/DeskView.vue`（语音通话）

**患者标识**

- header 中渲染 `<PatientTag :profile="state.patient" :summary="<state.helloAck.sessionId 对应的 live 条目>" />`。

**会话切换条**

- header 下方一排 chip：「我的通话」+ 每个 live 会话一枚（**排除本控制台自己的 session id** —— 在未查看他人会话时记住它）。
- 每枚 chip 显示 `PatientTag`（sm 尺寸）、未读数、phase 指示点。

**切换行为**

- 点患者 chip：`audioPlayer.stop()` → `focusSession(sid)` → 设置 `selectedLiveSessionId` → `markRead(sid)`。
- 点「我的通话」：`focusOwnSession()`。

**查看他人会话时（只读态）**

- 隐藏 `LanguageSelect`、`NewCallButton`、`MicButton`、`TextInput`。
- 显示提示：「正在查看 {患者} 的通话（只读）」。

**生命周期**

- `onMounted` → `startLiveSessions()`；`onUnmounted` → `stopLiveSessions()`，且若仍处于查看他人会话状态，先 `focusOwnSession()`。

### 4.4 验收命令

```bash
cd frontend && npm run build
```

---

## 8. Phase 5 — 四标签页手工验收

启动 `uvicorn app.main:app --port 8000` 与 `npm run dev`，开四个标签页：

| 标签 | URL | 角色 |
|---|---|---|
| A | `#/patient?patient=P0002` | 患者 李美儀 |
| B | `#/patient?patient=P0005` | 患者 鄭家豪 |
| C | `#/reception` | 前台 |
| D | `#/desk` | 语音通话 |

1. **前台同时列出两位患者，带姓名与编号。**
   C 的「实时会话」显示两条：`李美儀（李太）· 档案号 P0002 · 尾号 5678` 与 `鄭家豪（豪哥）· 档案号 P0005 · 尾号 4567`。
2. **消息互不串线。**
   在 A、B 交替输入：每条消息只出现在各自会话下；未选中会话的未读数实时递增；**A 永远看不到 B 的消息**。
3. **接管只到达该患者。**
   C 选中 P0005 → 点「接管对话」→ 发送消息：只在 B 出现并播放；**C 不发声**（验证 R6）。
4. **语音通话可切换查看。**
   D 的 chip 列出两位患者；点 P0002 后显示其历史、`李美儀 · 档案号 P0002` 标识、且输入控件隐藏；点「我的通话」能切回本机会话。
5. **关闭标签页显示离线。**
   关闭 B：**2 秒内** C 把 P0005 标为「患者离线」。
6. **刷新保持会话。**
   刷新 A：恢复同一 session id，C 侧不中断、不新增条目。
7. **切换语言不丢标识。**
   在 A 切换语言：C 的患者标识保持不变（验证 `set_lang_mode` 的 state 负载已由 `plan1` 修正为携带 patient）。

**最终检查**：

```bash
git diff --stat   # 只应出现本方案列出的文件
```

**自动验收（与本节 7 条对齐的后端 + 构建）**：

```bash
backend/scripts/accept_plan2_phase5.sh
```

| 手工步骤 | 自动覆盖 |
|---|---|
| 1 双患者 live 列表与编号 | `test_two_patients_get_distinct_sessions_and_live_list` |
| 2 消息不串线 | `test_messages_do_not_cross_sessions` |
| 3 接管只到该患者；前台可听到该会话音频 | `test_human_takeover_reaches_only_target_participant` + `test_monitor_receives_json_and_tts_audio`（2026-12-06 修订后：前台对选中会话播放 TTS） |
| 4 Desk chip / 只读 | 需浏览器点选（脚本末尾打印 URL） |
| 5 关标签离线 | `test_participant_leave_shows_detached_while_monitor_stays` + 前台 2s 轮询 |
| 6 刷新同 session | `test_patient_refresh_restores_same_session` |
| 7 切语言保留标识 | `test_set_lang_mode_keeps_patient_identity` |

Phase 5 额外修复：`PatientView.vue` 的 `activePatientId()` 使 `#/patient?patient=P0005` 生效（与文件内注释一致，否则步骤 2 无法在 B 标签复现）。

---

## 9. 变更文件清单

**后端（终端 A）**

| 文件 | 变更 |
|---|---|
| `backend/app/protocol/views.py` | `ProfileView.patient_id` + `profile_view_from_context` |
| `backend/app/api/ws.py` | `_build_patient_view` 收敛；`role=monitor` 分支；患者隔离；`participant_count` |
| `backend/app/runtime/turn.py` | `_build_state` 改用统一构建器 |
| `backend/app/runtime/outbox.py` | monitor 集合、音频过滤、计数、`last_activity_ms` |
| `backend/app/runtime/session.py` | `started_at_ms` |
| `backend/app/runtime/registry.py` | `live()` |
| `backend/app/api/staff.py` | 三处 profile 收敛 + `GET /api/staff/live-sessions` |
| `backend/app/agent/tools.py` | `_identify_patient` 补 profile 加载 / 落库 / 事件 |
| `backend/tests/integration/test_ws_patient_binding.py` | 追加 `patient_id` 与无 `phone` 断言 |
| `backend/tests/integration/test_ws_multi_patient.py` | **新增** |

**前端（终端 C）**

| 文件 | 变更 |
|---|---|
| `frontend/src/protocol.ts` | `ProfileView.patient_id`、`LiveSessionSummary` |
| `frontend/src/ws/client.ts` | options / role / 按患者隔离存储键 / 4404 |
| `frontend/src/state/session.ts` | `applyServerEvent`、`SessionHandle`、聚焦控制（**导出签名不变**） |
| `frontend/src/state/liveSessions.ts` | **新增** |
| `frontend/src/components/PatientTag.vue` | **新增** |
| `frontend/src/views/ReceptionistView.vue` | 多会话监看 + 患者标识 + 去音频 |
| `frontend/src/views/DeskView.vue` | 患者标识 + 会话切换条 |
| `frontend/src/views/PatientView.vue` | `?patient=` 覆盖默认 P0002（Phase 5 验收必需） |
| `backend/tests/integration/test_ws_multi_patient.py` | Phase 5 场景用例 |
| `backend/scripts/accept_plan2_phase5.sh` | Phase 5 一键自动验收 |

**不改动**：除上表外其余 components、`demo/` 下的演示数据模块。

---

## 10. 模型选择建议

**composer-2.5 足够。** 本方案已把每个文件、函数、字段、测试用例都钉死，属于「高约束执行」而非「开放式设计」。

三处最容易出错、已在上文显式标注的点：

1. `state/session.ts` 中 **`markRaw()` 包裹 WSClient**（否则运行时 `Illegal invocation`）；
2. `ws.py` 的 **monitor 分支必须提前 return，且绝不调用 `_registry.register`**；
3. **保持 `session.ts` 现有导出签名不变**，以免波及 `PatientView` 与全部 components。

**降级策略**：若某个阶段的验收命令**连续失败两次**，只把**该阶段**交给 sonnet-5.5 重做，不要整单升级 —— 其余阶段的产出可以保留。
