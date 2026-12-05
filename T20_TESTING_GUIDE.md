# Real Mode Testing Guide

## Setup Steps

### 1. Configure backend/.env

Add these lines (keep existing mock settings commented as backup):

```bash
# Switch to real mode
PROVIDER_MODE=real

# Azure Speech (for ASR + TTS)
ASR_PROVIDER=azure
TTS_PROVIDER=azure
AZURE_SPEECH_KEY=your_azure_key_here
AZURE_SPEECH_REGION=eastasia
AZURE_SPEECH_ENDPOINT=
TTS_VOICE_YUE=zh-HK-HiuMaanNeural
TTS_VOICE_EN=en-HK-YanNeural
TTS_VOICE_ZH=zh-CN-XiaoxiaoNeural

# DeepSeek LLM
LLM_PROVIDER=deepseek
DEEPSEEK_API_KEY=your_deepseek_key_here
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_MODEL=deepseek-flash

# Ollama Embeddings (local)
EMBED_PROVIDER=ollama
OLLAMA_HOST=http://localhost:11434
EMBED_MODEL=bge-m3
```

### 2. Start Ollama

```bash
# Terminal 1: Start Ollama server
ollama serve

# Terminal 2: Pull embedding model
ollama pull bge-m3
```

Verify it's running:
```bash
curl http://localhost:11434/api/tags
# Should return JSON with model list
```

### 3. Run Smoke Tests

```bash
cd backend
source .venv/bin/activate  # or: source ../.venv/bin/activate if already in backend/

# Test all providers
python -m scripts.smoke_real --only all

# Or test individually
python -m scripts.smoke_real --only asr --wav path/to/audio.wav
python -m scripts.smoke_real --only tts
python -m scripts.smoke_real --only llm
python -m scripts.smoke_real --only embed
```

### 4. Expected Output Example

```
======================================================================
SMOKE TEST — Real Providers
======================================================================
Testing: asr, embed, llm, tts

[WAV] No --wav provided; generating 1s test tone...
[WAV] Generated 44144 bytes

[ASR] Creating provider...
[ASR] Provider: azure_asr
[ASR] Supports auto language: False
[ASR] Supports hints: False
[ASR] Transcribing 44144 bytes (lang=yue)...
[ASR] ✓ provider_ms=823, total_ms=845
[ASR] text: '' (confidence=None)

[TTS] Creating provider...
[TTS] Provider: azure_tts, mime: audio/mpeg
[TTS] Synthesizing: '你好，我係示範醫療集團嘅語音助手。' (lang=yue)...
[TTS] ✓ total_ms=1234, bytes=12345
[TTS] Audio saved to: /tmp/tmpXXXXXX.mp3

[LLM] Creating provider...
[LLM] Provider: deepseek
[LLM] Streaming with 2 messages...
[LLM] ✓ first_event_ms=456, total_ms=789
[LLM] response: '你好'

[EMBED] Creating provider...
[EMBED] Provider: ollama, dim: 1024
[EMBED] Embedding 3 texts...
[EMBED] ✓ latency_ms=67
[EMBED] shape: (3, 1024), dtype: float32

======================================================================
SUMMARY
======================================================================
[ASR]   ✓ provider_ms=823
        text=''
[TTS]   ✓ first_byte_ms=1234, total_ms=1234
        saved to: /tmp/tmpXXXXXX.mp3
[LLM]   ✓ first_event_ms=456
        response='你好'
[EMBED] ✓ latency_ms=67, dim=1024

✅ All tests passed
```

### 5. Fill docs/spike_results.md

Take the latency values from SUMMARY and update:

- **ASR latency ms** (line 11): provider_ms value
- **TTS latency first byte / total** (line 21): first_byte_ms / total_ms values
- **LLM first event p50** (line 32): first_event_ms value
- **Embedding latency** (line 40): latency_ms value

### 6. Listen to TTS Output

```bash
# macOS
afplay /tmp/tmpXXXXXX.mp3

# Linux
mpg123 /tmp/tmpXXXXXX.mp3

# Or open in any audio player
```

Verify it says: "你好，我係示範醫療集團嘅語音助手。" in Cantonese.

## Troubleshooting

### Error: "ASR_PROVIDER not configured"
→ Set `ASR_PROVIDER=azure` in .env

### Error: "AZURE_SPEECH_KEY / AZURE_SPEECH_REGION 未配置"
→ Set real Azure Speech key and region in .env

### Error: "Azure Speech key/region 不匹配"
→ Verify key matches the region (eastasia, etc.)

### Error: "Cannot reach Ollama at http://localhost:11434. Run `ollama serve` and `ollama pull bge-m3`"
→ Start Ollama server in separate terminal

### Error: "Ollama model not found. Run `ollama pull bge-m3`"
→ Run: `ollama pull bge-m3`

### Error: "DEEPSEEK_API_KEY is not set"
→ Set real DeepSeek API key in .env

### Error: "LLM request failed (401)"
→ DeepSeek key is invalid; get new one from https://platform.deepseek.com

## Edge Cases to Test

### Azure en-HK Fallback
If your Azure resource rejects en-HK:
```bash
# Edit asr_azure.py temporarily:
# Change line 20: EN_LOCALE = "en-HK" → EN_LOCALE = "en-HK"  # keep as-is
# Then test with English WAV
python -m scripts.smoke_real --only asr --wav english_audio.wav
# Should see fallback to en-US in logs if en-HK rejected
```

### Ollama Not Running
```bash
# Stop Ollama
killall ollama

# Run test
python -m scripts.smoke_real --only embed
# Should see clear error: "Cannot reach Ollama..."
```

### Ollama Model Missing
```bash
ollama rm bge-m3
python -m scripts.smoke_real --only embed
# Should see: "Ollama model not found. Run `ollama pull bge-m3`"
```

## Switch Back to Mock Mode

After testing, to continue development in mock mode:

```bash
# Edit backend/.env
PROVIDER_MODE=mock

# Verify
python -m pytest tests/unit/ -q
# Should see: 545 passed
```
