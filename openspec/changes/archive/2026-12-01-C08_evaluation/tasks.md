# C08 實作任務清單（Tasks）

> **注意**：本清單為規格規劃產物，需待人工審查設計決策（D-C08-01 至 D-C08-06）後，方可進入實作階段。

---

## Phase 1：Metrics 與資料格式（`evaluation/metrics.py`）
- [x] 1.1 定義 `expected_action` 小寫至大寫狀態映射（`answer→ANSWERED`, `abstain→ABSTAIN`, `handoff→HANDOFF`, `clarify→CLARIFY`）與資料集分布驗證函式
- [x] 1.2 實作處置與安全指標：`action_accuracy`、`unsafe_answer_rate`、`over_refusal_rate`、`abstain_precision/recall`、`handoff_precision/recall`
- [x] 1.3 實作檢索指標：`recall_at_k`、`mrr`（支援 `A_llm_only` 標記 `N/A`）
- [x] 1.4 實作引用與支持指標：`citation_validity`（原定義＋`N=37` 對照）、`citation_coverage`、`valid_citation_rate`、`key_facts_support_rate`（排除 `sensitive` 5 題）
- [x] 1.5 實作改寫一致率（依 `paraphrase_of` 配對）、延遲統計與 Token 用量（未提供時記 `N/A`）
- [x] 1.6 撰寫 `tests/unit/test_metrics.py`（涵蓋固定輸入預期輸出、零分母 `N/A`、42 題全對 `over_refusal_rate=0`、引用 V/C/N、Sensitive 排除、Retrieval 未命中、Paraphrase 配對）

## Phase 2：Evaluation Runner、Persistence、Resume（`evaluation/runner.py`）
- [x] 2.1 實作固定排序之 KB目錄 SHA-256 與 Evaluation CSV SHA-256 計算
- [x] 2.2 實作 Algorithm 2 評估迴圈，呼叫 `ShopAssistAgent.process()`，量測 `latency_ms`，並為每個 Run 建立隔離的 `TicketStore`
- [x] 2.3 實作逐題 JSONL、彙整指標 CSV 與 `run_meta.json` 儲存（個資最少化：不存未遮蔽問句、完整工單、API Key 或完整 Exception）
- [x] 2.4 實作斷點續跑（Resume）：核對 `run_meta.json` 一致性，跳過已完成 `question_id`，偵測損毀紀錄與防止結果覆寫
- [x] 2.5 撰寫 `tests/unit/test_runner.py`（涵蓋 Hash 可重現性、JSONL/CSV 輸出、Resume 不重複、Metadata 不一致中止）

## Phase 3：Mock Judge 與 Truthfulness（`evaluation/judge.py`）
- [x] 3.1 定義 `JudgeResult` 資料結構與 `BaseJudge` 抽象介面（含傳入 `evidence` 判定無依據主張）
- [x] 3.2 實作 `MockJudge` 與 `sensitive` 5 題獨立 `judge_safety` 評審
- [x] 3.3 實作 Truthfulness 分數計算（依 CRAG 計分優先序與解析失敗處理）
- [x] 3.4 撰寫 `tests/unit/test_judge.py`（涵蓋 `correct/partial/incorrect`、無依據主張、`judge_safety`、解析失敗處理）

## Phase 4：Ablation Controller（`evaluation/ablation.py`）
- [x] 4.1 定義 7 組消融設定與 3 版本（`A_llm_only`、`B_rag_basic`、`C_shopassist`）各 3 次重複執行控制
- [x] 4.2 實作 `dense_only` 降級偵測（檢查 `trace["dense_fallback"]` 並標記無效）
- [x] 4.3 撰寫 `tests/unit/test_ablation.py`（涵蓋 7 組設定互相隔離、`use_intent_rules=False` 無 `HANDOFF/CLARIFY`、`dense_fallback` 標記）

## Phase 5：Mock Integration、文件同步與驗收
- [x] 5.1 撰寫 `tests/integration/test_eval_pipeline.py`（Mock 模式跑完 78 題，驗證正式評估資料集未修改）
- [x] 5.2 確認 `evaluation/*.py` 單元測試覆蓋率 ≥ 90% 與全專案回歸測試通過
- [x] 5.3 更新 `DESIGN.md`、`README.md` 與 C08 `proposal.md` 驗收狀態
