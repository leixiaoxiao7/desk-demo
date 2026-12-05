"""
Spike script for ASR provider testing.

测试内容：
1. 语言代码（yue, en, zh）
2. 自动语言识别能力
3. 短语提示（phrase hints）支持
4. 置信度（confidence）返回
5. 延迟测量
6. 中英混说质量

使用方法：
1. 录制音频到 backend/scripts/spike_audio/：
   - yue_name.wav：粤语名字（例如"我叫曾美華"）
   - en_name.wav：英文名字
   - zh_name.wav：普通话名字
   - yue_number.wav：粤语号码
   - en_number.wav：英文号码
   - zh_number.wav：普通话号码
   - mix1.wav：中英混说句子1
   - mix2.wav：中英混说句子2

2. 确保backend/.env已配置ASR服务商key

3. 运行：
   cd backend
   source .venv/bin/activate
   python -m scripts.spike_asr

输出：填写到docs/spike_results.md的ASR部分
"""

import os
import time
from pathlib import Path

# TODO: 等第4步（选服务商）完成后，根据实际选择的ASR服务商导入
# 例如：from app.providers.deepgram_adapter import DeepgramASR
# 或：from app.providers.openai_whisper import OpenAIWhisperASR
# 当前先用占位注释

def main():
    print("=" * 60)
    print("ASR Spike Test")
    print("=" * 60)

    audio_dir = Path(__file__).parent / "spike_audio"
    if not audio_dir.exists():
        print(f"错误：音频目录不存在：{audio_dir}")
        print("请先录制音频到backend/scripts/spike_audio/")
        return

    # 检查必需的音频文件
    required_files = [
        "yue_name.wav", "en_name.wav", "zh_name.wav",
        "yue_number.wav", "en_number.wav", "zh_number.wav",
        "mix1.wav", "mix2.wav"
    ]

    missing = [f for f in required_files if not (audio_dir / f).exists()]
    if missing:
        print(f"缺少音频文件：{', '.join(missing)}")
        print(f"请录制这些文件到 {audio_dir}/")
        return

    print("\n所有音频文件已就绪。")
    print("\n" + "=" * 60)
    print("TODO: 在第4步完成后实现以下测试：")
    print("=" * 60)
    print("""
测试步骤：
1. 初始化ASR提供商（从app/config.py读取配置）
2. 测试语言代码映射（yue/en/zh → 服务商的代码）
3. 测试自动语言识别：
   - 对每个文件不指定语言
   - 记录服务商返回的语言
4. 测试短语提示（如果支持）：
   - 提示词："曾美華", "Dr Wong", "六二三四五六七八"
   - 对比有无提示词的转写差异
5. 测试置信度（如果返回）
6. 测试延迟：
   - 记录每个文件的处理时间（ms）
7. 测试中英混说质量

输出格式（填入docs/spike_results.md）：
---
## ASR
- provider / model: <服务商名称> / <模型名>
- language codes: yue=<代码> en=<代码> zh=<代码>
- auto language ID: yes/no; candidates: [yue, en, zh]
- hints: yes/no; limit: <上限数量>
- confidence: yes/no
- latency ms (6 clips): <平均值>
- code-switch quality: <对mix1和mix2的评价>
- limits: <记录的限制，例如"粤语里的英文单词识别较差">
---
    """)

    print("\n提示：spike结果需要手动填写到docs/spike_results.md")
    print("      填写完成后继续第7步")

if __name__ == "__main__":
    main()
