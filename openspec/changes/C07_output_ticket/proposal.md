# C07 — 輸出 + 模擬工單（模組 ⑧ Output & Interaction）

## 狀態：REVIEW（已通過測試與嚴格驗證，待人工審查）

## 摘要

實作架構模組 ⑧（Output & Interaction），並與 C06 `ShopAssistAgent`（模組 ③）無縫整合：
1. **正式模擬工單儲存（`src/ticket_store.py`）**：實作 `TicketStoreProtocol`，以 UTF-8 JSONL 持久化模擬工單至 `data/tickets.jsonl`，確保同日序號於重啟後不重複、寫入失敗不回報成功。
2. **統一顧客回覆格式化（`src/output_formatter.py`）**：獨立輕量 formatter，依 `AgentResponse` 四種處置（`ANSWERED`、`ABSTAIN`、`CLARIFY`、`HANDOFF`）產生結構化顧客可見輸出，嚴格分離內部 `trace` 與顧客回覆。
3. **模擬轉接聲明與工單失敗區分**：所有 `HANDOFF` 回覆必含「模擬轉接，未通知任何真人客服。」，並明確區分 `ticket_store_missing` 與 `ticket_creation_failed`，絕不於 `ticket=None` 時聲稱建立成功。
4. **個資最少化**：盤點 C02 `pii_redactor.py` 實際遮蔽限制，規範工單與日誌之個資最少化策略。

---

## 範圍

### In Scope
- `src/ticket_store.py`（模組 ⑧）：`TicketStore` 實作 `TicketStoreProtocol` 與 JSONL 持久化
- `src/output_formatter.py`（模組 ⑧）：`FormattedOutput`、`format_response()`、`format_reply_text()`
- `.gitignore`：忽略執行期工單檔 `data/tickets.jsonl`
- `tests/unit/test_ticket_store.py`、`tests/unit/test_output_formatter.py`
- `tests/integration/test_ticket_output.py`（`ShopAssistAgent` 注入正式 `TicketStore` 與 formatter 端到端整合測試）

### Out of Scope
- 修改 C01–C06 核心邏輯、Algorithm 1、`TicketStoreProtocol`、`AgentResponse` 評估語意或 C02 `pii_redactor.py`
- 修改知識庫、`data/evaluation_questions.csv` 或 C04 閘門門檻
- Streamlit UI 顯示邏輯（C09）與評估迴圈（C08）
- 資料庫、跨程序檔案鎖、分散式架構或額外外部服務

---

## 技術設計摘要

### C06 介面相容性
- 完整沿用 C06 `TicketStoreProtocol.create_ticket(reason_code, redacted_query, summary, retrieved_chunks, note="") -> dict[str, Any]`，透過 Dependency Injection 注入 `ShopAssistAgent`。
- 不修改 `AgentResponse(status, answer, citations, ticket, trace)` 欄位與既有評估語意。
- 格式化邏輯獨立於 `src/output_formatter.py`，不重新呼叫 Retrieval、LLM、Score Gate 或 Grounding Checker。

### 工單格式（JSONL）

每張工單一行 UTF-8 JSON，附加至 `data/tickets.jsonl`（支援測試注入暫存路徑）：

```json
{
  "ticket_id": "TKT-20261201-001",
  "created_at": "2026-12-01T09:35:00+08:00",
  "status": "SIMULATED_PENDING",
  "reason_code": "REFUND_EXECUTION",
  "redacted_query": "[OMITTED_FOR_PII_MINIMIZATION]",
  "summary": "REFUND_EXECUTION: 退款執行",
  "retrieved_chunks": ["KB-02-03", "KB-02-04"],
  "note": ""
}
```

> **個資最少化與模擬聲明**：每則 `HANDOFF` 顧客回覆皆須包含「模擬轉接，未通知任何真人客服。」；`status` 固定為 `SIMULATED_PENDING`、`created_at` 為台灣時區（`+08:00`）ISO 8601、同日 `ticket_id` 序號於程式重啟後不得重複。
> `store_redacted_query=True` 與 `store_note=True` 僅供合成資料測試或受控評估使用；既有 C02 regex 無法保證完整遮蔽姓名、地址及市話，C08 與 C09 預設保持兩者為 `False`。

### 工單原因代碼（6 種）

| 代碼 | 觸發 |
|------|------|
| `USER_REQUEST` | 顧客明確要求真人、申訴 |
| `ORDER_LOOKUP` | 訂單查詢 |
| `PAYMENT_DISPUTE` | 付款爭議 |
| `REFUND_EXECUTION` | 退款執行 |
| `LOW_EVIDENCE_ESCALATION` | 拒答後按「轉人工」（`on_handoff_button`） |
| `POLICY_OVERRIDE_ATTEMPT` | 要求忽略規則 |

### 統一回覆格式化規則（對齊 C06 `src/agent.py`）

| 狀態 / 情境 | 顧客可見輸出行為 |
|------------|----------------|
| `ANSWERED`（一般） | 保留 `answer` 並附上 `citations` 引用來源 |
| `ANSWERED`（`route="SENSITIVE"`） | 保留 C06 固定安全提醒 `_FIXED_PRIVACY_REPLY`，不要求 KB 引用 |
| `ABSTAIN`（一般，`answer=None`） | 提供固定拒答文字，引導使用模擬轉接 |
| `ABSTAIN`（`route="REFUSE"`） | 保留 C06 固定拒答文字 `_FIXED_REFUSAL_REPLY` |
| `CLARIFY` | 保留 C06 既有追問文字 |
| `HANDOFF`（成功建單） | 保留已驗證政策說明（若有）＋工單編號與「模擬轉接，未通知任何真人客服。」 |
| `HANDOFF`（`ticket=None`） | 不得聲稱建單成功；區分 `ticket_store_missing` 與 `ticket_creation_failed`，仍含模擬聲明 |

---

## 已定案設計決策

- **D-C07-01（方案 B+）**：嚴格個資最少化：`store_redacted_query` 預設 `False`（寫入 `"[OMITTED_FOR_PII_MINIMIZATION]"`），`summary` 使用六種 `reason_code` 固定結構化標籤（忽略自由文字），`note` 預設持久化為 `""`（`AgentResponse.answer` 仍保留已驗證政策說明供 formatter 顯示），`retrieved_chunks` 僅保留符合既有 Chunk ID 格式之識別碼（詳見 `design.md §4`）。
- **D-C07-02（已核准）**：建立獨立輕量 `src/output_formatter.py`（`FormattedOutput`、`format_response`、`format_reply_text`），不修改 `AgentResponse`、不暴露完整 `ticket` dict 或 `trace`（詳見 `design.md §3`）。
- **D-C07-03（已核准）**：JSONL 採單程序循序附加、同一個台灣時區時間基準、處理最後一行缺換行；損毀行若可辨識合法當日 Ticket ID 則納入最大值，若無法可靠確認已使用序號則安全停止並拋出例外（詳見 `design.md §2.3`）。

---

## 驗收條件

- [x] `TicketStore` 符合 `TicketStoreProtocol` 且可透過 DI 注入 `ShopAssistAgent`
- [x] `create_ticket` 建立符合 UTF-8 JSONL 格式之工單並保留原 Proposal 8 個欄位
- [x] 工單 `status` 固定為 `SIMULATED_PENDING`，`created_at` 為台灣時區 ISO 8601
- [x] 工單 `ticket_id` 格式為 `TKT-{YYYYMMDD}-{序號:03d}`，同日重啟後序號不重複
- [x] 支援 6 種 `reason_code` 驗證；檔案不存在、格式損毀與寫入失敗行為明確且寫入失敗不回報成功
- [x] `data/tickets.jsonl` 已加入 `.gitignore`，執行期工單不提交至 Git
- [x] `output_formatter` 正確格式化四種處置（含 `SENSITIVE` 無引用、`REFUSE`、一般 `ABSTAIN`、`HANDOFF` 失敗區分），內部 `trace` 不外洩至顧客回覆
- [x] 轉接回覆必含「模擬轉接，未通知任何真人客服。」，`ticket=None` 時絕不聲稱建立成功
- [x] 個資最少化檢查通過，測試不使用真實個資且不保存完整 Exception Message
- [x] `src/ticket_store.py` 單元測試覆蓋率 ≥ 90%，整合測試全數通過且全專案無回歸

## 依賴

- C06（Agent Orchestration — 已 Archived，提供 `ShopAssistAgent`、`AgentResponse`、`TicketStoreProtocol`）

## 被依賴

- C08（評估迴圈讀取工單）
- C09（Streamlit UI 顯示格式化回覆與工單）
