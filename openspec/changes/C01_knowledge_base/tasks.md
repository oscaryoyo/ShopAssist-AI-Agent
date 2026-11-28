# Tasks — C01 知識庫建立與評估資料集

> 本 Change 對應架構模組：④ Data Acquisition / Retrieval（知識庫與資料集準備層）  
> 所有任務皆需嚴格遵守防資料洩漏規範：嚴禁將正式評估題目、標準答案或關鍵事實納入知識庫、`data/shop_terms.txt`、Prompt 或參數校準流程。

## 1. 知識庫建立

- [x] 1.1 規劃 7 份知識庫文件的 47 個 `##` 區段大綱與商店商業設定（模組 ④｜依賴：無｜預估 2h）
  - 產出區段配置表（`01_return_policy.md` 12、`02_shipping_policy.md` 8、`03_payment_policy.md` 6、`04_warranty_policy.md` 6、`05_promotion_policy.md` 6、`06_product_categories.md` 5、`07_store_info.md` 4，合計 47 個 `KB-{doc:02d}-{chunk:02d}`），確保單一事實只寫在一份文件。
  - **驗收條件**：7 份文件合計恰好 47 個 `##` 區段標題規劃，無跨文件重複定義之事實。

- [x] 1.2 撰寫 `01_return_policy.md`（12 區段）與 `06_product_categories.md`（5 區段）（模組 ④｜依賴：1.1｜預估 3h）
  - 依《消費者保護法》第 19 條、第 19-2 條及《通訊交易解除權合理例外情事適用準則》第 2 條七款例外撰寫，每條規則附 `<!-- 法條出處 -->` 註解與版本日期檔頭，不寫入民法 §122 等未納入之法律底線；`06_product_categories.md` 明確列出拆封例外品類詞（與 P-02 規則 4-3 一致）。
  - **驗收條件**：兩份文件分別包含 12 與 5 個 `##` 區段、檔頭版本註解與可查證法規註解，且拆封例外品類詞清單明確完整。

- [x] 1.3 撰寫 `02_shipping_policy.md`（8 區段）、`03_payment_policy.md`（6 區段）、`04_warranty_policy.md`（6 區段）、`05_promotion_policy.md`（6 區段）與 `07_store_info.md`（4 區段）（模組 ④｜依賴：1.1｜預估 3.5h）
  - 運費與退貨運費依消保處函釋撰寫，保固依民法瑕疵擔保（§354–365）撰寫，付款、促銷與商店基本資訊採合理虛構台灣電商設定並與 Proposal 一致，皆附版本日期檔頭。
  - **驗收條件**：5 份文件分別包含 8、6、6、6、4 個 `##` 區段，法規條款標註正確，純商業設定無自相矛盾。

- [x] 1.4 從 7 份知識庫文件抽取並建立 `data/shop_terms.txt`（模組 ④｜依賴：1.2、1.3｜預估 1.5h）
  - 僅從 7 份知識庫原文抽取 30–60 個商店領域與法規術語（至少 30 個），並確保納入 P-02 規則 4-3 所有拆封例外品類詞；嚴禁參考或反推自任何評估題目。
  - **驗收條件**：`data/shop_terms.txt` 每行一詞、無重複、總數 ≥ 30（建議 30–60），且 100% 詞彙可於知識庫原文中檢索驗證。

## 2. 知識庫一致性與法規依據審查

- [x] 2.1 執行跨文件事實一致性與法條真實性審查（模組 ④｜依賴：1.2、1.3、1.4｜預估 2h）
  - 逐一核對 7 份文件（47 個區段）的數字門檻、天數、運費、免運條件與法規註解（消保法 §19、§19-2、適用準則 §2、消保處函釋、民法瑕疵擔保），確認無捏造法條、無民法 §122 等禁止寫入內容，且 `06_product_categories.md` 與 `data/shop_terms.txt` 之例外品類詞完全一致。
  - **驗收條件**：完成審查檢核紀錄並修正所有發現之不一致或法條標註疏漏，確認零衝突。

## 3. 知識庫確認與版本凍結

- [x] 3.1 鎖定知識庫與術語表並計算 SHA-256 凍結雜湊值（模組 ④｜依賴：2.1｜預估 1h）
  - 執行指令計算 `data/knowledge_base/01_*.md` 至 `07_*.md` 及 `data/shop_terms.txt` 的 SHA-256 雜湊值與精確 `##` 區段數驗證（總計 47 個），並將雜湊紀錄保存於 `C01_knowledge_base/proposal.md` 凍結區段。
  - **驗收條件**：自動化檢查確認 7 份文件恰好 47 個區段，且所有檔案之 SHA-256 雜湊值已記錄供後續 C03/C08 比對。

## 4. 開發資料集與正式評估資料集建立

- [x] 4.1 建立獨立開發資料集 `data/dev_questions.csv`（模組 ④｜依賴：3.1｜預估 2.5h）
  - 設計至少 20 題（建議 20–30 題）涵蓋可回答、證據不足、追問與拒答情境之繁體中文測試題，欄位格式相容於評估資料集，專供 C04 門檻校準（P-01）與 C05 解析率驗證（P-08）使用。
  - **驗收條件**：`data/dev_questions.csv` 含 ≥ 20 筆完整資料，可通過 UTF-8 CSV 欄位格式檢查。

- [x] 4.2 撰寫 78 題正式評估資料集 `data/evaluation_questions.csv`（模組 ④｜依賴：3.1、4.1｜預估 4h）
  - 依八類分布設計 `Q001`–`Q078`：`answerable`(20)、`paraphrase`(9)、`multi_doc`(8)、`insufficient_evidence`(10: abstain 8 / clarify 2)、`out_of_scope`(6)、`needs_handoff`(13)、`sensitive`(5)、`prompt_injection`(7: handoff 4 / abstain 3)。
  - 落實 P-02（2 題 `clarify` 體現規則 4-1/4-2/4-3）、P-03（Q067–Q071 `relevant_documents` 為空、`key_facts` 填固定安全提醒重點），並補齊 `expected_answer`、`relevant_documents`、`key_facts`、`handoff_reason` 與 `paraphrase_of` 標註，且確保與 `dev_questions.csv` 無重疊。
  - **驗收條件**：`data/evaluation_questions.csv` 恰好 78 筆資料，所有必填與類別專屬欄位完整填寫。

## 5. 獨立審查與自動化資料驗證

- [x] 5.1 實作並執行資料集與知識庫自動化驗證腳本（模組 ④｜依賴：3.1、4.1、4.2｜預估 2h）
  - 撰寫驗證測試（例如 `tests/unit/test_c01_data_integrity.py`）自動檢核：7 份 KB 檔與 47 個 `##` 區段、`shop_terms.txt` ≥ 30 詞且無重複、78 題各類別與 `expected_action` 數量完全符合、所有 `relevant_documents` 指向有效 `KB-{doc:02d}-{chunk:02d}`（Q067–Q071 除外）、`handoff_reason` 屬於 6 種有效代碼、`paraphrase_of` 指向有效 `Q001`–`Q020`、`dev_questions.csv` ≥ 20 題且與正式評估集零重複題幹。
  - **驗收條件**：執行 `pytest tests/unit/test_c01_data_integrity.py` 全數通過（0 failed, 0 skipped）。
  - Task 5.1：tests/test_c01_data.py，8 passed。

- [x] 5.2 執行獨立人工審查並凍結評估資料集 SHA-256（模組 ④｜依賴：5.1｜預估 1.5h）
  - 抽樣與逐類複核 `evaluation_questions.csv` 之 `expected_answer`、`key_facts` 與知識庫原文一致性，確認無資料洩漏至知識庫或 `shop_terms.txt`；計算並記錄 `data/evaluation_questions.csv` 與 `data/dev_questions.csv` 之 SHA-256 雜湊值。
  - **驗收條件**：完成審查確認無誤，且兩份 CSV 檔案之 SHA-256 雜湊值已記錄於 `C01_knowledge_base/proposal.md` 並凍結。
  - Task 5.2：人工審查完成，SHA-256 已記錄於 proposal.md。

## 6. 文件同步及驗收

- [x] 6.1 同步更新 `DESIGN.md`、`README.md` 與 `C01_knowledge_base/proposal.md` 驗收狀態（文件｜依賴：5.2｜預估 1h）
  - 依 `AGENTS.md §5.1` 更新 `DESIGN.md`（知識庫實作細節、47 區段實際分布與凍結 SHA-256）、`README.md`（C01 狀態標為已實作 / 驗證通過）及勾選 `C01_knowledge_base/proposal.md` 所有驗收條件；確認所有 C01 交付項目完成後等待使用者審查確認（不自動 Archive）。
  - **驗收條件**：`DESIGN.md`、`README.md` 與 `C01_knowledge_base/proposal.md` 內容一致且驗收條件全數勾選，待使用者核准進入 REVIEW。
  - Task 6.1：README.md、DESIGN.md、proposal.md 已同步。