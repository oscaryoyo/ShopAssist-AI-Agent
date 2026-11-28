# evidence-gate Specification

## Purpose

定義 ShopAssist 模組 ⑤（Analytics Engine）的兩道證據閘門：`score_gate`（生成前分數閘門）與 `sufficiency_gate`（生成後充分性閘門），以程式控制拒答邊界。

## ADDED Requirements

### Requirement: 分數閘門（score_gate）
系統 SHALL 提供 `score_gate(dense_top, coverage, bm25_hits, tau_high=0.60, tau_low=0.55, tau_cov=0.40) -> bool`，依以下順序判斷是否通過生成前檢索品質門檻：
1. 若 `dense_top is None`（Dense 模型不可用或 `bm25`-only 模式），僅於 `bm25_hits >= 1` 且 `coverage >= tau_cov` 時回傳 `True`，否則回傳 `False`。
2. 若 `dense_top >= tau_high`，回傳 `True`。
3. 若 `tau_low <= dense_top < tau_high` 且 `coverage >= tau_cov`，回傳 `True`。
4. 其餘情況回傳 `False`。
`dense_top` 為原始 cosine similarity（數學範圍 `[-1.0, 1.0]`），不得以 RRF 分數替代；且門檻設定須維持 `tau_low <= tau_high`。

#### Scenario: Dense 分數達高門檻
- **WHEN** `dense_top = 0.60`、`coverage = 0.0`、`bm25_hits = 0`
- **THEN** `score_gate` 回傳 `True`

#### Scenario: Dense 分數介於高低門檻之間且 coverage 達標
- **WHEN** `dense_top = 0.55`、`coverage = 0.40`、`bm25_hits = 0`
- **THEN** `score_gate` 回傳 `True`

#### Scenario: Dense 分數低於低門檻或負值
- **WHEN** `dense_top = 0.54` 或 `dense_top = -0.25`，即使 `coverage = 1.0`
- **THEN** `score_gate` 回傳 `False`

#### Scenario: Dense 不可用或 BM25-only 模式之 fallback
- **WHEN** `dense_top = None`、`bm25_hits >= 1` 且 `coverage >= 0.40`
- **THEN** `score_gate` 回傳 `True`；若 `bm25_hits == 0` 或 `coverage < 0.40` 則回傳 `False`

### Requirement: 充分性閘門（sufficiency_gate）
系統 SHALL 提供 `sufficiency_gate(meta: dict | None) -> bool`，僅針對 C05 解析後傳入的 Metadata 字典進行充分性判斷：
- 當 `meta is None`（含 `<<ANSWER_META>>` 無法解析或缺失）時，回傳 `False`。
- 僅當 `meta.get("can_answer") is True`（嚴格布林值 `True`）時回傳 `True`。
- 若 `can_answer` 欄位缺少、為 `False`、`None`、字串（如 `"true"`）或數字（如 `1`），皆回傳 `False`。

#### Scenario: Metadata 確認可回答
- **WHEN** `meta = {"can_answer": True}`
- **THEN** `sufficiency_gate` 回傳 `True`

#### Scenario: Metadata 缺失、無法解析或非嚴格布林 True
- **WHEN** `meta` 為 `None`、`{}`、`{"can_answer": False}`、`{"can_answer": "true"}` 或 `{"can_answer": 1}`
- **THEN** `sufficiency_gate` 回傳 `False`

### Requirement: 開發集門檻掃描與凍結原則
系統 SHALL 僅使用 `data/dev_questions.csv` 進行 `tau_high`、`tau_low`、`tau_cov`（維持 `tau_low <= tau_high`）之門檻掃描，嚴禁使用 78 題正式評估集調參；正式校準入口須驗證路徑為官方開發集 `data/dev_questions.csv`（單元測試可使用受控暫存資料）。快取檢索訊號須包含題目（ID、內容、標籤）、檢索設定（`mode`、`k`、模型名稱）及知識庫／術語表指紋，任一不一致時不得沿用舊快取。在 C05/C06 尚未完成前，僅輸出 Score Gate 層級之初步指標（preliminary gate-level metrics）與取捨曲線，完整 Pipeline 校準與最終門檻凍結留待 C06 整合後、C08 正式評估前完成。

#### Scenario: 門檻掃描排除無效組合與評估集
- **WHEN** 執行 `dev_questions.csv` 門檻掃描腳本
- **THEN** 僅載入 `data/dev_questions.csv`，快取每題檢索訊號一次並驗證指紋後掃描有效門檻組合（`tau_low <= tau_high`），產出結果與取捨曲線圖

#### Scenario: 快取識別資訊不一致時自動失效
- **WHEN** 題目內容、標籤、檢索設定或知識庫指紋變更（即使題數相同）
- **THEN** 系統不得沿用舊快取，必須重新執行檢索並更新快取
