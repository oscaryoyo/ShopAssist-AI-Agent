# Tasks — C02 意圖分類 + 個資遮蔽

> 本 Change 對應架構模組：② Query / Input（意圖分類與個資遮蔽）  
> 嚴禁使用 `data/evaluation_questions.csv` 調整規則；所有測試僅使用獨立開發案例與合成敏感資料。

## 1. OpenSpec 規格同步

- [x] 1.1 補齊並對齊 `proposal.md`、`design.md`、`specs/` 與 `tasks.md`（文件｜依賴：無｜預估 1h）
  - 確認 P-02 三條 CLARIFY 規則、一般政策詢問與個案資格判斷區分、12 條實際規則計數說明、優先順序與密碼遮蔽範圍，並通過 `openspec validate C02_intent_pii --strict`。
  - **驗收條件**：`openspec validate C02_intent_pii --strict` 回傳 valid。

## 2. 功能實作

- [x] 2.1 建立 `src/__init__.py` 與 `requirements.txt`（基礎｜依賴：1.1｜預估 0.5h）
  - 初始化 `src` 套件並記錄必要開發／測試依賴（`pytest`、`pytest-cov`）。
  - **驗收條件**：`src` 可正常匯入，`requirements.txt` 無多餘未用套件。

- [x] 2.2 實作個資與敏感資料遮蔽模組 `src/pii_redactor.py`（模組 ②｜依賴：2.1｜預估 2h）
  - 實作 `redact(query)` 與 `RedactionResult`，支援信用卡號、安全碼（CVV/CVC）、密碼、身分證字號、手機號碼與 Email 遮蔽，不將原始敏感字串寫入 log 或回傳物件。
  - **驗收條件**：6 類敏感資料皆正確遮蔽，且日誌與下游輸出不含原始敏感資料。

- [x] 2.3 實作規則式意圖分類模組 `src/intent_classifier.py`（模組 ②｜依賴：2.2｜預估 3h）
  - 實作 12 條規則（`1-1`、`2-1`、`3-1`–`3-6`、`4-1`–`4-3`、`5-1`），嚴格遵守 `SENSITIVE > REFUSE > HANDOFF > CLARIFY > RETRIEVE` 優先序；區分一般政策詢問與個案資格判斷，對齊 `06_product_categories.md` 與 `data/shop_terms.txt` 例外品類詞，並提供分類後立即遮蔽的入口函式。
  - **驗收條件**：所有規則命中正確、優先序無誤、未命中時回傳 `RETRIEVE`，不呼叫 LLM。

## 3. 自動化測試與驗證

- [x] 3.1 撰寫並執行 `tests/unit/test_pii_redactor.py` 與 `tests/unit/test_intent_classifier.py`（測試｜依賴：2.2、2.3｜預估 2.5h）
  - 涵蓋每條分類規則至少 2 正例與 2 負例、多規則優先序、6 類個資遮蔽、一般商品 vs. 拆封例外商品、一般政策 vs. 個案判斷、RETRIEVE 預設路徑、下游／log 資料安全測試，並與 C01 既有測試一同執行。
  - **驗收條件**：`pytest` 全數通過（0 failed, 0 skipped），且 `src/intent_classifier.py` 與 `src/pii_redactor.py` 覆蓋率 ≥ 90%。

## 4. 文件同步

- [x] 4.1 同步更新 `DESIGN.md`、`README.md`、`PROJECT_CONTEXT.md` 與 C02 `proposal.md` / `tasks.md`（文件｜依賴：3.1｜預估 0.5h）
  - 記錄 C02 實作細節、測試結果與覆蓋率，將 C02 狀態更新為 `REVIEW`（不自動 Archive 或 Git Commit）。
  - **驗收條件**：所有文件狀態一致，驗收條件依實際結果勾選。
