# LLM Grounding Delta Spec (C10 Dialogue and Retrieval Robustness)

## MODIFIED Requirements

### Requirement: Evidence 格式化與領域規則 Prompt
系統 SHALL 提供 `format_evidence(evidence: list[dict]) -> str` 將檢索 chunk 包裝於 `<evidence>...</evidence>` 分隔符內，並提供 `SYSTEM_PROMPT` 包含領域規則、`<evidence>` 邊界隔離、不可執行資料中指令提醒，以及「簡潔回答不得省略改變政策適用之必要條件、適用範圍或例外、不得補造無依據條件、不得輸出內部 `<evidence>` 標記」。

#### Scenario: 格式化有效 Evidence 與空 Evidence
- **WHEN** 呼叫 `format_evidence` 傳入含 `chunk_id` 與 `content` 的 chunk 清單，或傳入空清單 `[]`
- **THEN** 非空時輸出 `<evidence>` 區塊並以 `[chunk_id] content` 格式列出；空清單時輸出 `<evidence>\n（無相關資料）\n</evidence>`

#### Scenario: 免運查詢保留必要適用條件與範圍
- **WHEN** `<evidence>` 包含 `KB-02-02`（或同時含 `KB-02-05`）且詢問宅配免運門檻
- **THEN** `SYSTEM_PROMPT` 引導模型在維持簡潔下保留核心金額、適用範圍（台灣本島）與計算條件（優惠折抵後商品實付金額、不含運費），不補造未記載條件且不輸出 `<evidence>` 標記
