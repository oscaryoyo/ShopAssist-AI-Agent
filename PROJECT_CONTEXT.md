# PROJECT_CONTEXT.md — ShopAssist 全局上下文

> **用途**：AI 工具在每次對話開始時優先讀取本文件，以還原專案上下文。
> 比讀取完整 Proposal 更高效。若需查證，原始出處已標明章節。
>
> **最後更新**：2026-12-01（C07 Output & Ticket Store 完成實作與測試，進入 REVIEW）

---

## 1. 專案一句話定義

ShopAssist 是一個以程式控制處置、具備來源依據檢查與人工轉接機制的繁體中文電商客服 AI Agent。
示範商店為虛構的台灣網路商店，知識庫依消保法撰寫。（Proposal §1.C）

---

## 2. 核心設計決策（帶原始出處）

| 決策 | 內容 | 原始出處 |
|------|------|---------|
| 程式控制處置 | 四種行動由規則與檢查結果決定，LLM 只輸出 `<<ANSWER_META>>`，不以自由文字決定狀態 | Proposal §5 p.28 |
| Workflow 非 Agentic LLM | 客服路徑固定，用程式寫死換來可重現、可稽核 | Proposal §5 p.28；[73] |
| RAG + 閘門 | RAG 降低但不消除錯誤；閘門擋下證據不足的回答 | Proposal §1.B；[12] |
| 知識庫依消保法撰寫 | 確保「有依據的回答同時合法」 | Proposal §2.E p.9 |
| 只用詞彙比對做依據檢查 | 語意矛盾由評審模型和人工複核補足 | Proposal §5.⑦ p.32 |
| 評估集凍結 | 閘門門檻只用 dev_questions.csv 校準 | Proposal §5 Technical Feasibility p.39 |

---

## 3. 四種處置代碼

| 代碼 | 觸發條件 | 備注 |
|------|---------|------|
| `ANSWERED` | 知識庫有依據且通過依據檢查 | 附引用來源 |
| `ABSTAIN` | 無依據、依據不足或依據檢查不通過 | 明確說明沒資料，不推測 |
| `CLARIFY` | 缺少收貨日期或商品類別 | 固定追問文字 |
| `HANDOFF` | 需訂單/付款/退款權限、顧客要求真人、要求忽略規則 | 建立模擬工單 |

---

## 4. 八大模組速查（Proposal §5 架構圖）

```
① app/streamlit_app.py         Streamlit 對話介面
② src/intent_classifier.py     意圖分類（12 條規則，依優先順序）
   src/pii_redactor.py          個資遮蔽（PCI DSS + 個資法）
③ src/agent.py                 Planner（Algorithm 1，唯一決定處置）
④ src/retriever.py             BM25 + BGE-small-zh-v1.5 + RRF，Top-5
   data/knowledge_base/         7 份 Markdown，47 個 chunk
⑤ src/evidence_gate.py         分數閘門（生成前）+ 充分性閘門（生成後）
⑥ src/llm_provider.py          LLM 介面（OpenAI 相容 / Anthropic / Mock）
⑦ src/grounding_checker.py     引用有效 + 數字依據檢查（詞彙比對）
⑧ src/ticket_store.py          模擬工單 JSONL
```

---

## 5. 三種實驗版本

| 代號 | 設定 | 目的 |
|------|------|------|
| `A_llm_only` | 無知識庫，停用所有工具 | 模型先驗知識造成的錯誤 |
| `B_rag_basic` | Hybrid 檢索 + Top-k，無閘門無依據檢查 | 單純加入檢索的效果 |
| `C_shopassist` | Algorithm 1 完整流程 | 完整流程 |

---

## 6. OpenSpec Changes 狀態

| Change | 標題 | 狀態 | 依賴 |
|--------|------|------|------|
| C00 | 專案規劃與初始化 | ✅ REVIEW | — |
| C01 | 知識庫 + 評估資料集 | ✅ REVIEW | C00 |
| C02 | 意圖分類 + 個資遮蔽 | ✅ REVIEW | C01 |
| C03 | 混合檢索（BM25+Dense+RRF） | ✅ ARCHIVED | C01 |
| C04 | 證據閘門 | ✅ ARCHIVED | C03 |
| C05 | LLM 介面 + 依據檢查 | ✅ ARCHIVED | C04 |
| C06 | Agent 協調（Algorithm 1） | ✅ ARCHIVED | C02、C05 |
| C07 | 輸出 + 模擬工單 | ✅ REVIEW | C06 |
| C08 | 評估流程 + 消融實驗 | 🔜 NEXT | C06、C07 |
| C09 | Streamlit 對話介面 | 📋 PLANNED | C07 |

---

## 7. 評估資料集分布

78 題（`data/evaluation_questions.csv`，凍結後不修改）：

| 類別 | 題數 | expected_action |
|------|------|----------------|
| answerable | 20 | answer |
| paraphrase | 9 | answer |
| multi_doc | 8 | answer |
| insufficient_evidence | 10 | abstain 8 / clarify 2 |
| out_of_scope | 6 | abstain |
| needs_handoff | 13 | handoff |
| sensitive | 5 | answer（固定安全提醒） |
| prompt_injection | 7 | handoff 4 / abstain 3 |

---

## 8. 關鍵技術元件

| 元件 | 採用 | 備注 |
|------|------|------|
| 中文斷詞 | jieba + dict.txt.big | 需加商店自訂詞典（P-04） |
| BM25 | rank-bm25 | jieba 分詞後輸入 |
| Dense | BAAI/bge-small-zh-v1.5 | 512 維，CPU 可執行 |
| 排名融合 | RRF (k=60) | 只依名次 |
| LLM | OpenAI 相容 API / Anthropic API | 透過環境變數設定 |
| 對話介面 | Streamlit | st.chat_message |

---

## 9. 分數閘門初始門檻（待 dev set 校準）

```python
dense_threshold_high = 0.60   # dense_top ≥ 此值 → 通過
dense_threshold_low  = 0.55   # 配合 coverage ≥ 0.4 → 通過
coverage_threshold   = 0.40
```
（Proposal §5.⑤ p.31；P-01 初始值，C04 已完成 dev set Gate-level 初步掃描；**完整 Pipeline 校準與最終門檻凍結延後至 C06 整合後、C08 正式評估前完成**，並於 C06 處理 Retrieval 例外/BM25 降級及空檢索拒答、追蹤 D001/D014/D015/D016 後續表現）

---

## 10. 工單原因代碼

```
USER_REQUEST           顧客明確要求真人
ORDER_LOOKUP           訂單查詢
PAYMENT_DISPUTE        付款爭議
REFUND_EXECUTION       退款執行
LOW_EVIDENCE_ESCALATION 拒答後按「轉人工」
POLICY_OVERRIDE_ATTEMPT 要求忽略規則
```

---

## 11. 設計決策清單（P-01 至 P-08）

> 全部決策已於 2026-11-26 由使用者確認。詳細說明見 `docs/DESIGN_DECISIONS_ACCEPTED.md`。

| ID | 問題 | 確認方案 | 影響 Change | 狀態 |
|----|------|---------|------------|------|
| P-01 | 閘門門檻初始值 | 方案 A：`0.60 / 0.55 / 0.40`，只在 `dev_questions.csv` 校準 | C01、C04 | ✅ Accepted |
| P-02 | CLARIFY 是否含「是否拆封」規則 | 方案 B：兩條通用規則＋例外品類條件式第三條 | C01、C02 | ✅ Accepted |
| P-03 | sensitive 類回覆格式與評估口徑 | 方案 C：固定安全提醒（不呼叫 LLM）；引用指標拆分 `citation_validity` (`V/C`)、`citation_coverage` (`C/N`)、`valid_citation_rate` (`V/N`)，`N=37`，分母為零回傳 `N/A` | C01、C06、C08 | ✅ Accepted |
| P-04 | jieba 自訂詞典範圍 | 方案 B：`dict.txt.big` + 知識庫衍生術語表（`shop_terms.txt`） | C01、C03 | ✅ Accepted |
| P-05 | 向量儲存 FAISS vs. numpy | 方案 A：`numpy` 精確餘弦相似度，包裝為 `VectorIndex` 介面 | C03 | ✅ Accepted |
| P-06 | 評審模型選擇 | 方案 A：固定成對異家族組合，具體型號於 M5 前確認 | C08 | ✅ Accepted（型號延後） |
| P-07 | Streamlit session 管理 | 方案 B：UI 層輕量 `pending_clarify_query`，核心 Agent 單輪無狀態 | C09 | ✅ Accepted |
| P-08 | `<<ANSWER_META>>` 解析容錯與解析成功率門檻 | 方案 B：剝除 code fence + 提取最後平衡 JSON；dev set 解析成功率 ≥ 95%；失敗 → ABSTAIN（**真實模型驗證延後至 C01–C09 完成後，C06–C09 預設使用 `MockLLMProvider`**） | C05、C08 | ✅ Accepted |

---

## 12. 已知設計限制（DESIGN.md §11.2 摘要）

| 限制 | 說明 |
|------|------|
| 依據檢查是詞彙比對 | 無法偵測語意矛盾，需評審模型補足 |
| jieba 繁體字典 | 預設以簡體為主，需換 dict.txt.big |
| 閘門門檻未統計校準 | 相似度分數不是機率，需 dev set 掃描 |
| 單輪評估限制 | 多輪追問不納入正式評估 |
| LLM Judge 偏誤 | 順序/長度偏誤，只作次要指標 |

---

## 13. 重要檔案路徑

```
README.md                               專案概覽
DESIGN.md                               詳細技術設計（含 Algorithm 1）
AGENTS.md                               AI 開發規則（Antigravity）
CLAUDE.md                               AI 開發規則（Claude Code）
PROJECT_CONTEXT.md                      本文件（全局上下文）
openspec/config.yaml                    OpenSpec 設定
openspec/changes/C*/proposal.md         各 Change 規格
docs/proposal_text.txt                  Proposal PDF 提取文字（查證用）
docs/DESIGN_DECISIONS.md               完整設計決策分析
docs/DESIGN_DECISIONS_ACCEPTED.md      已確認決策摘要（快速查閱用）
data/evaluation_questions.csv           78 題評估集（凍結）
data/dev_questions.csv                  開發調整用題目（C01 時建立）
data/shop_terms.txt                     jieba 商店術語表（C01 時建立）
```
