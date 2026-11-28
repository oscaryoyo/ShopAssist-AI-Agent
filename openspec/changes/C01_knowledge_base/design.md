# Design — C01 知識庫建立與評估資料集

## Context

C01 是 ShopAssist（架構模組 ④ Data Acquisition/Retrieval 之資料層）的基礎 Change，目標是在實作任何檢索或 Agent 程式碼前，建立並凍結示範商店政策知識庫、商店領域術語表、獨立開發資料集與 78 題正式評估資料集（詳見 `proposal.md` 及 `docs/DESIGN_DECISIONS_ACCEPTED.md` 中 P-01 至 P-04）。

## Goals / Non-Goals

**Goals:**
- 產出 7 份符合台灣消保法與民法規範之虛構台灣電商政策 Markdown 文件，精確切分為 47 個 `##` 知識區段（`KB-01-01` 至 `KB-07-04`）
- 產出僅衍生自知識庫的 `data/shop_terms.txt`（30–60 詞），並與 P-02 規則 4-3 的拆封例外品類詞一致
- 產出 78 題正式評估集（`data/evaluation_questions.csv`）與獨立開發集（`data/dev_questions.csv`，≥ 20 題），完成獨立審查與 SHA-256 版本凍結

**Non-Goals:**
- 不在本 Change 建立 BM25 / Dense 向量索引或實作 `src/retriever.py`（屬於 C03）
- 不在本 Change 實作意圖分類規則或執行門檻校準（屬於 C02、C04）
- 本階段僅完成 OpenSpec 規劃文件，不直接產出正式資料檔案

## Decisions

### 1. 知識庫 47 個區段配置與法規／商業設定邊界（Proposal §2.E、§4 Q2、DESIGN.md §8）
- **決策**：維持 7 份文件總計 47 個 `##` 區段之配置，並將每份文件區段數固定為：`01_return_policy.md`（12）、`02_shipping_policy.md`（8）、`03_payment_policy.md`（6）、`04_warranty_policy.md`（6）、`05_promotion_policy.md`（6）、`06_product_categories.md`（5）、`07_store_info.md`（4），合計 47 個。
- **理由**：固定區段數可確保 `KB-{doc:02d}-{chunk:02d}` 編號穩定，利於人工標註 `relevant_documents` 及後續 `grounding_checker` 驗證引用有效性。
- **法規與商業設定原則**：
  - 涉及消費者法定權利部分，僅引用可查證之現行條文與主管機關函釋：《消費者保護法》第 19 條（七日解除權）、第 19-2 條（退款與回復原狀）、《通訊交易解除權合理例外情事適用準則》第 2 條（七款合理例外情事）、行政院消保處關於退貨運費負擔之函釋、以及《民法》第 354 至 365 條（物之瑕疵擔保責任）。
  - 純商業設定（如示範商店名稱「安心購生活館」或同等級虛構名稱、免運門檻、超商取貨限制、付款方式、折價券使用門檻、客服時間）提出合理電商設定並與 Proposal 一致，且遵守「單一事實只寫在一份文件」及「不寫民法 §122 等未納入之法律底線」。
- **替代方案**：動態依字數切分 chunk → 捨棄，因無法保證每個 chunk 為完整語意單位，且會破壞 `KB-{doc:02d}-{chunk:02d}` 的可讀引用契約。

### 2. 拆封例外品類與商店術語表連動設計（P-02 方案 B、P-04 方案 B）
- **決策**：在 `06_product_categories.md` 中明確定義七種合理例外情事，並列出具體「已拆封不適用七日猶豫期」商品關鍵字（如內衣褲、耳塞、影音光碟、電腦軟體、個人衛生用品等）；完成 7 份知識庫後，再單向抽取 30–60 個術語建立 `data/shop_terms.txt`。
- **理由**：避免 `jieba` 預設詞典誤切台灣電商與消保法專有名詞（如「猶豫期」、「解除契約」、「瑕疵擔保」、「超商取貨」），同時確保 C02 意圖規則 4-3 與知識庫、BM25 詞彙完全對齊。
- **防洩漏約束**：詞表建立過程嚴禁參考 `evaluation_questions.csv`。

### 3. 評估資料集與開發資料集雙軌隔離設計（Proposal §5 p.39、P-01、P-03）
- **決策**：先設計並建立 `data/dev_questions.csv`（20–30 題，涵蓋可回答、證據不足、追問與拒答情境），再獨立設計 `data/evaluation_questions.csv`（78 題），兩者題幹與關鍵事實不重疊。
- **理由**：防止 C04 校準 `dense_threshold` / `coverage` 或 C05 調整 `<<ANSWER_META>>` 格式解析率時對正式評估集過擬合（data leakage）。
- **特殊類別設計**：
  - `clarify`（2 題）：體現 P-02 方案 B（例如 1 題缺收貨日期或商品類別、1 題提及拆封例外品類但未說明是否拆封）。
  - `sensitive`（Q067–Q071，5 題）：依 P-03 方案 C，`relevant_documents` 留空，`key_facts` 填入固定安全提醒三大重點（拒收卡號/密碼、安全替代管道、如需帳務協助可轉真人）。

### 4. 獨立審查與自動化驗證機制
- **決策**：在凍結版本前，對知識庫進行「跨文件一致性與法規依據人工審查」，並以自動化驗證腳本檢查 CSV schema、題數分布、欄位完整性、Chunk ID 參照有效性、術語表數量及資料集零重疊，最後產出 SHA-256 雜湊清單記錄於 `C01_knowledge_base/proposal.md`（或版本紀錄）。
- **理由**：78 題與 47 個 chunk 的交叉參照若僅靠人工檢查極易出現拼寫或編號錯誤，自動化檢核可將格式錯誤降至零。

## Risks / Trade-offs

- **[Risk] 知識庫條款撰寫過於簡略導致 `multi_doc` 題目無法跨文件串連，或過於繁瑣導致 `insufficient_evidence` 題目意外變為可回答** → **Mitigation**：撰寫知識庫前先規劃好 47 個區段的主題邊界，並在設計 `insufficient_evidence`（10 題）時刻意挑選知識庫未涵蓋的細節（例如特定海外離島特殊運費、未寫入的延長保固方案），於獨立審查階段雙向驗證。
- **[Risk] 評估資料集標註者與知識庫撰寫者為同一流程，可能無意間讓問句用詞與知識庫完全相同（降低檢索鑑別度）** → **Mitigation**：刻意區分 `answerable`（20 題）與 `paraphrase`（9 題，使用口語化與同義詞改寫），並由獨立審查階段檢視語句自然度與難度分級（easy / medium / hard）。
- **[Risk] 拆封例外品類詞定義不一致導致 C02 規則 4-3 誤判** → **Mitigation**：將 `06_product_categories.md` 的例外品類清單作為單一真實來源（Single Source of Truth），直接同步至 `data/shop_terms.txt` 並在驗收時逐詞比對。
