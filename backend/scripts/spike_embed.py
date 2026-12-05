"""
Spike script for embedding model testing.

测试内容：
1. Embedding模型配置
2. 跨语言语义相似度测试

使用方法：
cd backend && source .venv/bin/activate && python -m scripts.spike_embed

输出：填写到docs/spike_results.md的Embedding部分
"""

def main():
    print("=" * 60)
    print("Embedding Spike Test")
    print("=" * 60)
    print("\nTODO: 实现以下测试：")
    print("""
测试步骤：
1. 选择embedding模型候选：
   - OpenAI text-embedding-3-small
   - Cohere embed-multilingual-v3.0
   - Voyage AI voyage-multilingual-2
   - 或其他支持中文的模型

2. 准备测试句子（20句，繁简英混合）：
   繁体（粤语风格）：
   - "診所星期六開唔開？"
   - "我想約陳醫生"
   - "預約咗星期三下晝兩點半"

   简体（普通话）：
   - "诊所星期六开不开？"
   - "我想约陈医生"
   - "预约了星期三下午两点半"

   英文：
   - "Is the clinic open on Saturday?"
   - "I want to book Dr Chan"
   - "Booked for Wednesday 2:30 pm"

   skill名字（路由用）：
   - "clinic hours and contact"
   - "booking appointments"
   - "manage existing appointments"

3. 计算向量并测试相似度：
   import numpy as np

   def cosine(a, b):
       return np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b))

   测试对：
   - 繁体问句 vs 简体问句（应该高相似度）
   - 粤语问句 vs 英文问句（应该高相似度）
   - 用户句子 vs skill描述（路由相关性）
   - 不相关句子对（应该低相似度）

4. 记录模型信息：
   - 模型名称
   - 维度（例如1536、768）
   - 是否L2归一化

输出格式（填入docs/spike_results.md）：
---
## Embedding
- model / dim: <模型名> / <维度>
- cross-lingual check:
    yue-zh similarity: <分数>
    yue-en similarity: <分数>
    unrelated: <分数>
    comment: <"跨语言效果良好"或"简体繁体效果好，英文较弱">
---

选择标准：
- 跨语言相似度 >0.7 （相关句子）
- 不相关句子 <0.5
- 维度不要太大（<2048），否则向量库占空间
    """)

if __name__ == "__main__":
    main()
