# ShopAssist — AI 開發規則（Antigravity Workspace Rules）

本文件適用於 `c:\Users\user\Desktop\上課\物聯網大數據分析\final project\` 目錄及其所有子目錄。
所有 AI 工具（Antigravity、Claude Code 等）在此工作區操作時，必須遵守以下規則。

---

## 專案定位

ShopAssist 是一個以程式控制處置、具備來源依據檢查與人工轉接機制的繁體中文電商客服 AI Agent。
本專案採用 OpenSpec 進行 Spec-Driven Development。示範商店為虛構的台灣網路商店。

**現階段狀態**：規劃完成，尚未實作任何功能模組。

---

## 一、OpenSpec 工作流程

### 1.1 實作前必讀

開始任何實作工作前，必須依序讀取：

1. `PROJECT_CONTEXT.md` — 專案全局上下文與關鍵設計決策摘要
2. 目前 Change 的 `openspec/changes/<ChangeID>/proposal.md`
3. 相關模組在 `DESIGN.md` 中的對應章節
4. 若 Change 有 `tasks.md`，讀取當前待實作的 Task

**不得跳過以上步驟直接開始撰寫程式碼。**

### 1.2 Change 範圍控制

- 一次只實作一個已核准的 Change（C00–C09）
- 未經使用者確認，不得自行擴大 Change 的範圍（包括新增模組、修改介面、加入未規劃的功能）
- 若發現 Change 範圍不足以完成任務，必須提出並等待確認，不得自行決定

### 1.3 Change 生命週期

```
PLANNED → IN PROGRESS（使用者核准後）→ REVIEW（使用者審查）→ ARCHIVED
```

- 未經使用者確認，不得將 Change 狀態改為 ARCHIVED
- 不得自動推送至 GitHub 或任何遠端倉庫
- Archive 前必須確認所有驗收條件已通過，並更新 `DESIGN.md` 與 `README.md`

---

## 二、實作規範

### 2.1 測試規範（絕對禁止事項）

- **不得將未執行的測試標示為通過**
- **不得修改 `data/evaluation_questions.csv` 或其中的標準答案以提高測試通過率**
- **不得捏造實驗結果、指標數值或測試輸出**
- 每完成一項 Task，必須實際執行相關測試並確認結果
- 若測試失敗，修正程式碼而非修正標準答案

### 2.2 程式碼規範

- 所有程式碼必須保持模組化、低耦合、可單獨測試
- 每個模組（`src/*.py`）必須有對應的單元測試（`tests/unit/test_*.py`）
- API Key 與敏感資訊只能透過環境變數傳入，不得寫入程式碼或提交至 Git
- `.env` 檔案加入 `.gitignore`，只維護 `.env.example`
- Python 命名使用英文，說明文字使用繁體中文

### 2.3 架構遵守

- 嚴格遵循 Proposal §5 定義的八大模組架構（①–⑧）
- Algorithm 1 是核心流程，不得繞過或替換其結構
- 四種處置（`ANSWERED`、`ABSTAIN`、`CLARIFY`、`HANDOFF`）由程式決定，不由 LLM 自由文字決定
- 分數閘門門檻（`dense_top`、`coverage`）只在 `data/dev_questions.csv` 上校準，不使用正式評估集

---

## 三、安全與倫理規範

### 3.1 資料安全（絕對禁止事項）

- **不得直接執行真實退款、付款或修改訂單**
- **不得提交 API Key、密碼或任何敏感資訊至 Git**
- 工單狀態固定為 `SIMULATED_PENDING`，轉接訊息必須標明「模擬轉接，未通知任何真人客服」
- 模擬工單不得儲存真實姓名、電話、地址

### 3.2 實驗誠信

- 不得預先填入 `DESIGN.md §10 Results` 的實驗數字（必須等實驗實際執行後才填入）
- 不得為支持假設而選擇性報告結果
- 若實驗結果不支持假設（H1–H3），如實記錄

---

## 四、Context 與 Token 最佳化

### 4.1 文件讀取策略

- **優先讀取** `PROJECT_CONTEXT.md`（全局上下文）與目前 Change 的規格
- **除非需要查證**，不重新讀取完整 Proposal PDF（已提取為 `docs/proposal_text.txt`）
- 只讀取與目前任務相關的檔案，不進行與當前 Change 無關的程式碼探索
- 重要需求的查證請引用原始章節（例：Proposal §5.①）

### 4.2 回覆控制

- 最終對話回覆控制在 500 字以內，詳細內容儲存於專案文件
- 不重複輸出已寫入檔案的內容（以連結代替複製）
- 若規格存在重大矛盾或資訊不足，必須提出，不得為節省 Token 而省略

### 4.3 子代理使用

- 不啟動與目前任務無關的子代理（Subagents）
- 不自動進入下一個開發階段（例：完成 C01 後不自動開始 C02）

---

## 五、文件同步規範

### 5.1 完成 Change 後必須更新

| 文件 | 更新內容 |
|------|---------|
| `DESIGN.md` | 對應模組的實作細節、已知限制、與規格的差異 |
| `README.md` | 功能狀態（已實作 / 測試通過） |
| Change 的 `proposal.md` | 驗收條件勾選狀態 |

### 5.2 實驗記錄

- 保留實際執行紀錄（逐題 JSONL + 彙整 CSV），包含失敗案例與錯誤分析
- 已知限制（例：依據檢查是詞彙比對，抓不到語意矛盾）必須在 `DESIGN.md §11.2` 記錄
- 不得僅報告成功案例而省略失敗模式

---

## 六、待確認事項（實作前需解決）

以下事項在相關 Change 實作前，必須先獲得使用者確認：

| 編號 | 問題 | 影響 Change |
|------|------|------------|
| P-01 | 閘門門檻（dense_top、coverage）初始值 | C04 |
| P-02 | CLARIFY 是否包含「是否拆封」的第三條規則 | C02 |
| P-03 | sensitive 類回覆是固定文字還是允許 LLM 生成 | C06 |
| P-04 | jieba 商店自訂詞典的具體範圍 | C03 |
| P-05 | 向量儲存：FAISS vs. numpy | C03 |
| P-06 | 評審模型的選擇（確保與生成模型為不同模型家族） | C08 |
| P-07 | Streamlit session 管理需求 | C09 |
| P-08 | <<ANSWER_META>> 解析失敗率的可接受上限 | C05 |

---

## 七、架構速查

```
Proposal §5 模組編號對照：
① UI               → app/streamlit_app.py         → C09
② Query/Input      → src/intent_classifier.py      → C02
                     src/pii_redactor.py
③ Planner          → src/agent.py（Algorithm 1）   → C06
④ Retrieval        → src/retriever.py              → C03
                     data/knowledge_base/           → C01
⑤ Analytics        → src/evidence_gate.py          → C04
⑥ Domain Knowledge → src/llm_provider.py           → C05
⑦ Decision         → src/grounding_checker.py      → C05
⑧ Output           → src/ticket_store.py           → C07

四種處置代碼：ANSWERED / ABSTAIN / CLARIFY / HANDOFF
三個實驗版本：A_llm_only / B_rag_basic / C_shopassist
評估集：data/evaluation_questions.csv（78 題，凍結後不修改）
```
## MVP Development Policy

本專案為課程作業，以完成可運作、可驗證、可交付的 MVP 為優先。

- 遵循既有 OpenSpec 規格及已核准設計決策。
- 不增加原研究範圍以外的功能。
- 優先採用簡單、可讀、可測試的實作。
- 避免過度抽象化與非必要依賴。
- 每次僅讀取當前 Change 所需檔案。
- 規格同步後直接實作及測試，重大衝突才要求人工確認。
- 已驗收模組不重複開發。
- 不使用正式評估集進行調參。
- 不降低原定驗收標準。
- 不捏造測試或實驗結果。
- 非必要改善記錄至 Limitations 或 Future Work。
- 控制對話輸出及 Token 消耗。