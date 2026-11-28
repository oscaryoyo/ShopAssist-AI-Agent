# C04 Tasks — Evidence Gate

## 1. 規格對齊與文件補齊
- [x] 補齊 `specs/evidence-gate/spec.md`、`design.md`、`tasks.md`
- [x] 同步修正 `proposal.md` 中 `dense_top` 範圍（`-1` 至 `1`）與 `dense_top=None` 含 BM25-only 說明

## 2. Evidence Gate 實作
- [x] 建立 `src/evidence_gate.py`，實作 `score_gate`（預設門檻 `0.60 / 0.55 / 0.40`）與 `sufficiency_gate`
- [x] 確保兩函式為 deterministic、低耦合、不呼叫 LLM 與不解析原始文字

## 3. Threshold Calibration MVP
- [x] 建立門檻掃描腳本（僅讀 `data/dev_questions.csv`，快取每題檢索訊號一次）
- [x] 掃描 `tau_high`、`tau_low`（`0.30–0.90`、`tau_low <= tau_high`）與 `tau_cov`（`0.10–0.80`）
- [x] 計算並輸出 preliminary gate-level metrics 與取捨曲線圖（SVG）

## 4. 測試與驗證
- [x] 建立 `tests/unit/test_evidence_gate.py` 涵蓋所有邊界與型別案例
- [x] 執行 targeted tests，確認 C04 覆蓋率 ≥ 90%（100%）
- [x] 執行全套 `pytest` regression（120 passed）
- [x] 執行 `openspec validate C04_evidence_gate --strict`

## 5. 文件同步與審查準備
- [x] 同步 `DESIGN.md`、`README.md`、`PROJECT_CONTEXT.md`、`proposal.md`
- [x] 標記 C04 狀態為 `REVIEW`，明確區分已完成與待 C05/C06 完成之驗收條件
