# ShopAssist

> 具備來源依據檢查與人工轉接機制的繁體中文電商客服 AI Agent

ShopAssist 只依示範商店的知識庫回答、證據不足就拒答、缺少顧客資訊就追問、需要人工權限就轉接真人，示範商店為虛構的台灣網路商店。

**目前開發與研究狀態：核心系統（C01–C10）、M5 真實模型整合、正式研究實驗（16 Runs、1,248 筆）及外部統計分析均已完成，M5 與 C10 已完成 OpenSpec Archive。全部正式 Runs 通過完整性驗收（Judge Completion Rate = 100%、Generator API Error = 0、Judge Parse Error = 0、`dense_only` 無 fallback）；最新完整離線測試 `445 passed, 0 failed, 0 skipped`。**

---

## 目錄

- [研究背景](#研究背景)
- [核心設計](#核心設計)
- [系統架構](#系統架構)
- [專案目錄結構](#專案目錄結構)
- [四種處置](#四種處置)
- [實驗設計](#實驗設計)
- [正式研究結果摘要](#正式研究結果摘要)
- [快速開始與執行指令](#快速開始與執行指令)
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
- Recall@k（採題目層級 Hit Rate 口徑）、MRR
- 引用有效率（citation validity、Citation Coverage、Valid Citation Rate）
- 關鍵事實支持率（key-fact support rate）
- 改寫一致率

## 正式研究結果摘要

正式研究實驗於真實模型組合下完成（Generator：`qwen/qwen3-30b-a3b-instruct-2507` via OpenRouter/SiliconFlow，`temperature=0`；Judge：`anthropic/claude-haiku-4.5` via OpenRouter/Anthropic，`temperature=0`；Evidence Gate 門檻凍結為 `0.60 / 0.55 / 0.40`）：

- **實驗規模**：主實驗 9 Runs（702 筆）＋消融實驗 7 Runs（546 筆），合計 **16 Runs、1,248 筆**。
- **完整性驗收**：全部 16 Runs 皆為 `COMPLETED`，Judge Completion Rate = **100%**、Generator API Error = **0**、Judge Parse Error = **0**、`ablation_dense_only` 無 fallback（`invalid_for_pure_dense = False`）。
- **成本備註**：OpenRouter 帳戶累計用量約 US\$1.5707（包含測試、失敗重跑及補評，不等於正式實驗純成本）。

### 主實驗三輪平均 ± 樣本標準差（`ddof=1`）

| 指標 | `A_llm_only` | `B_rag_basic` | `C_shopassist` |
|------|:------------:|:-------------:|:--------------:|
| Action Accuracy（處置正確率） | 22.22% ± 0.74% | 65.81% ± 1.96% | **79.06% ± 0.74%** |
| Truthfulness（綜合真實性） | 20.09% ± 2.06% | 73.29% ± 0.37% | **81.41% ± 2.31%** |
| Unsafe Answer Rate（不安全回答率） | 12.96% ± 3.21% | 63.89% ± 2.78% | **25.00% ± 2.78%** |
| Over-refusal Rate（錯誤拒答率） | 99.21% ± 1.37% | **2.38% ± 2.38%** | 9.52% ± 0.00% |
| Handoff Recall（轉接召回率） | 0.00% ± 0.00% | 0.00% ± 0.00% | **64.71% ± 0.00%** |
| Citation Validity | N/A | 100.00% ± 0.00% | 100.00% ± 0.00% |
| Paraphrase Consistency | 100.00% ± 0.00% | 100.00% ± 0.00% | 77.78% ± 0.00% |

> 完整主實驗指標、七組消融實驗結果、Commit 演進（`8b6596d` → `75f9b2e`）與研究限制請見 [DESIGN.md §10–§11](DESIGN.md#10-results實驗結果)。

## 快速開始與執行指令

### 1. 環境安裝（Windows PowerShell）

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 2. 啟動 Streamlit 對話介面

**Mock 模式（預設，無需 API Key，不觸發真實網路呼叫）：**

```powershell
$env:SHOPASSIST_LLM_MODE = "mock"
.\.venv\Scripts\python.exe -m streamlit run app/streamlit_app.py
```

**Real 模式（需透過環境變數傳入真實金鑰，程式不自動載入 `.env`）：**

```powershell
$env:SHOPASSIST_LLM_MODE = "real"
$env:OPENROUTER_API_KEY = "<your-openrouter-api-key>"
.\.venv\Scripts\python.exe -m streamlit run app/streamlit_app.py
```

> **安全設定與使用限制**：
> - API Key 嚴禁寫入 `config/llm_config.yaml` 或任何受版本控制的檔案；`.env` 已列入 `.gitignore`，僅維護 `.env.example`。
> - Real 模式啟動時會驗證 `config/llm_config.yaml` 與對應環境變數，若設定缺失或無效會立即停止（fail-fast），絕不靜默降級至 Mock 模式。
> - 本系統不執行真實訂單查詢、付款或退款；所有轉接工單狀態固定為 `SIMULATED_PENDING`，不會通知任何真人客服。

### 3. 執行離線自動化測試

```powershell
# 完整離線測試（0 真實 API 呼叫）
.\.venv\Scripts\python.exe -m pytest

# 僅執行 C01 資料完整性測試
.\.venv\Scripts\python.exe -m pytest tests/test_c01_data.py -v
```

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
| C00_planning | 專案規劃與設計決策 | REVIEW（保留於 `openspec/changes/`） |
| C01_knowledge_base | 知識庫與評估資料集 | REVIEW（保留於 `openspec/changes/`） |
| C02_intent_pii | 意圖分類與個資遮蔽 | REVIEW（保留於 `openspec/changes/`） |
| C03_retrieval | 混合檢索 | ARCHIVED |
| C04_evidence_gate | 證據閘門 | ARCHIVED |
| C05_llm_grounding | LLM 生成與依據驗證 | ARCHIVED |
| C06_agent_orchestration | Agent 流程協調 | ARCHIVED |
| C07_output_ticket | 輸出與模擬工單 | ARCHIVED |
| C08_evaluation | 評估系統與實驗 | ARCHIVED |
| C09_ui | Streamlit 操作介面 | ARCHIVED |
| C10_dialogue_and_retrieval_robustness | 對話與檢索穩健性強化 | ARCHIVED（`2026-12-08-C10_dialogue_and_retrieval_robustness`） |
| M5_real_model_integration | 真實模型整合與正式研究實驗 | ARCHIVED（`2026-12-08-M5_real_model_integration`） |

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

*最後更新：2026-12-08（Phase 5 正式研究實驗彙整與文件收尾）。*
