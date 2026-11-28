# ShopAssist — Claude Code 開發規則

> 本文件供 Claude Code 在此專案中使用。
> 與 `AGENTS.md` 規則相同，本文件為 Claude Code 的專用格式版本。

---

## 專案快速定位

**ShopAssist** 是一個繁體中文電商客服 AI Agent，採用 OpenSpec Spec-Driven Development。
- 核心設計：**程式控制處置**，LLM 只輸出結構化 `<<ANSWER_META>>`，不決定行動
- 四種處置：`ANSWERED` / `ABSTAIN` / `CLARIFY` / `HANDOFF`
- 示範商店：虛構台灣網路商店，知識庫依消保法撰寫
- **現況**：規劃完成，尚未實作任何功能模組

---

## 開始工作前：必讀清單

```
1. PROJECT_CONTEXT.md                              （全局上下文，每次必讀）
2. openspec/changes/<ChangeID>/proposal.md         （目前 Change 規格）
3. DESIGN.md § 對應模組章節                       （技術設計細節）
4. openspec/changes/<ChangeID>/tasks.md            （若存在，讀取當前 Task）
```

**不得跳過以上步驟直接撰寫程式碼。**

---

## 絕對禁止（NEVER DO）

```
❌ 修改 data/evaluation_questions.csv 或標準答案
❌ 將未執行的測試標示為通過
❌ 捏造實驗結果、指標數值或測試輸出
❌ 在 DESIGN.md §10 Results 預填實驗數字
❌ 提交 API Key 或任何敏感資訊至 Git
❌ 執行真實退款、付款或修改訂單
❌ 未獲使用者確認就 Archive Change 或推送至 GitHub
❌ 自行擴大 Change 範圍（未規劃的功能）
❌ 自動進入下一個開發階段
```

---

## OpenSpec 工作流程

### Change 生命週期
```
PLANNED → IN PROGRESS（使用者核准後開始）
       → REVIEW（使用者審查）
       → ARCHIVED（使用者確認後）
```

### 每個 Task 的工作流程
```
1. 讀取 Task 規格與驗收條件
2. 實作程式碼
3. 執行單元測試（pytest）
4. 確認測試通過
5. 更新 Task 狀態
6. 回報結果給使用者
```

---

## 實作規範

### 架構遵守
- 嚴格遵循 Proposal §5 的八大模組（①–⑧），對應 `src/` 下的各模組
- Algorithm 1（`src/agent.py`）是核心，不繞過其結構
- 每個模組有對應的單元測試（`tests/unit/test_<module>.py`）

### 程式碼規範
- 程式命名：**英文**
- 說明文字：**繁體中文**
- API Key 只從環境變數讀取（`.env`，已加入 `.gitignore`）
- 每個函式有型別標註（type hints）

### 安全規範
- 工單 `status` 固定 `SIMULATED_PENDING`
- 轉接訊息必須含「模擬轉接，未通知任何真人客服」
- 模擬工單不儲存真實個資

---

## Context 最佳化規則

- 優先讀取 `PROJECT_CONTEXT.md`，不重新讀取完整 Proposal
- 閘門門檻只在 `data/dev_questions.csv` 校準，不用正式評估集
- 回覆控制在 500 字以內，詳細內容寫入專案文件
- 若規格存在矛盾，必須提出，不得省略

---

## 待確認事項（實作前必須解決）

| ID | 問題摘要 | 影響 |
|----|---------|------|
| P-01 | 閘門門檻初始值 | C04 |
| P-02 | CLARIFY 是否含「是否拆封」規則 | C02 |
| P-03 | sensitive 類回覆格式 | C06 |
| P-04 | jieba 自訂詞典範圍 | C03 |
| P-05 | 向量儲存 FAISS vs. numpy | C03 |
| P-06 | 評審模型選擇 | C08 |
| P-07 | Streamlit session 管理 | C09 |
| P-08 | <<ANSWER_META>> 解析失敗率上限 | C05 |

---

## 架構速查

```
src/
├── agent.py              ③ Planner（Algorithm 1）→ C06
├── intent_classifier.py  ② 意圖分類 13 條規則   → C02
├── pii_redactor.py       ② 個資遮蔽              → C02
├── retriever.py          ④ BM25+Dense+RRF        → C03
├── evidence_gate.py      ⑤ 分數閘門+充分性閘門   → C04
├── llm_provider.py       ⑥ LLM 介面              → C05
├── grounding_checker.py  ⑦ 引用有效+數字依據     → C05
└── ticket_store.py       ⑧ 模擬工單 JSONL        → C07

app/streamlit_app.py      ① Streamlit 介面        → C09
evaluation/               評估迴圈+指標+消融       → C08
data/knowledge_base/      知識庫 7 份 Markdown    → C01
data/evaluation_questions.csv  78 題（凍結）      → C01
```

---

## 完成 Change 後必須更新

```
□ DESIGN.md — 實作細節、與規格的差異、已知限制
□ README.md — 功能狀態更新
□ openspec/changes/<ChangeID>/proposal.md — 驗收條件勾選
□ 實驗完成後：DESIGN.md §10 Results（填入實際數字）
```
