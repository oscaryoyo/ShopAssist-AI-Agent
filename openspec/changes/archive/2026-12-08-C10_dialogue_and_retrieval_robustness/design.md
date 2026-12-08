# OpenSpec Change Design: C10_dialogue_and_retrieval_robustness

- **Change ID**: `C10_dialogue_and_retrieval_robustness`
- **對應架構模組**: ① UI、② Query/Input、④ Retrieval、⑥ Domain Knowledge Integration、評估與測試
- **設計原則**: 嚴格遵守 Proposal §5 八大模組邊界與 Algorithm 1（L01–L24），不改變單輪研究基準公平性，不修改 Evaluation Set 與既有 Gate 門檻。

---

## 1. 對 Algorithm 1–3 的影響評估

| 演算法 | 對應模組／職責 | C10 影響評估 |
|---|---|---|
| **Algorithm 1**（`src/agent.py` L01–L24） | ShopAssist Agent 核心流程（含 Evidence Gate 與 Grounding Checker 組成模組） | **主流程零修改**。C10-01 改善 L15 檢索詞表；C10-02 在 L01 呼叫前於 UI 層組裝上下文問句；C10-03 在 L01 擴充規則比對；C10-04 在 L17 調整 `SYSTEM_PROMPT`。Evidence Gate 門檻（`0.60/0.55/0.40`）與 Grounding Checker 邏輯均維持不變。 |
| **Algorithm 2**（`evaluation/runner.py`、`evaluation/metrics.py`） | Evaluation Loop（單輪評估迴圈與研究指標計算） | **零修改**。UI 多輪上下文不進入正式 Evaluation Runner，維持單輪研究基準公平性。 |
| **Algorithm 3**（`src/retriever.py`） | Hybrid Retrieval（BM25 + Dense + RRF） | **核心演算法零修改**（維持 RRF `k=60`、Top-k=5、Embedding Model）；僅透過 `data/shop_terms.txt` 改善 Jieba 斷詞與 BM25 索引。 |

---

## 2. C10-01：檢索穩健性設計（模組 ④）

### 2.1 設計理由（引用 Proposal §5.④ & DESIGN.md P-04）
P-04 採「`dict.txt.big` + 知識庫衍生術語表 `shop_terms.txt`」。Phase B0 發現未收錄詞（如「宅配運費」）被切分為無意義子詞（`["宅", "配運費"]`），拉低 BM25 排名並導致 RRF 將 Dense #1（`KB-02-02`）擠出 Top-5。

### 2.2 候選詞與驗證設計
- **候選詞**：`宅配運費`、`免運費門檻`、`退貨期限`（均為知識庫與顧客高頻領域詞彙，僅為候選，不未經實測直接定案）。
- **快取與索引重置規範**：`src/utils/text_utils.py` 之 `_DICT_INITIALIZED` 與 `HybridRetriever._bm25` 均為程序內快取。修改 `shop_terms.txt` 或測試不同詞表時，必須重建 `HybridRetriever` 並重置 Jieba 字典初始化狀態（或於新程序執行），避免沿用舊 BM25 倒排索引。
- **對照實驗設計**：於實作階段針對第一至第四組（Dev Paraphrase）與第五組（拒答控制）執行修改前後對照，記錄 Jieba Tokens、BM25/Dense/Hybrid Top-5、Recall@5、`dense_top`、`coverage`、Score Gate 與 False Abstain，確認改善 `D001` 且無副作用後才凍結詞表。

---

## 3. C10-02：UI 輕量上下文設計（模組 ①）

### 3.1 設計理由（引用 Proposal §5.① & DESIGN.md P-07）
依 B0 診斷採**方案 A（UI 層有限上下文補足）**：維持 `ShopAssistAgent.process(query)` 單輪無狀態介面，確保離線研究與 `evaluation/runner.py` 單輪基準不受任何影響。

### 3.2 機制設計（於 `app/streamlit_app.py`）
1. **狀態儲存**：於 `st.session_state` 維護受限的單會話主題紀錄（例如 `last_topic_query`：僅保存上一輪**已通過 `pii_redact()`** 之一般 `RETRIEVE`/`ANSWERED` 或政策詢問使用者問句，嚴禁儲存未遮蔽輸入、LLM 回答本文或跨 Session 共用）。
2. **觸發與改寫條件（僅限非 `pending_clarification` 之一般對話）**：
   - 先對原始 `user_input` 檢查是否命中問候語、或包含高優先安全／控制訊號（`SENSITIVE`、`REFUSE`、`HANDOFF` 關鍵詞，透過呼叫 `classify(user_input)` 或預檢判定）。**若原始輸入為 `SENSITIVE`、`REFUSE`、`HANDOFF` 或明確完整 `CLARIFY`，絕不進行上下文改寫，直接以原始輸入進入安全路由。**
   - 僅當輸入為簡短追問、含指代／接續詞（如 `那`、`如果`、`超過`、`還有嗎`、`那這個呢` 等且缺少獨立主詞）且長度低於門檻時，將「上一輪已遮蔽主題問句的關鍵詞／主題前綴」與當前追問組合為 `query_for_agent`。
   - 若偵測到明確主題切換（含新領域主詞如 `免運`、`付款`、`保固`、`發票`、`超商`），則清除或更新 `last_topic_query`，不沿用舊主題。
   - 若無前置主題或指代仍極度模糊（如單純「還有呢？」且無可靠主題），保留提示引導使用者澄清或送交 Agent 正常處理。
3. **九項情境覆蓋**：
   1. 退貨政策後接續詢問超過期限 → 補上退貨主題，使 `dense_top` 脫離 `0.545` 誤拒區。
   2. 同主題簡短追問（如「那超商呢？」）→ 延續上輪主題（如運費/免運）。
   3. 主題切換（退貨 → 保固/付款）→ 重置主題，不混入舊詞。
   4. 指代不明時之澄清 → 不強行猜測錯誤主題。
   5. 現有 `pending_clarification` 流程 → 優先權與現有行為完全保留。
   6. 新對話／重置對話 → 清除 `last_topic_query` 與 `pending_clarification`。
   7. 高優先安全路由保護 → 原始輸入先檢，確保 `SENSITIVE`/`REFUSE` 不被上下文稀釋或掩蓋。
   8. 雙重安全檢查 → 原始輸入與改寫後輸入皆經 `pii_redact()` 與 `classify()`。
   9. Session 隔離 → 所有上下文僅存於該使用者之 `st.session_state`。

---

## 4. C10-03：取消訂單意圖設計（模組 ②）

### 4.1 現況與方案比較
`TicketStore`（`src/ticket_store.py`）目前嚴格驗證 `reason_code in REASON_LABELS`（僅允許 6 種既有代碼：`USER_REQUEST`、`ORDER_LOOKUP`、`PAYMENT_DISPUTE`、`REFUND_EXECUTION`、`LOW_EVIDENCE_ESCALATION`、`POLICY_OVERRIDE_ATTEMPT`），且 `DESIGN.md` 與評估指標皆依此定義。

| 方案 | 實作位置 | 優點 | 缺點 / 影響 |
|---|---|---|---|
| **方案 1：擴充 `3-2` 複用 `ORDER_LOOKUP`** | `src/intent_classifier.py` | 不改 `TicketStore` schema | 與訂單狀態查詢混用 |
| **方案 2：複用 `USER_REQUEST`（核准採用）** | `src/intent_classifier.py` | 不改 `TicketStore` schema 與 `REASON_LABELS`，完全相容既有評估，不與 `ORDER_LOOKUP` 混淆，且明確標示需真人客服協助 | 與其他主動要求真人協助共用代碼 |
| **方案 3：新增 `ORDER_CANCELLATION`** | `intent_classifier.py` + `ticket_store.py` + `DESIGN.md` | 報表分類最精確 | 需修改 `REASON_LABELS` 契約與 C07/C08 規格及測試 |

### 4.2 區分「政策詢問」與「執行請求」
- **必須維持 `RETRIEVE`**：包含疑問詞或政策語境（如「取消訂單的規定是什麼？」、「如何取消訂單？」、「下單後可以取消訂單嗎？」）。
- **必須路由 `HANDOFF`**：具第一人稱執行/指令意圖（如「幫我取消訂單」、「我要取消這筆訂單」、「可以幫我取消訂單嗎？」），透過要求「操作/執行動詞 + 訂單」（如 `(?:幫我|我要|想|請|協助|直接|立即).{0,6}取消(?:這筆|該筆|我的)?訂單` 或 `取消我的訂單`）精確匹配，避免誤傷一般政策問句。

---

## 5. C10-04：回答完整性設計（模組 ⑥）

### 5.1 宅配免運實測歸因診斷（「請問宅配滿多少錢可以免運？」）
檢視知識庫原文：
- `KB-02-02` 明確記載：「單筆訂單於商品折價券、會員點數等優惠折抵後之『商品實付金額』（不含運費）滿 NT$ 1,000（含）以上，即享台灣本島宅配或超商取貨免運費優惠。」
- `KB-02-05` 記載離島宅配免運僅折抵本島基本運費 NT$ 80，離島處理費 NT$ 100 仍須負擔。
- `KB-01-10` 記載部分退貨不補扣原基本運費。

針對 B0/Real Mode 回覆「宅配滿 NT$1,000 可免運。[KB-01-10]」進行歸因：
- **A. Retrieval 證據**：B0 實測 `D001`（相似問句）即顯示 `KB-02-02` 在 Hybrid Top-5 中漏失（C10-01 主因），導致 `KB-01-10` 成為唯一含「NT$ 1,000」的證據。
- **B. Generator 遺漏必要條件** & **C. Citation 選擇不足**：當 `KB-02-02` 與 `KB-02-05` 同時在 `<evidence>` 時，現有 `SYSTEM_PROMPT`（`src/llm_provider.py` L28-44）僅要求「只能依 evidence 回答、逐句標註來源、不得補造」，**未要求「保留會改變政策適用的關鍵條件、適用範圍與重要例外」**，導致 Generator 傾向過度精簡摘要而遺漏條件與主要來源 `KB-02-02`。
- **D. 既有評估指標**：`key_facts_support_rate` 依賴人工標註之 `key_facts`（如 D001 僅標「滿 NT$ 1,000 免運;本島宅配 NT$ 80」），不會懲罰遺漏「折抵後商品實付金額」或「不含運費」。

### 5.2 最小 Prompt 改善設計
於 `SYSTEM_PROMPT` 新增一條精簡規範（不更動 `<<ANSWER_META>>` 格式，不新增後置複雜驗證器）：
- 要求在 `<evidence>` 有明確記載時，回答須保持簡潔，但**不得省略會影響政策適用的必要條件、適用範圍或重要例外**（例如金額門檻的計算基準、適用地區或除外條件）；若 `<evidence>` 未記載則不得自行推論補造，且嚴禁於回答中輸出 `<evidence>` 等內部標記。

---

## 6. C10-05：測試與研究隔離設計

- **基準隔離**：保留 M5 現有成果與 Phase A checkpoint（403 passed），不覆蓋舊有 P-08 驗收紀錄。
- **多輪獨立性**：UI 多輪上下文測試僅於獨立開發／多輪測試集驗證，**絕不混入** `evaluation/runner.py` 的單輪研究指標（A/B/C 三版本比較）。
- **實作後驗證**：C10 完成後，於離線環境執行完整回歸（含原有 403 項 + 新增單元/整合測試）；詞典變更後須於 Dev Set 重新驗證 `0.60/0.55/0.40` 門檻之適用性，不預先決定調參。
