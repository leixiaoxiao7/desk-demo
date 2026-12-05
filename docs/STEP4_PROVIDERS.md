# 第 4 步：选服务商 —— 本地存档（不含密钥）

> 生成时间：2026-12-05。用途：面试 demo（2026-12-07 周一）前的第 4 步选型存档。
> 本文件**不放任何 key**。真实密钥只填在本地 `backend/.env`（已 gitignore，永不提交、不贴给模型）。
> 唯一事实来源仍是 `docs/TECH_PLAN.md`；本文件只是把已拍板的选型和接线参数集中抄一份。

---

## 0. 一句话结论

| 角色 | 选型 | 已落地代码 | 状态 |
|---|---|---|---|
| 运行时 LLM | **DeepSeek**（OpenAI 兼容，`deepseek-flash`，关思考） | `app/providers/llm_deepseek.py`，`factory.create_llm` 已接线 | ✅ |
| Embedding | **Ollama 本地 bge-m3**（1024 维，已归一化） | `app/providers/embed_ollama.py`，`factory.create_embedder` 已接线 | ✅ |
| ASR | **Azure Speech**（短音频 REST，老实时 locale） | 待 Cursor 实现 `asr_azure.py` | ⏳ 待接线 |
| TTS | **Azure Speech**（SSML REST，mp3） | 待 Cursor 实现 `tts_azure.py` | ⏳ 待接线 |

`PROVIDER_MODE=mock` 时以上四家都不被调用，行为完全不变。

---

## 1. LLM：DeepSeek

### 1.1 选型参数

| 项 | 值 |
|---|---|
| Provider 标识（`.env`） | `LLM_PROVIDER=deepseek` |
| 接入方式 | OpenAI SDK 兼容（`openai` 包已在 requirements） |
| `base_url` | `https://api.deepseek.com` |
| 模型 | `deepseek-flash` |
| 思考模式 | **关闭**（`extra_body={"thinking": {"type": "disabled"}}`）。理由：实时链路要首 token 快；开思考时 `tool_choice` 受限 |
| 流式 | `stream=True`，`stream_options={"include_usage": True}` |
| 工具调用 | OpenAI function-calling 格式，`tools=[...]` 直传 |
| 路由兜底 JSON | `complete_json()`：非流式，`response_format={"type":"json_object"}`，`temperature=0` |
| 首 token 超时 | 30 s；总超时 120 s；`max_retries=0`（重试由上层做） |
| 温度 | 默认 0.2（调用方传），`max_tokens=600` |

### 1.2 `.env` 键（key 留空，自己填）

```ini
LLM_PROVIDER=deepseek
DEEPSEEK_API_KEY=          # 只填本地 .env，别贴模型
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_MODEL=deepseek-flash
```

### 1.3 代码现状

- `app/providers/llm_deepseek.py`：`DeepSeekLLM`，暴露 `stream()` 与 `complete_json()`。
- 错误映射：超时/连接错 → `LLM_FAILED, retryable=True`；`APIStatusError` 5xx → retryable=True，4xx → False。
- `factory.create_llm()`：mock 分支返回 `DemoMockLLM`/`ScriptedLLM`；real 且 `llm_provider==deepseek` 校验 key 非空后返回 `DeepSeekLLM`。

---

## 2. Embedding：Ollama 本地 bge-m3

### 2.1 选型参数

| 项 | 值 |
|---|---|
| Provider 标识 | `EMBED_PROVIDER=ollama` |
| 接入方式 | `POST {OLLAMA_HOST}/api/embed`（httpx，不装 SDK） |
| 模型 | `bge-m3` |
| 维度 | 1024 |
| 归一化 | Ollama 端点已 L2 归一化，客户端不再重复归一化；余弦相似度由检索层自己算 |
| 超时 | 10 s |
| 空输入 | 返回 `(0, 1024)` 的 zeros，不发请求 |

### 2.2 `.env` 键

```ini
EMBED_PROVIDER=ollama
OLLAMA_HOST=http://localhost:11434
EMBED_MODEL=bge-m3
```

### 2.3 代码现状

- `app/providers/embed_ollama.py`：`OllamaEmbedder`，`embed(texts) -> np.ndarray(float32, (N,1024))`。
- 校验：返回条数 = 输入条数、每行 1024 维、全 finite；错则 `EMBED_FAILED`，5xx retryable=True。
- 本地跑之前先 `ollama pull bge-m3` 并确认 `ollama serve` 在 11434 端口。

---

## 3. ASR：Azure Speech（短音频 REST）

### 3.1 选型事实

| 项 | 值 |
|---|---|
| Provider 标识 | `ASR_PROVIDER=azure` |
| 接入方式 | 短音频 REST（不引 `azure-cognitiveservices-speech` SDK，用已装的 httpx） |
| 资源 | 已在 Azure 门户建好（订阅 Azure subscription 1，资源组 `voice-desk-rg`，资源名 `voice-desk-speech`，区域 East Asia / `eastasia`，定价层 F0 免费；F0 无货时 S0） |
| 音频 | 前端已打包 16 kHz、单声道、16-bit PCM WAV，直接发字节 |
| 自动语种检测 | **不做**（短音频 REST 不支持）；`supports_auto_lang=False`，auto 模式退化为 fixed，取 `candidates[0]`（默认 yue） |
| 短语提示 hints | **不传给服务端**（短音频 REST 不接）；`supports_hints=False`，hints 只写 trace |
| 置信度 | 取 `NBest[0].Confidence` |

### 3.2 内部语言 → Azure locale 映射

| 内部 `Lang` | Azure locale | 说明 |
|---|---|---|
| `yue` | `zh-HK` | 粤语（香港） |
| `en` | `en-HK` | 香港英语；资源不支持时回退 `en-US`（常量可改） |
| `zh` | `zh-CN` | 普通话 |

### 3.3 REST 端点

```
POST https://{region}.stt.speech.microsoft.com/speech/recognition/conversation/cognitiveservices/v1?language={locale}&format=detailed
Headers:
  Ocp-Apim-Subscription-Key: {AZURE_SPEECH_KEY}
  Content-Type: audio/wav; codecs=audio/pcm; samplerate=16000
Body: 原始 WAV 字节
```

返回取 `DisplayText`；`NBest[0].Confidence`；`provider_ms = perf_counter 差值 × 1000`。

### 3.4 `.env` 键（key 留空）

```ini
ASR_PROVIDER=azure
AZURE_SPEECH_KEY=
AZURE_SPEECH_REGION=eastasia
AZURE_SPEECH_ENDPOINT=        # https://<资源名>.cognitiveservices.azure.com/，可空
```

> region 必须和门户"密钥和终结点"页的"区域"完全一致（小写），错了 401。

---

## 4. TTS：Azure Speech（SSML REST）

### 4.1 选型事实

| 项 | 值 |
|---|---|
| Provider 标识 | `TTS_PROVIDER=azure` |
| 接入方式 | SSML REST（httpx，不装 SDK） |
| 输出 | `audio/mpeg`（`audio-24khz-48kbitrate-mono-mp3`，浏览器 `decodeAudioData` 可解） |
| 音色选择 | 调用方传 `voice` 优先；空则按 `lang` 选默认音色 |
| 单句超时 | 8 s；重试由调用方 worker 负责（本层不做重试循环） |
| 朗读格式 | 句子闸门、分句、`speak.py` 读法、`lexicon.py` 同音字替代都在调用方；本层只负责 SSML 转义 + 合成 |

### 4.2 默认音色（先占位，面试前去 voicegallery 试听后可在 `.env` 改）

| 内部 `Lang` | 默认音色 | 性别 |
|---|---|---|
| `yue` | `zh-HK-HiuMaanNeural` | 女 |
| `en` | `en-HK-YanNeural`（备选 `en-US-JennyNeural`） | 女 |
| `zh` | `zh-CN-XiaoxiaoNeural` | 女 |

试听页：https://speech.microsoft.com/portal/voicegallery

### 4.3 REST 端点

```
POST https://{region}.tts.speech.microsoft.com/cognitiveservices/v1
Headers:
  Ocp-Apim-Subscription-Key: {AZURE_SPEECH_KEY}
  Content-Type: application/ssml+xml
  X-Microsoft-OutputFormat: audio-24khz-48kbitrate-mono-mp3
Body (SSML):
  <speak version='1.0' xml:lang='{locale}'><voice name='{voice}'>{xml_escape(text)}</voice></speak>
```

`& < >` 用 `xml.sax.saxutils.escape` 转义。非 200 → `TTS_FAILED, retryable=True`；401/403 → retryable=False。

### 4.4 `.env` 键

```ini
TTS_PROVIDER=azure
TTS_VOICE_YUE=zh-HK-HiuMaanNeural
TTS_VOICE_EN=en-HK-YanNeural
TTS_VOICE_ZH=zh-CN-XiaoxiaoNeural
```

---

## 5. 协议签名（`app/providers/base.py`，不要改）

```python
# ASR
class ASRProvider(Protocol):
    name: str
    supports_auto_lang: bool
    supports_hints: bool
    async def transcribe(self, wav: bytes, spec: AsrLangSpec, hints: list[str]) -> AsrResult: ...

@dataclass
class AsrResult(BaseModel):
    text: str
    lang: Lang | None = None
    confidence: float | None = None
    provider_ms: int

# TTS
class TTSProvider(Protocol):
    name: str
    audio_mime: str            # "audio/mpeg" | "audio/wav"
    async def synthesize(self, text: str, lang: Lang, voice: str) -> bytes: ...

# Lang = Literal["yue", "en", "zh"]（app/protocol/events.py）
```

注意：`voice/asr_lang.py` 里的 `AsrLangSpec` 是完整版（`mode: fixed|auto`, `lang`, `candidates`, `prior`），适配器以它为准；`base.py` 里那份是历史简化版，本轮不顺手合并。

---

## 6. factory 接线位置（待 Cursor 填）

`app/providers/factory.py`：

- `create_asr()`：mock 分支保留；real 且 `asr_provider=="azure"` → 校验 `AZURE_SPEECH_KEY/REGION` 非空，返回 `AzureASR(...)`；其它值仍 `raise ProviderError(INTERNAL, "Real ASR providers not yet implemented")`。
- `create_tts()`：mock 分支保留；real 且 `tts_provider=="azure"` → 返回 `AzureTTS(...)`，音色从 `TTS_VOICE_YUE/EN/ZH` 读；其它值仍 `raise`。
- 新类放函数内 import，避免 mock 模式强依赖。

## 7. config.py 待补字段（pydantic-settings，alias 大写）

```python
azure_speech_key: str = Field(default="", alias="AZURE_SPEECH_KEY")
azure_speech_region: str = Field(default="", alias="AZURE_SPEECH_REGION")
azure_speech_endpoint: str = Field(default="", alias="AZURE_SPEECH_ENDPOINT")
tts_voice_yue: str = Field(default="zh-HK-HiuMaanNeural", alias="TTS_VOICE_YUE")
tts_voice_en: str = Field(default="en-HK-YanNeural", alias="TTS_VOICE_EN")
tts_voice_zh: str = Field(default="zh-CN-XiaoxiaoNeural", alias="TTS_VOICE_ZH")
```

现有 `asr_provider/asr_api_key/tts_provider/tts_api_key` 旧字段保留，不删。

---

## 8. 安全铁律（CLAUDE.md）

1. secret 只经 pydantic-settings 从 `backend/.env` 读；绝不打印、不写日志、不硬编码、不提交。
2. 测试用 `MockTransport`/`AsyncMock`，绝不打真实网络。
3. `git add/commit/push` 只由你手动做；AI 会话禁止。
4. 不擅自加第三方包；Azure 走 httpx REST，不引 SDK。

---

## 9. 自检（拿到 key 之后，本地 .env 填好再跑）

```bash
# 1) LLM 通不通
curl https://api.deepseek.com/chat/completions \
  -H "Authorization: Bearer $DEEPSEEK_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"model":"deepseek-flash","messages":[{"role":"user","content":"ping"}],"stream":false}'

# 2) Ollama 本地 embed
curl http://localhost:11434/api/embed \
  -d '{"model":"bge-m3","input":["测试"]}'

# 3) Azure ASR（替换 <region>、<key>，wav 是 16k 单声道）
curl -X POST "https://<region>.stt.speech.microsoft.com/speech/recognition/conversation/cognitiveservices/v1?language=zh-HK&format=detailed" \
  -H "Ocp-Apim-Subscription-Key: <key>" \
  -H "Content-Type: audio/wav; codecs=audio/pcm; samplerate=16000" \
  --data-binary @sample.wav

# 4) Azure TTS
curl -X POST "https://<region>.tts.speech.microsoft.com/cognitiveservices/v1" \
  -H "Ocp-Apim-Subscription-Key: <key>" \
  -H "Content-Type: application/ssml+xml" \
  -H "X-Microsoft-OutputFormat: audio-24khz-48kbitrate-mono-mp3" \
  -d "<speak version='1.0' xml:lang='zh-HK'><voice name='zh-HK-HiuMaanNeural'>你好</voice></speak>" \
  --output hello.mp3
```

---

## 10. 待办（面试前）

- [ ] 把 `AZURE_SPEECH_KEY / REGION / ENDPOINT` 填进 `backend/.env`（不进 git）。
- [ ] 跑通 §9 的 4 条自检。
- [ ] 去 voicegallery 试听三音色，必要时改 `.env` 的 `TTS_VOICE_*`。
- [ ] 让 Cursor 按已给 prompt 实现 `asr_azure.py` / `tts_azure.py`，补 factory 分支、config 字段、`.env.example` 占位、MockTransport 测试。
- [ ] 全量 `pytest -q` 保持 244 绿。
