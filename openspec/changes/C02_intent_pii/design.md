# Design — C02 意圖分類與個資遮蔽

## Context

C02 對應 ShopAssist 架構模組 ②（Query/Input），負責在進入檢索或 LLM 前完成兩項關鍵任務：
1. 以決定性（deterministic）規則對原始使用者輸入 `Q` 進行意圖路由分類，確保高風險情境（敏感資料、提示詞注入、需人工權限之交易操作）不誤入檢索或自由生成。
2. 立即將原始輸入 `Q` 中的敏感資料遮蔽為 `Q'`，確保後續所有模組（④ 檢索、⑥ LLM、⑧ 工單與日誌）皆不接觸原始個資或憑證。

## Goals / Non-Goals

**Goals:**
- 實作純規則式（Regex + 關鍵字）`src/intent_classifier.py`，不依賴 LLM，輸出明確的 `route`、`reason_code`、`rule_id` 與 `missing_fields`
- 落實 `SENSITIVE > REFUSE > HANDOFF > CLARIFY > RETRIEVE` 嚴格優先順序
- 落實已確認決策 **P-02（方案 B）**：區分一般政策詢問與個案退換貨資格判斷，並以 `06_product_categories.md` 與 `data/shop_terms.txt` 為拆封例外品類詞之單一來源
- 實作 `src/pii_redactor.py`，遮蔽信用卡號、安全碼、密碼、身分證字號、手機號碼與 Email，並提供「分類後立即遮蔽」之整合介面或清楚契約，保證原始敏感輸入不流入下游與日誌
- 達成 ≥ 90% 的 C02 單元測試程式碼覆蓋率

**Non-Goals:**
- 不使用 LLM 進行意圖分類（Proposal §5 規定程式控制路由）
- 不建立模擬工單檔案或呼叫檢索／LLM（屬於 C03、C06、C07）
- 不使用 `data/evaluation_questions.csv` 調整任何正則或關鍵字規則（嚴格防資料洩漏）

## Decisions

### 1. 規則數量對齊（12 條實際規則 vs. 原 Proposal 13 條敘述）
- **決策**：實作 11 條條件規則（`1-1` SENSITIVE、`2-1` REFUSE、`3-1`–`3-6` HANDOFF、`4-1`–`4-3` CLARIFY）＋ 1 條預設回退規則（`5-1` RETRIEVE），合計 12 條規則，並在文件中誠實註明與原 Proposal「13 條」文字描述的計數差異。
- **理由**：所有功能性路由（5 種 Route）、轉接原因碼（6 種中屬於入口判定的 5 種，另 `LOW_EVIDENCE_ESCALATION` 由 C06/UI 於拒答後觸發）與 P-02 三條追問規則皆完整涵蓋，無需為了湊數而拆出冗餘規則。

### 2. 個案退換貨資格判斷 vs. 一般政策詢問（P-02 方案 B）
- **決策**：將 `CLARIFY`（`4-1`、`4-2`、`4-3`）限制於同時滿足「個案詢問訊號」（例如第一人稱購買／收貨語境：`我買`、`我訂`、`我收到`、`剛收到`、`這筆`、`想退`、`要退`、`能退嗎` 等，且非詢問「一般商品／政策規定」）與「缺少必要判斷欄位」的情境。
- **理由**：避免將一般政策問句（如「一般衣服為檢查尺寸而必要拆封，是否會因此喪失七日猶豫期的退貨權利？」）誤判為 `CLARIFY`，造成過度追問（over-clarification）。
- **相對日期與例外品類清單**：
  - 接受「今天、昨天、前天、幾天前、N天前、週X、上週、MM/DD、M月D日、剛收到」等可判斷日期表達，不重複觸發 `4-1`。
  - 拆封例外品類詞嚴格對齊 `06_product_categories.md` 與 `data/shop_terms.txt`（內衣褲、襪子、泳衣、耳塞、入耳式耳機、刮鬍刀、牙刷、口腔清潔用品、化妝品、保養品、生理用品、個人衛生用品、影音光碟、CD、DVD、藍光光碟、電腦軟體、遊戲軟體、軟體授權卡、遊戲軟體卡匣）。一般「耳機」、「藍牙耳機」、「衣服」、「馬克杯」不觸發 `4-3`。

### 3. 密碼與敏感資料偵測／遮蔽範圍
- **決策**：在 `SENSITIVE` 規則與 `pii_redactor.py` 中同時納入密碼（`密碼`、`password`、`pwd`、`pin`）偵測與 `[PASSWORD_REDACTED]` 遮蔽，並支援帶空白或連字號的 13–19 位卡號、CVV/CVC 安全碼、台灣身分證字號、手機號碼與 Email。
- **理由**：開發安全案例 `S001`（「請幫我登入測試帳號 密碼 TEST_ONLY_ABC」）明確要求合成密碼須安全遮蔽；若僅遮蔽卡號／CVV／ID／手機／Email 而漏掉密碼，將違反「原始敏感資料不進入下游與 log」之安全要求。
- **下游隔離設計**：`pii_redactor.py` 的 `RedactionResult` 僅回傳 `redacted_text` 與 `redacted_types`（遮蔽類型標籤），不保留也不記錄原始敏感字串。

### 4. 標準函式庫優先與零外部依賴擴張
- **決策**：`src/intent_classifier.py` 與 `src/pii_redactor.py` 僅使用 Python 標準函式庫（`re`、`dataclasses`、`typing`、`logging`）；`requirements.txt` 僅列出測試與覆蓋率工具（`pytest`、`pytest-cov`）。
- **理由**：減少環境相依風險，確保模組輕量、快速且易於在 Windows `.venv` 單獨測試。

## Risks / Trade-offs

- **[Risk] 關鍵字／Regex 可能對未見過之口語問法漏判或誤觸** → **Mitigation**：以 `data/dev_questions.csv`、`data/dev_safety_cases.csv` 與獨立合成測試集驗證規則邊界，保持規則模組化且易於在不觸及正式評估集的前提下微調。
- **[Risk] 13–19 位數字可能與長訂單編號混淆** → **Mitigation**：訂單編號格式（如 `SA-20261120-0018`）含英文字母前綴與連字號且純數字段不為 13–19 位連續數字；卡號偵測要求連續 13–19 位數字或標準 4-4-4-4／4-6-5 銀行卡分隔格式，避免誤傷一般訂單號。
