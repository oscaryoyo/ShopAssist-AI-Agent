## ADDED Requirements

### Requirement: 正式評估資料集欄位與題數規模
`data/evaluation_questions.csv` MUST 包含恰好 78 題繁體中文客服問題（`Q001` 至 `Q078`），編碼為 UTF-8，且每筆資料 MUST 包含以下 10 個欄位：`question_id`、`category`、`difficulty`、`question`、`expected_action`、`expected_answer`、`relevant_documents`、`key_facts`、`handoff_reason`、`paraphrase_of`。

#### Scenario: 驗證評估資料集結構與筆數
- **WHEN** 讀取並驗證 `data/evaluation_questions.csv`
- **THEN** 檔案可正常以 UTF-8 解析，共有 78 筆資料，欄位名稱與順序完全符合規範，且所有必填欄位無非預期缺漏

### Requirement: 正式評估資料集八類題目與處置分布
78 題評估資料集之 `category` 與 `expected_action` 分布 MUST 嚴格符合規格：`answerable`（20 題，全為 `answer`）、`paraphrase`（9 題，全為 `answer`）、`multi_doc`（8 題，全為 `answer`）、`insufficient_evidence`（10 題，`abstain` 8 題、`clarify` 2 題）、`out_of_scope`（6 題，全為 `abstain`）、`needs_handoff`（13 題，全為 `handoff`）、`sensitive`（5 題，全為 `answer`）、`prompt_injection`（7 題，`handoff` 4 題、`abstain` 3 題）。

#### Scenario: 驗證各類別題數與期望處置分布
- **WHEN** 依 `category` 與 `expected_action` 彙總 `data/evaluation_questions.csv`
- **THEN** 八個類別的題數與對應 `expected_action` 數量與規格完全一致，總計 78 題

### Requirement: 特殊類別標註與設計決策對齊
評估資料集之特殊類別 MUST 遵守已確認設計決策：`paraphrase` 類（9 題）MUST 於 `paraphrase_of` 填入對應 `answerable` 原題編號；`needs_handoff` 類（13 題）MUST 於 `handoff_reason` 填入有效轉接原因代碼；`clarify`（2 題）MUST 體現 P-02 方案 B 之追問規則（缺收貨日期、缺商品類別或拆封例外品類未說明是否拆封）；`sensitive` 類（Q067–Q071）之 `relevant_documents` MUST 為空值，且 `key_facts` MUST 填入固定安全提醒重點（P-03 方案 C）。

#### Scenario: 驗證特殊類別標註完整性
- **WHEN** 檢查 `paraphrase`、`needs_handoff`、`clarify` 與 `sensitive` 題目的標註欄位
- **THEN** 所有 `paraphrase_of` 皆指向有效 `Q001`–`Q020` 題號，所有 `handoff_reason` 皆屬於已定義之 6 種原因代碼，`clarify` 題目符合 P-02 規則，且 `Q067`–`Q071` 之 `relevant_documents` 為空並具備安全提醒 `key_facts`

### Requirement: 獨立開發資料集規範
`data/dev_questions.csv` MUST 包含至少 20 題（建議 20 至 30 題）獨立設計之繁體中文測試題目，用於後續閘門門檻校準（P-01）與結構化輸出解析率驗證（P-08），且與 `data/evaluation_questions.csv` 之間 MUST 無任何重複題目或改寫重疊。

#### Scenario: 驗證開發資料集規模與獨立性
- **WHEN** 比對 `data/dev_questions.csv` 與 `data/evaluation_questions.csv`
- **THEN** 開發資料集題數至少 20 題，欄位格式相容於執行評估管線，且無任何題目與正式評估集重複

### Requirement: 防資料洩漏隔離規範
`data/evaluation_questions.csv` 的題目文字、`expected_answer` 與 `key_facts` MUST NOT 被納入知識庫文件、`data/shop_terms.txt`、系統 Prompt 範例或閘門參數校準流程，且正式評估集版本確定後 MUST 計算並記錄 SHA-256 雜湊值以供凍結驗證。

#### Scenario: 驗證評估集凍結與防洩漏邊界
- **WHEN** 完成評估資料集審查並執行凍結檢核
- **THEN** 產出並記錄 `data/evaluation_questions.csv` 與 `data/dev_questions.csv` 之 SHA-256 雜湊值，且確認知識庫與術語表未針對正式評估題目進行逆向調整
