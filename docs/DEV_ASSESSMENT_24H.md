# 24 小时开发评估 — VoiceDesk

**评估时间**：2026-12-05
**评估对象**：`voice-desk` 仓库 2026-12-04 23:09 → 2026-12-05 19:17 的开发产出
**面试日**：2026-12-07（周一）

---

## 结论

**产出维度 9/10，可信度维度 5/10。**

做了远超「24 小时 demo」该有的东西。但正因为超得太多，面试官第一反应会是「这是 AI 堆的」——目前手里能反驳这一点的证据还不够硬。

---

## 一、硬数据（实测）

| 项 | 数字 |
|---|---|
| 时间跨度 | 12-04 23:09 → 12-05 19:17，约 **20 小时** |
| 提交数 | 35 |
| 后端 | 74 个文件 / **15,556 行** |
| 测试 | 53 个文件 / **12,221 行** / 697 用例 |
| 前端 | 6,264 行 |
| 评测集 | 40 用例 / 13 类别 / mock 模式 100% |
| 文档 | 1.6 MB，`TECH_PLAN.md` **3,255 行** |

**测试实测结果**（2026-12-05 复跑）：

- `pytest tests/unit` → **637 passed，2.36s**
- `pytest tests/integration tests/providers` → **60 passed, 1 skipped，2.85s**

跑得快，说明测试里没有偷偷打真实网络，是干净的单测。

---

## 二、拿得出手的三件事

### 1. 分层不是摆设

`protocol / runtime / agent / voice / memory / rag / safety / eval / observability / providers` 十层各有实质内容，不是文件夹充数。`runtime` 下 session / turn / outbox / history / registry 分得清楚——这层抽象通常要写过一版烂代码才悟得出来。

### 2. 粤语深度是真正的差异化

- `voice/asr_lang.py` — zh-HK vs zh-CN 区分
- `domain/names.py` + Unihan — 姓氏读音对齐（曾 / 單 / 區）
- `voice/lexicon.py` — 替换词典
- `voice/splitter.py` — code-switch 切分

`spike_results.md` 里连「曾家明 → 增家明」「曾經 → céng jīng 不替换」这种边界都验了。**这是整个项目最像「真的在香港做过产品」的地方**，比 15,000 行代码更有说服力。

### 3. 在评测，不只是写功能

40 用例 / 13 类别 + `eval/attribute.py` 四层归因。

绝大多数 demo 到「能跑」就停。能说出「我这版 abstain 类 3/3」的人，和只会说「我做了个语音助手」的人，是两个价位。

---

## 三、会被刺穿的五处

### ① 全绿是 mock 的绿（最高风险）

`known_limits.md` 写 674 tests、40/40，但 `spike_results.md` 里明摆着留了 TODO：

- `real-speech verification: TODO(user)` — 只跑过 1 秒正弦波
- `code-switch quality: To be tested`
- `first event p50: ~768ms（single sample）`

**面试官问「你拿真粤语电话录音跑过吗」，目前答不上。**

### ② 三个新页面数字写死

Admin 大盘「今日通话 248 / 成功率 99.2%」是内置 demo 数据，接口不通就走 fallback。面试官点一下「近 7 天」没反应，前面二十分钟全白讲。

### ③ 根目录像工地

`处理结果.md`、`COMPLETION_REPORT.md`、`IMPLEMENTATION_PLAN.md`、`T06-T15_*`、`T17_*`、`T18_*`、`T19_*`、`T20_*` 十几份散在根目录；`.DS_Store` 和 `.obsidian/` 被 git 跟踪。

**他打开仓库第一眼看到的就是这个。** 15,000 行代码的分数会被这堆东西扣掉。

### ④ 20 小时 15,000 行，人的手速解释不了

不需要辩解。2026 年的正确答案是主动认：

> 我写了 3,255 行技术方案 + `CLAUDE.md` 铁律，AI 执行，我用 697 个测试和 40 个评测用例验收。

这是**编排能力**的证明，比「我手打 27,000 行」值钱。但前提是——他随手挑一个模块问为什么这么设计，你得答得出。**必问三题**：

1. 为什么选 LangGraph，而不是自己写状态机？
2. router 阈值为什么是这个数，怎么校准的？
3. soft memory 和 hard memory 的边界在哪？

### ⑤ 一个测试文件被删了没清理

`tests/integration/test_vad_auto_send.py` 在 git 里是 `D` 状态，磁盘上已不存在。跑全量 `pytest` 会受影响。演示当天如果 `pytest -q` 挂住，场面很难看。

---

## 四、到周一早上，性价比最高的三件事

| 优先级 | 动作 | 耗时 | 收益 |
|---|---|---|---|
| P0 | 录一段真粤语音频跑通全链路，把 ASR 文本 / TTS 音频 / trace 延迟摆出来 | 30 min | 可信度 5/10 → 8/10 |
| P0 | Admin 数字换成 `/api/staff/overview` 真数据，或明确标注「Demo Data」 | 20 min | 避免被抓假 |
| P1 | 根目录清理：`*_REPORT.md` / `*_SUMMARY.md` 移入 `docs/reports/`；`.DS_Store`、`.obsidian/` 加 `.gitignore` 并 `git rm --cached` | 10 min | 第一印象 |

第 3 件不花脑子，但直接影响第一印象。

---

## 五、一句话自评

> 架构和粤语细节是真的；真实音频链路和演示可信度是虚的。补上后者，这就是一份能进 HK 中高价位的 portfolio。