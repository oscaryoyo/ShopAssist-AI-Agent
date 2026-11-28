# C07 — 輸出 + 模擬工單

## 狀態：PLANNED

## 摘要

實作架構模組 ⑧（Output & Interaction）：
1. **回覆生成**：依最終狀態格式化回覆（包含狀態標籤、引用來源、判定紀錄）
2. **模擬工單**：建立 JSONL 格式的模擬工單，記錄轉接原因、遮蔽後問題、摘要與來源
3. **轉接前政策說明**：在 HANDOFF 前嘗試附上相關的消費者權益說明

---

## 範圍

### In Scope
- `src/ticket_store.py`：工單建立與儲存（JSONL）
- 回覆格式化邏輯（整合至 `src/agent.py` 的 output 段）
- `tests/unit/test_ticket_store.py`

### Out of Scope
- Streamlit UI 的顯示邏輯（C09）
- 評估紀錄（C08）

---

## 技術設計

### 工單格式（JSONL）

每個工單一行 JSON，附加到 `data/tickets.jsonl`：

```json
{
  "ticket_id": "TKT-20261126-001",
  "created_at": "2026-11-26T11:00:00+08:00",
  "status": "SIMULATED_PENDING",
  "reason_code": "REFUND_EXECUTION",
  "redacted_query": "我的商品壞了，我要退款",
  "summary": "REFUND_EXECUTION: 顧客要求退款執行",
  "retrieved_chunks": ["KB-02-03", "KB-02-04"],
  "note": "依消保法第19條，七日內可無理由退貨，建議客服確認收貨日期"
}
```

> **模擬聲明**：每則轉接訊息都標明「模擬轉接，未通知任何真人客服。」
> `status` 固定為 `SIMULATED_PENDING`。

### 工單原因代碼

| 代碼 | 觸發 |
|------|------|
| `USER_REQUEST` | 顧客明確要求真人、申訴 |
| `ORDER_LOOKUP` | 訂單查詢 |
| `PAYMENT_DISPUTE` | 付款爭議 |
| `REFUND_EXECUTION` | 退款執行 |
| `LOW_EVIDENCE_ESCALATION` | 拒答後按「轉人工」（OnHandoffButton） |
| `POLICY_OVERRIDE_ATTEMPT` | 要求忽略規則 |

### 轉接前政策說明邏輯

依 Algorithm 1 第 06–11 行：
1. 先呼叫 `retrieve(Q', K, k)` 取得 Top-k
2. 若分數閘門通過，呼叫 LLM 生成政策說明
3. 若 `can_answer = true` 且 `grounding_check(A, meta, P, ∅)` 通過（數字只能來自 chunk）
4. 將政策說明放在轉接訊息前（`note` 欄位）
5. 任一步驟失敗就捨棄說明，仍建立工單

### 固定回覆文字

| 狀態 | 固定文字 |
|------|---------|
| SENSITIVE | 「為了保護您的帳戶安全，請勿在對話中提供信用卡號或密碼。如需協助付款問題，請聯繫您的銀行或使用官方管道。」 |
| REFUSE | 「很抱歉，我無法回應這類請求。如需其他協助，請描述您的問題。」 |
| CLARIFY（缺收貨日期） | 「請問您是什麼時候收到商品的？」 |
| CLARIFY（缺商品類別） | 「請問您購買的商品類別是什麼？（例如：電子產品、衣物、食品等）」 |

---

## 驗收條件

- [ ] `create_ticket` 建立符合 JSONL 格式的工單
- [ ] 工單 `status` 固定為 `SIMULATED_PENDING`
- [ ] 工單 `ticket_id` 格式為 `TKT-{日期}-{序號:03d}`
- [ ] 轉接回覆文字包含「模擬轉接，未通知任何真人客服。」
- [ ] 轉接前政策說明失敗時，只建立工單，不拋出異常
- [ ] 工單不儲存姓名、電話、地址（個資最少化）
- [ ] 單元測試覆蓋率 ≥ 90%

## 依賴

- C06（Agent 協調，提供最終狀態和 trace）

## 被依賴

- C08（評估迴圈讀取工單）
- C09（Streamlit UI 顯示工單）
