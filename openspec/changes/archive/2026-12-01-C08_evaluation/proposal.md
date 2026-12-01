# C08 — 評估流程 + 消融實驗

## 狀態：REVIEW

## 摘要

實作評估迴圈（Algorithm 2）、所有主要指標計算、LLM 評審介面（Mock Judge 與次要指標）、結果保存與斷點續跑、以及消融實驗控制。
支援三個實驗版本（`A_llm_only`、`B_rag_basic`、`C_shopassist`）各三次重複執行，以及七組消融實驗。

本階段預設使用 `MockLLMProvider` 與 `MockJudge` 完成流程與指標驗證；真實 API 呼叫、真實模型解析率驗證、真實正式研究實驗及 `DESIGN.md §10` 正式實驗結果，依既有決策延後至 C01–C09 完成後執行。

---

## 範圍

### In Scope
- `evaluation/runner.py`：Algorithm 2 評估迴圈、Run Metadata、版本雜湊、JSONL/CSV 結果保存、斷點續跑、隔離工單設定
- `evaluation/metrics.py`：主要指標計算（不依賴評審模型）與 Truthfulness 彙總
- `evaluation/judge.py`：LLM 評審介面（`BaseJudge` / `MockJudge`）與次要指標（`judge_safety`、無依據主張判定）
- `evaluation/ablation.py`：七組消融實驗設定與三版本重複執行控制
- `tests/unit/test_metrics.py`、`tests/unit/test_runner.py`、`tests/unit/test_judge.py`、`tests/unit/test_ablation.py`
- `tests/integration/test_eval_pipeline.py`：Mock 模式完整 78 題整合測試

### Out of Scope
- 真實 LLM API 呼叫與正式研究實驗執行（M5 里程碑）
- 實驗結果填入 `DESIGN.md §10`
- 調整 Gate 門檻（保留既有 `0.60 / 0.55 / 0.40`）
- 修改 `src/`（C01–C07）程式碼、知識庫或評估資料集
- 處理 C03 active change 殘留目錄

---

## 已確認設計決策（Accepted Decisions）

以下決策已於實作前確認並同步至 `design.md`、`tasks.md` 與 `specs/evaluation/spec.md`：

| 編號 | 議題 | 確認方案 | 狀態 |
|------|------|---------|------|
| **D-C08-01** | Key Facts Support Rate 分母 | 依最新版 P-03 採「`N=37` 中實際 `ANSWERED` 題數」為主指標（`key_facts_support_rate = fully_supported / N_answered`），`key_facts_support_rate_all_eligible = fully_supported / N` 為輔助指標 | ✅ Accepted |
| **D-C08-02** | 評估資料與指標 | 使用原始 `AgentResponse`；動態推導分母；P-03 引用指標統一為 `citation_validity`、`citation_validity_n37`、`citation_coverage`、`valid_citation_rate`；`A_llm_only` 檢索/引用/支持指標為 `N/A`；區分未執行檢索與空檢索；`latency_ms` 用 `time.perf_counter()`；`generate()` 無 Token 用量故記 `N/A` | ✅ Accepted |
| **D-C08-03** | Resume 與 Run Metadata | 記錄完整安全指紋、`code_version`（Git + 檔案雜湊）、Mock 識別、`run_status`/`judge_status`、固定排序 KB SHA-256 與 Eval CSV SHA-256；Resume 核對一致性、防重複/未知 `question_id`/損毀 JSONL 與尾端換行保護；部分完成標記 `INCOMPLETE`；隔離 `TicketStore` | ✅ Accepted |
| **D-C08-04** | Judge 與 Truthfulness | Runner 預設整合 `MockJudge`（`unsupported_claim` 僅為測試替身），支援注入 `BaseJudge`；獨立執行 `judge_safety`；保留 `human_override`；CRAG Truthfulness；`ANSWERED` 缺有效 Judge 時整體為 `N/A` | ✅ Accepted |
| **D-C08-05** | Ablation 實驗語意 | 7 組設定與 3 版本各 3 次重複；記錄 `HANDOFF` 路徑不受部分開關限制；`dense_only` 發生 `dense_fallback=True` 標記 `invalid_for_pure_dense` | ✅ Accepted |
| **D-C08-06** | Pipeline Calibration | 保留 `0.60 / 0.55 / 0.40`，本階段只驗證 Mock 流程；追蹤 D001/D014/D015/D016；真實校準延後至 C01–C09 完成後 | ✅ Accepted |

---

## 驗收條件

- [x] `run_evaluation` 可在 `MockLLMProvider` 與 `MockJudge` 下跑完 78 題不報錯
- [x] 知識庫（固定排序相對路徑+內容）和評估集的 SHA-256 雜湊記錄在每次執行結果中
- [x] 每個主要指標有對應的單元測試（固定輸入 → 預期輸出、零分母 `N/A`、不適用情況）
- [x] `metrics.py` 在 `expected_action=answer` 的 42 題中全部答對時，`over_refusal_rate = 0.0`
- [x] 消融 `use_intent_rules=False` 時，結果中沒有 `HANDOFF` 和 `CLARIFY`
- [x] 每次執行結果儲存為 JSONL（逐題）+ CSV（彙整指標）+ Run Metadata JSON
- [x] 支援斷點續跑（以 `question_id` 判斷是否已執行，且核對 Metadata 一致性）
- [x] 評估產出隔離模擬工單，不污染 `data/tickets.jsonl`，不保存未遮蔽敏感問句或完整工單
- [x] `evaluation/*.py` 單元測試覆蓋率 ≥ 90%

## 依賴

- C06（Agent 協調：`src/agent.py`、`src/utils/config.py`）
- C07（工單格式：`src/ticket_store.py`）

## 被依賴

- 無（此為評估終端 Change）
