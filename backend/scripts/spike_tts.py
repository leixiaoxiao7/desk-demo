"""
Spike script for TTS provider testing.

测试内容：
1. 三种语言的音色配置
2. 输出格式和MIME类型
3. 延迟测量（首字节和总时长）
4. 多音字姓氏读音测试
5. 粤语夹英文单词测试
6. SSML读音标注支持

使用方法：
cd backend && source .venv/bin/activate && python -m scripts.spike_tts

输出：填写到docs/spike_results.md的TTS部分
"""

def main():
    print("=" * 60)
    print("TTS Spike Test")
    print("=" * 60)
    print("\nTODO: 在第4步完成后实现以下测试：")
    print("""
测试步骤：
1. 初始化TTS提供商（从app/config.py读取配置）
2. 配置三种语言的音色
3. 测试句子："今天是十二月九号星期三下午两点半"（粤语/普通话各20字）
            "It's Wednesday, ninth December at 2:30 pm"（英文约20字）
4. 多音字测试：
   - "曾家明醫生" （姓氏应读"增"）
   - "增家明醫生"  （对比替换后的读音）
   - "曾經"         （这个"曾"不能读成"增"）
5. 粤语夹英文："我想book個body check"
6. SSML支持：测试phoneme标签（如果服务商支持）
7. 延迟：首字节时间 / 总时间

输出格式（填入docs/spike_results.md）：
---
## TTS
- provider / voices: yue=<音色名> en=<音色名> zh=<音色名>
- output format / mime: <格式，例如audio/mpeg>
- latency first byte / total (20 chars): <ms> / <ms>
- 曾家明 read as: <听写>  增家明 read as: <听写>  曾經 read as: <听写>
- English word inside Cantonese: <评价，例如"可接受"或"不自然">
- SSML phoneme: yes/no
---

注意：人工听写"曾家明"三个测试，记录TTS实际读出的音
    """)

if __name__ == "__main__":
    main()
