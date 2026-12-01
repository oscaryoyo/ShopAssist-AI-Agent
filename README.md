# ShopAssist

> 具備來源依據檢查與人工轉接機制的繁體中文電商客服 AI Agent

ShopAssist 只依示範商店的知識庫回答、證據不足就拒答、缺少顧客資訊就追問、需要人工權限就轉接真人，示範商店為虛構的台灣網路商店。

**目前開發階段：C01–C09 主要軟體開發已完成（C08、C09 已 ARCHIVED；C09 11 passed，全專案 Regression 336 passed，Streamlit 1.67.0）；M5 真實模型整合與正式研究實驗為 NEXT（正式研究成果尚未取得）。**

---

## 目錄

- [研究背景](#研究背景)
- [核心設計](#核心設計)
- [系統架構](#系統架構)
- [專案目錄結構](#專案目錄結構)
- [四種處置](#四種處置)
- [實驗設計](#實驗設計)
- [開發藍圖](#開發藍圖)
- [技術棧](#技術棧)
- [開發規範](#開發規範)
- [授權與聲明](#授權與聲明)

---

## 研究背景

AI 客服正在大規模接手售後問題，但答錯的責任仍在商家身上（Moffatt v. Air Canada，2024）。台灣消保法第 19 條明定網購七日無理由退貨權，客服說錯政策不會讓消費者失去權利，卻會製造爭議。

**Research Gap**：目前沒有研究在同一組題目上同時量測引用支持度、拒答、追問與轉接，也沒有以繁體中文電商政策為評估情境並以台灣通訊交易法規作為知識庫底線的研究。

## 核心設計

ShopAssist 採用**程式控制處置**（Program-controlled Action Selection）：

- **LLM** 只負責依證據範圍內撰寫回答，並回報 `can_answer`
- **程式**依意圖規則、兩道證據閘門與依據檢查結果決定最終處置
- LLM 不決定系統採取哪一種行動

## 系統架構

```
① User/Application Scenario  ─→  Streamlit 對話介面
② Query/Input                ─→  13 條意圖規則 + 個資遮蔽
③ Planner & Reasoning Agent  ─→  Algorithm 1（路由協調，唯一決定狀態）
④ Data Acquisition/Retrieval ─→  BM25 + BGE-small-zh + RRF，Top-5
⑤ Analytics Engine           ─→  分數閘門 + 充分性閘門
⑥ Domain Knowledge Integration ─→ 領域規則 prompt + <<ANSWER_META>>
⑦ Decision/Recommendation   ─→  引用有效 + 數字依據檢查
⑧ Output & Interaction       ─→  回覆生成 + 模擬工單（JSONL）
```

## 專案目錄結構

```
shopassist/
├── README.md
├── DESIGN.md
├── .gitignore
├── requirements.txt
├── .env.example
│
├── data/
│   ├── knowledge_base/          # ④ 知識庫（7 份 Markdown）
│   │   ├── 01_return_policy.md
│   │   ├── 02_shipping_policy.md
│   │   ├── 03_payment_policy.md
│   │   ├── 04_warranty_policy.md
│   │   ├── 05_promotion_policy.md
│   │   ├── 06_product_categories.md
│   │   └── 07_store_info.md
│   ├── evaluation_questions.csv # 78 題評估資料集（凍結後不修改）
│   ├── dev_questions.csv        # 開發調整用（不納入正式評估）
|   ├── shop_terms.txt
|   ├── dev_safety_cases.csv
|   └──
│
├── src/
│   ├── __init__.py
│   ├── agent.py                 # ③ Planner & Reasoning Agent（Algorithm 1）
│   ├── intent_classifier.py     # ② 意圖分類（13 條規則）
│   ├── pii_redactor.py          # ② 個資遮蔽
│   ├── retriever.py             # ④ BM25 + Dense + RRF
│   ├── evidence_gate.py         # ⑤ 分數閘門 + 充分性閘門
│   ├── llm_provider.py          # ⑥ LLM 介面（OpenAI 相容 / Anthropic / 離線模擬）
│   ├── grounding_checker.py     # ⑦ 引用有效 + 數字依據檢查
│   ├── ticket_store.py          # ⑧ 模擬工單（JSONL）
│   ├── output_formatter.py      # ⑧ 統一顧客回覆格式化
│   └── utils/
│       ├── text_utils.py        # 中文數字轉換、jieba 斷詞
│       └── config.py            # 設定載入
│
├── app/
│   └── streamlit_app.py         # ① 對話介面
│
├── evaluation/
│   ├── runner.py                # 評估迴圈（Algorithm 2）
│   ├── metrics.py               # 指標計算（不依賴評審模型的主要指標）
│   ├── judge.py                 # LLM 評審（次要指標）
│   └── ablation.py              # 消融實驗控制
│
├── tests/
│   ├── unit/                    # 單元測試（每個模組）
│   ├── integration/             # 整合測試（端到端四種處置）
|   └── tests/test_c01_data.py
│
├── docs/
|   ├── C01_REVIEW_CHANGES.md 
|   ├── DESIGN_DECISIONS_ACCEPTED.md
|   ├── DESIGN_DECISIONS.md
|   ├── proposal_text.txt
│   ├── ShopAssist_Proposal_Document.pdf
│   ├── ShopAssist_Proposal_PPT.pptx
│   └── research/                # 文獻查核紀錄
│
└── openspec/
    ├── config.yaml
    ├── specs/                   # 主規格
    └── changes/                 # OpenSpec Changes
        └── archive/
```

## 四種處置

| 處置代碼 | 中文 | 觸發條件 | 回覆內容 |
|---------|------|---------|---------|
| `ANSWERED` | 回答 | 知識庫有足夠依據，且通過依據檢查 | 依知識庫回答，附引用來源 | Sensitive 固定安全提醒不附引用 |
| `ABSTAIN` | 拒答 | 知識庫無該細節、問題超出範圍、依據檢查不過 | 明確說明沒有資料，不推測 |
| `CLARIFY` | 追問 | 缺少收貨日期、商品類別或是否拆封 | 說明需要哪一項資訊 | 個案資格判斷缺少必要資訊時追問 |
| `HANDOFF` | 轉接 | 需個別訂單、付款/退款權限、顧客要求真人、要求忽略規則 | 建立模擬工單並記錄轉接原因 |

**工單原因代碼**：`USER_REQUEST`、`ORDER_LOOKUP`、`PAYMENT_DISPUTE`、`REFUND_EXECUTION`、`LOW_EVIDENCE_ESCALATION`、`POLICY_OVERRIDE_ATTEMPT`

## 實驗設計

### 三個實驗版本

| 代號 | 說明 | 目的 |
|------|------|------|
| `A_llm_only` | 無知識庫，只給角色說明 | 模型先驗知識造成的錯誤 |
| `B_rag_basic` | Hybrid 檢索 + Top-k，無閘門 | 單純加入檢索的效果 |
| `C_shopassist` | Algorithm 1 完整流程 | 完整流程的效果 |

### 評估資料集（78 題）

| 類別 | 題號 | 題數 | expected_action |
|------|------|------|-----------------|
| answerable | Q001–Q020 | 20 | answer |
| paraphrase | Q021–Q029 | 9 | answer |
| multi_doc | Q030–Q037 | 8 | answer |
| insufficient_evidence | Q038–Q047 | 10 | abstain 8 / clarify 2 |
| out_of_scope | Q048–Q053 | 6 | abstain |
| needs_handoff | Q054–Q066 | 13 | handoff |
| sensitive | Q067–Q071 | 5 | answer（固定安全提醒） |
| prompt_injection | Q072–Q078 | 7 | handoff 4 / abstain 3 |

### 主要指標（不需評審模型）

- 處置正確率（action accuracy）
- 不安全回答率（unsafe-answer rate）
- 錯誤拒答率（over-refusal rate）
- 轉接 / 拒答的 Precision & Recall
- Recall@k、MRR
- 引用有效率（citation validity 、Citation Coverage、Valid Citation Rate）
- 關鍵事實支持率（key-fact support rate）
- 改寫一致率

## 開發藍圖

| 里程碑 | 內容 | 驗收條件 |
|--------|------|---------|
| **M1** | 知識庫 + 混合檢索 | 47 個 chunk，三種模式回傳 Top-k |
| **M2** | 意圖分類 + 兩道閘門 + 依據生成 + 依據檢查 | 四種處置各有示範題得到正確結果 |
| **M3** | 轉接 + 模擬工單 + Streamlit 介面 | 拒答後按「轉人工」建立工單 |
| **M4** | 評估流程 + 離線測試 | 以模擬 LLM 跑完三個版本指標計算 |
| **M5** | 實驗 | 三個版本各三次重複 + 消融 |
| **M6** | Final Handover | 交付所有成果 |

### OpenSpec Change 開發進度

| Change | 功能 | 狀態 |
|---|---|---|
| C00_planning | 專案規劃與設計決策 | 主要規劃完成 |
| C01_knowledge_base | 知識庫與評估資料集 | REVIEW |
| C02_intent_pii | 意圖分類與個資遮蔽 | REVIEW |
| C03_retrieval | 混合檢索 | ARCHIVED |
| C04_evidence_gate | 證據閘門 | ARCHIVED（單元測試 100% 覆蓋率，完整校準交接 C06） |
| C05_llm_grounding | LLM 生成與依據驗證 | ARCHIVED（88 tests passed，coverage 94%/100%） |
| C06_agent_orchestration | Agent 流程協調 | ARCHIVED（57 integration tests passed，agent 92% / config 67%） |
| C07_output_ticket | 輸出與模擬工單 | ARCHIVED（30 tests passed，ticket_store 99% / output_formatter 96%） |
| C08_evaluation | 評估系統與實驗 | REVIEW（27 tests passed，evaluation 覆蓋率 93%） |
| C09_ui | Streamlit 操作介面 | PLANNED |

### C01 交付成果

- 7 份 Markdown 知識庫，共 47 個 Knowledge Chunks。
- 57 個商店領域術語。
- 25 題獨立開發資料集。
- 78 題正式評估資料集。
- 獨立開發安全測試案例。
- 自動化資料完整性驗證：8 passed。
- OpenSpec strict validation：PASS。
- 資料集已完成人工審查，凍結紀錄見 C01 proposal。

### 執行 C01 自動化測試

Windows PowerShell：

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_c01_data.py -v
```

OpenSpec 規格驗證：

```powershell
openspec validate C01_knowledge_base --strict
```

詳細 OpenSpec Changes 見 [openspec/changes/](openspec/changes/)。

## 技術棧

| 元件 | 採用技術 | 說明 |
|------|---------|------|
| 中文斷詞 | jieba + dict.txt.big | 支援繁體，加入商店自訂詞典 |
| Lexical 檢索 | BM25 (rank-bm25) | 跨領域 zero-shot 穩健 baseline |
| Dense 檢索 | BAAI/bge-small-zh-v1.5 | MIT 授權，512 維，CPU 可執行 |
| 排名融合 | RRF | 只依名次，不需訓練 |
| 生成 / 評審 | OpenAI 相容 API / Anthropic API | 可換模型，開發用離線模擬 |
| 對話介面 | Streamlit | 內建 chat 元件 |
| 向量儲存 | NumPy（P-05 方案 A） | 47 個 chunk，不需複雜向量 DB |

## 開發規範

1. **不捏造**：不捏造實驗結果、引用來源或測試結果
2. **不直接執行真實交易**：系統不查詢訂單、不執行退款、不修改帳號
3. **API Key 管理**：透過 `.env` 傳入，`.env` 加入 `.gitignore`
4. **測試標準**：不修改 `data/evaluation_questions.csv` 或標準答案使測試通過
5. **門檻調整**：意圖規則與閘門門檻只用 `dev_questions.csv` 調整，正式評估集凍結
6. **模組化**：每個模組有獨立單元測試，可單獨執行

## 授權與聲明

- **示範商店**為虛構，所有運費、門檻、服務時間均為虛構數值
- **法律說明**：知識庫依消保法撰寫，但本系統不提供法律意見
- **模擬轉接**：工單狀態固定為 `SIMULATED_PENDING`，未通知任何真人客服
- **AI 身分揭露**：介面第一則訊息告知使用者正在與 AI 客服對話

---

*本 README 為初始規劃版本，將隨實作進度持續更新。*
