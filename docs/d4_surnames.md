# D4: Surname Resolution — Test Corpus and Implementation

**Task:** D4 (Documentation)  
**Date:** 2026-12-05  
**Scope:** Name resolution system test coverage and data sources

---

## 1. COMMON_SURNAMES Constant

**Location:** `backend/app/domain/names.py:16`

```python
COMMON_SURNAMES = (
    "陳陈張张李王劉刘楊杨黃黄吳吴趙赵周徐孫孙馬马朱胡郭林何高梁鄭郑羅罗宋謝谢唐韓韩曹許许"
    "鄧邓蕭萧馮冯曾程蔡彭潘袁於于董余蘇苏葉叶魏呂吕蔣蒋田杜丁沈姜范江傅鍾钟盧卢汪戴崔任"
    "陸陆廖姚方金邱秋夏譚谭韋韦賈贾鄒邹石熊孟秦閻阎薛侯雷白龍龙段郝孔邵史毛常萬万顧顾賴赖"
    "武康賀贺嚴严尹錢钱施牛洪龔龚區区麥麦冼岑温植甘歐欧區区"
)
```

**Coverage:** Includes Traditional and Simplified pairs, plus Hong Kong common surnames (區, 麥, 冼, 歐, etc.)

---

## 2. Surname Splits Database

**Location:** `backend/data/surname_splits.json`  
**Entry count:** 76 entries

**Purpose:** Maps spoken explanations (e.g., "弓长张") to target characters for name disambiguation.

---

## 3. The 20-Name Test Corpus

**Source:** `backend/tests/unit/test_names.py` (specification table from §9.4)

| # | Heard Name | Spelling Explanation | Reading Explanation | Expected Resolution | Note |
|---|------------|---------------------|---------------------|---------------------|------|
| 1 | 雷萧萧 | 雷電嘅雷，瀟灑嘅瀟 | — | 雷瀟瀟 | Full explanation, changed |
| 2 | 雷萧萧 | 瀟灑嘅瀟 | — | 雷瀟瀟 | Surname rule applied |
| 3 | 雷萧萧 | 雷電嘅雷，瀟灑嘅瀟，蕭何嘅蕭 | — | ❌ NAME_SPELLING_UNCLEAR | Too many hints |
| 4 | 章伟 | 弓长张 | — | 张伟 | Split table lookup |
| 5 | 张伟 | 弓长张，伟大的伟 | — | 张伟 | No change needed |
| 6 | 李小明 | 木子李，小朋友嘅小，明天嘅明 | — | 李小明 | Full name explanation |
| 7 | 曾美華 | 曾經嘅曾 | 做姓讀增 | 曾美華 + reading_aliases={'曾': '增'} | Reading alias captured |
| 8 | 曾美華 | — | 做姓读 zēng | ❌ NAME_SPELLING_UNCLEAR | Reading without homophone |
| 9 | 陳大文 | — | — | 陳大文 | No explanation, methods=['heard'] |
| 10 | 歐陽小美 | — | — | 歐陽小美 | Compound surname |
| 11 | 王小姐 | 三橫王 | — | 王 | Title removed |
| 12 | Kerry | — | — | Kerry | English, no change |
| 13 | Kerry | K, E, double L, Y | — | Kelly | English letter correction |
| 14 | Kerry Chan | K, E, double L, Y | — | Kelly Chan | English full name correction |
| 15 | Kelly | K for kilo, E, L, L, Y | — | Kelly | NATO alphabet |
| 16 | 雷瀟瀟瀟瀟瀟瀟 | — | — | ❌ NAME_INVALID | Name too long (>6 chars) |
| 17 | 张美华 | 美麗嘅美 | 张讀章 | 张美华 + reading_aliases={'张': '章'} | Homophone for different char |
| 18 | 陈小明 | 耳東陳，小朋友嘅小 | — | 陳小明 | Mixed Trad/Simp input |
| 19 | 李小明 | 明天嘅明，木子李，小朋友嘅小 | — | 李小明 | Explanation order shuffled |
| 20 | 陳大文醫生 | 耳東陳 | — | 陳大文 | Doctor title removed |

**Additional boundary tests (not shown in table):**
- Mr/Mrs/Miss title removal (English)
- Single character names
- "pronounced like" reading pattern
- Letter spelling without existing name_en
- NATO alphabet mixed with regular letters

---

## 4. Resolution Methods

The `resolve_name()` function uses these methods in cascading order:

1. **heard** — Accept heard name as-is (no explanation)
2. **word_hint** — Match spoken word hints (e.g., "木子李", "耳東陳")
3. **split_table** — Lookup in `surname_splits.json` (e.g., "弓长张" → 张)
4. **letters** — English letter spelling (e.g., "K, E, double L, Y" → Kelly)
5. **reading** — Cantonese/Mandarin reading alias (e.g., "做姓讀增")
6. **surname_rule** — Infer first character from common surname, apply hint to given name

---

## 5. Error Codes

| Code | Trigger | Hint |
|------|---------|------|
| `NAME_SPELLING_UNCLEAR` | Too many hints, or reading without homophone | `ask_each_char` or `ask_homophone` |
| `NAME_INVALID` | Name >6 characters | — |

---

## 6. Implementation Status

✅ **Complete:**
- All 20 specification cases pass
- 76-entry split table loaded from JSON
- NATO alphabet support
- Traditional/Simplified cross-matching
- Reading alias capture

⚠️ **Known Limits:**
- No automatic Unihan pronunciation lookup (requires ENABLE_UNIHAN flag, P1)
- No phonetic similarity scoring beyond exact word hint match

---

**Test command:**
```bash
cd backend && .venv/bin/pytest tests/unit/test_names.py -v
```

**Files:**
- Implementation: `backend/app/domain/names.py`
- Tests: `backend/tests/unit/test_names.py`
- Data: `backend/data/surname_splits.json`
