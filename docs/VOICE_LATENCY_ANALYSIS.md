# 语音链路延迟分析

日期：2026-12-06
范围：一轮语音对话，从松开 Push to Talk 到听到第一句回复。
方法：只读代码；在本机测了 Ollama、LangGraph 编译、系统提示词长度；查了 Azure 官方文档。没有调用 Azure 或 DeepSeek 的付费接口，没有读 `backend/.env`，也没有改代码。

数字的来源分四种，下文都会标出：

- **实测**：这次在本机实际跑出来的。
- **spike**：来自 `docs/spike_results.md`，大多只测了一次。
- **截图**：来自 2026-12-06 13:35 的 `#/desk` 页面 Trace 面板。
- **估算**：根据代码和上面几类数字推出来的，只能用来排优先级，不能当结论。

---

## 0. 结论

1. **ASR 要等松手以后才开始。** 录音期间，音频帧虽然实时发到了后端，但后端只是先存起来。等 `audio_end` 到了，才把整段 WAV 一次性上传给 Azure，而且拿不到中间结果。所以松手后的 "transcribing" 阶段，用户什么反馈都看不到。
2. **Auto 语言模式是 ASR 里最慢的一条路。** 每一轮都先请求一次 Fast Transcription，被拒绝（返回 400）后，再并发发出三次 short-audio 请求（zh-HK、zh-CN、en-HK）。按 Azure 官方配额，F0 免费档的实时识别**只允许 1 个并发请求**。如果资源是 F0（spike 里写的是 F0），三路并发里另外两路很可能拿到 429。这样既慢，选出来的语言也不可靠。
3. **截图里 Turn 3 的 `total_ms=20004`，而且没有 `asr_ms`。** 这和"ASR 第一次 10 s 超时，重试又 10 s 超时"完全吻合。第二次超时抛出的是 `TimeoutError`，不是 `ProviderError`，所以不会走错误模板，用户什么都听不到。（这是推断，需要后端日志确认，见 §4。）
4. **每次调用 Azure 都新建一条 TCP+TLS 连接。** Auto 模式下一轮最多 4 次 ASR 握手，TTS 每句再握手一次。DeepSeek 的客户端是复用的，没有这个问题。
5. **"thinking" 阶段：需要查资料的技能，要跑两轮 LLM 才出第一句。** `clinic_faq`、`booking` 等技能，第一轮只产出 tool call，执行完工具后还要再请求一轮 LLM，才开始有文字和语音。过渡语 `ENABLE_FILLER` 默认是关的，这段时间完全没有声音。
6. **路由里的 embedding 是同步调用，会阻塞整个事件循环。** Ollama 热的时候约 25–77 ms，模型被卸载后的冷启动约 550 ms（实测）。Ollama 默认 5 分钟不用就卸载模型。另外，LLM 兜底路由的调用参数写错了，一直不生效，拿不准的句子都会落到 `clinic_faq`，也就是两轮 LLM 的慢路径。
7. **现在没法精确知道时间花在哪。** 计划里的 `tts_first_ms`、`e2e_first_audio_ms`、`memory_search_ms` 都没实现。`llm_ttft_ms` 会被后一轮覆盖。前端上报的 `first_audio_ms` 实际量的是播放时长。应用里的 `logger.info` 不会输出到终端。

**明天演示前不用改代码就能做的（详见 §5.1）：** 语言选「粵語」而不是 Auto；打开 `ENABLE_FILLER=true`；让 Ollama 常驻内存；确认 Azure 资源是 F0 还是 S0。

---

## 1. 一轮语音的完整链路

```mermaid
sequenceDiagram
    participant U as 浏览器 (MicButton / capture / player)
    participant W as ws.py
    participant T as TurnPipeline (turn.py)
    participant A as Azure STT
    participant G as LangGraph (graph.py)
    participant O as Ollama bge-m3
    participant L as DeepSeek
    participant S as SpeechOutput + Azure TTS

    U->>W: audio_start
    loop 按住期间，每 20 ms 一帧
        U->>W: 二进制 PCM 帧（只存进 audio_buffer）
    end
    U->>W: audio_end（松手）
    W->>T: 拼成 WAV → start_turn(AudioInput)
    T-->>U: state: transcribing
    T->>A: Auto：Fast Transcription（新连接）
    A-->>T: 400 不支持
    par 三路并发，每路新连接
        T->>A: short-audio zh-HK
    and
        T->>A: short-audio zh-CN
    and
        T->>A: short-audio en-HK
    end
    A-->>T: 取置信度最高的一路
    T-->>U: transcript_final（用户这时才看到自己说的话）
    T-->>U: state: thinking
    T->>G: ainvoke
    G->>G: load_context（已识别患者时才查档案和记忆）
    G->>O: route：规则没命中 → 同步 embedding（阻塞事件循环）
    G-->>U: route_selected
    G->>L: 第 1 轮 LLM（流式）
    alt 不用工具的技能（smalltalk）
        L-->>S: 文字增量 → 分句
    else 要用工具的技能（clinic_faq / booking ...）
        L-->>G: 只有 tool call
        G->>O: 执行工具（search_knowledge 也要 embedding）
        G->>L: 第 2 轮 LLM（流式）
        L-->>S: 文字增量 → 分句
    end
    S-->>U: assistant_sentence #0（文字先出来）
    S->>S: Azure TTS 合成整句 MP3（新连接）
    S-->>U: 二进制音频帧 #0
    S-->>U: state: speaking
    U->>U: decodeAudioData → 播放
```

各阶段对应的代码位置：

| 阶段 | 代码 |
|---|---|
| 采集，20 ms 一帧 PCM16 | `frontend/public/pcm-capture-worklet.js`，`frontend/src/audio/capture.ts:128-156` |
| 后端只存帧 | `backend/app/api/ws.py:113-116` |
| 松手后拼 WAV、开始一轮 | `backend/app/api/ws.py:367-383` |
| ASR 调用、10 s 超时、重试 1 次 | `backend/app/runtime/turn.py:273-304` |
| Auto：先 Fast，再三路 short-audio | `backend/app/providers/asr_azure.py:100-122` |
| 选择 Auto 还是固定语言 | `backend/app/voice/asr_lang.py:35-48` |
| 路由级联 | `backend/app/agent/router.py:213-253` |
| 同步 embedding 适配器 | `backend/app/deps.py:47-57`，`backend/app/providers/embed_ollama.py:53-60` |
| LLM 一轮（首事件 8 s，整轮 20 s） | `backend/app/agent/llm_round.py:29-138` |
| 工具分派和过渡语 | `backend/app/agent/graph.py:493-592`（过渡语在 516-519） |
| 分句 | `backend/app/voice/splitter.py` |
| TTS 串行 worker | `backend/app/voice/speech.py:185-245` |
| Azure TTS | `backend/app/providers/tts_azure.py:97-119` |
| 浏览器解码和播放 | `frontend/src/audio/player.ts:88-181` |

---

## 2. 每段耗时

| # | 阶段 | 现状耗时 | 来源 |
|---|---|---|---|
| 1 | 松手 → 后端拼好 WAV | 不到 5 ms | 估算 |
| 2 | ASR（固定语言，一次 short-audio） | 约 581 ms（1 秒测试音，不是真实语音） | spike |
| 2' | ASR（Auto：Fast 被拒 + 三路并发） | 未测。比 2 多一次完整往返（含握手和上传整段 WAV），再等三路里最慢的一路；F0 下可能有 429 | 代码 + 官方配额 |
| 2'' | ASR 最坏情况 | 20 s（10 s × 2），用户什么都听不到 | 代码 + 截图 Turn 3 |
| 3 | 规范化、判断语言、安全闸门 | 毫秒级 | 估算 |
| 4 | `build_graph()`（每轮都重新编译） | 进程第一轮约 100 ms（含 import），之后约 2 ms | 实测 |
| 5 | `load_context` | 没识别患者时是 0；识别后要并发查档案和记忆（embedding），上限 3 s | 代码 |
| 6 | `route` | 规则命中约 0 ms；没命中走同步 embedding：热 25–77 ms，冷约 550 ms | 实测 |
| 7 | 第 1 轮 LLM 首事件 | 约 768 ms（只测了一次） | spike |
| 8 | 工具类技能多出来的部分 | 第 1 轮把 tool call 生成完 + 执行工具 + 第 2 轮首事件（又约 0.8 s） | 代码 + spike |
| 9 | 等第一句成句 | 要等到 `。！？!?；;.` 或换行；逗号只有在超过 40 个汉字（或 80 个字符）以后才能切 | 代码 |
| 10 | 第一句 TTS | 约 236 ms（20 个字，每次新连接） | spike |
| 11 | 浏览器解码整段 MP3 再播放 | 几十 ms | 估算 |

系统提示词大约 2,060 个字符（实测，不含 SOP 和历史），预填充不是瓶颈。

**粗估**（只用来排优先级，不是实测结果）：

- smalltalk + 固定语言：松手到出声约 2–3 s。
- smalltalk + Auto：再多 0.5–1.5 s，F0 下可能更多。
- clinic_faq / booking：在上面基础上再加 1.2–2.5 s（多一轮 LLM 加工具），而且这段时间没有声音。

---

## 3. 问题清单（按对体感的影响排序）

### P1. ASR 等松手后才开始，整段上传，没有中间结果

- 证据：`ws.py:113-116` 录音期间只做 `audio_buffer.append(payload)`；`ws.py:367-383` 收到 `audio_end` 才拼 WAV；`asr_azure.py:151-159` 用 `content=wav` 一次性 POST。
- 官方文档：short-audio REST 只返回最终结果，不给中间结果；官方强烈建议用 `Transfer-Encoding: chunked` + `Expect: 100-continue` 边录边传，"can significantly reduce the latency"。（[Speech to text REST API for short audio](https://learn.microsoft.com/en-us/azure/ai-services/speech-service/rest-speech-to-text-short)）
- 体感：松手后看到的只是 "transcribing"，自己说的话要等 ASR 全部做完才出现。

### P2. Auto 语言模式每轮多一次往返，F0 下并发受限

- 证据：`asr_lang.py:35-48` 在 `lang_mode == "auto"` 时总是走 auto；`asr_azure.py:100-106` 每轮都先请求 Fast Transcription，收到 "fast transcription is not supported" 的 400 后，`asr_azure.py:108-122` 再用 `asyncio.gather` 并发三路 short-audio，要等最慢的一路回来。
- "不支持"这个结果没有缓存，**每一轮**都会再白跑一次 Fast 请求。
- 官方配额（[Quotas and limits](https://learn.microsoft.com/en-us/azure/ai-services/speech-service/speech-services-quotas-and-limits)）：F0 实时识别（包括 short-audio REST）的并发上限是 **1，不能调整**；F0 的 Fast transcription 一栏是 "Not applicable"。也就是说，就算换一个支持 Fast 的区域，F0 照样走降级路径。
- 推论（需日志确认）：F0 下三路并发里很可能有两路被 429 拒绝。`_short_locale_candidate` 遇到 `>= 400` 就直接丢弃（`asr_azure.py:135-136`），于是"选置信度最高的语言"实际变成了"选抢到并发名额的那一路"。这会影响语言判断的准确性。
- 截图里语言选择器是 **Auto**。

### P3. ASR 双超时最长卡 20 s，第二次超时被静默吞掉

- 证据：`turn.py:294-304`：第一次 `wait_for(..., 10.0)` 超时后重试一次；第二次的 `TimeoutError` 直接往外抛。`turn.py:397-404` 只捕获 `CancelledError` 和 `ProviderError/DomainError`，所以：
  - 不会播放 `error_generic`，也不会发 `error` 事件；
  - `finally` 里照常发 `turn_summary`（只有 `total_ms`）和 `state: idle`。
- 截图里 Turn 3 正好是这个特征：`total_ms: 20004ms`，没有 `asr_ms`、`route_ms`、skill（显示 placeholder），也没有 flags 和 error。
- `asr_azure.py:37` 里 httpx 自己的超时是 15 s，比外层 10 s 长，所以总是外层先超时。

### P4. 每次调用 Azure 都新建连接

- 证据：`factory.py:55-59` 和 `factory.py:92-98` 创建 `AzureASR`/`AzureTTS` 时没有传 `client`；`asr_azure.py:178-179` 和 `tts_azure.py:113-119` 在 `client is None` 时每次都 `async with httpx.AsyncClient(...)`。
- 影响：Auto 模式一轮 ASR 有 4 次 TCP+TLS 握手（Fast 一次加三路），TTS 每句一次。每次握手的耗时取决于你到 Azure 区域的网络往返时间，没测过。
- 对比：`DeepSeekLLM` 只在构造时建一次 `AsyncOpenAI`（`llm_deepseek.py:73-78`），`get_deps()` 会缓存它（`deps.py:61-69`），所以 LLM 的连接是复用的。

### P5. 工具类技能要两轮 LLM 才出第一句，过渡语默认关闭

- 证据：`backend/skills/clinic_faq.md` 的 SOP 第一条是 "Call search_knowledge ... before stating any clinic fact"，`max_rounds: 2`；`booking` 的 `max_rounds: 3`。`graph.py:493-592` 先把第一轮的 tool call 执行完，再回到 `agent` 节点跑第二轮。
- 过渡语：`graph.py:516-519` 只在 `ENABLE_FILLER=true` 时播 `filler_checking`（「我幫你查一查。」）；`config.py:31` 默认 `False`。模板预合成（`main.py:18-19`）也只在这个开关打开时才做。
- 体感：这类问题的 "thinking" 比 smalltalk 长一截，而且全程没声音。

### P6. 路由会阻塞事件循环；兜底路由一直不生效

- 证据：`router.py:280` 用同步的 `self.embedder.embed(text)`，背后是 `deps.py:56-57` → `embed_ollama.py:59-60`：每次新建一个线程池和一个新事件循环，再用 `.result()` **阻塞主事件循环**。阻塞期间这个进程里所有会话的收发都会停住。
- 实测：这种调用方式热的时候 25–77 ms；`ollama ps` 显示模型被卸载以后，第一次请求约 548 ms，之后约 12 ms。从 `expires_at` 看，模型 5 分钟不用就会卸载。
- 没有 smalltalk 规则：「你好」「Hello」「多謝」这类话每次都要走 embedding（`router.py:42-122`）。
- 兜底 LLM 路由参数写错：`router.py:347-349` 调用 `complete_json(..., temperature=0, timeout=3.0)`，但 `DeepSeekLLM.complete_json` 只接受 `max_tokens` 这一个关键字参数（`llm_deepseek.py:153-159`），而且调用时也没有 `await`。结果是立刻抛 `TypeError`，被 `except Exception` 吞掉，返回 `None`，最后 `router.py:253` 落到 `clinic_faq`。所以 embedding 拿不准的句子，都会走两轮 LLM 的慢路径。

### P7. 首句分句门槛偏高；TTS 整句合成而且串行

- 证据：`splitter.py:20-23,77-84`：逗号只有在超过 40 个汉字（或 80 个字符）以后才能切。如果第一句很长，要等它整句生成完才开始合成。
- `speech.py:199-226`：worker 一次只合成一句，下一句要等上一句合成完、发出去之后才开始。因为发送很快、每句的播放时间又比合成时间长，这一点主要影响第一句，后面的句子影响不大。
- `tts_azure.py`：等整句 MP3 全部返回才发出去（句内流式在计划里是 P2）。

### P8. 可观测性缺口：现在没法看到时间具体花在哪

- `TECH_PLAN §15.2` 定义的 `memory_search_ms`、`tts_first_ms`、`e2e_first_audio_ms`、`client_first_audio_ms` 都没写进 trace（全仓库只有 `asr_ms`、`route_ms`、`llm_ttft_ms`、`total_ms` 四个指标）。
- `llm_round.py:117-118` 每一轮都覆盖 `llm_ttft_ms`，所以两轮的技能只留下第二轮的值。
- `turn_summary` 不带 spans（`turn.py:529-541`），所以 Trace 面板只能显示指标，看不到瀑布图。
- 前端的 `first_audio_ms` 算的是"从开始播放到播放结束"（`player.ts:133-135,150-152`），不是计划里"从 `audio_end` 到开始播放"。后端收到后也只打了一条 debug 日志（`ws.py:564-571`）。
- 应用日志：根 logger 没有配置，`logger.info(...)`（比如 `graph.agent`、`speech.feed`）不会出现在 uvicorn 终端。现在后端终端里只有 uvicorn 自己的访问日志。

---

## 4. 截图里 4 条 Trace 的解读

| Turn | 现象 | 解读 |
|---|---|---|
| 1 | `total_ms 126`，`cancelled` | 还在 ASR 的时候就被取消了（没有 `asr_ms`）。`audio_start` 会先取消正在跑的那一轮（`ws.py:345-356`），说明松手后约 0.13 s 又按了一次，或者事件被重复触发了。 |
| 2 | `total_ms 135`，`cancelled` | 同上。 |
| 3 | `total_ms 20004`，没有其他指标，没有 flags | 和 P3 的"ASR 双超时"完全吻合（推断）。 |
| 4 | 不在截图里 | 应该就是页面上那句「你好，我希望你幫我做一些事情。」和 smalltalk 风格的两句回复。 |

确认方法：如果推断成立，后端终端里会出现 asyncio 打出的 `Task exception was never retrieved ... TimeoutError`。这条日志要等任务对象被垃圾回收才打印，可能出现得晚一些，目前的终端输出里还没有。更直接的办法是按 §6，看下一次的 WS 时间戳。

---

## 5. 建议

### 5.1 演示前，不改代码

1. **语言选「粵語」（或者其他固定语言），不要选 Auto。** ASR 就只发一次 short-audio，不再白跑 Fast 请求，也没有三路并发。这是 P2 里最大的一块。代价是用户说其他语言时识别会变差，演示脚本里只说粤语的话没有影响。
2. **`.env` 里设 `ENABLE_FILLER=true`，然后重启后端。** 启动时会预合成 7 个模板 × 3 种语言 = 21 条音频，启动会慢几秒，而且需要 Azure TTS 可用。之后工具类技能会先播「我幫你查一查。」来填补两轮 LLM 之间的空白；`greeting`、`abstain` 等固定模板也会直接用缓存，不用再合成。
3. **让 Ollama 常驻内存。** 用 `OLLAMA_KEEP_ALIVE=-1`（或者 `24h`）重启 `ollama serve`，就不会每隔 5 分钟冷启动一次（约 0.5 s，而且会阻塞事件循环）。
4. **确认 Azure Speech 资源的档位。** 如果是 F0，实时识别只有 1 个并发，而且用不了 Fast transcription。升级到 S0 需要付费，由你决定。
5. 演示时不要连续快速点按麦克风按钮（Turn 1、2 就是这样被取消的）。

### 5.2 小改动（每项都需要任务卡；目录归属见 `.cursor/rules/voicedesk-dev.mdc`）

| 改动 | 解决 | 目录 / 终端 | 备注 |
|---|---|---|---|
| Azure ASR/TTS 复用同一个 `httpx.AsyncClient` | P4 | `providers/`（终端 B） | 不改任何对外接口 |
| Auto 模式记住"不支持 Fast"，之后直接走 short-audio | P2 | `providers/`（终端 B） | 每轮少一次往返 |
| Auto 模式在 F0 下改成"用上一轮语言先识别一次" | P2 | `providers/` + `voice/asr_lang.py` | 改的是 §6.3 的行为，需要你确认 |
| 第二次 ASR 超时转成 `ProviderError`，走错误模板 | P3 | `runtime/turn.py`（终端 A） | 至少别让用户干等 20 s 还没反馈 |
| 把 ASR 单次超时从 10 s 调低 | P3 | `runtime/turn.py` | §12.6 是合同里的数值，需要你确认 |
| 路由 embedding 改成异步 `await`；加 smalltalk 规则 | P6 | `agent/router.py`（终端 A） | 规则也属于 §7.5 的合同 |
| 修 `_route_llm` 的调用参数并 `await` | P6 | `agent/router.py`（终端 A） | 这是正确性 bug |
| 首句在逗号处提前切（比如首句满 8 个字以上遇到逗号就切） | P7 | `voice/splitter.py`（终端 A） | §6.6 规则，需要你确认 |
| 补齐 §15.2 的指标；`turn_summary` 带上 spans；修正前端 `first_audio_ms`；配置应用日志级别 | P8 | `runtime/`、`agent/`、`frontend/` | 建议**最先做**，后面每一项改完都能量化效果 |

### 5.3 结构性改造（演示之后）

1. **边录边识别**：在 `audio_start` 时就向 Azure 打开 short-audio 请求，用 chunked 上传把每一帧转发过去，松手后只需要等识别收尾。这只适用于固定语言；Auto 的三路并发在 F0 下行不通。
2. **中间结果**（`transcript_partial`，在计划里是 P1）：需要 Speech SDK 或 WebSocket 协议。这要新增依赖，§4 的白名单需要你审批。
3. **TTS 句内流式**（计划里是 P2）：Azure 返回音频分块时就转发给浏览器，前端改成流式播放。

---

## 6. 不改代码先把耗时量出来

每个服务端事件的信封里都有 `ts` 字段（后端放进发送队列时的毫秒时间戳，见 `session.py:95-101`）。打开 Chrome DevTools → Network → 选 `/ws` → Messages，说一句话，然后按下表相减：

| 想知道 | 计算方法 |
|---|---|
| ASR 耗时 | `transcript_final.ts` − `state(phase=transcribing).ts` |
| 语言判断 + 闸门 + 编译图 + load_context + 路由 | `route_selected.ts` − `transcript_final.ts` |
| LLM 到第一句成句（工具类技能包含两轮） | 第一条 `assistant_sentence.ts` − `route_selected.ts` |
| 第一句 TTS | `state(phase=speaking).ts` − 第一条 `assistant_sentence.ts` |
| 服务端：松手到第一句音频 | `state(phase=speaking).ts` − `state(phase=transcribing).ts` |
| 浏览器侧 | DevTools 里看发出 `audio_end` 的时间和收到第一个二进制帧的时间 |

说明：`assistant_sentence` 是 TTS worker 从队列里取出这一句时立刻发的，在合成之前（`speech.py:208-209`），所以它和 `speaking` 之间的差值大约就是第一句的 TTS 耗时。

建议用固定语言和 Auto 各说同一句 3 次，smalltalk（「你好」）和 clinic_faq（「你哋星期六開唔開？」）各测一组。这样就能用真实数字替换 §2 里的估算。
