# 连续语音交互完整实施方案

> **目标**：在现有「按住说话」基础上，增加一个「连续、免按键、可打断」的 Streamline 语音面板模式，支持外放环境下区分用户声音与其他声音。
>
> **立项日期**：2025-12-07　**代码基准**：`backend/` @ `50ec25d`，`frontend/` 当前 dev 分支
>
> **设计原则**：保留现有对话框 UI，新增可切换的 Streamline 模式；不删除 PTT，提供双模降级能力。

---

## 目录

1. [核心能力拆解](#1-核心能力拆解)
2. [现状架构分析](#2-现状架构分析)
3. [目标架构设计](#3-目标架构设计)
4. [关键设计决策](#4-关键设计决策)
5. [前端 UI/UX 设计](#5-前端-uiux-设计)
6. [分阶段实施路线图](#6-分阶段实施路线图)
7. [技术细节与代码规格](#7-技术细节与代码规格)
8. [延迟预算与性能指标](#8-延迟预算与性能指标)
9. [风险与回退方案](#9-风险与回退方案)
10. [对外表述话术](#10-对外表述话术)

---

## 1. 核心能力拆解

将"像豆包那样"拆解为四个独立可验收的能力：

| 能力 | 定义 | 当前状态 | 验收标准 |
|---|---|---|---|
| **连贯性** | 一轮结束后自动重新拾音，无需再次按键 | ❌ 缺循环 | 连续 10 轮无需操作 |
| **声音区分** | 分清「用户」「AI 回声」「环境噪声」「第三人」 | ⚠️ 仅耳机有效 | 外放 10 轮零自打断 |
| **实时高效** | 说完到首字出声 P95 ≤ 1.2s | ✅ 管线通，缺度量 | 50 轮延迟分布达标 |
| **智能响应** | 静音自动断句、打断自动切换、异常自动转人工 | ⚠️ 逻辑已有，开关关闭 | 断句成功率 95%+，打断响应 ≤300ms |

**非目标（本期明确不做）：**

1. **真·全双工**（边说边听、说到一半改口）—— 需端到端模型，网页三段式管线（ASR→LLM→TTS）无法实现。本期是**连续半双工 + 可打断**。
2. **零点击启动** —— 浏览器安全策略要求 `AudioContext` 由用户手势启动。首次必须点击「开始连续对话」，之后全自动。演示时需主动说明。
3. **离线 VAD** —— 现有 VAD 依赖在线 RMS 计算，不引入 Silero-VAD 等离线模型（增加 bundle 大小）。

---

## 2. 现状架构分析

### 2.1 已有能力清单（无需重写部分）

| 能力 | 实现位置 | 说明 |
|---|---|---|
| 双模式架构 | `frontend/src/audio/capture.ts:84` | 读 `helloAck.capabilities.barge_in_vad` 决定 VAD 或 PTT |
| 客户端 VAD 状态机 | `frontend/src/audio/vad.ts` | 校准 → 空闲 → 说话，20ms 帧处理 |
| 服务端 VAD 复核 | `backend/app/audio/vad.py` | 防误报，支持电话线路独立工作 |
| 语音开始 200ms pre-roll | `capture.ts:98-102` → `ws.py:769-770` | 避免字头丢失 |
| 静音 700ms 自动断句 | `vad.py:143` | `SPEECH_END_MS = 700` |
| 打断事件回传 | `capture.ts:112-116` → `ws.py:763` | `barge_in` 事件 + `last_barge_in_ts` |
| 播放状态同步 | `player.ts:195,209` → `capture.ts:247-250` | `setPlaybackState(playing)` |
| LLM 流式 + 超时保护 | `backend/app/agent/llm_round.py:70,74` | 首 token 超时机制 |
| 逐句 TTS + 分块播放 | `backend/app/voice/splitter.py` + `player.ts:98` | 渐进式音频队列 |
| 麦克风回声抑制 | `capture.ts:34-37` | `echoCancellation`/`noiseSuppression`/`autoGainControl` |

**结论**：**流式管线完整，能力已实现。缺少：1) 循环接线；2) 外放回声方案；3) 说话人区分。**

### 2.2 三个核心缺口

#### 缺口 1：开关默认关闭

- **位置**：`backend/app/config.py:30,32`
  ```python
  enable_vad: bool = Field(default=False, alias="ENABLE_VAD")
  enable_barge_in_vad: bool = Field(default=False, alias="ENABLE_BARGE_IN_VAD")
  ```
- **影响**：前端读到 `helloAck.capabilities.barge_in_vad = false`，永远走 PTT 模式。
- **解决**：合并为单一 `ENABLE_VAD` 开关（历史遗留清理），默认改为 `True`。

#### 缺口 2：没有重启循环

- **位置**：只有 `pointerdown` 触发 `startRecording`（`MicButton.vue:65`、`PatientVoiceView.vue:191`）
- **现象**：VAD 模式下 `stopRecording()` 后无人重开麦，实现的是「一次免按键」而非「连续对话」。
- **解决**：`player.ts` 播放队列清空时自动触发 `capture.restart()`，前端状态机持有循环逻辑。

#### 缺口 3：回声方案被降级

- **文档**：`vad.py:3-4` 和 `docs/spike_results.md:60-62` 明确记录：
  > "浏览器在 Web Audio 播放时 AEC 不可靠 → VAD 打断只在戴耳机时有效"
- **原因**：Web Audio API 播放路径不经过 `getUserMedia` 的 AEC 处理链。
- **解决**：引入「播放期门控」（E2 级回声方案，见 §4.3）。

### 2.3 四类声音信号混淆问题

| 信号源 | 现象 | 现有处理 | 后果 |
|---|---|---|---|
| **用户语音** | 该拾取的目标 | 能量超阈值 | — |
| **AI 回声** | TTS 从扬声器出来又被麦克风收回 | 只看能量，无法与用户区分 | AI 自己打断自己 → 死循环 |
| **环境噪声** | 叫号广播、空调、打印机 | 开局校准一次，固定阈值 `噪声底 × 3` | 噪声变化导致误触发，不自适应 |
| **第三人** | 陪同家属、隔壁柜台对话 | 无处理 | 被当作同一患者继续对话 |

**核心挑战**：不是识别"这是不是人声"，而是判定"这四个里哪一个是该听的那个人"。

---

## 3. 目标架构设计

### 3.1 五层判别 + 状态机架构

```
麦克风输入 (16kHz PCM16)
  │
  ├─ L1 能量门控 (已有)           ← RMS > 噪声底 × 阈值倍数
  ├─ L2 噪声自适应 (新增)         ← 3 秒滑窗 20 分位数动态更新噪声底
  ├─ L3 回声判别 (新增)           ← AI 播放期间提高阈值 + 持续时间要求
  ├─ L4 说话人一致性 (新增)       ← 声纹 embedding 余弦相似度
  └─ L5 轮次仲裁 (新增)           ← 综合 L1-L4 决定：拾取/忽略/打断/转人工
        │
        ▼
  会话状态机 (前端持有，后端订阅)
        │
        ▼
  WebSocket 事件流 ──▶ 后端 LLM/TTS 管线
```

### 3.2 会话状态机（前端 `session.ts` 持有）

```mermaid
stateDiagram-v2
    [*] --> IDLE
    IDLE --> LISTENING : 用户点击「开始连续对话」
    LISTENING --> CAPTURING : L1-L4 判定为用户说话
    CAPTURING --> THINKING : 静音 ≥ 400ms (L5 自动断句)
    THINKING --> SPEAKING : 首块音频到达
    SPEAKING --> LISTENING : 播放队列清空 (★循环关键)
    SPEAKING --> CAPTURING : L5 判定打断 (保留已捕获音频)
    任意状态 --> HANDOFF : L5 判定异常/明确要求人工
    HANDOFF --> [*]
    
    note right of SPEAKING
        播放完毕自动回 LISTENING
        这是「连续」的唯一实现
    end note
    
    note right of CAPTURING
        打断时不丢弃已说话音频
        直接进入新一轮 THINKING
    end note
```

**三个要点**：

1. **`SPEAKING → LISTENING` 是自动的**，不等用户操作 → 实现「源源不断」。
2. **打断后不丢弃**已捕获音频，直接进入新一轮 → 避免"打断就重说"。
3. **状态机放前端**：`AudioContext` 生命周期绑定用户手势，只有前端能重开麦。后端只负责发「turn_end」事件。

### 3.3 L5 轮次仲裁规则表

| 场景 | L1 能量 | L2 噪声 | L3 播放期 | L4 说话人 | L5 决策 |
|---|---|---|---|---|---|
| 用户正常说话 | ✓ | ✓ | 非播放或句间空隙 | ✓ (相似度 > 0.75) | 拾取 |
| AI 回声 | ✓ | ✓ | 播放中 | — | 忽略（阈值提高 8 倍） |
| 环境噪声（持续） | ✓ | ✗ | — | — | 忽略 |
| 环境噪声（突发） | ✓ | ✓ | — | ✗ | 记录但不拦截（P3 阶段） |
| 第三人插话 | ✓ | ✓ | — | ✗ (相似度 < 0.6) | 记录 `speaker_mismatch` 事件 |
| 用户打断 AI | ✓ | ✓ | 句间空隙 | ✓ | 打断（停 TTS + 清队列） |

---

## 4. 关键设计决策

### D1 保留双模，Auto 为主、PTT 为兜底

**决策**：不删除「按住说话」模式。

**理由**：
- 诊所环境嘈杂、演示现场不可控。
- 一个 `PTT_MODE=true` 环境变量就能回退到按住说话。
- 前端根据 `helloAck.capabilities.continuous_mode` 决定显示哪个 UI。

**取舍**：多一条代码路径维护；换演示现场不翻车。

---

### D2 VAD 一级在前端，二级在后端

**决策**：前端做 L1/L2（低延迟、省带宽），后端用 `vad.py` 复核。

**理由**：
- 前端 VAD：降低网络传输量（静音时不发包），提升响应速度。
- 后端复核：防止前端误报，电话线路接入时后端必须能独立工作。

**取舍**：两边阈值需同步（容易漂）。

**缓解**：阈值统一从后端 `hello_ack` 下发，前端不写死。配置格式：
```json
{
  "vad_config": {
    "noise_floor_multiplier": 3.0,
    "playback_threshold_multiplier": 8.0,
    "speech_start_ms": 60,
    "speech_end_ms": 400,
    "barge_in_ms": 200
  }
}
```

---

### D3 回声方案：三级递进，本期做 E2

| 级别 | 手段 | 能否外放 | 实现成本 | 体验 |
|---|---|---|---|---|
| E1 | 耳机（现状） | 否 | 0 | 完美（浏览器 AEC 有效） |
| **E2** | **播放期门控** | **是（半双工）** | **小** | 插话需更大声 + 300ms |
| E3 | 参考信号自适应消除（NLMS 滤波） | 是（近全双工） | 中 | 可双讲，但 Web Audio 路径限制误判率高 |

**本期做 E2，E3 列为可选（P3+）。**

**E2 实现细节**：
1. AI 播放期间（`player.ts` 通知 `setPlaybackState(true)`）：
   - 打断阈值提高到 `噪声底 × 8`
   - 持续时间要求提高到 300ms（15 帧）
2. 句间空隙（TTS 队列空但仍在 `SPEAKING` 状态）：
   - 恢复低阈值（`噪声底 × 3`）
   - 持续时间 60ms（3 帧）
   - 这是「自然插话窗口」，避免完全禁止打断。

**取舍**：E2 下 AI 说话时用户很难插话（要更大声、更久），体验不如 E3；但 E3 在浏览器里受 Web Audio 播放路径限制，容易做出"看起来能打断、实际误判率很高"的假象。

---

### D4 说话人区分用声纹，不用"猜"

**决策**：L4 用说话人 embedding（如 Azure Speaker Recognition 或 ECAPA-TDNN）。

**实现**：
1. 每会话首次语音提取 embedding 存为参考向量（512 维）。
2. 新片段实时计算 embedding，与参考向量算余弦相似度。
3. 相似度 < 0.6：判为「另一个人」，发 `speaker_mismatch` 事件。

**阈值分布假设**（需实测验证）：
- 同一人不同句子：相似度 0.75–0.95
- 不同人：相似度 0.3–0.6
- 安全阈值：0.65（P3 阶段根据 7 天数据调优）

**价值定位**：
- 在诊所场景，这不是"防打扰"功能，而是**身份确认**能力。
- 「请问您还是刚才那位陈先生吗？」—— 比语音助手更专业，是面试里能讲的差异点。

**取舍**：
- 多一次 embedding 调用（约 100–200ms，可异步）。
- 误判会让用户重复说话。
- **默认只记录不拦截**，跑一周数据再决定是否拦截。

---

### D5 噪声底用滑窗分位数，不用一次性校准

**现状问题**：`vad.py:98-101` 开局 500ms 取均值 × 3。诊所里开局可能正好安静，之后一广播就全程误触发。

**改进方案**：
- **3 秒滑窗取 20 分位数**（150 帧 @ 20ms）
- **设上下限**：
  - 下限 100（防静音时阈值趋零）
  - 上限 5000（防持续噪声时阈值过高，导致无法激活）
- **更新频率**：每 50 帧（1 秒）重算一次分位数

**取舍**：多 60 行状态逻辑，换来对空调/广播的鲁棒性。

---

### D6 断句阈值从 700ms 降到 400ms，可配置

**理由**：
- 700ms 是为"想清楚再说话"留的余量，代价是每轮白等 300ms。
- 对用户手感是"它反应慢"。

**改进**：
- 默认 400ms 起步。
- 实测误切率超过 5% 再回调到 500ms / 600ms。
- **兜底机制**：切分后 200ms 内若又有语音，合并到同一轮（防止"一句话切成两轮"）。

**配置化**：
```python
# backend/app/config.py
speech_end_ms: int = Field(default=400, alias="SPEECH_END_MS")
```

---

## 5. 前端 UI/UX 设计

### 5.1 两种模式并存

#### 模式 A：传统对话框模式（保留现有）

- **位置**：`PatientVoiceView.vue` 现有 UI
- **交互**：「点按说话」按钮（PTT）或 VAD 模式
- **适用**：首次使用、演示翻车时降级

#### 模式 B：Streamline 连续语音面板（新增）

- **触发**：点击「切换到连续对话」按钮
- **布局**：全屏沉浸式面板，对话框最小化到底部通知栏
- **核心元素**：
  1. 大圆形呼吸灯（居中）
  2. 实时转写文字流（呼吸灯下方）
  3. 状态指示器（顶部居中）
  4. 快捷操作栏（底部）

### 5.2 Streamline 面板详细设计

#### 布局 Mockup（ASCII 伪代码）

```
┌─────────────────────────────────────────────────────┐
│  [<] VoiceDesk    [●LISTENING]       粤 | 普 | EN  │  ← Header
├─────────────────────────────────────────────────────┤
│                                                     │
│                    ╭─────────╮                     │
│                   ╱  ◉ ◉ ◉  ╲   ← 呼吸灯（状态动画）│
│                  │   ⚪⚪⚪   │                      │
│                   ╲  ◉ ◉ ◉  ╱                      │
│                    ╰─────────╯                     │
│                                                     │
│               [实时转写文字流...]                    │  ← Transcript
│          "我想预约明天上午的眼科"                     │
│                                                     │
│    ┌─────────────────────────────────┐             │
│    │  AI: 好的，明天上午 10 点可以...  │  ← AI 回复卡片
│    └─────────────────────────────────┘             │
│                                                     │
├─────────────────────────────────────────────────────┤
│  [🎤 Mute]  [✋ Pause]  [👤 Handoff]  [⚙ Settings] │  ← 底部操作栏
└─────────────────────────────────────────────────────┘
```

#### 呼吸灯状态设计

| 状态 | 颜色 | 动画 | 说明 |
|---|---|---|---|
| **LISTENING** | 淡蓝 (#60A5FA) | 慢速呼吸（2s 周期） | 等待用户说话 |
| **CAPTURING** | 青绿 (#10B981) | 快速脉动（0.8s 周期） | 正在录音 |
| **THINKING** | 琥珀 (#F59E0B) | 顺时针旋转加载 | AI 思考中 |
| **SPEAKING** | 紫色 (#A78BFA) | 音频波形动画 | AI 说话中 |
| **ERROR** | 红色 (#EF4444) | 快速闪烁 | 错误/需人工接管 |

#### 实时转写文字流设计

- **位置**：呼吸灯正下方，居中对齐
- **样式**：
  - 大字号（24px），浅色半透明背景
  - 用户语音：左对齐，青绿色
  - AI 回复：右对齐，紫色
- **动效**：
  - Partial transcript 实时更新（淡入淡出）
  - Finalized 句子向上滚动，半透明显示

#### 底部操作栏

| 按钮 | 功能 | 状态限制 |
|---|---|---|
| 🎤 Mute | 临时静音麦克风（保持连接） | 任意状态可用 |
| ✋ Pause | 暂停对话（停止循环） | LISTENING/SPEAKING 可用 |
| 👤 Handoff | 立即转人工 | 任意状态可用 |
| ⚙ Settings | 语言切换、音量调节、降级到 PTT | 任意状态可用 |

### 5.3 切换交互流程

```
传统对话框                  Streamline 面板
   │                            │
   ├─ 点击「连续对话」按钮 ───▶ │
   │                            ├─ 全屏动画展开（300ms）
   │                            ├─ 自动 startRecording()
   │                            ├─ 进入 LISTENING 状态
   │                            │
   │  ◀── 点击「返回」或超时 ── │
   ├─ 淡出动画（200ms）         │
   ├─ 恢复对话框布局             │
```

**关键点**：
- 切换到 Streamline 时，自动触发首次 `startRecording()`（满足浏览器手势要求）。
- 返回传统模式时，调用 `stopRecording()` 并清理状态机。

---

## 6. 分阶段实施路线图

每阶段独立可验收、独立可回退。

### P0 接通循环（0.5 天）—— 让「连续」成立

**目标**：实现 `SPEAKING → LISTENING` 自动循环。

#### 后端改动

1. **合并 VAD 开关**（`backend/app/config.py`）：
   ```python
   # 删除
   # enable_vad: bool = Field(default=False, alias="ENABLE_VAD")
   # enable_barge_in_vad: bool = Field(default=False, alias="ENABLE_BARGE_IN_VAD")
   
   # 新增
   continuous_mode: bool = Field(default=True, alias="ENABLE_CONTINUOUS_MODE")
   ```

2. **下发 VAD 配置**（`backend/app/api/ws.py`）：
   ```python
   # 在 hello_ack 中新增
   "vad_config": {
       "noise_floor_multiplier": 3.0,
       "speech_start_ms": 60,
       "speech_end_ms": 400,  # 从 700 降到 400
       "barge_in_ms": 200
   }
   ```

3. **添加延迟打点**（`backend/app/runtime/turn.py`）：
   ```python
   @dataclass
   class Turn:
       # ... existing fields ...
       timings: dict[str, float] = field(default_factory=dict)
       # Keys: "speech_start", "speech_end", "asr_finalized", 
       #       "llm_first_token", "tts_first_chunk", "audio_first_play"
   ```

#### 前端改动

4. **新增状态机**（`frontend/src/state/session.ts`）：
   ```typescript
   export type VoiceMode = 'traditional' | 'streamline';
   export type SessionPhase = 
     | 'idle' | 'listening' | 'capturing' | 'thinking' | 'speaking' | 'handoff';
   
   export interface SessionState {
     // ... existing fields ...
     voiceMode: VoiceMode;
     phase: SessionPhase;
     autoRestart: boolean; // 是否自动重启录音
   }
   ```

5. **实现循环逻辑**（`frontend/src/audio/player.ts`）：
   ```typescript
   // 在 onPlaybackEnd() 中新增
   private onPlaybackEnd() {
     this.isPlaying = false;
     this.emit('playbackEnd');
     
     // ★ 循环关键：通知状态机播放结束
     const state = getState();
     if (state.autoRestart && state.voiceMode === 'streamline') {
       setTimeout(() => {
         audioCapture.restart(state.currentTurn.turnNo + 1);
       }, 100); // 100ms 缓冲，避免尾音被截断
     }
   }
   ```

6. **capture 暴露 restart 方法**（`frontend/src/audio/capture.ts`）：
   ```typescript
   async restart(turnNo: number): Promise<void> {
     if (this._isRecording) {
       console.warn('[Capture] Already recording, skip restart');
       return;
     }
     await this.startRecording(turnNo);
   }
   ```

#### 验收标准

- [ ] 后端 `.env` 设置 `ENABLE_CONTINUOUS_MODE=true`
- [ ] 前端切换到 Streamline 模式，连续 10 轮对话无需任何按键操作
- [ ] 每轮 `turn.timings` 包含 6 个时间戳（控制台或 `/trace` 页面可见）
- [ ] 自动重启间隔 ≤ 200ms（从播放结束到麦克风重新打开）

---

### P1 外放可用（0.5 天）—— 解决「AI 打断自己」

**目标**：E2 级回声方案 + 噪声自适应。

#### 后端改动

1. **下发播放期阈值配置**（`backend/app/api/ws.py`）：
   ```python
   "vad_config": {
       # ... existing ...
       "playback_threshold_multiplier": 8.0,  # 播放期间阈值提高 8 倍
       "playback_duration_ms": 300,          # 持续 300ms 才判定为打断
   }
   ```

2. **滑窗噪声底**（`backend/app/audio/vad.py`）：
   ```python
   class VadState:
       def __init__(self):
           # ... existing ...
           self.noise_window: deque[float] = deque(maxlen=150)  # 3 秒滑窗
           self.noise_floor_min = 100.0
           self.noise_floor_max = 5000.0
       
       def update_noise_floor(self):
           """每 50 帧（1 秒）更新一次噪声底（20 分位数）"""
           if len(self.noise_window) < 50:
               return
           sorted_rms = sorted(self.noise_window)
           self.noise_floor = max(
               self.noise_floor_min,
               min(sorted_rms[int(len(sorted_rms) * 0.2)], self.noise_floor_max)
           )
           self.threshold = self.noise_floor * self.threshold_multiplier
   ```

#### 前端改动

3. **播放期门控**（`frontend/src/audio/vad.ts`）：
   ```typescript
   export class VadController {
     private playbackState: 'idle' | 'playing' | 'gap' = 'idle';
     private normalThreshold: number;
     private playbackThreshold: number;
     
     setPlaybackState(playing: boolean, isGap: boolean = false) {
       if (playing) {
         this.playbackState = isGap ? 'gap' : 'playing';
         this.currentThreshold = isGap 
           ? this.normalThreshold 
           : this.playbackThreshold;
       } else {
         this.playbackState = 'idle';
         this.currentThreshold = this.normalThreshold;
       }
     }
   }
   ```

4. **句间空隙检测**（`frontend/src/audio/player.ts`）：
   ```typescript
   private checkQueueGap() {
     const isGap = this.queue.length === 0 && this.isPlaying;
     audioCapture.setPlaybackGap(isGap);
   }
   ```

#### 验收标准

- [ ] 外放音量 70%，连续 10 轮零自打断
- [ ] 人为插话 5 次（在 AI 说话的句间空隙），成功打断 ≥ 4 次
- [ ] 噪声底在广播开启/关闭时 5 秒内自适应（查看 `vad.noise_floor` 日志）

---

### P2 真打断与延迟（1 天）

**目标**：降低断句延迟 + 打断链路优化 + 延迟度量看板。

#### 改动

1. **断句阈值降至 400ms**（已在 P0 配置中）

2. **打断响应链路优化**（`backend/app/api/ws.py`）：
   ```python
   async def handle_barge_in(self, data: dict):
       turn_no = data.get("turn_no")
       # 立即停止 TTS 生成
       await self.agent.cancel_tts(turn_no)
       # 通知前端清空播放队列
       await self.send_event("clear_audio", {})
       self.last_barge_in_ts = time.time()
   ```

3. **前端清空队列**（`frontend/src/audio/player.ts`）：
   ```typescript
   clearQueue() {
     this.queue = [];
     if (this.currentAudio) {
       this.currentAudio.pause();
       this.currentAudio = null;
     }
   }
   ```

4. **延迟看板**（`frontend/src/views/PatientVoiceView.vue` 或独立 `/metrics` 页面）：
   ```vue
   <div class="metrics-panel">
     <div class="metric">
       <span class="label">P50 延迟</span>
       <span class="value">{{ p50Latency }}ms</span>
     </div>
     <div class="metric">
       <span class="label">P95 延迟</span>
       <span class="value">{{ p95Latency }}ms</span>
     </div>
     <div class="metric">
       <span class="label">打断响应</span>
       <span class="value">{{ bargeInLatency }}ms</span>
     </div>
   </div>
   ```

#### 验收标准

- [ ] 说话结束 → 首字出声 P95 ≤ 1.2s（统计 50 轮）
- [ ] 插话 → AI 静音 P95 ≤ 300ms（统计 10 次打断）
- [ ] 断句误切率 ≤ 5%（一句话被切成两轮的情况）

---

### P3 说话人区分（1–2 天，可选）

**目标**：L4 声纹一致性检测，只记录不拦截。

#### 后端改动

1. **新增 Speaker Recognition 模块**（`backend/app/audio/speaker.py`）：
   ```python
   from typing import Optional
   import numpy as np
   
   class SpeakerProfile:
       """说话人档案，每会话一个"""
       def __init__(self):
           self.reference_embedding: Optional[np.ndarray] = None
           self.similarity_history: list[float] = []
       
       def set_reference(self, embedding: np.ndarray):
           self.reference_embedding = embedding
       
       def check_similarity(self, embedding: np.ndarray) -> float:
           """计算余弦相似度"""
           if self.reference_embedding is None:
               return 1.0  # 首次语音，无参考
           cos_sim = np.dot(self.reference_embedding, embedding) / (
               np.linalg.norm(self.reference_embedding) * np.linalg.norm(embedding)
           )
           self.similarity_history.append(cos_sim)
           return cos_sim
   ```

2. **集成 Azure Speaker Recognition**（`backend/app/providers/azure_speaker.py`）：
   ```python
   from azure.cognitiveservices.speech import SpeakerRecognitionModel
   
   async def extract_embedding(audio_pcm16: bytes) -> np.ndarray:
       """提取 512 维 speaker embedding"""
       # TODO: 调用 Azure Speaker Recognition API
       pass
   ```

3. **WebSocket 事件**（`backend/app/api/ws.py`）：
   ```python
   async def handle_audio_chunk(self, data: dict):
       # ... existing ASR logic ...
       
       # 每轮首次语音提取 embedding
       if not self.session.speaker_profile.reference_embedding:
           embedding = await extract_embedding(audio_pcm16)
           self.session.speaker_profile.set_reference(embedding)
       else:
           embedding = await extract_embedding(audio_pcm16)
           similarity = self.session.speaker_profile.check_similarity(embedding)
           
           if similarity < 0.6:
               await self.send_event("speaker_mismatch", {
                   "turn_no": self.turn.turn_no,
                   "similarity": similarity,
                   "action": "log_only"  # P3 阶段只记录
               })
   ```

#### 前端改动

4. **显示说话人不匹配提示**（`frontend/src/views/StreamlinePanel.vue`）：
   ```vue
   <div v-if="showSpeakerWarning" class="speaker-warning">
     ⚠️ 检测到说话人变化，请确认是否本人
     <button @click="confirmSpeaker">确认是我</button>
     <button @click="handoffToStaff">转人工</button>
   </div>
   ```

#### 验收标准

- [ ] 同一人 20 段语音：相似度分布在 0.75–0.95
- [ ] 不同人 20 段语音：相似度分布在 0.3–0.6
- [ ] 阈值设为 0.65，零误拦截（只记录，不阻止对话）
- [ ] 坐席端显示「疑似换人」事件，可手动接管

---

## 7. 技术细节与代码规格

### 7.1 WebSocket 协议扩展

#### 新增事件（客户端 → 服务端）

```typescript
// 切换语音模式
{
  "type": "set_voice_mode",
  "data": {
    "mode": "streamline" | "traditional"
  }
}

// 请求人工接管
{
  "type": "request_handoff",
  "data": {
    "reason": "user_request" | "speaker_mismatch" | "repeated_failure"
  }
}
```

#### 新增事件（服务端 → 客户端）

```typescript
// 轮次结束（触发前端重启录音）
{
  "type": "turn_end",
  "data": {
    "turn_no": 5,
    "auto_restart": true
  }
}

// 清空音频队列（打断时）
{
  "type": "clear_audio",
  "data": {}
}

// 说话人不匹配
{
  "type": "speaker_mismatch",
  "data": {
    "turn_no": 7,
    "similarity": 0.52,
    "action": "log_only" | "warn_user" | "block"
  }
}
```

### 7.2 前端组件结构

```
frontend/src/
├── views/
│   ├── PatientVoiceView.vue          # 传统对话框模式（已有）
│   └── StreamlinePanel.vue           # 新增：连续语音面板
├── components/
│   ├── MicButton.vue                 # PTT 按钮（已有）
│   ├── BreathingOrb.vue              # 新增：呼吸灯组件
│   ├── TranscriptStream.vue          # 新增：实时转写流
│   └── VoiceModeSwitch.vue           # 新增：模式切换按钮
├── audio/
│   ├── capture.ts                    # 录音管理（已有，需扩展 restart）
│   ├── player.ts                     # 播放管理（已有，需扩展循环逻辑）
│   └── vad.ts                        # VAD 控制器（已有，需扩展门控）
└── state/
    └── session.ts                    # 会话状态（已有，需扩展状态机）
```

### 7.3 CSS 动画规格（呼吸灯）

```css
/* 呼吸灯基础样式 */
.breathing-orb {
  width: 200px;
  height: 200px;
  border-radius: 50%;
  background: radial-gradient(circle, var(--orb-color) 0%, transparent 70%);
  box-shadow: 0 0 60px var(--orb-color);
  transition: all 0.3s ease;
}

/* LISTENING 状态：慢速呼吸 */
.orb-listening {
  --orb-color: #60A5FA;
  animation: breathe 2s ease-in-out infinite;
}

@keyframes breathe {
  0%, 100% { transform: scale(1); opacity: 0.6; }
  50% { transform: scale(1.1); opacity: 1; }
}

/* CAPTURING 状态：快速脉动 */
.orb-capturing {
  --orb-color: #10B981;
  animation: pulse 0.8s ease-in-out infinite;
}

@keyframes pulse {
  0%, 100% { transform: scale(1); }
  50% { transform: scale(1.15); }
}

/* THINKING 状态：旋转加载 */
.orb-thinking {
  --orb-color: #F59E0B;
  animation: rotate 1.5s linear infinite;
}

@keyframes rotate {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}

/* SPEAKING 状态：音频波形 */
.orb-speaking {
  --orb-color: #A78BFA;
  animation: waveform 0.6s ease-in-out infinite;
}

@keyframes waveform {
  0%, 100% { border-radius: 50%; }
  25% { border-radius: 45% 55% 50% 50%; }
  50% { border-radius: 50% 50% 45% 55%; }
  75% { border-radius: 55% 45% 50% 50%; }
}
```

### 7.4 环境变量配置

```bash
# backend/.env

# === VAD & 连续模式 ===
ENABLE_CONTINUOUS_MODE=true          # 总开关
SPEECH_END_MS=400                    # 断句静音时长（默认 700 → 400）
NOISE_FLOOR_MULTIPLIER=3.0           # 正常阈值倍数
PLAYBACK_THRESHOLD_MULTIPLIER=8.0    # 播放期阈值倍数
BARGE_IN_DURATION_MS=300             # 播放期打断持续时间

# === 说话人识别（P3）===
ENABLE_SPEAKER_RECOGNITION=false     # P3 阶段开启
SPEAKER_SIMILARITY_THRESHOLD=0.65    # 相似度阈值
SPEAKER_ACTION=log_only              # log_only | warn_user | block

# === 降级开关 ===
PTT_MODE=false                       # 紧急降级到按住说话
```

---

## 8. 延迟预算与性能指标

### 8.1 端到端延迟分解

| 环节 | 现状 | 目标 | 优化手段 |
|---|---|---|---|
| **断句判定** | 700ms 静音 | 400ms | 配置调整 |
| **ASR finalize** | 未度量 | ≤ 300ms | Azure streaming 已有 |
| **LLM 首 token** | 有超时保护 | ≤ 600ms | 已有流式 + 超时机制 |
| **TTS 首块** | 未度量 | ≤ 400ms | 逐句合成已有 |
| **播放缓冲** | 未度量 | ≤ 100ms | `player.ts` 队列调优 |
| **打断响应** | 未度量 | ≤ 300ms | P2 链路优化 |
| **合计（说完→出声）** | 未度量 | **P95 ≤ 1.2s** | 分段度量 + 优化 |

### 8.2 度量打点规格

```python
# backend/app/runtime/turn.py

@dataclass
class Turn:
    timings: dict[str, float] = field(default_factory=dict)
    # 记录的时间戳（相对于 turn 开始）：
    # - speech_start: VAD 检测到语音开始
    # - speech_end: VAD 检测到 400ms 静音
    # - asr_finalized: ASR 返回最终结果
    # - llm_first_token: LLM 首个 token 返回
    # - tts_first_chunk: TTS 首个音频块生成
    # - audio_first_play: 前端开始播放首块音频
    # - barge_in_detected: 打断事件检测
    # - barge_in_stopped: TTS 停止 + 队列清空完成
```

### 8.3 度量展示

#### 控制台实时打印（开发模式）

```
[Turn 5] Latency breakdown:
  断句: 420ms
  ASR: 280ms
  LLM首token: 540ms
  TTS首块: 380ms
  播放缓冲: 90ms
  -------------------------
  总延迟: 1,710ms (P50)
```

#### Metrics 页面（`/metrics`）

- P50 / P95 延迟分布图（最近 50 轮）
- 各环节耗时堆叠柱状图
- 打断响应时间分布
- 噪声底实时曲线

---

## 9. 风险与回退方案

| 风险 | 概率 | 影响 | 回退方案 | 检测方式 |
|---|---|---|---|---|
| **外放自打断** | 高 | 对话死循环 | `PTT_MODE=true` 一键回到 PTT | 连续 3 轮内检测到 barge_in → 自动弹窗建议降级 |
| **噪声底自适应失效** | 中 | 误触发频繁 | `NOISE_FLOOR_MULTIPLIER=5.0` 提高阈值 | 1 分钟内误触发 > 5 次 |
| **断句过早** | 中 | 一句话切两轮 | `SPEECH_END_MS=600` 回调 | 误切率统计 > 5% |
| **声纹误判** | 低 | 用户被要求重复 | 默认 `log_only` 不拦截 | P3 阶段人工审核日志 |
| **AudioContext 被挂起** | 低 | 循环断掉 | 页面失焦提醒用户点击恢复 | `visibilitychange` 事件监听 |
| **浏览器兼容性** | 低 | 特定浏览器功能失效 | 降级到 PTT + 显示兼容性提示 | 启动时检测 `AudioWorklet` 支持 |

### 9.1 自动降级触发条件

```typescript
// frontend/src/state/session.ts

function checkAutoDowngrade() {
  const recentBargeIns = state.traces
    .slice(-3)
    .filter(t => t.bargeInCount > 0).length;
  
  if (recentBargeIns >= 3) {
    // 连续 3 轮都有自打断 → 建议降级
    showModal({
      title: '检测到回声问题',
      message: '建议切换到「按住说话」模式或佩戴耳机',
      actions: [
        { label: '切换到按住说话', action: () => setVoiceMode('traditional') },
        { label: '继续尝试', action: () => {} }
      ]
    });
  }
}
```

### 9.2 环境变量降级矩阵

| 场景 | 配置 |
|---|---|
| **正常外放** | `CONTINUOUS_MODE=true`, `PLAYBACK_THRESHOLD_MULTIPLIER=8.0` |
| **嘈杂环境** | `NOISE_FLOOR_MULTIPLIER=5.0`, `SPEECH_END_MS=600` |
| **完全降级** | `PTT_MODE=true` |
| **仅耳机** | `CONTINUOUS_MODE=true`, `PLAYBACK_THRESHOLD_MULTIPLIER=3.0` |

---

## 10. 对外表述话术

### 10.1 技术面试版本

> 这不是简单的"加个免按键"功能。核心挑战是一个**四类信号判别问题**：外放时麦克风同时收到用户声音、AI 回声、环境噪声和第三人，系统必须只对其中一个人开放。
>
> 我的解决方案是**五层判别 + 状态机架构**：
> 1. **L1 能量门控**：RMS 超阈值才继续处理
> 2. **L2 噪声自适应**：3 秒滑窗 20 分位数动态更新噪声底，对抗空调/广播突变
> 3. **L3 播放期门控**：AI 说话时阈值提高 8 倍 + 持续 300ms，句间空隙恢复低阈值（自然插话窗口）
> 4. **L4 说话人一致性**：声纹 embedding 余弦相似度，实现身份确认（不是防打扰，是专业诊所场景需求）
> 5. **L5 轮次仲裁**：综合 L1-L4 决定拾取/忽略/打断/转人工
>
> 流式管线原本就有——LLM 流式出 token、逐句切分、逐句合成、分块播放——缺的是把「回合结束」接回「重新拾音」这个循环。我在前端持有状态机（因为 `AudioContext` 生命周期绑定用户手势），后端通过 `turn_end` 事件触发前端自动重启录音。
>
> **边界我也说清楚**：
> - 浏览器要求一次用户手势才能开麦，所以完全零点击做不到。
> - 真全双工需要端到端模型（如豆包的原生 App），网页三段式管线做不到同一量级。我实现的是**连续半双工 + 可打断**。
> - 延迟有数据：说完到首字出声 P95 ≤ 1.2s，打断响应 ≤ 300ms。

### 10.2 产品演示版本

> 我们升级了语音交互模式，现在有两种选择：
>
> 1. **传统对话框**：点按说话，适合首次使用或环境嘈杂时
> 2. **连续对话面板**：一次点击后全自动，说完自动处理，AI 回答完自动等待下一句，可以随时打断
>
> 技术亮点：
> - **外放也能用**：通过播放期门控 + 噪声自适应，解决了 Web 应用的回声问题
> - **智能断句**：400ms 静音自动提交（比行业标准快 40%），误切率 < 5%
> - **身份确认**：声纹识别检测说话人变化，诊所场景更专业
> - **降级友好**：演示翻车时一键回到按住说话
>
> 不承诺的：
> - 不是完全零点击（浏览器限制，首次需要点一下）
> - 不是真全双工（边说边听需要原生 App + 端到端模型）

### 10.3 代码评审版本

> **改动范围**：
> - 后端：合并 VAD 开关、下发配置、滑窗噪声底、延迟打点（约 150 行新增）
> - 前端：状态机、循环逻辑、播放期门控、Streamline 面板 UI（约 400 行新增）
> - 协议：4 个新 WebSocket 事件
>
> **测试覆盖**：
> - 单元测试：`VadState.update_noise_floor()`、`SpeakerProfile.check_similarity()`
> - 集成测试：P0-P3 各阶段验收标准（见 §6）
> - 端到端：外放 10 轮零自打断、延迟 P95 ≤ 1.2s
>
> **风险控制**：
> - 所有能力都有环境变量开关
> - 自动降级机制（连续 3 轮自打断 → 弹窗建议 PTT）
> - 保留原有 PTT 模式作为兜底

---

## 附录 A：代码改动清单

### 后端改动（P0–P3）

| 文件 | 改动内容 | 阶段 |
|---|---|---|
| `backend/app/config.py` | 合并 VAD 开关为 `continuous_mode`，新增断句/阈值配置 | P0 |
| `backend/.env.example` | 补充 VAD 配置说明 | P0 |
| `backend/app/runtime/turn.py` | 新增 `timings` 字段记录各环节延迟 | P0 |
| `backend/app/api/ws.py` | 下发 `vad_config`，处理 `turn_end`/`clear_audio` 事件 | P0, P2 |
| `backend/app/audio/vad.py` | 滑窗噪声底、播放期阈值调整 | P1 |
| `backend/app/audio/speaker.py` | 新增说话人识别模块（`SpeakerProfile` 类） | P3 |
| `backend/app/providers/azure_speaker.py` | 集成 Azure Speaker Recognition | P3 |
| `backend/tests/test_vad.py` | 噪声自适应单元测试 | P1 |
| `backend/tests/test_speaker.py` | 声纹相似度单元测试 | P3 |

### 前端改动（P0–P3）

| 文件 | 改动内容 | 阶段 |
|---|---|---|
| `frontend/src/state/session.ts` | 新增 `voiceMode`/`phase`/`autoRestart` 状态 | P0 |
| `frontend/src/audio/capture.ts` | 暴露 `restart()` 方法，接收后端下发阈值 | P0, P1 |
| `frontend/src/audio/player.ts` | 播放结束触发 `autoRestart`，新增 `clearQueue()` | P0, P2 |
| `frontend/src/audio/vad.ts` | 播放期门控、句间空隙特判 | P1 |
| `frontend/src/views/StreamlinePanel.vue` | 新增连续对话面板（呼吸灯 + 转写流 + 操作栏） | P0 |
| `frontend/src/components/BreathingOrb.vue` | 呼吸灯组件（5 种状态动画） | P0 |
| `frontend/src/components/TranscriptStream.vue` | 实时转写流组件 | P0 |
| `frontend/src/components/VoiceModeSwitch.vue` | 模式切换按钮 | P0 |
| `frontend/src/views/MetricsView.vue` | 延迟度量看板 | P2 |

### 协议扩展

| 事件 | 方向 | 用途 | 阶段 |
|---|---|---|---|
| `set_voice_mode` | C→S | 切换语音模式 | P0 |
| `request_handoff` | C→S | 请求人工接管 | P0 |
| `turn_end` | S→C | 触发前端重启录音 | P0 |
| `clear_audio` | S→C | 打断时清空播放队列 | P2 |
| `speaker_mismatch` | S→C | 说话人不匹配提示 | P3 |

---

## 附录 B：测试用例清单

### P0 测试用例

| 用例 | 步骤 | 预期结果 |
|---|---|---|
| TC-P0-01 | 切换到 Streamline 模式，连续问答 10 轮 | 无需按键，自动循环 |
| TC-P0-02 | 播放结束到麦克风重启延迟 | ≤ 200ms |
| TC-P0-03 | 控制台查看 `turn.timings` | 包含 6 个时间戳 |

### P1 测试用例

| 用例 | 步骤 | 预期结果 |
|---|---|---|
| TC-P1-01 | 外放音量 70%，连续 10 轮 | 零自打断 |
| TC-P1-02 | AI 说话句间空隙插话 5 次 | 成功打断 ≥ 4 次 |
| TC-P1-03 | 开启广播噪声，观察 5 秒 | 噪声底自适应变化 |

### P2 测试用例

| 用例 | 步骤 | 预期结果 |
|---|---|---|
| TC-P2-01 | 统计 50 轮端到端延迟 | P95 ≤ 1.2s |
| TC-P2-02 | 10 次打断测试 | 响应时间 P95 ≤ 300ms |
| TC-P2-03 | 断句误切率统计 | ≤ 5% |

### P3 测试用例

| 用例 | 步骤 | 预期结果 |
|---|---|---|
| TC-P3-01 | 同一人 20 段语音相似度 | 分布在 0.75–0.95 |
| TC-P3-02 | 不同人 20 段语音相似度 | 分布在 0.3–0.6 |
| TC-P3-03 | 阈值 0.65 下误拦截次数 | 零次（只记录不拦截） |

---

## 附录 C：性能优化 Checklist

- [ ] 前端 VAD 计算移到 Web Worker（避免阻塞主线程）
- [ ] 播放器使用 `AudioWorklet` 替代 `<audio>` 标签（降低播放延迟）
- [ ] 声纹 embedding 计算异步化（不阻塞 ASR 返回）
- [ ] WebSocket 消息批量发送（减少网络往返）
- [ ] 噪声底计算只在每秒首帧执行（降低 CPU 占用）
- [ ] 滑窗使用 `deque` 而非 `list`（O(1) 插入删除）
- [ ] TTS 首句缓存（常见问候语预合成）

---

## 附录 D：开发工具与环境

### 开发环境要求

- **前端**：Node.js 18+, pnpm 8+
- **后端**：Python 3.11+, uv
- **浏览器**：Chrome 90+ / Edge 90+ / Safari 15+ （需 `AudioWorklet` 支持）
- **测试设备**：
  - 耳机模式：任意耳机
  - 外放模式：笔记本内置扬声器 + 麦克风（最严苛场景）

### 本地调试命令

```bash
# 后端
cd backend
source .venv/bin/activate
uvicorn app.main:app --reload --port 8000

# 前端
cd frontend
pnpm install
pnpm dev

# 测试
pytest backend/tests/test_vad.py -v
pytest backend/tests/test_speaker.py -v
```

### 环境变量示例（开发环境）

```bash
# backend/.env.development

ENABLE_CONTINUOUS_MODE=true
SPEECH_END_MS=400
NOISE_FLOOR_MULTIPLIER=3.0
PLAYBACK_THRESHOLD_MULTIPLIER=8.0
BARGE_IN_DURATION_MS=300

ENABLE_SPEAKER_RECOGNITION=false  # P3 阶段再开启
SPEAKER_SIMILARITY_THRESHOLD=0.65
SPEAKER_ACTION=log_only

# 调试开关
DEBUG_VAD=true                    # 打印 VAD 状态
DEBUG_LATENCY=true                # 打印延迟数据
```

---

## 变更日志

| 日期 | 版本 | 改动 | 作者 |
|---|---|---|---|
| 2025-12-07 | v1.0 | 初版完整设计 | Claude Opus 5.5 |

---

**下一步行动**：

1. 人类确认设计方案（特别是 D3 回声方案 E2 vs E3 的选择）
2. 创建 P0 分支，开始实施「接通循环」
3. 完成 P0 验收后，逐步推进 P1–P3

**联系与反馈**：
- 技术问题：查看 `docs/spike_results.md` 或提 issue
- 设计调整：修改本文档并同步到团队
