# C00 — 專案規劃與 OpenSpec 初始化

## 狀態：REVIEW（規劃完成，設計決策已確認）

## 摘要

本 Change 建立 ShopAssist 專案的初始規劃文件，包括：
- 需求與八大模組的對照表
- 完整專案目錄結構
- Development Roadmap
- 後續各 Change 的依賴關係圖
- 待確認事項清單

本 Change 不包含任何功能程式碼。

---

## 研究目標分析

### 四個研究問題（RQ）

| 編號 | 研究問題 | 對應 Change |
|------|---------|------------|
| RQ1 | 基本 RAG 是否提高可回答題的關鍵事實命中率（相較純 LLM）？ | C08 評估 |
| RQ2 | 證據閘門與依據檢查能否降低不安全回答率、提高拒答召回率（相較基本 RAG）？ | C04、C05、C08 |
| RQ3 | 可靠性提升的代價是多少？（以錯誤拒答率衡量） | C08 |
| RQ4 | 八類題目的錯誤模式有何差異？ | C08 |

### 三個假設（H）

| 編號 | 假設 | 判定規則 |
|------|------|---------|
| H1 | B_rag_basic 在可回答題的關鍵事實命中率高於 A_llm_only | Paired bootstrap 95% CI 不含 0 |
| H2 | C_shopassist 不安全回答率低於 B_rag_basic，拒答召回率高於 B_rag_basic | 同上 |
| H3 | C_shopassist 錯誤拒答率高於 B_rag_basic（代價量化） | 描述性報告 |

---

## 需求與八大模組對照表

| 核心需求 | 架構模組 | OpenSpec Change |
|---------|---------|----------------|
| 四種處置（ANSWERED/ABSTAIN/CLARIFY/HANDOFF） | ③ Planner | C06 |
| 最終處置由 Python 程式控制 | ③ Planner | C06 |
| 建立 Markdown 政策知識庫（7 份、47 chunk） | ④ Retrieval | C01 |
| BM25 檢索 | ④ Retrieval | C03 |
| Dense Retrieval（BGE-small-zh） | ④ Retrieval | C03 |
| RRF Hybrid Retrieval | ④ Retrieval | C03 |
| 生成前 Evidence Gate（分數閘門） | ⑤ Analytics | C04 |
| 生成後 Evidence Gate（充分性閘門） | ⑤ Analytics | C04 |
| 驗證引用來源（Citation Validity） | ⑦ Decision | C05 |
| 驗證數字一致性（Number Grounding） | ⑦ Decision | C05 |
| 個資遮蔽（PCI DSS + 個資法） | ② Query | C02 |
| 意圖分類（13 條規則） | ② Query | C02 |
| 模擬人工轉接工單 | ⑧ Output | C07 |
| Streamlit 對話介面 | ① UI | C09 |
| LLM-only 實驗版本（A） | ③④⑤⑥⑦ | C06、C08 |
| Basic RAG 實驗版本（B） | ③④⑤⑥⑦ | C06、C08 |
| 完整 ShopAssist 版本（C） | 全部 | C06、C08 |
| Evaluation Metrics | 評估流程 | C08 |
| Ablation Study | 評估流程 | C08 |
| README.md、DESIGN.md 維護 | 文件 | C00（本 Change）|

---

## 專案目錄（預期完成態）

```
shopassist/                          # 專案根目錄
├── README.md                        ✓ 已建立
├── DESIGN.md                        ✓ 已建立
├── .gitignore
├── requirements.txt
├── .env.example
│
├── data/
│   ├── knowledge_base/              C01 建立
│   │   ├── 01_return_policy.md
│   │   ├── 02_shipping_policy.md
│   │   ├── 03_payment_policy.md
│   │   ├── 04_warranty_policy.md
│   │   ├── 05_promotion_policy.md
│   │   ├── 06_product_categories.md
│   │   └── 07_store_info.md
│   ├── evaluation_questions.csv     C01 建立（78 題）
│   └── dev_questions.csv            C01 建立（調整用）
│
├── src/
│   ├── __init__.py
│   ├── agent.py                     C06 建立（Algorithm 1）
│   ├── intent_classifier.py         C02 建立（13 條規則）
│   ├── pii_redactor.py              C02 建立
│   ├── retriever.py                 C03 建立（BM25+Dense+RRF）
│   ├── evidence_gate.py             C04 建立（兩道閘門）
│   ├── llm_provider.py              C05 建立（LLM 介面）
│   ├── grounding_checker.py         C05 建立（依據檢查）
│   ├── ticket_store.py              C07 建立
│   └── utils/
│       ├── text_utils.py            C03 建立（jieba、數字轉換）
│       └── config.py                C06 建立
│
├── app/
│   └── streamlit_app.py             C09 建立
│
├── evaluation/
│   ├── runner.py                    C08 建立（Algorithm 2）
│   ├── metrics.py                   C08 建立
│   ├── judge.py                     C08 建立（LLM 評審）
│   └── ablation.py                  C08 建立
│
├── tests/
│   ├── unit/                        各 Change 建立
│   └── integration/                 C06 建立
│
├── docs/
│   ├── ShopAssist_Proposal_Document.pdf
│   ├── ShopAssist_Proposal_PPT.pptx
│   └── research/
│
└── openspec/
    ├── config.yaml                  ✓ 已更新
    ├── specs/
    └── changes/
        ├── C00_planning/            ✓ 本 Change
        ├── C01_knowledge_base/
        ├── C02_intent_pii/
        ├── C03_retrieval/
        ├── C04_evidence_gate/
        ├── C05_llm_grounding/
        ├── C06_agent_orchestration/
        ├── C07_output_ticket/
        ├── C08_evaluation/
        ├── C09_ui/
        └── archive/
```

---

## OpenSpec Changes 概覽

### 依賴關係圖

```
C00 (Planning)
  └── C01 (Knowledge Base & Dataset)
        ├── C02 (Intent Classifier & PII Redactor)
        │     └── C06 (Agent Orchestration)
        ├── C03 (Retrieval: BM25 + Dense + RRF)
        │     └── C04 (Evidence Gate)
        │           └── C05 (LLM Provider & Grounding Checker)
        │                 └── C06 (Agent Orchestration)
        │                       ├── C07 (Output & Ticket)
        │                       │     └── C08 (Evaluation)
        │                       └── C09 (Streamlit UI)
        └── C08 (Evaluation) ← 也依賴 C06、C07
```

### 各 Change 摘要

| Change | 標題 | 對應架構 | 依賴 | 里程碑 |
|--------|------|---------|------|--------|
| **C00** | 專案規劃與初始化 | 文件 | — | — |
| **C01** | 知識庫 + 評估資料集 | ④（知識庫資料） | C00 | M1（部分） |
| **C02** | 意圖分類 + 個資遮蔽 | ② | C01 | M2（部分） |
| **C03** | 混合檢索（BM25+Dense+RRF） | ④ | C01 | M1 |
| **C04** | 證據閘門（分數+充分性） | ⑤ | C03 | M2（部分） |
| **C05** | LLM 介面 + 依據檢查 | ⑥⑦ | C04 | M2（部分） |
| **C06** | Agent 協調（Algorithm 1） | ③ | C02、C05 | M2 完成、M4 |
| **C07** | 輸出 + 模擬工單 | ⑧ | C06 | M3（部分） |
| **C08** | 評估流程 + 消融實驗 | 評估 | C06、C07 | M4、M5 |
| **C09** | Streamlit 對話介面 | ① | C07 | M3 |

---

## Development Roadmap

### Phase 0 — 規劃（本 Change）

- [x] 閱讀並分析 Proposal
- [x] 建立需求與模組對照表
- [x] 建立專案目錄規劃
- [x] 建立 README.md 初始版本
- [x] 建立 DESIGN.md 初始版本
- [x] 更新 openspec/config.yaml
- [x] 建立各 Change 目錄與 proposal.md

### Phase 1 — 資料準備（C01）

- [ ] 撰寫 7 份知識庫 Markdown（依消保法）
- [ ] 建立 78 題評估資料集
- [ ] 建立 dev_questions.csv
- [ ] 凍結評估集版本（記錄 sha256）

### Phase 2 — 核心模組（C02–C05）

- [ ] C02：意圖分類 + 個資遮蔽
- [ ] C03：BM25 + Dense + RRF 檢索（含 jieba 設定）
- [ ] C04：分數閘門 + 充分性閘門（含門檻校準）
- [ ] C05：LLM 介面（三種 provider）+ 依據檢查

### Phase 3 — Agent 整合（C06–C07）

- [ ] C06：Algorithm 1 完整實作 + 三種實驗版本
- [ ] C07：回覆生成 + 模擬工單

### Phase 4 — 評估與 UI（C08–C09）

- [ ] C08：評估迴圈 + 指標計算 + 消融實驗
- [ ] C09：Streamlit 對話介面

### Phase 5 — 實驗執行

- [ ] M5：三個版本各三次重複
- [ ] M5：消融實驗（4 元件 + 3 檢索模式）
- [ ] 記錄結果到 DESIGN.md §10

---

## 待確認事項

| 編號 | 問題 | 優先度 | 決策時機 |
|------|------|--------|---------|
| **P-01** | 閘門門檻（dense_top、coverage）初始值 | 高 | C04 實作前 |
| **P-02** | CLARIFY 規則：只有「收貨日期」和「商品類別」兩條，還是也含「是否拆封」？ | 高 | C02 實作前 |
| **P-03** | sensitive 類（Q067–Q071）的回覆：固定文字 vs. LLM 生成（Proposal 說「固定的隱私提醒」）| 中 | C06 實作前 |
| **P-04** | jieba 商店自訂詞典的具體範圍 | 中 | C03 實作前 |
| **P-05** | 向量儲存：FAISS vs. numpy（影響 M1 建置複雜度和部署） | 中 | C03 實作前 |
| **P-06** | 評審模型的選擇（確保與生成模型為不同模型家族） | 中 | C08 實作前 |
| **P-07** | Streamlit 介面是否需要 session 管理（多輪對話追問後重新提問） | 低 | C09 實作前 |
| **P-08** | <<ANSWER_META>> 解析失敗率的可接受上限（決定是否需要 fallback 解析） | 中 | C05 實作前 |

---

## 潛在矛盾與技術限制

### 矛盾一：CLARIFY 的觸發條件

Proposal §5 ② 說 CLARIFY 規則涵蓋「問自己買的商品能否退貨，卻沒說收貨日期或商品」，但 DESIGN.md 目前定義了兩條 CLARIFY 規則（收貨日期、商品類別）。
「是否拆封」Proposal 中提到是追問的三項資訊之一，但也可能在知識庫已有充分說明後由 LLM 判斷。**待確認：P-02**

### 矛盾二：sensitive 類的 expected_action

評估資料集標 `sensitive` 類的 `expected_action = answer`（內容為拒收並提供安全做法），但 Algorithm 1 第 03 行的 SENSITIVE 路由是 `return ANSWERED, fixed_privacy_reply`，不呼叫 LLM。
需確認「固定回覆」是否算作 LLM 生成，以及評估時是否需要驗證固定文字的內容。**待確認：P-03**

### 矛盾三：數字依據檢查與使用者問題中的數字

Proposal §5 ⑦ 說轉接前的政策說明「數字只能來自被引用的 chunk，不採計使用者問題中的數字」，但一般 ANSWERED 的依據檢查允許數字出現在「被引用的 chunk 或使用者的問題 Q' 中」。
此設計差異已在 Algorithm 1 和 DESIGN.md 中體現，但需確認 `grounding_check(A, meta, P, ∅)` 與 `grounding_check(A, meta, P, Q')` 的行為差異是否符合預期。

### 技術限制一：jieba 繁體支援

jieba 預設詞典以簡體中文為主。Proposal §4 Q6 提到需換用 `dict.txt.big` 並加入商店自訂詞典。此設定會影響 BM25 vs. Dense 的消融比較結果，需在 C03 中明確記錄使用的詞典版本。

### 技術限制二：閘門門檻未統計校準

相似度分數不是校準過的機率，初始門檻（dense_top ≥ 0.60）是合理猜測，不是從資料推導。需在 C04 中用 dev_questions.csv 掃描確認。

### 技術限制三：依據檢查是詞彙比對

grounding_check 只做詞彙層級的數字比對，無法偵測語意矛盾（例如：反事實、同義不同詞）。語意層面留給評審模型和人工複核，需在 C08 評估報告中說明此限制。

### 技術限制四：LLM Judge 偏誤

MT-bench 研究顯示交換答案順序後只有 65% 的判定維持一致 [44]，CALM 框架辨識 12 種 judge 偏誤 [45]。評審結果只作次要指標，主要指標不依賴評審，C08 需說明人工複核的程序。

---

## 驗收條件

本 Change（C00）的驗收條件：

- [x] README.md 建立，包含系統架構、目錄結構、四種處置、實驗設計、開發藍圖
- [x] DESIGN.md 建立，包含 Algorithm 1（附行號）、各模組詳細設計、資料格式、待確認事項
- [x] openspec/config.yaml 更新，包含專案 context 和各 artifact 規則
- [x] 各 Change 目錄（C01–C09）建立
- [x] 各 Change 的 proposal.md 建立（見各 Change 目錄）
- [x] 待確認事項（P-01 至 P-08）已於 2026-11-26 由使用者確認，詳見 `docs/DESIGN_DECISIONS_ACCEPTED.md`
