# OpenSpec Tasks: C10_dialogue_and_retrieval_robustness

> 註：設計決策 `D-C10-01`～`D-C10-05` 已獲核准，依序執行實作與驗證。

## 1. 檢索詞典改善與對照驗證（C10-01 — 模組 ④）
- **前置依賴**：`D-C10-01` 確認 ｜ **預估工時**：2.5 小時
- [x] 1.1 於 `data/shop_terms.txt` 測試候選詞（`宅配運費`、`免運費門檻`、`退貨期限`），每次皆重置 Jieba 字典與 BM25 索引快取。
- [x] 1.2 產出修改前後對照數據（Tokens、Top-5、Recall@5、`dense_top`、`coverage`、Score Gate、False Abstain）並凍結最終詞表（實測三候選詞均無改善或造成退步，依規格保留原詞典）。
- **驗收條件**：`D001` 之 `KB-02-02` 進入 Hybrid RRF Top-5；第五組拒答控制仍全數攔截；RRF `k=60`、`Top-k=5` 與 Gate 門檻不變。

## 2. Streamlit UI 輕量多輪上下文補足（C10-02 — 模組 ①）
- **前置依賴**：`D-C10-02` 確認 ｜ **預估工時**：3.5 小時
- [x] 2.1 於 `app/streamlit_app.py` 之 `st.session_state` 新增單會話隔離、已遮蔽之主題上下文追蹤。
- [x] 2.2 實作一般追問輕量補足邏輯，覆蓋 9 項規格情境並保留 `pending_clarification` 與高優先安全路由。
- **驗收條件**：退貨期限接續逾期追問可正確通過 Gate 且不呼叫額外 LLM；PII/Injection 於補足前即觸發原始安全路由；不影響 `ShopAssistAgent.process()` 與 `evaluation/runner.py`。

## 3. 取消訂單操作意圖規則擴充（C10-03 — 模組 ②）
- **前置依賴**：`D-C10-03` 確認 ｜ **預估工時**：1.5 小時
- [x] 3.1 依核准之 `D-C10-03` 方案擴充 `src/intent_classifier.py` HANDOFF 規則以識別操作型取消訂單請求。
- [x] 3.2 確保政策詢問句維持 `RETRIEVE`，並依決策確認 `TicketStore` 與 `DESIGN.md` 相容性。
- **驗收條件**：「幫我取消訂單」等執行請求路由至 `HANDOFF`；「如何取消訂單？」等政策詢問維持 `RETRIEVE`；原有測試全數通過。

## 4. 回答完整性最小 Prompt 規範調整（C10-04 — 模組 ⑥）
- **前置依賴**：`D-C10-04` 確認 ｜ **預估工時**：1.5 小時
- [x] 4.1 微調 `src/llm_provider.py` `SYSTEM_PROMPT`，要求簡潔回答不得省略影響政策適用之必要條件、適用範圍或例外，且嚴禁補造或洩漏 `<evidence>`。
- **驗收條件**：`SYSTEM_PROMPT`、`parse_answer_meta` 與 `grounding_checker` 既有測試全部通過。

## 5. 完整測試擴充與隔離回歸驗證（C10-05 — 評估與測試）
- **前置依賴**：Task 1–4 ｜ **預估工時**：3.0 小時
- [x] 5.1 新增單元與離線整合測試（同義問句一致性、Recall@5、False Abstain、拒答控制、多輪追問與主題切換、HANDOFF 正負例、PII/Injection 安全、回答完整性）。
- [x] 5.2 執行完整離線 pytest 回歸（403 項 + 新增測試）並另行執行 Dev Set 檢索與 Gate 適用性驗證（獨立留存，不覆蓋 M5／Phase A 基準）。
- **驗收條件**：完整離線 pytest 100% 通過；`data/evaluation_questions.csv` 未被讀取用於調參且未修改。
