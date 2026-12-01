# C09 實作任務清單（Tasks）

> **狀態**：已完成實作與驗收測試（REVIEW），待人工結案。

---

## Phase 1：UI 初始化與 Session State
- [x] 1.1 於 `requirements.txt` 補齊最小依賴 `streamlit>=1.35.0` 並於 `.venv` 安裝驗證
- [x] 1.2 建立 `app/streamlit_app.py`，實作頁面標題、Mock 模式明確標示與第一則 AI 身分揭露訊息
- [x] 1.3 實作 `st.session_state` 初始化（每 Session 獨立 `ShopAssistAgent`、`TicketStore` B+ 預設、`messages`、`prev_response`、`handoff_done`）

## Phase 2：對話輸出、判定紀錄與轉接
- [x] 2.1 實作單輪問答流程：使用者輸入經 `pii_redactor.redact()` 遮蔽後展示、`agent.process()` 僅傳入當前問句、`format_response()` 格式化回覆與四種狀態視覺標籤（含 `SENSITIVE` 與 `REFUSE`）
- [x] 2.2 實作安全欄位 allowlist `build_trace_summary()` 與判定紀錄 `st.expander`（未執行步驟標示「未執行」或「N/A」）
- [x] 2.3 實作 `ABSTAIN` 後「轉人工」按鈕（呼叫 `on_handoff_button()`、防重複點擊與 rerun 重複建單、`ticket=None` 失敗處理、模擬轉接聲明）與基本例外處理

## Phase 3：測試、啟動驗證與文件同步
- [x] 3.1 使用 Streamlit 內建 `AppTest` 撰寫測試（含初始 AI 身分揭露、四種處置、`SENSITIVE`/`REFUSE`、引用與判定紀錄 allowlist、`ABSTAIN` 後手動轉人工、工單失敗、rerun 不重複處理/建單、Session 隔離、隔離工單路徑）
- [x] 3.2 驗證 `streamlit run app/streamlit_app.py --server.headless true` 可正常啟動且執行 Full Regression 測試通過
- [x] 3.3 同步 `PROJECT_CONTEXT.md`、`DESIGN.md`、`README.md` 與 C09 規格文件狀態
