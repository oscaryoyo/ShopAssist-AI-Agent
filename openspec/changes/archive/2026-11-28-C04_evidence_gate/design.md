# C04 Design — Evidence Gate（分數閘門 + 充分性閘門）

## 1. 模組邊界與設計原則

- **模組路徑**：`src/evidence_gate.py`
- **架構定位**：Proposal §5 模組 ⑤（Analytics Engine），為純函式（deterministic、無狀態、低耦合）。
- **與 C03 介面**：消費 `HybridRetriever.retrieve()` 回傳字典中的 `dense_top`（`float | None`）、`coverage`（`float`）、`bm25_hits`（`int`）。`dense_top` 為原始 cosine similarity，數學範圍 `[-1.0, 1.0]`，不使用 RRF 分數替代。
- **與 C05 介面**：`sufficiency_gate(meta)` 僅接收已解析的 `dict | None`，不負責呼叫 LLM 或解析 `<<ANSWER_META>>` 字串（由 C05 實作）。

## 2. 介面定義

```python
DEFAULT_TAU_HIGH: float = 0.60
DEFAULT_TAU_LOW: float = 0.55
DEFAULT_TAU_COV: float = 0.40

def score_gate(
    dense_top: float | None,
    coverage: float,
    bm25_hits: int,
    tau_high: float = DEFAULT_TAU_HIGH,
    tau_low: float = DEFAULT_TAU_LOW,
    tau_cov: float = DEFAULT_TAU_COV,
) -> bool:
    ...

def sufficiency_gate(meta: dict | None) -> bool:
    ...
```

### 參數不變條件
- `tau_low <= tau_high`（若於掃描或外部呼叫違反此條件，應明確排除或驗證）。
- `sufficiency_gate` 使用 `meta.get("can_answer") is True`，避免 Python 中 `1 == True` 或非空字串被誤判為通過。

## 3. 門檻校準 MVP（P-01）

- **資料來源**：僅限 `data/dev_questions.csv`（25 題），嚴禁讀取 `data/evaluation_questions.csv`。
- **檢索快取策略**：對 `dev_questions.csv` 每題僅呼叫一次 `HybridRetriever.retrieve(..., mode="hybrid", k=5)`，快取 `dense_top`、`coverage`、`bm25_hits` 至記憶體或 JSON 快取檔，重複使用快取訊號掃描門檻，避免重複執行 Embedding 推論。
- **掃描範圍與步長**：
  - `tau_high` ∈ `[0.30, 0.90]`（步長 `0.05`）
  - `tau_low` ∈ `[0.30, 0.90]`（步長 `0.05`，且僅保留 `tau_low <= tau_high`）
  - `tau_cov` ∈ `[0.10, 0.80]`（步長 `0.05`）
- **初步閘門層級指標（Preliminary Gate-Level Metrics）**：
  因 C05（LLM 生成與 Metadata 解析）與 C06（意圖路由整合）尚未實作，C04 僅針對 `score_gate` 目標題目計算初步指標：
  - **正例（應通過 `score_gate`）**：`expected_action == "answer"` 的題目（D001–D013，共 13 題）。
  - **負例（應被 `score_gate` 擋下或不可依賴 KB 回答）**：`expected_action == "abstain"` 的題目（D014–D016 `insufficient_evidence` 與 D019–D021 `out_of_scope`，共 6 題）。
  - **排除於分母之題目**：`clarify`（2 題）與 `handoff`（4 題）不屬於本次一般 KB 回答／拒答的二元評估範圍，因此排除於指標分母（註：Algorithm 1 的 `HANDOFF` 路由仍可能執行 Retrieval、Score Gate、LLM 與 Grounding Check，此處不修改 Algorithm 1）。
  - **初步誤放行率（Preliminary Gate False-Pass Rate）** = 負例通過 `score_gate` 題數 / 負例總題數。
  - **初步錯誤拒答率（Preliminary Gate Over-Refusal Rate）** = 正例未通過 `score_gate` 題數 / 正例總題數。
- **取捨曲線與 Pareto Frontier**：以純 Python 標準函式庫產出 SVG 取捨曲線圖（無須額外安裝繪圖套件），並輸出掃描結果 JSON。`compute_pareto_frontier` 目前僅保留每個 `(false_pass_rate, over_refusal_rate)` 指標組合的第一個代表性門檻，尚未選定最終門檻。
- **驗收拆分與凍結限制**：
  - **C04**：完成兩道 Evidence Gate、初步門檻掃描及 Gate-level 取捨曲線。
  - **C06 整合後**：完成完整 Pipeline 校準與最終門檻凍結（必須於 C08 正式評估前完成），並追蹤 D001、D014、D015、D016 後續表現（不針對單題調參）。
