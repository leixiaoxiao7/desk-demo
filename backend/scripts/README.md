# Spike Scripts

这个目录包含用于测试和选择第三方服务商的spike脚本。

## 执行顺序（见docs/DEV_STEPS.md第7步）

按以下顺序运行spike脚本，每个脚本会输出需要填入`docs/spike_results.md`的内容：

### 准备工作（15分钟）
1. 注册并获取服务商key
2. 在`backend/.env`中配置key（见`.env.example`）

### Spike脚本（总计约3小时）

#### 1. spike_asr.py（40分钟）
测试ASR服务商的语音识别能力。

**前置条件：**
- 录制8个WAV文件到`backend/scripts/spike_audio/`：
  - yue_name.wav：粤语名字
  - en_name.wav：英文名字
  - zh_name.wav：普通话名字
  - yue_number.wav：粤语号码
  - en_number.wav：英文号码
  - zh_number.wav：普通话号码
  - mix1.wav：中英混说句子1
  - mix2.wav：中英混说句子2

**运行：**
```bash
cd backend
source .venv/bin/activate
python -m scripts.spike_asr
```

#### 2. spike_tts.py（30分钟）
测试TTS服务商的语音合成能力，特别是多音字姓氏。

```bash
python -m scripts.spike_tts
```

#### 3. spike_llm.py（30分钟）
测试运行时LLM的流式输出、工具调用和书面粤语质量。

```bash
python -m scripts.spike_llm
```

#### 4. spike_embed.py（15分钟）
测试embedding模型的跨语言语义相似度。

```bash
python -m scripts.spike_embed
```

#### 5. spike_graph.py（30分钟）
测试LangGraph的集成、取消传播和开销。

```bash
python -m scripts.spike_graph
```

#### 6. spike_mem0.py（40分钟）
测试Mem0的写入、检索、隔离和延迟。

**前置条件：**
- 需要先实现`app/memory/privacy.py`的filter函数

```bash
python -m scripts.spike_mem0
```

### 决策（见docs/spike_results.md）

根据spike结果，你需要在`spike_results.md`中填写：

1. **USE_LANGGRAPH**：
   - true：如果取消传播OK且开销<100ms
   - false：使用备用执行器（`app/agent/runner.py`）

2. **MEMORY_BACKEND**：
   - mem0：如果隔离OK且延迟<500ms
   - local：使用`app/memory/local_adapter.py`

3. **粤语语音支持**：
   - 如果ASR粤语识别质量差：改用粤语文字输入+粤语TTS
   - 否则：支持粤语语音输入

## spike_audio目录

录音要求：
- 格式：WAV, 16kHz, 单声道, PCM16
- Mac录音：QuickTime Player → 文件 → 新建音频录制
- 转换格式：
  ```bash
  afconvert -f WAVE -d LEI16@16000 -c 1 input.m4a output.wav
  ```

## 双视角验收脚本（shell）

从仓库根目录运行（路径自洽，可在任意 cwd 下执行）：

```bash
./backend/scripts/test_dual_view.sh
./backend/scripts/test_dual_view_audio.sh   # 含音频模块与 grep 检查
```

## 注意事项

1. **不要提交录音文件**：已在`.gitignore`中排除`spike_audio/`
2. **不要提交.env**：密钥只保存在本地
3. **填写spike_results.md后再继续**：所有【待定】项都依赖spike结果
4. **时间盒**：每个spike有时间上限，超时就记录问题并继续
5. **失败不是终点**：spike不通过时有备用方案（见DEV_STEPS.md第7步）
