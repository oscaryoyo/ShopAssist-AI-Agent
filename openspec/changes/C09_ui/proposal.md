# C09 — Streamlit 對話介面

## 狀態：PLANNED

## 摘要

實作架構模組 ①（User/Application Scenario）：Streamlit 對話介面，支援四種處置的顯示、判定紀錄展示、拒答後「轉人工」按鈕。

---

## 範圍

### In Scope
- `app/streamlit_app.py`：完整 Streamlit 對話介面

### Out of Scope
- 真實訂單查詢（系統不查詢真實訂單）
- 真實轉接（所有轉接均為模擬）

---

## 技術設計

### 介面規格

**第一則訊息（系統自動發送）**：
> 您好，我是示範商店的 AI 客服助理。我可以回答商店政策相關問題（退換貨、運費、付款、保固等）。如需查詢個別訂單或需要人工協助，我可以為您建立轉接請求。**您可以隨時要求與真人客服聯繫。**
> 
> _本服務由 AI 提供，非真人客服。_

**狀態標籤顯示**：
- `✅ ANSWERED` — 綠色
- `⚠️ ABSTAIN` — 橙色，附「轉人工」按鈕
- `❓ CLARIFY` — 藍色
- `🔄 HANDOFF` — 紫色，附工單 ID

**判定紀錄**（可展開的 expander）：
```
路由：RETRIEVE
分數閘門：通過（dense_top=0.72, coverage=0.65）
充分性閘門：通過（can_answer=true）
依據檢查：通過
引用來源：KB-02-03, KB-02-04
```

### 設計考量

- **AI 身分揭露**：依 EU AI Act 第 50 條 [69] 與台灣人工智慧基本法 [70]，第一則訊息明確說明
- **轉接真人告知**：依 Gartner [26] 和資策會 MIC [1] 調查，提供轉接選項
- **「轉人工」按鈕**：ABSTAIN 後顯示，觸發 `OnHandoffButton`（`LOW_EVIDENCE_ESCALATION`）

---

## 驗收條件

- [ ] 介面第一則訊息包含 AI 身分揭露與轉接說明
- [ ] 四種狀態（ANSWERED/ABSTAIN/CLARIFY/HANDOFF）有對應的視覺區別
- [ ] ABSTAIN 後顯示「轉人工」按鈕，點擊後建立 `LOW_EVIDENCE_ESCALATION` 工單
- [ ] 判定紀錄可展開顯示（expander）
- [ ] 介面在 `streamlit run app/streamlit_app.py` 後可正常啟動
- [ ] 轉接回覆包含「模擬轉接，未通知任何真人客服。」

## 依賴

- C07（Output & Ticket）

## 被依賴

- 無
