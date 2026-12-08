# OpenSpec Change Proposal: C10_dialogue_and_retrieval_robustness

- **Change ID**: `C10_dialogue_and_retrieval_robustness`
- **狀態**: `REVIEW`（C10-01～C10-05 實作與驗證已完成，待 Archive；C10-01 詞典實測差異已如實記錄）
- **架構涵蓋模組**：
  - 模組 ① UI（`app/streamlit_app.py`）— C10-02
  - 模組 ② Query/Input（`src/intent_classifier.py`）— C10-03
  - 模組 ④ Retrieval（`data/shop_terms.txt`、`src/utils/text_utils.py`、`src/retriever.py`）— C10-01
  - 模組 ⑥ Domain Knowledge Integration（`src/llm_provider.py` `SYSTEM_PROMPT`）— C10-04
  - 評估與測試（`tests/`、獨立多輪／穩健性驗證腳本）— C10-05
- **前置依賴**: C01–C09 已完成並歸檔；M5 OpenRouter 真實 Generator 已整合（`qwen/qwen3-30b-a3b-instruct-2507` via SiliconFlow）；Phase A Grounding Checker 千分位修正已完成（403 passed）；Phase B0 唯讀診斷已完成。

---

## 1. 背景與動機（Why）

依據 Phase B0 唯讀診斷與 Real Mode 實測，目前系統在以下五個面向存在可改善的穩健性缺口：

1. **一般多輪上下文缺口（C10-02）**：目前依 P-07 採單輪無狀態 Agent，Streamlit 僅支援 `pending_clarification` 補充。B0 實測「那如果已經超過期限呢？」因缺少前輪主題詞，`dense_top` 僅 `0.5450`（低於 `tau_low=0.55`）而遭 `score_gate` 誤拒；同句補上「七天退貨」後 `dense_top` 升至 `0.7856`。應優先補強問題上下文完整性，而非降低閘門門檻。
2. **檢索斷詞與 Top-5 召回缺口（C10-01）**：B0 實測 `D001` 的標準文件 `KB-02-02` 在 Dense 排名第一（`0.7480`），但因 Jieba 將「宅配運費」切分為 `["宅", "配運費"]`，導致 BM25 排名落後並在 RRF 融合後掉出 Top-5。`免運費門檻`、`退貨期限` 等複合詞亦有切分或術語對齊問題。
3. **取消訂單操作意圖缺口（C10-03）**：`src/intent_classifier.py` 現有 `3-1`～`3-6` HANDOFF 規則未涵蓋「幫我取消訂單」等操作型請求，易誤入 `RETRIEVE`。須在區分「政策詢問」與「執行請求」的前提下補齊路由。
4. **回答完整性缺口（C10-04）**：Real Mode 實測「請問宅配滿多少錢可以免運？」僅回答「宅配滿 NT$1,000 可免運。[KB-01-10]」，遺漏 `KB-02-02`／`KB-02-05` 中的台灣本島適用範圍、優惠折抵後商品實付金額、不含運費與離島處理費例外等必要條件。
5. **相似問句後置差異保留診斷（C10-05）**：B0 證實「一般商品的退貨期限是幾天？」與「一般商品退貨期限是幾天？」的 `dense_top`（`0.7646` vs `0.7650`）、`coverage`（`0.8`）及 `score_gate`（均通過）幾乎一致，先前 Streamlit 最終 Action 差異須於 C10-05 保留後置驗證診斷，不誤歸因於 Score Gate。

**不變更項目**：不修改 `ShopAssistAgent.process(query)` 單輪公開介面與 Algorithm 1 主流程；不修改 RRF `k=60`、`Top-k=5`、Embedding Model（`BAAI/bge-small-zh-v1.5`）或 Evidence Gate 門檻（`0.60/0.55/0.40`）；不修改正式 KB、Dev Set 或 Evaluation Set；不提前實作 Real Judge；不覆蓋 M5／Phase A 既有基準。

---

## 2. 變更範圍（What）

| 子任務 | 架構模組 | 預計變更檔案 | 規劃內容摘要 |
|---|---|---|---|
| **C10-01** | ④ Retrieval | `data/shop_terms.txt`（及驗證快取重建機制） | 針對候選詞（`宅配運費`、`免運費門檻`、`退貨期限`）進行修改前後對照實驗，僅收錄經實測改善 Recall@5 且無副作用之詞彙；明確規範詞典變更後重置 Jieba 與 BM25 索引。 |
| **C10-02** | ① UI | `app/streamlit_app.py` | 採 B0 方案 A，於 UI 層對一般追問進行有限、已遮蔽之上下文補足；維持 `pending_clarification`、主題切換、澄清、新對話清除、跨 Session 隔離與安全路由優先權；評估 Runner 不受影響。 |
| **C10-03** | ② Query/Input | `src/intent_classifier.py` | 擴充操作型取消訂單意圖判定，嚴格區分 `RETRIEVE`（政策詢問）與 `HANDOFF`（執行請求），決定複用既有 Reason Code 或新增代碼（待確認）。 |
| **C10-04** | ⑥ Domain Knowledge | `src/llm_provider.py`（`SYSTEM_PROMPT`） | 依據診斷確認遺漏主因後，以最小幅度的 `SYSTEM_PROMPT` 規範要求輸出涵蓋必要適用條件、適用範圍與重要例外，嚴禁在證據不足時補造條件，並避免洩漏內部 evidence 標記。 |
| **C10-05** | 評估與測試 | `tests/`、獨立診斷／回歸腳本 | 建立同義問句一致性、Recall@5、False Abstain、拒答控制、多輪追問與主題切換、HANDOFF 正負例、PII/Injection 安全、回答完整性測試與 403 項既有測試回歸，並於實作後另行重跑 Dev Set 驗收（保留舊紀錄）。 |

---

## 3. 已核准設計決策

| 決策編號 | 主題 | 狀態 | 核准內容 |
|---|---|---|---|
| `D-C10-01` | `shop_terms.txt` 最終增補詞表 | **Accepted** | 先測試候選詞 `宅配運費`、`免運費門檻`、`退貨期限`，依實測結果決定最終詞典 |
| `D-C10-02` | UI 輕量上下文補足觸發條件 | **Accepted** | 採方案 A：UI 層輕量主題補足，維持單輪無狀態 Agent |
| `D-C10-03` | 取消訂單意圖之 Reason Code | **Accepted** | 採方案 2：取消訂單執行請求使用 `USER_REQUEST`，不使用 `ORDER_LOOKUP`，不新增 Reason Code |
| `D-C10-04` | 回答完整性之 Prompt 調整幅度 | **Accepted** | 採最小 `SYSTEM_PROMPT` 改善，要求保留重要政策適用條件及例外 |
| `D-C10-05` | 詞典更新後 Gate 門檻處置 | **Accepted** | 保留 `0.60/0.55/0.40` 門檻，實作後重新確認 Dev Set 適用性 |

---

## 4. 驗收條件（Acceptance Criteria）

- [x] **AC-1（C10-01，實測保留原詞典）**：已完成 `shop_terms.txt` 三項候選詞（`宅配運費`、`免運費門檻`、`退貨期限`）修改前後對照實驗（含 Jieba 與 BM25 快取重置）。實測結果顯示三候選詞均無改善或造成退步，依規格原則保留原詞典並維持拒答控制、RRF `k=60`、`Top-k=5` 與 Gate 門檻不變。**差異備註**：因此 `D001` 之 `KB-02-02` 未透過詞典增補進入 Hybrid RRF Top-5，如實記錄為研究與檢索限制，不為達標而強制修改詞典或門檻。
- [x] **AC-2（C10-02）**：UI 輕量上下文涵蓋規格定義之 9 項情境，維持 `ShopAssistAgent.process(query)` 單輪介面，不呼叫額外 LLM API，且不影響正式單輪 Evaluation Runner。
- [x] **AC-3（C10-03）**：取消訂單政策詢問維持 `RETRIEVE`，執行請求正確路由至 `HANDOFF`（複用 `USER_REQUEST`），不使既有測試與常識性政策問句誤觸 `HANDOFF`。
- [x] **AC-4（C10-04）**：完成宅配免運案例四項歸因診斷並以最小 `SYSTEM_PROMPT` 改善完整度，且不違反 `grounding_checker` 規範、不補造無依據條件、不洩漏內部 `<evidence>` 標記。
- [x] **AC-5（C10-05）**：所有新增單元／整合測試與既有離線測試全數通過；Dev Set 新驗收獨立留存，不覆蓋 M5／Phase A 既有基準紀錄。
