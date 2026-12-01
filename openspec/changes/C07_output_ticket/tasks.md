# C07 Tasks — Output & Ticket Store

> **開發規則提醒**：每項 Task 最多對應一個架構模組、預估不超過 4 小時、須標明前置依賴與驗收條件。D-C07-01（方案 B+）、D-C07-02、D-C07-03 已定案，進入實作階段。

## Phase 1：TicketStore（模組 ⑧ `src/ticket_store.py`）

- [x] **T1.1 更新 `.gitignore` 忽略執行期工單檔**
  - **架構模組**：模組 ⑧（檔案隔離）
  - **依賴**：無
  - **工時預估**：0.5 小時
  - **內容**：於 `.gitignore` 加入 `data/tickets.jsonl`。
  - **驗收條件**：`git status` 不追蹤 `data/tickets.jsonl`。

- [x] **T1.2 實作 `src/ticket_store.py`（`TicketStore`）**
  - **架構模組**：模組 ⑧（Output & Interaction）
  - **依賴**：T1.1、D-C07-01、D-C07-03 確認
  - **工時預估**：3 小時
  - **內容**：實作符合 `TicketStoreProtocol` 之 `TicketStore`，支援預設 `data/tickets.jsonl` 與路徑注入、UTF-8 JSONL append、6 種 `reason_code` 驗證、`TKT-{YYYYMMDD}-{序號:03d}`（重啟不重複）、台灣時區 ISO 8601、固定 `SIMULATED_PENDING`、損毀行安全跳過、寫入失敗拋出例外（不記錄完整 Exception Message）與個資最少化。
  - **驗收條件**：`isinstance(TicketStore(tmp_path / "t.jsonl"), TicketStoreProtocol)` 為 `True`，且滿足所有規格場景。

- [x] **T1.3 撰寫 `tests/unit/test_ticket_store.py`**
  - **架構模組**：模組 ⑧（測試）
  - **依賴**：T1.2
  - **工時預估**：2.5 小時
  - **內容**：使用 `tmp_path` 涵蓋 JSONL 建立/append、8 欄位完整性、6 種 `reason_code`、ID 唯一性與重啟續號、時間格式與固定 status、個資最少化、檔案不存在/格式損毀/寫入失敗等測試（不含真實個資）。
  - **驗收條件**：`pytest tests/unit/test_ticket_store.py` 全數通過，`src/ticket_store.py` 覆蓋率 ≥ 90%。

## Phase 2：Output Formatting（模組 ⑧ `src/output_formatter.py`）

- [x] **T2.1 實作 `src/output_formatter.py`**
  - **架構模組**：模組 ⑧（Output & Interaction）
  - **依賴**：D-C07-02 確認
  - **工時預估**：2 小時
  - **內容**：實作 `FormattedOutput`、`format_response(response)` 與 `format_reply_text(response)`，統一格式化 `ANSWERED`（含 `SENSITIVE` 無引用）、`ABSTAIN`（一般固定拒答與 `REFUSE`）、`CLARIFY` 與 `HANDOFF`（含政策說明、模擬聲明、區分 `ticket_store_missing` 與 `ticket_creation_failed`），嚴格隔離內部 `trace`。
  - **驗收條件**：不修改 `AgentResponse` 或呼叫 Retrieval/LLM/Gates/Grounding，四種處置輸出與模擬聲明皆符合規格。

- [x] **T2.2 撰寫 `tests/unit/test_output_formatter.py`**
  - **架構模組**：模組 ⑧（測試）
  - **依賴**：T2.1
  - **工時預估**：2 小時
  - **內容**：驗證四種處置、`SENSITIVE` 無引用、`REFUSE`、一般 `ABSTAIN`、`HANDOFF` 建單成功與失敗區分（`ticket=None` 不得聲稱成功）、模擬聲明必現、內部 `trace` 不外洩。
  - **驗收條件**：`pytest tests/unit/test_output_formatter.py` 全數通過。

## Phase 3：Agent Integration & Tests（模組 ⑧ 整合驗證）

- [x] **T3.1 撰寫 `tests/integration/test_ticket_output.py` 並執行全專案回歸**
  - **架構模組**：模組 ⑧（整合測試）
  - **依賴**：T1.3、T2.2
  - **工時預估**：2.5 小時
  - **內容**：使用 `ShopAssistAgent` + 正式 `TicketStore` + `MockLLMProvider` + `format_response`，測試自動/手動 `HANDOFF`、政策說明失敗仍建單、寫入失敗時 `ticket=None` 與 formatter 不顯示成功、不重複呼叫 LLM；執行全專案 `pytest`。
  - **驗收條件**：C07 整合測試全數通過、全專案回歸通過（含 C06 既有測試）、`src/ticket_store.py` 覆蓋率 ≥ 90%。

## Phase 4：文件同步與驗收

- [x] **T4.1 同步專案文件並執行嚴格驗證**
  - **架構模組**：文件同步（無程式碼模組）
  - **依賴**：T3.1
  - **工時預估**：1.5 小時
  - **內容**：更新 `DESIGN.md`（§3.6 實作細節與 §11.2 限制）、`README.md`、`PROJECT_CONTEXT.md` 與 C07 `proposal.md` 驗收勾選狀態；執行 `openspec validate C07_output_ticket --strict`。
  - **驗收條件**：OpenSpec Strict Validation 通過；待人工審查確認後才可執行 Archive。
