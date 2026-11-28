## ADDED Requirements

### Requirement: 敏感資料與個資偵測遮蔽
系統 MUST 提供 `redact(query)` 函式，針對信用卡號（13–19 位數字含分隔格式）、安全碼（CVV/CVC）、密碼（`密碼`／`password` 等）、台灣身分證字號、手機號碼與 Email 進行偵測與遮蔽，分別替換為 `[CARD_REDACTED]`、`[CVV_REDACTED]`、`[PASSWORD_REDACTED]`、`[ID_REDACTED]`、`[PHONE_REDACTED]` 與 `[EMAIL_REDACTED]`。

#### Scenario: 遮蔽六類敏感資料與個資
- **WHEN** 輸入包含合成信用卡號、CVV 安全碼、合成密碼、合成身分證字號、手機號碼或 Email
- **THEN** `redact(query)` 回傳的 `redacted_text` MUST 不包含任何原始敏感數值，且以對應的 `[..._REDACTED]` 標記取代

### Requirement: 原始敏感資料不外洩至下游與日誌
意圖分類讀取原始輸入後，MUST 立即執行遮蔽；下游模組、回傳結構之安全欄位與系統日誌 MUST 僅取得遮蔽後的文字，不得寫入原始敏感輸入。

#### Scenario: 流程整合與日誌記錄不洩漏原始敏感字串
- **WHEN** 執行分類與遮蔽流程並檢查輸出及日誌紀錄
- **THEN** 下游取得的文字與日誌紀錄中 MUST 完全不含原始卡號、安全碼、密碼、身分證字號、手機號碼或 Email
