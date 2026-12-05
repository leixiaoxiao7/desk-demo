"""
Spike script for LangGraph integration testing.

测试内容：
1. 节点内流式LLM调用
2. 图执行开销
3. 任务取消传播
4. 运行时对象传递（config["configurable"]）

使用方法：
cd backend && source .venv/bin/activate && python -m scripts.spike_graph

输出：填写到docs/spike_results.md的LangGraph部分
"""

def main():
    print("=" * 60)
    print("LangGraph Spike Test")
    print("=" * 60)
    print("\nTODO: 实现以下测试：")
    print("""
测试步骤：
1. 安装LangGraph：pip install langgraph

2. 构建简单图：
   from langgraph.graph import StateGraph

   两个节点：
   - node_a: 流式调用LLM，打印增量
   - node_b: 收到state后返回

3. 测试config["configurable"]传递：
   class FakeTurn: pass
   turn = FakeTurn()
   config = {"configurable": {"turn": turn}}

   在节点内：
   def node_a(state, config):
       t = config["configurable"]["turn"]
       assert t is turn

4. 测试开销：
   - 直接调用节点函数20次：记录总时间
   - 通过graph.ainvoke()调用20次：记录总时间
   - 计算每轮开销：(图时间 - 直接时间) / 20

5. 测试取消：
   async def test_cancel():
       task = asyncio.create_task(graph.ainvoke(...))
       await asyncio.sleep(0.5)
       task.cancel()
       try:
           await task
       except asyncio.CancelledError:
           print("✓ CancelledError传播")

   在节点内的LLM流式调用应该被关闭

6. 确认LangGraph版本：
   import langgraph
   print(langgraph.__version__)

输出格式（填入docs/spike_results.md）：
---
## LangGraph
- version: <版本号>
- runtime objects via: configurable | context_schema
- overhead per turn (ms): <平均开销>
- cancel closes LLM stream: yes/no
- decision: USE_LANGGRAPH=true/false
---

决策标准：
- 如果取消不能关闭LLM流 → USE_LANGGRAPH=false
- 如果每轮开销 >100ms → USE_LANGGRAPH=false
- 否则 → USE_LANGGRAPH=true
    """)

if __name__ == "__main__":
    main()
