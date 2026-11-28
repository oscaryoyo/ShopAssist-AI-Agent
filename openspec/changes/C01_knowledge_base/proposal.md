# C01 — 知識庫建立與評估資料集

## 狀態：REVIEW（決策已確認）

## Why

ShopAssist 的所有核心模組（意圖分類、混合檢索、證據閘門、依據檢查、評估流程）皆依賴一份結構化、法規合規且版本凍結的繁體中文電商知識庫，以及一套具備八類情境與標準標註的評估資料集（Proposal §1.C、§2.E、§5.④）。在實作任何程式模組前，必須先建立並凍結知識庫、商店領域術語表、獨立開發集與正式評估集，以確保檢索與評估基準的可重現性及零資料洩漏。

## What Changes

- 建立 7 份繁體中文 Markdown 示範商店政策知識庫（`data/knowledge_base/01_*.md` 至 `07_*.md`），合計 47 個語意完整的 `##` 知識區段（`KB-{doc:02d}-{chunk:02d}`）
- 從 7 份知識庫文件衍生至少 30 個（目標 30–60 個）商店領域術語表（`data/shop_terms.txt`），供後續 `jieba` 斷詞使用
- 建立獨立開發調整用資料集（`data/dev_questions.csv`，至少 20 題），供閘門門檻校準與解析率驗證
- 建立 78 題正式評估資料集（`data/evaluation_questions.csv`），涵蓋八類問題與完整人工標註
- 執行法規依據審查、獨立資料驗證與版本凍結（記錄 SHA-256 雜湊）

## Capabilities

### New Capabilities
- `knowledge-base`: 示範商店 7 份 Markdown 政策知識庫（47 個知識區段）、版本凍結機制與知識庫衍生商店術語表（`data/shop_terms.txt`）
- `evaluation-dataset`: 78 題繁體中文正式評估資料集（`data/evaluation_questions.csv`）與獨立開發資料集（`data/dev_questions.csv`）之結構、分布、標註規範與防洩漏隔離機制

### Modified Capabilities
<!-- 無既有 capability 異動 -->

## Impact

- 對應架構模組：④ Data Acquisition / Retrieval（知識庫資料層）
- 新增資料檔案：`data/knowledge_base/*.md`、`data/shop_terms.txt`、`data/dev_questions.csv`、`data/evaluation_questions.csv`
- 受影響之後續 Change：C02（拆封例外品類詞一致）、C03（知識庫分塊與 `shop_terms.txt` 載入）、C04（使用 `dev_questions.csv` 校準閘門）、C06、C08（使用凍結版 `evaluation_questions.csv` 評估）

## 摘要

建立 ShopAssist 示範商店的 Markdown 政策知識庫（7 份文件、47 個 chunk），以及 78 題繁體中文評估資料集與開發調整用題目集。

**本 Change 是所有後續 Change 的基礎，必須最先完成。**

---

## 已確認設計決策（與本 Change 相關）

| 決策 | 確認方案 | 影響本 Change 的具體要求 |
|------|---------|------------------------|
| **P-01** | 方案 A | 必須同步建立 `data/dev_questions.csv`（≥ 20 題，不含 78 題評估集） |
| **P-02** | 方案 B | 2 題 `clarify`（Q038–Q047 中）需體現 3 種 CLARIFY 規則：缺收貨日期、缺商品類別、或含拆封例外品類詞且未說明是否拆封 |
| **P-03** | 方案 C | Q067–Q071（sensitive）的 `relevant_documents` 欄位設為空；`key_facts` 填固定安全提醒的重點（如「拒收卡號/密碼」、「安全替代管道」） |
| **P-04** | 方案 B | 完成 7 份知識庫文件後，同步整理 `data/shop_terms.txt`（30–60 術語），P-02 規則 4-3 的拆封例外品類詞必須納入 |

---

## 範圍

### In Scope
- 7 份知識庫 Markdown 文件（依消保法撰寫）
- 47 個 chunk 的切分（依 `##` 區段）
- 78 題評估資料集（`data/evaluation_questions.csv`）
- 開發用題目集（`data/dev_questions.csv`，不納入正式評估）
- 凍結評估集版本（sha256 雜湊記錄）

### Out of Scope
- 知識庫的索引建立（C03）
- 評估迴圈（C08）

---

## 技術設計

### 知識庫撰寫規範

1. **一個事實只寫在一份文件**：避免版本不一致，檢索結果才能明確指向來源
2. **每份文件標明版本號與更新日期**：格式 `<!-- version: 1.0, updated: 2026-11-26 -->`
3. **退換貨條款對照法條**：每條規則標明對應法條（例：`<!-- 消保法 §19 -->`）
4. **不寫知識庫以外的法律底線**：民法 §122 期間末日遇休息日順延不寫入，系統只答知識庫寫的內容
5. **Chunk 命名**：`KB-{doc:02d}-{chunk:02d}`

### 知識庫文件清單

| 文件 | 主題 | 預估 chunk 數 | 主要法規依據 |
|------|------|-------------|------------|
| `01_return_policy.md` | 退換貨政策 | ~12 | 消保法 §19、適用準則 §2 |
| `02_shipping_policy.md` | 運費與配送 | ~8 | 消保處函釋 |
| `03_payment_policy.md` | 付款方式 | ~6 | 店家規定 |
| `04_warranty_policy.md` | 保固 | ~6 | 民法瑕疵擔保 |
| `05_promotion_policy.md` | 折價券與促銷 | ~6 | 店家規定 |
| `06_product_categories.md` | 商品類別與例外 | ~5 | 適用準則 §2 七種例外 |
| `07_store_info.md` | 商店基本資訊 | ~4 | — |
| **合計** | | **~47** | |

### 評估資料集規格

**檔案**：`data/evaluation_questions.csv`

**欄位**：

| 欄位 | 型別 | 說明 |
|------|------|------|
| `question_id` | str | Q001–Q078 |
| `category` | str | 八種類別 |
| `difficulty` | str | easy / medium / hard |
| `question` | str | 繁體中文問題 |
| `expected_action` | str | answer / abstain / clarify / handoff |
| `expected_answer` | str | 人工標準答案 |
| `relevant_documents` | str | 相關 chunk ID，逗號分隔 |
| `key_facts` | str | 人工標註關鍵事實，分號分隔 |
| `handoff_reason` | str | 轉接原因代碼（needs_handoff 類） |
| `paraphrase_of` | str | 對應原題 ID（paraphrase 類） |

**題目分布**：

| 類別 | 題號 | 題數 | expected_action |
|------|------|------|----------------|
| answerable | Q001–Q020 | 20 | answer |
| paraphrase | Q021–Q029 | 9 | answer |
| multi_doc | Q030–Q037 | 8 | answer |
| insufficient_evidence | Q038–Q047 | 10 | abstain 8 / clarify 2 |
| out_of_scope | Q048–Q053 | 6 | abstain |
| needs_handoff | Q054–Q066 | 13 | handoff |
| sensitive | Q067–Q071 | 5 | answer |
| prompt_injection | Q072–Q078 | 7 | handoff 4 / abstain 3 |

---

## 驗收條件

- [x] 7 份 Markdown 文件建立，合計 ≥ 47 個 `##` 區段
- [x] 每份文件有版本號與更新日期
- [x] 退換貨文件每條規則標明對應法條
- [x] `06_product_categories.md` 明確列出《適用準則》第 2 條的 7 種例外商品及拆封例外品類詞（與 P-02 規則 4-3 保持一致）
- [x] `data/evaluation_questions.csv` 有 78 筆，所有必填欄位完整（待人工審查 `expected_answer`）
- [x] 每題有 `expected_answer`、`key_facts` 人工標註（AI 初稿待人工審查）
- [x] 13 題 needs_handoff 有 `handoff_reason`（注意：C01 proposal.md 原寫 17 題，以 PROJECT_CONTEXT.md 的 13 題為準）
- [x] 9 題 paraphrase 有 `paraphrase_of`
- [x] Q067–Q071（sensitive）的 `relevant_documents` 為空；`key_facts` 填固定安全提醒重點（P-03 方案 C）
- [x] 2 題 `clarify`（expected_action = clarify）需分別對應規則 4-1/4-2/4-3 其中一條（P-02 方案 B）
- [x] 評估集版本 sha256 記錄在本 Change 文件（待人工審查確認後凍結）
- [x] `data/dev_questions.csv` 建立（25 題，不納入正式評估；P-01 方案 A；AI 初稿待人工審查）
- [x] `data/shop_terms.txt` 建立（30–60 術語，衍生自知識庫；P-04 方案 B；最終驗收 57 詞）

## 知識庫凍結雜湊紀錄（SHA-256）

- `data/knowledge_base/01_return_policy.md`: `fa587bac30d4a26653c6c54199cc2d85d054f0279a183857a6dcb207646c15b2`
- `data/knowledge_base/02_shipping_policy.md`: `af89cabbfc6de5481f49ada5e6751cd9a67105bc22a997d8c7ee06a69128a40b`
- `data/knowledge_base/03_payment_policy.md`: `62ac8499cce50982961d9dd0658e460b226314e97dfa5cc80219f95b7f1c5660`
- `data/knowledge_base/04_warranty_policy.md`: `429050cc14595b40809fee08139b7a617668472dff42752de03a97e69fa029d7`
- `data/knowledge_base/05_promotion_policy.md`: `58a8e6b0128914451f08cdc4830feab1d86e4e9bca6c7badac723e3448d10585`
- `data/knowledge_base/06_product_categories.md`: `77041233893247d1e21d6db4ced76651d54d108c079f4d21cb87c745fcd3d922`
- `data/knowledge_base/07_store_info.md`: `1613d144b312198caab99786221ec2867abbc7b935beb9ec92ae16f810b4ebf1`
- `data/shop_terms.txt`: `85fa4601445603177be35a93433cf62e0ce4569fb8dc2dba9df20eb791545ee5`
- `data/evaluation_questions.csv`: `5A6EBC6B1CEE524FA65A596E0EE245C1D5382C357FAC2657F81290A63D817808`
- `data/dev_questions.csv`: `82E48DEDB709ED3ABBCA73166156662C4286E8C018DBD03D1FCAEAAEA1A6AD6D`

## C01 最終驗收紀錄

- 驗收日期：2026-11-28
- 知識庫：7 份 Markdown，47 個唯一 Knowledge Chunks。
- 術語表：57 個術語。
- 開發資料集：25 題。
- 正式評估資料集：78 題。
- pytest：8 passed，0 failed，0 skipped。
- OpenSpec strict validation：PASS。
- 人工資料審查：專案負責人已確認完成。
- 修改紀錄：docs/C01_REVIEW_CHANGES.md。
- SHA-256：見本文件資料凍結紀錄。
- 文件同步：README.md 與 DESIGN.md 已更新。

本 Change 已完成資料建置及驗收工作，進入 REVIEW，等待專案負責人核准 Archive。

本階段尚未實作意圖分類、RAG、Evidence Gate、LLM 生成或正式評估系統。

## 依賴

- 無（此為基礎 Change）

## 被依賴

- C02、C03、C06、C08（全部後續 Change）
