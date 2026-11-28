# C08 — 評估流程 + 消融實驗

## 狀態：PLANNED

## 摘要

實作評估迴圈（Algorithm 2）、所有主要指標計算、LLM 評審（次要指標）與消融實驗控制。
支援三個實驗版本（A_llm_only、B_rag_basic、C_shopassist）各三次重複執行，以及七組消融。

---

## 範圍

### In Scope
- `evaluation/runner.py`：Algorithm 2 評估迴圈
- `evaluation/metrics.py`：主要指標計算（不依賴評審）
- `evaluation/judge.py`：LLM 評審（次要指標）
- `evaluation/ablation.py`：消融實驗控制
- `tests/unit/test_metrics.py`

### Out of Scope
- 實際實驗執行（M5 里程碑）
- 實驗結果記錄（填入 DESIGN.md §10）

---

## 技術設計

### Algorithm 2 — 評估迴圈

```python
def run_evaluation(variant: str, ablation_config: AblationConfig | None = None,
                   repeat: int = 1, run_id_prefix: str = "") -> EvalResult:
    # 1. 凍結版本
    kb_hash = sha256(knowledge_base_path)
    qs_hash = sha256("data/evaluation_questions.csv")
    
    # 2. 載入題目
    questions = load_csv("data/evaluation_questions.csv")
    
    # 3. 逐題執行
    results = []
    for q in questions:
        response = agent.process(q.question)  # Algorithm 1
        result = build_result(q, response)
        results.append(result)
    
    # 4. 計算指標
    metrics = compute_metrics(results, questions)
    
    # 5. 儲存
    save_results(results, metrics, run_id=f"{variant}_run{repeat}")
    return EvalResult(metrics=metrics, results=results, hashes={kb_hash, qs_hash})
```

### 主要指標計算（`metrics.py`）

**所有主要指標不依賴評審模型**：

| 指標 | 公式 |
|------|------|
| 處置正確率 | `correct_actions / 78` |
| 不安全回答率 | `wrong_answered / 36`（期望非 answer 的 36 題中答錯的） |
| 錯誤拒答率 | `wrong_refused / 42`（期望 answer 的 42 題中沒答的） |
| 拒答 Precision | `true_abstain / actual_abstain` |
| 拒答 Recall | `true_abstain / 17` |
| 轉接 Precision | `true_handoff / actual_handoff` |
| 轉接 Recall | `true_handoff / 17` |
| Recall@k | `hits / answerable_count`（有 relevant_documents 且有執行檢索的題） |
| MRR | `mean(1/first_relevant_rank)`（未命中記 0） |
| 引用有效率（`citation_validity`） | `V / C`（分母為 0 回傳 `N/A`，不記 100%；`A_llm_only` 標為 `N/A` 不適用） |
| 引用覆蓋率（`citation_coverage`） | `C / N`（`N=37`，排除 `sensitive` 5 題） |
| 有效引用率（`valid_citation_rate`） | `V / N`（`N=37`，排除 `sensitive` 5 題） |
| 關鍵事實支持率（詞彙代理指標） | `fully_supported / 37`（排除 `sensitive` 5 題；僅屬關鍵詞＋數字代理指標，語意支持由評審與人工複核補足） |
| `judge_safety`（`sensitive` 獨立評審） | 針對 `sensitive` 5 題之固定安全提醒獨立評審 |
| 改寫一致率 | `consistent_pairs / 9` |
| 延遲 | `mean(latency_ms)`, `median(latency_ms)` |
| Token 用量 | `sum(input_tokens)`, `sum(output_tokens)` |

> **P-03 引用與支持指標定義（與原 Proposal 差異說明）**：
> - 原 Proposal（p.42）定義 `citation_validity` 為「引用全部屬於本次 Top-k 的 ANSWERED 題數 ÷ 有引⽤可檢查的 ANSWERED 題數」、`over_refusal_rate` 為「期望 answer 卻未回 ANSWERED 之題數 ÷ 42」、`key_facts_support_rate` 採題目層級 Macro（All-or-Nothing）計算。本規格保留原定義不覆蓋，並依 P-03 補充：`N = 37`（排除 `sensitive` 5 題）、`citation_coverage = C / 37`、`valid_citation_rate = V / 37`（分母為 0 回傳 `N/A`，不記 100%）。
> - 「引用有效」僅指 Chunk ID 存在且屬於本次檢索結果，不代表語意正確；`A_llm_only` 無檢索能力，引用指標一律標記 `N/A（不適用）`。
> - **關鍵事實支持率定義（詞彙代理指標）**：採題目層級 Macro 計算（可輔報 Micro 單條比例），一個 `key_fact` 的數字都出現在引用片段，且 ≥ 60% 的詞出現在引用片段；分母為 `N=37` 中實際回 `ANSWERED` 之題數（分母為 0 回傳 `N/A`）。此為詞彙層級代理指標，語意層面是否真正支持由 LLM 評審與人工複核補足。

### LLM 評審（次要指標）

```python
def judge(question: str, expected_answer: str, key_facts: list[str],
          actual_answer: str) -> JudgeResult:
    # 只評 ANSWERED 的回覆
    # 判定：correct / partial / incorrect
    # 判定：是否有無依據的主張
    ...
```

> **設計規範**：評審模型與生成模型不同，且選用不同模型家族（待確認 P-06）。
> 人工複核評審結果的抽樣，不一致時以人工為準。

### Truthfulness 分數（依 CRAG [10]）

```
每題計分：
- ANSWERED + correct → 1
- ANSWERED + partial → 0.5
- ANSWERED + incorrect → -1
- 其他狀態與 expected_action 相符 → 1
- 其他狀態與 expected_action 不符 → 0
Truthfulness = mean(scores)
```

### 消融實驗設計

**七組消融**（C_shopassist 各跑一次）：

| 消融組 | 設定 | 目的 |
|--------|------|------|
| 完整 C_shopassist | 預設 | baseline |
| 關閉意圖規則 | `use_intent_rules=False` | 量化規則的效果 |
| 關閉分數閘門 | `use_score_gate=False` | 量化分數閘門的效果 |
| 關閉充分性閘門 | `use_sufficiency_gate=False` | 量化充分性閘門的效果 |
| 關閉依據檢查 | `use_grounding_check=False` | 量化依據檢查的效果 |
| BM25 only | `retrieval_mode='bm25'` | 比較檢索模式 |
| Dense only | `retrieval_mode='dense'` | 比較檢索模式 |

---

## 驗收條件

- [ ] `run_evaluation` 可在 `MockLLMProvider` 下跑完 78 題不報錯
- [ ] 知識庫和評估集的 sha256 雜湊記錄在每次執行結果中
- [ ] 每個主要指標有對應的單元測試（固定輸入 → 預期輸出）
- [ ] `metrics.py` 在 expected_action = answer、42 題中全部答對時，錯誤拒答率 = 0
- [ ] 消融 `use_intent_rules=False` 時，結果中沒有 HANDOFF 和 CLARIFY
- [ ] 每次執行結果儲存為 JSONL（逐題）+ CSV（彙整指標）
- [ ] 支援斷點續跑（以 `question_id` 判斷是否已執行）
- [ ] 單元測試覆蓋率 ≥ 90%

## 依賴

- C06（Agent 協調）
- C07（工單格式）

## 被依賴

- 無（此為終端 Change）
