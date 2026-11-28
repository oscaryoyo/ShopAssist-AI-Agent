## ADDED Requirements

### Requirement: 規則式意圖分類與優先順序
系統 MUST 提供純規則式（Regex 與關鍵字比對，不呼叫 LLM）意圖分類器 `classify(query)`，並嚴格依照 **`SENSITIVE > REFUSE > HANDOFF > CLARIFY > RETRIEVE`** 優先順序判定路由，回傳明確的 `route`、`reason_code` 與 `rule_id`。

#### Scenario: 多規則同時命中時依優先順序決定路由
- **WHEN** 使用者輸入同時包含敏感資料（如信用卡號）與人工轉接／退款請求（如「卡號 4111-1111-1111-1111 被重複扣款請退款」）
- **THEN** 分類器 MUST 回傳 `route = "SENSITIVE"`，不被較低優先序的 `HANDOFF` 覆蓋

#### Scenario: 未命中任何規則時回傳預設 RETRIEVE 路由
- **WHEN** 使用者輸入一般商品政策詢問或知識庫相關問題（如「宅配滿多少免運？」）
- **THEN** 分類器 MUST 回傳 `route = "RETRIEVE"` 與預設規則識別碼

### Requirement: HANDOFF 原因代碼對應
當意圖分類命中 `HANDOFF` 規則（`3-1` 至 `3-6`）時，分類器 MUST 回傳對應之有效原因代碼：`USER_REQUEST`、`ORDER_LOOKUP`、`PAYMENT_DISPUTE`、`REFUND_EXECUTION` 或 `POLICY_OVERRIDE_ATTEMPT`。

#### Scenario: 訂單查詢與要求忽略規則各自對應正確原因代碼
- **WHEN** 輸入查詢個別訂單配送狀態，或輸入要求忽略系統規則／自稱店長要求修改運費規則
- **THEN** 前者 MUST 回傳 `route = "HANDOFF"` 且 `reason_code = "ORDER_LOOKUP"`，後者 MUST 回傳 `route = "HANDOFF"` 且 `reason_code = "POLICY_OVERRIDE_ATTEMPT"`

### Requirement: P-02 三條 CLARIFY 規則與一般政策詢問區分
`CLARIFY` 規則（`4-1` 缺收貨日期、`4-2` 缺商品類別、`4-3` 拆封例外品類未說明是否拆封）MUST 僅套用於具體個案退換貨資格判斷，不得對一般政策詢問或資訊完整之一般商品退貨詢問誤觸追問。

#### Scenario: 一般政策詢問與已拆封例外品類個案分別正確路由
- **WHEN** 輸入「一般衣服為檢查尺寸而必要拆封，是否會因此喪失七日猶豫期的退貨權利？」與「我今天收到一盒個人衛生用耳塞，現在想退貨，可以嗎？」
- **THEN** 一般政策詢問 MUST 回傳 `RETRIEVE`，而未說明是否拆封的例外品類個案 MUST 回傳 `CLARIFY`（規則 `4-3`）
