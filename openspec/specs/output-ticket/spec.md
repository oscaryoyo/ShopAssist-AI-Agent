# output-ticket Specification

## Purpose

定義 ShopAssist 模組 ⑧（Output & Interaction）之模擬工單持久化（`src/ticket_store.py`）與統一顧客回覆格式化（`src/output_formatter.py`）規格，涵蓋 `TicketStoreProtocol` 相容性、UTF-8 JSONL 單程序寫入、同日不重複 `ticket_id`、損毀行安全恢復、D-C07-01 方案 B+ 個資最少化、模擬轉接聲明與內部 `trace` 隔離。

## Requirements

### Requirement: TicketStore JSONL Persistence and Protocol Compatibility
系統 SHALL 提供 `src/ticket_store.py` 中的 `TicketStore` 類別，實作 `TicketStoreProtocol.create_ticket(reason_code, redacted_query, summary, retrieved_chunks, note="") -> dict[str, Any]`，以 UTF-8 編碼將模擬工單單行附加寫入 JSONL 檔案（預設 `data/tickets.jsonl`，並支援注入自訂路徑），且執行期工單檔不得提交至 Git。

#### Scenario: Create and append ticket in JSONL format
- **WHEN** 透過 `TicketStore(path).create_ticket(...)` 連續建立兩張工單
- **THEN** 目標路徑 SHALL 自動建立（含父目錄）並以 UTF-8 JSONL 寫入兩行有效 JSON，每張工單皆包含 `ticket_id`、`created_at`、`status`、`reason_code`、`redacted_query`、`summary`、`retrieved_chunks` 與 `note` 欄位

#### Scenario: Dependency Injection into ShopAssistAgent
- **WHEN** 將 `TicketStore` 實例注入 `ShopAssistAgent(config, ticket_store=store)` 並觸發自動 `HANDOFF` 或 `on_handoff_button()`
- **THEN** `AgentResponse.ticket` SHALL 為非 `None` 的工單字典且工單已持久化至 JSONL 檔案

### Requirement: Ticket ID Uniqueness, Timestamp, Status, and Reason Codes
系統 SHALL 產生格式為 `TKT-{YYYYMMDD}-{序號:03d}` 的唯一 `ticket_id`（同日於程式重新啟動後序號不得重複）、台灣時區（`+08:00`）ISO 8601 格式之 `created_at`、固定為 `"SIMULATED_PENDING"` 的 `status`，並驗證 `reason_code` 屬於六種合法代碼之一。

#### Scenario: Sequence number persists across TicketStore restarts
- **WHEN** 同一日內以 `TicketStore(path)` 建立兩張工單後重新建立新的 `TicketStore(path)` 實例並再建立一張工單
- **THEN** 第三張工單的 `ticket_id` 序號 SHALL 為 `003`，不得與既有工單重複

#### Scenario: Validate fixed status, timezone, and six reason codes
- **WHEN** 依序以 `USER_REQUEST`、`ORDER_LOOKUP`、`PAYMENT_DISPUTE`、`REFUND_EXECUTION`、`LOW_EVIDENCE_ESCALATION`、`POLICY_OVERRIDE_ATTEMPT` 建立工單
- **THEN** 所有工單的 `status` SHALL 為 `"SIMULATED_PENDING"`、`created_at` 包含 `"+08:00"`，且傳入未定義 `reason_code` 時 SHALL 拋出 `ValueError`

### Requirement: Corrupted JSONL and Write Failure Handling
系統 SHALL 明確處理檔案不存在、JSONL 格式損毀、最後一行缺少換行與寫入失敗情境，且寫入失敗或無法可靠確認序號時絕不得回報建單成功。

#### Scenario: Handle corrupted lines with or without recognizable Ticket ID
- **WHEN** 既有 `tickets.jsonl` 包含損毀行，若該行仍可辨識合法當日 `TKT-{YYYYMMDD}-{seq}` 則納入最大值計算，若無法可靠確認已使用序號則安全停止
- **THEN** 可辨識當日 Ticket ID 時 SHALL 跳過損毀內容並續編 `max_seq + 1`；無法可靠確認時 SHALL 拋出例外停止建單，且皆不得於日誌輸出損毀行原始內容

#### Scenario: Handle missing trailing newline before append
- **WHEN** 既有 `tickets.jsonl` 最後一行缺少換行符號 `\n`
- **THEN** `TicketStore` SHALL 先補寫換行後再附加新工單，避免兩筆 JSON 黏在同一行

#### Scenario: Propagate write failure without faking success
- **WHEN** 寫入目標路徑發生 `OSError` 或權限失敗
- **THEN** `TicketStore.create_ticket()` SHALL 拋出例外而不回傳假工單；整合至 `ShopAssistAgent` 時 `AgentResponse.ticket` SHALL 為 `None` 且 `trace["ticket_creation_failed"]` 為 `True`

### Requirement: Unified Customer Output Formatting and Trace Separation
系統 SHALL 提供 `src/output_formatter.py`，在不修改 `AgentResponse` 評估語意且不重新呼叫 Retrieval、LLM、Score Gate 或 Grounding Checker 的前提下，依四種處置產生統一顧客可見回覆，並嚴格分離內部 `trace`。

#### Scenario: Format ANSWERED, SENSITIVE, ABSTAIN, REFUSE, and CLARIFY
- **WHEN** `format_response(response)` 處理一般 `ANSWERED`、`SENSITIVE`（`ANSWERED` 且 `citations=[]`）、一般 `ABSTAIN`（`answer=None`）、`REFUSE`（`ABSTAIN` 含固定拒答）與 `CLARIFY`
- **THEN** 一般 `ANSWERED` SHALL 保留回答與引用來源，`SENSITIVE` SHALL 保留固定安全提醒且不要求引用，一般 `ABSTAIN` SHALL 提供固定拒答文字，`REFUSE` 與 `CLARIFY` SHALL 保留 C06 固定回覆，且顧客可見文字不得出現任何內部 `trace` 欄位或鍵值

### Requirement: Handoff Simulation Notice and Ticket Failure Distinction
系統 SHALL 於所有 `HANDOFF` 顧客可見輸出包含「模擬轉接，未通知任何真人客服。」；當 `ticket=None` 時不得聲稱建單成功，並須區分 `ticket_store_missing` 與 `ticket_creation_failed`。

#### Scenario: Handoff with valid ticket and optional policy note
- **WHEN** `response.status == "HANDOFF"` 且 `response.ticket` 存在
- **THEN** 格式化輸出 SHALL 保留 `response.answer`（若有政策說明）、顯示 `ticket_id` 與 `SIMULATED_PENDING`，並包含「模擬轉接，未通知任何真人客服。」

#### Scenario: Handoff when ticket is None
- **WHEN** `response.status == "HANDOFF"` 且 `response.ticket is None`
- **THEN** 格式化輸出 SHALL 絕不聲稱工單建立成功，依 `trace["ticket_store_missing"]` 或 `trace["ticket_creation_failed"]` 區分未啟用工單服務或建單失敗，若兩旗標皆不存在則顯示中性訊息（如「未取得工單編號」），同時仍包含「模擬轉接，未通知任何真人客服。」

### Requirement: PII Minimization and Safe Logging
系統 SHALL 落實 D-C07-01 方案 B+ 個資最少化與安全日誌規範，工單持久化層預設不保存自由文字個資，日誌不得保存完整 Exception Message，且測試不得使用真實個資。

#### Scenario: Strict PII minimization on persisted ticket fields
- **WHEN** 以預設設定呼叫 `TicketStore.create_ticket(...)`
- **THEN** `redacted_query` SHALL 寫入 `"[OMITTED_FOR_PII_MINIMIZATION]"`、`summary` SHALL 為 `reason_code` 固定結構化標籤、`note` SHALL 為 `""`、`retrieved_chunks` SHALL 僅保留合法 Chunk ID，且日誌 SHALL 僅記錄事件代碼或 `type(e).__name__`
