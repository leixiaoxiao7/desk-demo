"""
Spike script for Mem0 integration testing.

测试内容：
1. Mem0配置（LLM + embedder + 本地向量库）
2. 写入延迟
3. 检索延迟
4. 返回格式
5. 用户隔离
6. list和delete功能

使用方法：
cd backend && source .venv/bin/activate && python -m scripts.spike_mem0

输出：填写到docs/spike_results.md的Mem0部分
"""

def main():
    print("=" * 60)
    print("Mem0 Spike Test")
    print("=" * 60)
    print("\nTODO: 实现以下测试：")
    print("""
测试步骤：
1. 安装Mem0：pip install mem0ai

2. 配置Mem0：
   from mem0 import Memory

   config = {
       "llm": {
           "provider": "<spike_llm选定的服务商>",
           "model": "<更便宜的模型，例如sonnet或gpt-4o-mini>"
       },
       "embedder": {
           "provider": "<spike_embed选定的服务商>",
           "model": "<embedding模型>"
       },
       "vector_store": {
           "provider": "qdrant",  # 或chroma
           "config": {
               "path": "backend/data/mem0_spike"
           }
       }
   }

   memory = Memory.from_config(config)

3. 写入测试（用户A）：
   记录写入前先过privacy.filter：
   - 轮1：user="我鍾意朝早嘅時段", assistant="好的"
   - 轮2：user="通常去沙田分店", assistant="明白"
   - 轮3：user="我發燒食緊藥", assistant="..." → 过滤后不写入

   每次add()记录延迟（ms）

4. 写入测试（用户B）：
   - 轮1：user="我prefer afternoon", assistant="noted"

5. 检索测试（用户A）：
   query="我平時去邊間分店"，测10次，记录延迟
   期望：返回"沙田分店"相关

6. 隔离测试：
   用户A检索"afternoon" → 应该没有结果（属于用户B）
   用户B检索"沙田" → 应该没有结果（属于用户A）

7. list和delete：
   list(user_id="A") → 应返回2条（轮3被过滤）
   delete(memory_id=<A的第一条>) → 再list只剩1条

8. 记录方法名和返回格式：
   - add()返回什么？list[dict]？{"results": [...]}？
   - search()返回什么？
   - 记录结果里的字段名（id、text、score等）

输出格式（填入docs/spike_results.md）：
---
## Mem0
- version / class: <版本号> / Memory
- vector store: <qdrant或chroma> (local)
- add ms / search ms: <平均> / <平均>
- return format: <描述结构，例如"list[dict], 每条有id/text/score">
- isolation OK: yes/no
- decision: MEMORY_BACKEND=mem0/local
---

决策标准：
- 如果隔离测试失败 → MEMORY_BACKEND=local
- 如果add或search >500ms → MEMORY_BACKEND=local
- 否则 → MEMORY_BACKEND=mem0

注意：privacy.filter要先实现（见TECH_PLAN §8.4）
    """)

if __name__ == "__main__":
    main()
