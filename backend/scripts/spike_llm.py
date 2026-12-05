"""
Spike script for runtime LLM testing.

测试内容：
1. 流式输出 + 工具调用
2. 书面粤语质量
3. 首个事件延迟（测5次取中位数）
4. 工具参数JSON格式
5. complete_json能力（路由兜底用）

使用方法：
cd backend && source .venv/bin/activate && python -m scripts.spike_llm

输出：填写到docs/spike_results.md的LLM部分
"""

def main():
    print("=" * 60)
    print("LLM Spike Test")
    print("=" * 60)
    print("\nTODO: 在第4步完成后实现以下测试：")
    print("""
测试步骤：
1. 初始化LLM提供商（从app/config.py读取配置）

2. 流式 + 工具调用测试：
   系统：你是香港诊所的前台助手
   工具：find_slots(doctor, date), book(doctor, time, name)
   用户："我想約陳醫生星期三下午"
   期望：调用find_slots，返回书面粤语回答

3. 书面粤语质量（1-5分）：
   提示要求用书面粤语（嘅、咗、喺）
   检查生成的句子，评分：
   1 = 只会普通话书面语
   3 = 混合，有粤语词
   5 = 地道书面粤语
   记录示例句子

4. 首个事件延迟：
   简单问题"你好"，测5次，记录首个token时间（ms）
   取p50（中位数）

5. 工具参数JSON：
   检查返回的arguments是否是合法JSON
   是否需要额外解析

6. complete_json测试：
   提示："分类这句话：'我想約醫生'"
   schema: {"category": "booking" | "faq" | "other"}
   温度0，测试3次一致性

输出格式（填入docs/spike_results.md）：
---
## LLM (runtime)
- provider / model: <服务商> / <模型名>
- streaming + tools OK: yes/no
- first event p50 of 5 (ms): <中位数>
- written Cantonese (1–5) + example: <分数> / "<示例句子>"
- router model: <如果用更便宜的模型做路由兜底，填这里；否则写"same">
---

另外测试候选：Claude Opus 5.5, Sonnet 5.5, GPT-4o, Gemini 1.5 Pro
选择标准：粤语质量 > 延迟 < 成本
    """)

if __name__ == "__main__":
    main()
