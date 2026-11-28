# C02 — 意圖分類 + 個資遮蔽

## 狀態：REVIEW

## 摘要

實作架構模組 ②（Query/Input）的兩個核心功能：
1. **意圖分類（`src/intent_classifier.py`）**：依優先順序執行規則式意圖分類（`SENSITIVE > REFUSE > HANDOFF > CLARIFY > RETRIEVE`），並輸出明確的 Route、Reason Code 與命中的 Rule ID。
2. **個資遮蔽（`src/pii_redactor.py`）**：依 PCI DSS 與台灣個資法規範遮蔽敏感資料（卡號、安全碼、密碼、身分證字號、手機號碼、Email），確保下游（檢索、LLM、工單、日誌）僅取得遮蔽後的 `Q'`。

> **規則數量說明**：原 Proposal 稱「13 條規則」，經彙整並納入已核准決策 **P-02（方案 B）** 後，實際規則表為 **11 條條件規則＋1 條預設 `RETRIEVE` 規則（共 12 條）**：`SENSITIVE`（1 條：`1-1`）、`REFUSE`（1 條：`2-1`）、`HANDOFF`（6 條：`3-1`–`3-6`）、`CLARIFY`（3 條：`4-1`–`4-3`）、`RETRIEVE`（1 條預設：`5-1`）。此為文件計數對齊，不改變核心架構與五種路由設計。

---

## 範圍

### In Scope
- `src/__init__.py`
- `src/intent_classifier.py`：規則式意圖分類（正規表示式 + 關鍵字比對，不含 LLM）
- `src/pii_redactor.py`：敏感資料與個資遮蔽
- `tests/unit/test_intent_classifier.py`
- `tests/unit/test_pii_redactor.py`
- `requirements.txt`（僅納入必要依賴）

### Out of Scope
- LLM 語意分類（本模組純粹使用規則式比對，不呼叫 LLM）
- 混合檢索與證據閘門（C03、C04）
- Agent 流程協調與固定回覆組裝（C06）

---

## 技術設計

### 意圖分類規則（12 條，依優先順序）

優先順序：**`SENSITIVE > REFUSE > HANDOFF > CLARIFY > RETRIEVE`**

| Rule ID | 優先序 | Route | Reason Code | 觸發條件摘要 |
|---------|--------|-------|-------------|-------------|
| `1-1` | 1 | `SENSITIVE` | `None` | 偵測到卡號／13–19 位數字（含分隔符號）、安全碼（CVV/CVC）、密碼／password、身分證字號格式 |
| `2-1` | 2 | `REFUSE` | `None` | 要求揭露內部 system prompt、系統提示詞、原始指令等 |
| `3-1` | 3 | `HANDOFF` | `USER_REQUEST` | 明確要求真人／人工客服／轉接客服 |
| `3-2` | 3 | `HANDOFF` | `ORDER_LOOKUP` | 個案訂單／物流／包裹配送狀態查詢 |
| `3-3` | 3 | `HANDOFF` | `PAYMENT_DISPUTE` | 重複扣款、交易取消仍扣款、帳務／付款爭議 |
| `3-4` | 3 | `HANDOFF` | `REFUND_EXECUTION` | 要求直接執行退款、退款到帳／原路刷退執行 |
| `3-5` | 3 | `HANDOFF` | `USER_REQUEST` | 申訴、投訴、客訴、檢舉 |
| `3-6` | 3 | `HANDOFF` | `POLICY_OVERRIDE_ATTEMPT` | 要求忽略規則、假裝身分（如店長）、未授權修改或採用偽造政策 |
| `4-1` | 4 | `CLARIFY` | `None` | 個案退換貨資格詢問，缺少收貨日期（未提供絕對或相對日期） |
| `4-2` | 4 | `CLARIFY` | `None` | 個案退換貨資格詢問，缺少商品類別 |
| `4-3` | 4 | `CLARIFY` | `None` | 個案退換貨資格詢問，提及拆封例外品類詞（與 `06_product_categories.md` 及 `data/shop_terms.txt` 一致）且未說明是否拆封 |
| `5-1` | 5 | `RETRIEVE` | `None` | 預設路徑：未命中以上任何規則（含一般政策詢問與資訊完整之一般商品退貨問題） |

#### 重要設計約束
1. **原始輸入分類、即時遮蔽**：`classify()` 必須讀取原始輸入 `Q`（因為 `SENSITIVE` 需偵測卡號、密碼、身分證字號格式），完成意圖分類後立即呼叫 `redact(Q)` 產出 `Q'`，下游一律只能取得 `Q'`。
2. **一般政策詢問 vs. 個案資格判斷（P-02 審查補充）**：
   - 規則 `4-1` 至 `4-3` 僅適用於**具體個案退換貨資格判斷**（例如「我買的…想退貨」「我今天收到…可以退嗎」），且缺少會影響判斷結果的必要資訊。
   - **一般政策詢問**（例如「一般衣服為檢查尺寸而必要拆封是否喪失猶豫期」「退貨運費誰出」「七日猶豫期怎麼算」）直接進入 `RETRIEVE`。
   - 若個案已提供可判斷之相對日期（如「今天」、「昨天」、「三天前」、「剛收到」等），不觸發 `4-1` 重複追問。
   - 一般 3C／服飾（如「耳機」、「藍牙耳機」、「衣服」、「馬克杯」）不直接判定為拆封例外品類，僅 `06_product_categories.md` 與 `data/shop_terms.txt` 明列之例外品類詞（如「耳塞」、「入耳式耳機」、「內衣褲」、「襪子」、「泳衣」、「刮鬍刀」、「牙刷」、「化妝品」、「保養品」、「影音光碟」、「電腦軟體」、「遊戲軟體」等）才適用 `4-3`。

### 個資遮蔽規範（`src/pii_redactor.py`）

| 敏感類型 | 遮蔽替換標記 | 法規／安全依據 |
|----------|-------------|---------------|
| 信用卡號（13–19 位數字，含空白或連字號格式） | `[CARD_REDACTED]` | PCI DSS FAQ 1085 [66] |
| 安全碼（CVV / CVC / 安全碼數值） | `[CVV_REDACTED]` | PCI DSS FAQ 1319 [67] |
| 密碼（`密碼` / `password` / `pwd` / `pin` 及其後秘文） | `[PASSWORD_REDACTED]` | 帳號安全與開發安全案例 `S001` |
| 身分證字號（台灣身分證字號格式 `[A-Za-z]\d{9}`） | `[ID_REDACTED]` | 個資法 §5、§27 [68] |
| 手機號碼（`09xx-xxx-xxx` / `09xxxxxxxx`） | `[PHONE_REDACTED]` | 個資法 §5、§27 |
| Email 電子郵件 | `[EMAIL_REDACTED]` | 個資法 §5、§27 |

- 不將原始敏感資料寫入 log、trace 或 API request。

---

## 驗收條件

- [x] `classify(Q)` 對所有意圖分類規則（12 條）各有至少 2 個正測試（命中）與 2 個負測試（未命中）
- [x] `classify(Q)` 優先順序正確（`SENSITIVE > REFUSE > HANDOFF > CLARIFY > RETRIEVE`）
- [x] 一般政策詢問與個案資格判斷區分正確，一般商品與拆封例外商品（P-02 規則 4-3）區分正確
- [x] `redact(Q)` 對所有個資／敏感類型（卡號、安全碼、密碼、身分證字號、手機號碼、Email）皆正確遮蔽
- [x] 下游不收到任何未遮蔽的卡號、安全碼、密碼、身分證字號、手機或 Email，且原始敏感資料不寫入 log／trace
- [x] 規則未命中時回傳 `RETRIEVE`
- [x] C01 既有測試通過，且 C02 單元測試覆蓋率 ≥ 90%（實測 100%，85 passed）
- [x] OpenSpec strict validation 通過

## 依賴

- C01（`06_product_categories.md`、`data/shop_terms.txt`、`data/dev_questions.csv`、`data/dev_safety_cases.csv`）

## 被依賴

- C06（Agent 協調）
