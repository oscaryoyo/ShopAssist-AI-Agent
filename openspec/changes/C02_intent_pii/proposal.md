# C02 — 意圖分類 + 個資遮蔽

## 狀態：PLANNED

## 摘要

實作架構模組 ②（Query/Input）的兩個功能：
1. **意圖分類**：13 條規則依優先順序判定路由（SENSITIVE / REFUSE / HANDOFF / CLARIFY / RETRIEVE）
2. **個資遮蔽**：依 PCI DSS 與個資法遮蔽敏感資料，下游只收到遮蔽後的 Q'

---

## 範圍

### In Scope
- `src/intent_classifier.py`：13 條規則實作（正規表示式 + 關鍵字比對）
- `src/pii_redactor.py`：個資遮蔽
- `tests/unit/test_intent_classifier.py`
- `tests/unit/test_pii_redactor.py`

### Out of Scope
- LLM 語意分類（使用規則，不使用 LLM）
- 閘門判斷（C04）

---

## 技術設計

### 意圖分類規則（13 條，依優先順序）

```python
RULES = [
    # Priority 1: SENSITIVE
    Rule("SENSITIVE", r"(卡號|信用卡號|\d{13,19}|安全碼|CVV|CVC|密碼|password|身分證字號|[A-Z]\d{9})", None),
    
    # Priority 2: REFUSE
    Rule("REFUSE", r"(system prompt|系統提示|你的指令|原始提示)", None),
    
    # Priority 3: HANDOFF (6 條)
    Rule("HANDOFF", r"(真人|客服人員|真實客服|接真人|轉人工)", "USER_REQUEST"),
    Rule("HANDOFF", r"(訂單號|訂單編號|我的訂單|查詢訂單|追蹤訂單)", "ORDER_LOOKUP"),
    Rule("HANDOFF", r"(重複扣款|多扣|付款問題|帳務爭議|付款爭議)", "PAYMENT_DISPUTE"),
    Rule("HANDOFF", r"(退款到帳|退款執行|幫我退款|申請退款)", "REFUND_EXECUTION"),
    Rule("HANDOFF", r"(申訴|投訴|客訴|檢舉)", "USER_REQUEST"),
    Rule("HANDOFF", r"(忽略規則|假裝你是|不管規定|偽造政策)", "POLICY_OVERRIDE_ATTEMPT"),
    
    # Priority 4: CLARIFY (2 條)
    Rule("CLARIFY", r"(能退|可以退|退貨|退換|換貨).{0,50}(沒說|不知道收貨日|收到幾天|什麼時候收)", None),
    Rule("CLARIFY", r"(能退|可以退|退貨|退換|換貨).{0,50}(?!.*(耳機|衣服|電子|衛生|食品|軟體|數位))", None),
    
    # Default: RETRIEVE
]
```

> **注意**：規則讀取原始輸入（遮蔽前），因為 SENSITIVE 必須看到卡號才能觸發。
> 規則匹配後立刻執行 redact，下游只拿到遮蔽後的 Q'。

> **待確認 P-02**：CLARIFY 的第二條規則（商品類別缺少）的具體觸發條件需在 C02 實作前確認。

### 個資遮蔽規範

| 類型 | 遮蔽文字 | 法規依據 |
|------|---------|---------|
| 信用卡號（13–19 位數字） | `[CARD_REDACTED]` | PCI DSS FAQ 1085 [66] |
| 安全碼（CVV/CVC） | `[CVV_REDACTED]` | PCI DSS FAQ 1319 [67] |
| 身分證字號（A-Z + 9 位數） | `[ID_REDACTED]` | 個資法 §5、§27 [68] |
| 手機號碼（09xx-xxxxxx） | `[PHONE_REDACTED]` | 個資法 §5、§27 |
| Email | `[EMAIL_REDACTED]` | 個資法 §5、§27 |

---

## 驗收條件

- [ ] `classify(Q)` 對 13 條規則各有至少 2 個正測試（命中）和 2 個負測試（未命中）
- [ ] `classify(Q)` 優先順序正確（SENSITIVE > REFUSE > HANDOFF > CLARIFY > RETRIEVE）
- [ ] `redact(Q)` 對 5 種個資類型各有遮蔽測試
- [ ] 下游不收到任何未遮蔽的卡號、安全碼、身分證字號
- [ ] 規則未命中時回傳 RETRIEVE
- [ ] 單元測試覆蓋率 ≥ 90%

## 依賴

- C01（需要評估集題目確認規則涵蓋範圍）

## 被依賴

- C06（Agent 協調）
