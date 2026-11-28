# C04 — 證據閘門（分數閘門 + 充分性閘門）

## 狀態：ARCHIVED

## 摘要

實作架構模組 ⑤（Analytics Engine）的兩道證據閘門：
1. **分數閘門**（生成前）：讀取 `dense_top` 與 `coverage`，擋下明顯無關的問題，不呼叫 LLM
2. **充分性閘門**（生成後）：讀取 LLM 回傳的 `can_answer`，擋下主題相關但缺少細節的問題

---

## 範圍

### In Scope
- `src/evidence_gate.py`：兩道閘門邏輯
- 門檻掃描腳本（依 `dev_questions.csv` 校準）
- `tests/unit/test_evidence_gate.py`

### Out of Scope
- LLM 呼叫（C05）
- Agent 協調（C06）

---

## 技術設計

### 分數閘門（`score_gate`）

**輸入訊號**：
- `dense_top`：Top-k 中最高的 cosine similarity（float，數學範圍 `-1` 至 `1`；若 Dense 不可用或為 BM25-only 模式則為 `None`）
- `coverage`：問題去除虛詞後的詞，出現在 Top-k 文字中的比例（float，0–1）
- `bm25_hits`：BM25 命中筆數（int，dense 不可用或 BM25-only 時的備案）

**初始門檻**（待 `dev_questions.csv` 校準，見 P-01）：

```python
def score_gate(dense_top: float | None, coverage: float, bm25_hits: int, 
               τ_high=0.60, τ_low=0.55, τ_cov=0.40) -> bool:
    if dense_top is None:  # Dense 不可用（模型載入失敗）或 BM25-only 模式
        return bm25_hits >= 1 and coverage >= τ_cov
    if dense_top >= τ_high:
        return True
    if τ_low <= dense_top < τ_high and coverage >= τ_cov:
        return True
    return False
```

> **注意**：分數閘門不讀 RRF 分數，RRF 分數只反映名次，不反映相似程度。

### 充分性閘門（`sufficiency_gate`）

```python
def sufficiency_gate(meta: dict | None) -> bool:
    if meta is None:
        return False
    return meta.get("can_answer") is True
```

> `<<ANSWER_META>>` 解析失敗時 meta 為 None，視為不通過（ABSTAIN）。

### 設計依據

- 加入 RAG 後強模型在 context 不足時仍傾向回答 [12]，需要充分性閘門
- 分數閘門只擋明顯無關（主題相關但缺細節的問題相似度通常不低）[12]
- 閘門省下 LLM 呼叫（分數閘門未通過不呼叫 LLM）

### 門檻校準程序

1. 以 `dev_questions.csv` 題目執行完整流程
2. 在 `dense_top ∈ [0.3, 0.9]` 和 `coverage ∈ [0.1, 0.8]` 掃描門檻組合
3. 畫出不安全回答率 vs. 錯誤拒答率的取捨曲線（ROC 風格）
4. 選定門檻後凍結，78 題正式評估集不參與校準
5. 在實驗報告中揭露校準方式

---

## 驗收條件

- [x] `score_gate` 在 `dense_top ≥ 0.60` 時回傳 `True`
- [x] `score_gate` 在 `dense_top < 0.55` 時回傳 `False`（與 coverage 無關）
- [x] `score_gate` 在 `dense_top is None` 時只依 BM25 與 coverage 判斷（含 BM25-only 與 Dense 不可用）
- [x] `sufficiency_gate` 在 `can_answer = false` 或 meta 缺少時回傳 `False`
- [x] `sufficiency_gate` 在 meta 無法解析（傳入 `None`）時回傳 `False`
- [x] 門檻掃描腳本可在 `dev_questions.csv` 上執行並輸出 Gate-level 初步取捨曲線圖（`docs/calibration/c04_tradeoff_curve.svg`，Pareto 前緣每組指標僅保留首個代表性門檻，尚未選定最終門檻）
- [ ] **延後至 C06 整合後（須於 C08 前完成）**：完整 Pipeline（含 `sufficiency_gate` 與 `grounding_checker`）校準與最終門檻凍結，並追蹤 D001、D014、D015、D016 後續表現
- [x] 單元測試覆蓋率 ≥ 90%（實測 100%）

## 依賴

- C03（需要 `dense_top`、`coverage`、`bm25_hits`）
- C01（`dev_questions.csv` 供門檻校準）

## 被依賴

- C05（充分性閘門讀 <<ANSWER_META>>）
- C06（Agent 協調）
