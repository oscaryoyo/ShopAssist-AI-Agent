# C09 設計規格書（Design Specification）

## 1. 架構與模組相容性

`app/streamlit_app.py` 為模組 ①（User/Application Scenario），直接組合既有 C06 與 C07 公開介面，不修改 Algorithm 1 或任何後端模組：
- **Agent 初始化**：使用 `make_c_shopassist_config(llm_config=None)`（預設 `MockLLMProvider`、`C_shopassist`、Hybrid Retrieval），注入 `TicketStore(store_redacted_query=False, store_note=False)`（B+ 個資最少化預設）。
- **單輪問答**：呼叫 `agent.process(user_query)` 取得 `AgentResponse`，再交由 `src/output_formatter.py` 的 `format_response(response)` 產生 `FormattedOutput` 作為顧客可見回覆。
- **手動轉人工**：於 `ABSTAIN` 回覆後呼叫 `agent.on_handoff_button(prev_response)`，取得 `HANDOFF` 之 `AgentResponse` 並以 `format_response()` 呈現結果。
- **單程序工單寫入序列化**：UI 組裝層以單程序 `threading.Lock` 包裝 `TicketStore` 建單操作，避免多 Session 並發寫入同一 JSONL 時序號衝突（不修改 C07，不宣稱支援多程序正式部署）。

---

## 2. 五項設計決策細節

### D-C09-01：Session State
- `st.session_state` 每個瀏覽器 Session 獨立保存：
  - `agent`: `ShopAssistAgent` 實例（僅在 Session 初始化時建立一次，避免 rerun 重建索引/Agent）
  - `messages`: `list[dict]`（含 `role`、`content`、`status`、`citations`、`ticket_id`、`trace_summary` 等顯示用安全欄位）
  - `prev_response`: 最近一次 `AgentResponse | None`
  - `handoff_done`: `bool`（標記目前 `ABSTAIN` 是否已執行手動轉人工，避免 rerun 或連點重複建單）
  - `last_processed_input_id` / Streamlit `st.chat_input` 單次觸發機制：確保 rerun 不重複呼叫 `agent.process()`。
- 不使用任何模組層級全域可變對話狀態。

### D-C09-02：判定紀錄（Safe Allowlist）
- 抽出 `build_trace_summary(response: AgentResponse) -> dict[str, Any]` 純函式，僅讀取以下 allowlist 欄位：
  - `route`
  - `dense_top`
  - `coverage`
  - `score_gate_passed`
  - `can_answer`
  - `grounding_passed`
  - `retrieved_chunks`
  - `citations`
  - `dense_fallback`
- 若某步驟未執行（欄位缺失或為 `None`），UI 明確顯示「未執行」或「N/A」，不得顯示為失敗。
- 除欄位名稱外，亦驗證欄位值：`route` 僅接受合法路由、`dense_top`/`coverage` 僅接受合理數值、Gate 結果依 `bool` 型別處理、Chunk ID 與 `citations` 僅顯示合法識別碼，不直接將任意物件或字典轉成字串顯示。
- 嚴禁顯示完整 `trace`、完整 `ticket` dict、原始敏感問句、API Key、完整 Exception Message 或內部 `SYSTEM_PROMPT`。

### D-C09-03：手動轉人工
- 僅當最近一輪 `prev_response.status == "ABSTAIN"` 且 `handoff_done is False` 時顯示「轉人工」按鈕。
- 點擊後呼叫 `agent.on_handoff_button(prev_response)`（內部產生 `LOW_EVIDENCE_ESCALATION` 工單），並將 `handoff_done = True`。
- 若回傳 `response.ticket is None`（`ticket_store_missing` 或 `ticket_creation_failed`），必須依 `format_agent_output()` 顯示失敗/未取得工單編號訊息與「模擬轉接，未通知任何真人客服。」，**不得**聲稱建單成功。

### D-C09-04：執行模式與依賴
- 預設 `MockLLMProvider` 與 `C_shopassist`（Hybrid Retrieval，Dense 失敗由 C06 Agent 既有 fallback 機制處理）。
- UI 頁面頂部明確標示「目前為離線 Mock LLM 示範模式，未連接真實 LLM API。目前主要驗證系統流程，回答可能不包含完整政策內容。」。
- **依賴狀態**：`requirements.txt` 已新增 `streamlit>=1.35.0`，`.venv` 實裝版本為 `1.67.0`。

### D-C09-05：對話歷史與資料安全
- 對話歷史僅保存於 `st.session_state["messages"]` 供 UI 展示，不寫入磁碟；仍排除完整多輪推理與 Conversation Memory，僅允許 D-C09-07 之有限式 CLARIFY 接續。
- 使用者輸入加入 `messages` 展示前，先經 `src.pii_redactor.redact(user_input).redacted_text` 取得純字串遮蔽結果（UI 與文件同時明確說明 C02 無法保證完整遮蔽姓名、地址與市話）。
- `TicketStore` 維持 B+ 預設：`store_redacted_query=False`、`store_note=False`，並透過 `@st.cache_resource` 取得單程序共用 `threading.Lock` 序列化寫入。

### D-C09-06：基本問候語
- 以 `match_greeting_reply()` 正規化後精確比對純問候/致謝/服務範圍（如「你好」、「謝謝」、「你可以做什麼」），不呼叫 `agent.process()`、不偽造 `AgentResponse` 或閘門紀錄；混合問句（如「你好，我想退貨」）與敏感輸入仍走正常 Agent 流程。

### D-C09-07：有限式 CLARIFY 接續
- 收到 `CLARIFY` 時於 `st.session_state["pending_clarification"]` 保存固定遮蔽後原問句（`base_query`，不覆蓋累積）、`missing_fields`、`confirmed_supplements`、`invalid_attempts` 與 `clarify_rounds`；補充資訊與原問句組合後重新呼叫 `agent.process()`，收到非 `CLARIFY` 狀態、取消或全新/敏感輸入時即清除待補充狀態。

### D-C09-08：CLARIFY 補充辨識與退出策略
- `classify_clarify_input()` 依 `missing_fields`（支援 `receive_date`、`product_category`、`unboxing_status`）區分 `VALID_SUPPLEMENT`、`UNKNOWN_INFORMATION`、`INVALID_SUPPLEMENT`、`NEW_QUERY`（敏感或新問題不攔截）。
- 回答「不知道／忘記了」時提示查看訂單紀錄或物流通知，不重複相同追問；無效補充最多 2 次、有效補充後仍 `CLARIFY` 最多 3 次即退出並清除狀態。有限式追問僅適用 C02 已支援欄位，不具備完整多輪語意理解，Mock 生成品質延後至 M5 驗證。

---

## 3. UI 視覺與例外處理
- **第一則系統訊息**：包含 AI 身分揭露（「本服務由 AI 提供，非真人客服。」）與隨時可轉接真人之說明。
- **四種處置視覺區別**：
  - `✅ ANSWERED`（綠色提示 / 附引用來源）
  - `⚠️ ABSTAIN`（橙色提示 / 附「轉人工」按鈕）
  - `❓ CLARIFY`（藍色提示）
  - `🔄 HANDOFF`（紫色/資訊提示 / 附工單編號或失敗狀態 + 模擬轉接聲明）
- **例外處理**：若 `agent.process()` 或 `on_handoff_button()` 發生未預期例外，UI 僅顯示友善錯誤提示（不含完整 Exception Message 或堆疊追蹤），確保頁面不崩潰。
