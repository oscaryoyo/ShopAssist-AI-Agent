# C09 — Streamlit 對話介面

## 狀態：IN PROGRESS

## 摘要

實作架構模組 ①（User/Application Scenario）：`app/streamlit_app.py` 對話介面，整合 C06 `ShopAssistAgent`（預設 `MockLLMProvider`、`C_shopassist`、Hybrid Retrieval）與 C07 `output_formatter` / `TicketStore`，支援 AI 身分揭露、四種處置視覺顯示、安全欄位 allowlist 判定紀錄 expander、ABSTAIN 後「轉人工」按鈕及基本例外處理。

---

## 範圍

### In Scope
- `app/streamlit_app.py`：Streamlit 對話介面（含 Session State 隔離與 Mock 模式標示）
- `requirements.txt`：補齊最小必要依賴 `streamlit`（不新增其他前端套件）
- `tests/unit/test_streamlit_app.py`（或整合測試）：使用 Streamlit 內建 `AppTest` 驗證介面、Session 隔離、轉人工與防重複觸發

### Out of Scope
- 真實訂單查詢（系統不查詢真實訂單）
- 真實轉接（所有轉接均為模擬，狀態固定 `SIMULATED_PENDING`）
- 真實 LLM API 呼叫與 M5 正式研究實驗
- 完整多輪推理、Conversation Memory、登入或資料庫持久化（僅允許有限式 CLARIFY 接續）

---

## 設計決策（D-C09-01 至 D-C09-05）

| 編號 | 議題 | 方案摘要 | 狀態 |
|------|------|---------|------|
| **D-C09-01** | Session State | 以 `st.session_state` 保存各 Session 獨立之 `agent`、對話歷史 `messages`、`prev_response` 與 `handoff_done` 旗標，每次新問句重置 `handoff_done` 並於失敗時清除上一輪操作權；單程序以共用 `threading.Lock` 序列化 `TicketStore` 寫入 | ✅ Accepted |
| **D-C09-02** | 判定紀錄 | 採安全欄位與欄位值雙重 allowlist（`route`、`dense_top`、`coverage`、`score_gate_passed`、`can_answer`、`grounding_passed`、`retrieved_chunks`、`citations`、`dense_fallback`），未執行步驟標示「未執行」或「N/A」；回覆文字使用 C07 `format_response()` | ✅ Accepted |
| **D-C09-03** | 手動轉人工 | 沿用 C06 `on_handoff_button()` 與 C07 `TicketStore`；僅於最近一次合法 `ABSTAIN` 後顯示按鈕，成功建立 `LOW_EVIDENCE_ESCALATION` 工單並顯示模擬轉接聲明；`ticket=None` 時不得聲稱成功；以 `handoff_done` 防重複點擊與 rerun 重複建單，不自動重試 | ✅ Accepted |
| **D-C09-04** | 執行模式 | 預設 `MockLLMProvider`、`C_shopassist` 與 Hybrid Retrieval（Dense 失敗由 C06 Agent 既有 fallback 機制處理）；UI 明確標示離線 Mock LLM 示範模式；`requirements.txt` 已新增 `streamlit>=1.35.0`（實裝 `1.67.0`） | ✅ Accepted |
| **D-C09-05** | 對話歷史與資料安全 | 對話歷史僅供 UI 展示，每次 `process()` 僅傳入當前單輪問句（或經有限式 CLARIFY 接續組合），不持久化至磁碟；歷史顯示經 `pii_redactor.redact().redacted_text` 遮蔽（並揭露 C02 無法保證遮蔽人名、地址、市話之限制）；不使用 `unsafe_allow_html=True`；`TicketStore` 維持 B+ 預設 | ✅ Accepted |
| **D-C09-06** | 基本問候語 | 以正規化完整比對處理純問候/致謝/服務範圍詢問，不進 `Agent.process()`；混合問句與敏感/惡意輸入仍走正常 Agent 流程 | ✅ Accepted |
| **D-C09-07** | 有限式 CLARIFY 接續 | 以 `st.session_state["pending_clarification"]` 保存遮蔽後原問句與缺失欄位，支援補充輸入或「取消追問」，組合後重新呼叫 `agent.process()`；不實作完整多輪推理或 Conversation Memory | ✅ Accepted |
| **D-C09-08** | CLARIFY 補充辨識與退出策略 | 依 `missing_fields` 區分 `VALID_SUPPLEMENT` / `UNKNOWN_INFORMATION` / `INVALID_SUPPLEMENT` / `NEW_QUERY`；「不知道/忘記了」不重複相同追問並提供物流提示；無效補充上限 2 次、有效補充仍 CLARIFY 上限 3 次後退出；有限式追問只適用已支援欄位，不具完整多輪語意理解，Mock 品質延後 M5 驗證 | ✅ Accepted |

---

## 驗收條件

- [ ] 介面第一則訊息包含 AI 身分揭露與轉接說明
- [ ] 四種狀態（ANSWERED/ABSTAIN/CLARIFY/HANDOFF）有對應的視覺區別
- [ ] ABSTAIN 後顯示「轉人工」按鈕，點擊後建立 `LOW_EVIDENCE_ESCALATION` 工單
- [ ] 判定紀錄可展開顯示（expander），僅含安全 allowlist 欄位
- [ ] 介面在 `streamlit run app/streamlit_app.py` 後可正常啟動
- [ ] 轉接回覆包含「模擬轉接，未通知任何真人客服。」

## 依賴

- C06（`src/agent.py`、`src/utils/config.py`）
- C07（`src/output_formatter.py`、`src/ticket_store.py`）

## 被依賴

- 無
