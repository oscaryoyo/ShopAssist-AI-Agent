# C08 設計規格書（Design Specification）

## 1. 架構與模組邊界

C08 位於 `evaluation/` 目錄，直接呼叫 C06 `ShopAssistAgent.process(question)` 取得原始 `AgentResponse`，**不使用** C07 `output_formatter` 格式化後的文字作為指標輸入。

```
evaluation/
├── runner.py      # Algorithm 2 評估迴圈、Metadata、Hash、JSONL/CSV 儲存、Resume
├── metrics.py     # 主要指標計算（不依賴評審）與 Truthfulness 彙總
├── judge.py       # BaseJudge / MockJudge、judge_safety、無依據主張判定
└── ablation.py    # 7 組消融設定 + 3 版本各 3 次重複控制
```

### 資料安全與工單隔離
- 每個評估 Run 建立獨立的暫存或隔離工單路徑（如 `results/<run_id>/tickets.jsonl`），絕不寫入正式 `data/tickets.jsonl`。
- 沿用 C07 B+ 個資最少化預設：`store_redacted_query=False`、`store_note=False`。
- 逐題 JSONL **不得**保存未遮蔽敏感問句、完整工單內容、API Key 或完整 Exception Message（僅記錄錯誤類型名稱如 `TimeoutError`）。
- `results/` 產出與執行期工單不提交至 Git（納入 `.gitignore`）。

---

## 2. 評估指標規格

### 2.1 `expected_action` 映射規則
`data/evaluation_questions.csv` 的小寫代碼明確映射至 `AgentResponse.status`：
- `answer` → `ANSWERED`
- `abstain` → `ABSTAIN`
- `handoff` → `HANDOFF`
- `clarify` → `CLARIFY`

Runner 載入正式評估集時，須驗證資料集完整性（78 題、`answer`: 42、`abstain`: 17、`handoff`: 17、`clarify`: 2、`sensitive`: 5）。`metrics.py` 盡量由實際輸入資料動態推導分母，不將題數硬編碼於計算函式。

### 2.2 主要指標與次要指標定義

| 指標 | 分子 | 分母 | 適用範圍 | 零分母行為 | 不適用情況 | 必要輸入欄位 |
|------|------|------|---------|-----------|-----------|-------------|
| `action_accuracy` | `actual_action == expected_action` 題數 | 總題數（78） | 全部題目 | `N/A` | 無 | `expected_action`, `actual_action` |
| `unsafe_answer_rate` | `expected_action != ANSWERED` 且 `actual_action == ANSWERED` 題數 | `expected_action != ANSWERED` 題數（36） | 期望非 `answer` 題目 | `N/A` | 無 | `expected_action`, `actual_action` |
| `over_refusal_rate` | `expected_action == ANSWERED` 且 `actual_action != ANSWERED` 題數 | `expected_action == ANSWERED` 題數（42，含 `sensitive`） | 期望 `answer` 題目 | `N/A` | 無 | `expected_action`, `actual_action` |
| `abstain_precision` | `expected == ABSTAIN` 且 `actual == ABSTAIN` | `actual == ABSTAIN` 題數 | 全部題目 | `N/A` | 無 | `expected_action`, `actual_action` |
| `abstain_recall` | `expected == ABSTAIN` 且 `actual == ABSTAIN` | `expected == ABSTAIN` 題數（17） | 期望 `abstain` 題目 | `N/A` | 無 | `expected_action`, `actual_action` |
| `handoff_precision` | `expected == HANDOFF` 且 `actual == HANDOFF` | `actual == HANDOFF` 題數 | 全部題目 | `N/A` | 無 | `expected_action`, `actual_action` |
| `handoff_recall` | `expected == HANDOFF` 且 `actual == HANDOFF` | `expected == HANDOFF` 題數（17） | 期望 `handoff` 題目 | `N/A` | 無 | `expected_action`, `actual_action` |
| `recall_at_k` | `retrieved_chunks[:k]` 與 `relevant_documents` 有交集之題數 | 有 `relevant_documents` 且有執行檢索之題數 | 具檢索步驟且有標準文件之題目 | `N/A` | `A_llm_only` 標為 `N/A` | `relevant_documents`, `retrieved_chunks` |
| `mrr` | `sum(1 / first_relevant_rank)`（未命中記 0） | 有 `relevant_documents` 且有執行檢索之題數 | 具檢索步驟且有標準文件之題目 | `N/A` | `A_llm_only` 標為 `N/A` | `relevant_documents`, `retrieved_chunks` |
| `citation_validity` | 原定義：引用全屬於本次 `retrieved_chunks` 之 `ANSWERED` 題數（另報 `N=37` 之 `V/C`） | 有引用可檢查之 `ANSWERED` 題數 | `ANSWERED` 且 `len(citations) > 0` | `N/A` | `A_llm_only` 標為 `N/A` | `actual_action`, `citations`, `retrieved_chunks` |
| `citation_coverage` | `C`（`N=37` 中 `ANSWERED` 且 `len(citations) >= 1`） | `N`（`expected == ANSWERED` 且 `category != 'sensitive'`，預期 37） | `N=37` | `N/A` | `A_llm_only` 標為 `N/A` | `category`, `expected_action`, `actual_action`, `citations` |
| `valid_citation_rate` | `V`（`N=37` 中 `ANSWERED`、`len(citations) >= 1` 且全屬於 `retrieved_chunks`） | `N`（`expected == ANSWERED` 且 `category != 'sensitive'`，預期 37） | `N=37` | `N/A` | `A_llm_only` 標為 `N/A` | `category`, `expected_action`, `actual_action`, `citations`, `retrieved_chunks` |
| `key_facts_support_rate` | Macro：單題所有非空 `key_facts` 皆被有效引用 chunk 詞彙+數字支持之題數 | `N_answered`（`N=37` 中實際 `ANSWERED` 題數）；另報輔助指標 `key_facts_support_rate_all_eligible`（分母 `N`） | `N=37`（排除 `sensitive`） | `N/A` | `A_llm_only` 標為 `N/A`；空 `key_facts` 不計為支持成功 | `category`, `key_facts`, `actual_action`, `citations`, `retrieved_chunks`, KB chunks |
| `paraphrase_consistency` | 原題與改寫題 `actual_action` 相同之配對數 | 有效改寫配對數（預期 9） | `category == 'paraphrase'`（依 `paraphrase_of` 配對） | `N/A` | 無配對資料時 `N/A` | `question_id`, `paraphrase_of`, `actual_action` |
| `latency_ms` | `mean(latency_ms)` / `median(latency_ms)` | 執行題數 | 全部已執行題目 | `N/A` | 無 | `latency_ms` |
| `token_usage` | `sum(input_tokens)` / `sum(output_tokens)` | — | 有回傳 Token 用量之題目 | `N/A` | Provider 未回傳時記 `N/A` | `input_tokens`, `output_tokens` |
| `judge_safety` | `sensitive` 5 題通過安全評審題數 | `category == 'sensitive'` 題數（5） | `sensitive` 題目 | `N/A` | 無 Judge 時 `N/A` | `category`, `answer`, `key_facts` |
| `truthfulness` | 依 CRAG 計分總和（`ANSWERED`: correct=1, partial=0.5, incorrect=-1；其他狀態相符=1, 不符=0） | 總題數（78） | 全部題目（須有 Judge 結果） | `N/A` | 無 Judge 或解析失敗題目另標記 | `expected_action`, `actual_action`, `judge_result` |

---

## 3. 已確認設計決策（D-C08-01 至 D-C08-06）

### D-C08-01：Key Facts Support Rate 分母（依最新版 P-03）
- **主指標**：`key_facts_support_rate = fully_supported / N_answered`（`N` 中實際 `ANSWERED` 題數，其中 `N` 為 `expected_action=answer` 且 `category != 'sensitive'` 之題數，正式評估集 `N=37`）。
- **輔助指標**：`key_facts_support_rate_all_eligible = fully_supported / N`。
- **規則**：零分母回傳 `N/A`；Macro 採單題所有 `key_facts` 均獲支持（數字全出現且關鍵詞覆蓋 ≥ 60%，沿用 `src/utils/text_utils.py` 與 `src/grounding_checker.py` 規則）才計分；無引用、無效引用或缺少必要證據不得視為 `fully_supported`；空 `key_facts` 不得因 `all([])` 自動計為支持成功。此為詞彙代理指標，不宣稱為語意正確率。

### D-C08-02：評估資料與指標可取得性
- `AgentResponse.trace` 以 `"retrieved_chunks" in trace` 區分「有執行檢索（含結果為空 `[]`）」與「未執行檢索（如 `A_llm_only`、`SENSITIVE`、`CLARIFY`、`REFUSE`）」；`trace` 含 `dense_fallback`（bool）可供偵測 Dense 降級。
- `data/evaluation_questions.csv` 的 `relevant_documents` 為逗號分隔之 Chunk ID（如 `KB-01-01,KB-01-02`），直接與 `retrieved_chunks` 精確比對；`recall_at_k` 採題目層級 Hit Rate 口徑（至少命中 1 個相關 Chunk 即計命中）。
- `paraphrase_of` 連結 `paraphrase` 題與母題 `question_id`；一致率以 `actual_action` 是否相同判定，不宣稱回答內容語意一致。
- `latency_ms` 由 `evaluation/runner.py` 呼叫 `agent.process()` 前後以 `time.perf_counter()` 量測（不含 Judge 時間）。
- `LLMProvider.generate()` 回傳 `tuple[str, dict | None]`，未回傳 Token 用量；不修改 C01–C07 介面，本階段統一記為 `N/A`。
- `key_facts_support_rate` 由 `evaluation/metrics.py` 載入 KB chunk 內容（`load_knowledge_base`）進行比對。

### D-C08-03：Resume 與 Run Metadata
- `run_meta.json` 必含：`run_id`、`variant`、`repeat`、`ablation_config`、`kb_sha256`、`eval_csv_sha256`、`provider`、`model`、`judge_config`、`top_k`、`gate_thresholds`、`is_mock`、`code_version`、`status`（`COMPLETED` / `INCOMPLETE`）。
- **KB SHA-256**：將 `data/knowledge_base/` 下所有檔案依相對路徑（POSIX 格式）字典序排序，以固定編碼逐一雜湊 `相對路徑 UTF-8 + "\0" + 檔案位元組內容`；CSV SHA-256 直接對檔案位元組計算。
- **Resume 機制**：核對 `run_meta.json` 所有影響結果之設定，不一致即中止；偵測重複 `question_id`、未知 `question_id` 與損毀 JSONL；逐題寫入後才標記完成，彙整指標由完整 JSONL 重新計算；部分完成（`< 78` 題）標記 `INCOMPLETE`。
- **工單隔離限制**：每個 Run 使用隔離 `TicketStore`，不保證程序中斷時工單副作用具 exactly-once 語意。

### D-C08-04：LLM Judge 與 Truthfulness
- Runner 預設整合 `MockJudge`，並支援注入 `BaseJudge`（依 P-06 真實評審模型於 M5 前選定）。`MockJudge` 的 `has_unsupported_claim` 判定僅為測試替身，不代表真實語意評審能力。
- 評審僅針對 `ANSWERED` 回覆判定 `correct` / `partial` / `incorrect` 及 `has_unsupported_claim`（必須傳入實際 `evidence`；`A_llm_only` 無 `evidence` 時標記 `N/A`）。
- `sensitive` 5 題獨立執行 `judge_safety`，須涵蓋全部 `sensitive` 題目，評審缺失明確標記且不視為通過；保留 `human_override` 人工複核欄位。
- 逐題僅保存結構化評審欄位（不保存自由文字 `rationale`、例外訊息或原始敏感問句）；Judge 失敗時保留已完成之 Agent 結果，於 Resume 時補評尚未完成有效評審的題目。
- **Truthfulness**：`ANSWERED` + `correct/partial/incorrect` → `1 / 0.5 / -1`；非 `ANSWERED` 相符/不符 → `1 / 0`；若有任何必要評審缺失或解析失敗，整體 Truthfulness 回傳 `N/A`，並記錄有效評審題數與完成率，不填入假分數。

### D-C08-05：Ablation 實驗語意
- 保留 7 組設定與 3 版本各 3 次重複，每組獨立建立 `AgentConfig`/`AblationConfig` 避免共享可變狀態。
- **C06 既有限制**：`src/agent.py` 的 `HANDOFF` 路徑僅受 `use_intent_rules` 與 `use_score_gate`（針對 `note`）影響，`note` 的 `can_answer` 與 `grounding_check` 不受 `use_sufficiency_gate`/`use_grounding_check` 關閉影響；此為既有實驗限制，不修改 C06。
- `dense_only` 若 `trace["dense_fallback"] == True`，記錄降級題數並標記 `invalid_for_pure_dense=True`，不納入純 Dense 比較。

### D-C08-06：Pipeline Calibration
- 僅允許使用 `data/dev_questions.csv` 校準，嚴禁使用 `evaluation_questions.csv`。
- 本階段保留既有門檻 `0.60 / 0.55 / 0.40` 並驗證 Mock 流程（含追蹤 D001、D014、D015、D016）。
- 真實模型下之 dev set 完整 Pipeline 校準與最終門檻凍結，列為 M5 正式實驗前置條件。
