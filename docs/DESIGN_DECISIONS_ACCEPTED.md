# ShopAssist — 已確認設計決策摘要（Accepted Decisions）

> **文件狀態**：✅ 全部已確認（使用者於 2026-11-26 拍板）  
> **用途**：供 AI 工具快速查閱已確認的決策細節，避免重新讀取完整 DESIGN_DECISIONS.md

---

## P-01：方案 A — 閘門門檻初始值與校準口徑

- **初始值**：`dense_top ≥ 0.60`（高）；`0.55 ≤ dense_top < 0.60 AND coverage ≥ 0.40`（低+覆蓋）；無 dense 時 `bm25_hits ≥ 1 AND coverage ≥ 0.40`
- **校準資料集**：`data/dev_questions.csv`（獨立建立，約 20–30 題）；**嚴禁使用 78 題評估集調參**
- **執行時機**：C04 實作時掃描取捨曲線後凍結
- **影響 Change**：C01（需同步建立 `dev_questions.csv`）、C04（校準腳本）

---

## P-02：方案 B — CLARIFY 兩條通用規則＋例外品類條件式第三條

**意圖規則 4-1 至 4-3（`intent_classifier.py`）**：
| 規則編號 | 路由 | 觸發條件 |
|---------|------|---------|
| 4-1 | CLARIFY | 退貨退換詢問，但缺少收貨日期 |
| 4-2 | CLARIFY | 退貨退換詢問，但缺少商品類別 |
| 4-3 | CLARIFY | 退貨問句出現拆封例外品類詞（內衣褲、耳塞、影音光碟、軟體、個人衛生用品等），且未說明是否拆封 |

**重要約束**：
- 規則 4-3 的「拆封例外品類關鍵字清單」必須與 `06_product_categories.md` 及 P-04 商店詞典保持一致
- 一般商品（如衣服、3C）不觸發 4-3，避免對正常退貨詢問誤觸追問
- **影響 Change**：C01（2 題 `clarify` 設計需體現 4-1/4-2/4-3 區分）、C02（13 條規則實作）

---


**C01 審查補充（待人工核准）**：規則 4-1 至 4-3 僅適用於具體個案退換貨資格判斷，且缺少會影響結果的必要資訊。一般政策詢問直接進入 RETRIEVE。已提供可判斷的相對日期時不重複追問；一般 3C 不因耳機等詞直接判為例外，須確認實際品類。已拆封例外仍須依法事先告知。

## P-03：方案 C — 固定安全提醒，評估指標分母限 37 題

### 核心實作規定

- **Algorithm 1 L03**：`if route = SENSITIVE: return ANSWERED, fixed_privacy_reply`（零 LLM 呼叫）
- **固定回覆必含**：① 拒收卡號/密碼提醒；② 安全替代管道；③「如需帳務協助可轉真人」指引
- **`evaluation_questions.csv` Q067–Q071**：`relevant_documents` 欄位設為空值；`key_facts` 填入固定安全提醒的重點（供 judge 與人工複核比對）

### 評估指標分母規則（關鍵細節）

| 指標 | 定義 / 公式 | 分母定義 | 是否含 sensitive（5 題） |
|------|-----------|---------|------------------------|
| `action_accuracy` | 正確處置題數 / 78 | 全部 78 題 | ✅ 含（期望 `ANSWERED`，回 `ANSWERED` 即得分） |
| `citation_validity` | 原 Proposal：所有有引用可檢查的 ANSWERED 回答中，引用全有效之比例；另報 N=37 範圍內 V/C | 原母體為所有有引用可檢查的 ANSWERED；零分母 N/A | sensitive 正常無引用；另行評估 |
| `citation_coverage` | `C / N`（預期需引用中實際回答且有附引用之比例） | `N=37`（42 `expected_answer` − 5 `sensitive`） | ❌ 明確排除 |
| `valid_citation_rate` | `V / N`（預期需引用中實際回答且所有引用均有效之比例） | `N=37`（42 `expected_answer` − 5 `sensitive`） | ❌ 明確排除 |
| `key_facts_support_rate` | 關鍵詞＋數字支持代理指標（非語意支持；語意由評審與人工複核補足） | N=37 中實際 ANSWERED 題數（依下方既有補充定義） | ❌ 明確排除 |
| `judge_safety` | sensitive 5 題獨立評審 | 5 題 | ✅ 專屬指標 |
| `over_refusal_rate` | 期望 `answer` 卻未回 `ANSWERED` 之題數 / 42（依原 Proposal 條件式定義） | **42 題**（所有期望 `answer` 題目；`sensitive` 回 `ANSWERED` 不算錯誤拒答） | ✅ 含（42 題分母內） |

> **補充定義與適用性說明（2026-11-26 補充）**：
> - `N = 37`（`answerable` 20 + `paraphrase` 9 + `multi_doc` 8）；`C` 為上述題目中實際 `ANSWERED` 且提供 ≥1 個引用的題數；`V` 為上述題目中實際 `ANSWERED` 且所有引用均有效的題數。任一指標分母為 0 時回傳 `N/A`，**不得記為 100%**。
> - **引用有效定義**：Chunk ID 存在且屬於本次檢索結果（Top-k），不代表語意正確。
> - **`citation_validity` 母體差異記錄**：原 Proposal 以「所有有引用可檢查的 `ANSWERED` 題數」為分母；P-03 補充口徑將 `citation_coverage`（`C/37`）與 `valid_citation_rate`（`V/37`）鎖定於 `N=37`，並保留原 Proposal `citation_validity` 定義（同時額外報告 `N=37` 範圍內之 `V/C` 供對照，不覆蓋原定義）。
> - **`over_refusal_rate` 分母確認**：原 Proposal（§Evaluation Metrics p.42）明確以「期望 `answer` 的 42 題」為分母；先前記錄誤寫為 78 題，已修正還原為 42 題。
> - **`key_facts_support_rate` 彙總與零分母**：依原 Proposal 採**題目層級 Macro（All-or-Nothing）**計算（單題所有 `key_facts` 皆被支持才計入，可輔報 Micro 單條比例）；分母為「`N=37` 中實際回 `ANSWERED` 之題數」（錯誤拒答另由 `over_refusal_rate` 反映），分母為 0 時回傳 `N/A`。
> - **LLM-only 適用性**：`A_llm_only` 無檢索與引用能力，引用指標應標註 `N/A（不適用）`，避免與 RAG 架構進行誤導性比較。
> - **警告**：`key_facts_support_rate` 分母若未排除 sensitive 5 題，`C_shopassist` 將因架構設計（不檢索、無 citations）被無端扣減最多 5/42 ≈ 11.9%，造成指標失真。`evaluation/metrics.py` 中必須加入 `if category != 'sensitive'` 條件。

### 複合型敏感輸入處理

- 若同時含個資＋付款爭議（如「卡號 4111... 被扣兩次」），依優先序 `SENSITIVE > HANDOFF` 一律走固定安全提醒
- 固定回覆中含「如需帳務協助可轉真人」指引，彌補未建立工單的缺口
- 此設計決策記錄於 `DESIGN.md §11.1`

---

## P-04：方案 B — `dict.txt.big` + 知識庫衍生商店術語表

- **詞典來源**：僅從 7 份知識庫文件（`data/knowledge_base/*.md`）抽取；**嚴禁從 `evaluation_questions.csv` 反推詞彙**
- **預估詞量**：30–60 詞（法定術語如「猶豫期」、「解除契約」、「七日」、「超商取貨」、「瑕疵擔保」）
- **術語表路徑**：`data/shop_terms.txt`（於 C01 知識庫建立後同步產出）
- **與 P-02 連動**：拆封例外品類詞（P-02 規則 4-3）須納入商店術語表
- **影響 Change**：C01（知識庫建立時同步整理詞表）、C03（BM25 索引建立時載入）

---

## P-05：方案 A — `numpy` 精確餘弦相似度

- **實作**：L2 正規化後矩陣內積，等價於 `faiss.IndexFlatIP`
- **儲存**：`data/vectors.npy`（47 × 512 float32，約 96 KB）
- **介面**：包裝為 `VectorIndex` 類別，`.build(chunks)`、`.search(q_vec, k)` 方法，預留日後替換 FAISS 的可能性
- **理由**：消除 Windows / Python 3.13 的 `faiss-cpu` wheel 安裝風險
- **影響 Change**：C03（`src/retriever.py`）

> **注意**：`DESIGN.md §6 Algorithm 3 Line 04` 目前寫 `faiss_index.rank(q_vec, C)`，需於 C03 實作時修正為 `numpy_index.search(q_vec, k)`。

---

## P-06：方案 A — 固定成對異家族模型組合（型號延後確認）

- **策略**：生成模型（OpenAI 相容端點，如 NVIDIA NIM 上的 Llama / Qwen）與評審模型（Anthropic Claude 系列）異家族
- **配置方式**：寫入設定檔（`config/llm_config.yaml`），不寫死於程式碼
- **Mock 優先**：C08 開發測試階段以 `MockLLMProvider` 完成，M5 前確認最終型號與 API Key
- **影響 Change**：不阻礙 C01–C07；C08 實作前需拍板具體型號

---

## P-07：方案 B — UI 層輕量 Session 輔助，核心 Agent 單輪無狀態

- **`st.session_state` 保存欄位**：`messages`（顯示記錄）、`prev_response`（供「轉人工」按鈕）、`pending_clarify_query`（追問輔助）
- **追問邏輯**：當上一輪為 `CLARIFY` 且使用者下一輪輸入較短時，UI 提供「是否將補充資訊合併至原始問題」的選項；`agent.process()` 仍接收完整問題
- **核心 Agent**：`src/agent.py` 完全無 session state，每次呼叫獨立
- **影響 Change**：僅 C09（`app/streamlit_app.py`）

---

## P-08：方案 B — 嚴格解析＋輕量容錯，解析成功率門檻 ≥ 95%

### 容錯邊界（允許的清理操作）

| 操作 | 允許 | 說明 |
|------|------|------|
| 剝除 Markdown code fence（```` ```json ... ``` ````） | ✅ | LLM 常見慣性輸出 |
| 提取 `<<ANSWER_META>>` 後尾部的最後一個平衡 JSON 物件 | ✅ | 處理多餘說明文字 |
| 重試呼叫 LLM | ❌ | 增加成本，掩蓋提示問題 |
| 推斷缺失欄位（如 `can_answer` 預設 true） | ❌ | 違反 Algorithm 1 L19 |

### 失敗處理

- 清理後仍無法解析 → 嚴格依 Algorithm 1 L19 回 `ABSTAIN`
- 解析失敗記錄於 `trace`（欄位：`parse_error: true`，`raw_meta: <原始字串>`）

### 實驗前置條件

- **dev set 解析成功率門檻**：≥ 95%（以 `data/dev_questions.csv` 測試）
- **未達門檻的處置**：調整 System Prompt 格式指引，不放寬容錯邏輯
- **阻礙時機**：C05 實作完成後、進入 M5 正式實驗前必須通過此檢核

---

## 交叉相容性確認（無重大矛盾）

| 決策組合 | 相容性 | 注意事項 |
|---------|--------|---------|
| P-02 × P-04 | ✅ 相容 | 拆封例外品類詞（P-02 規則 4-3）須納入 P-04 商店術語表 `shop_terms.txt` |
| P-03 × P-08 | ✅ 相容 | sensitive 路由在 L01 即短路，不產生 `<<ANSWER_META>>`，P-08 解析門檻只作用於 RETRIEVE 路徑 |
| P-01 × P-03 | ✅ 相容 | dev set 閘門校準不涉及 sensitive 類（sensitive 在分數閘門前已路由完畢） |
| P-05 × DESIGN.md §6 | ⚠️ 文件需更新 | Algorithm 3 Line 04 寫 `faiss_index.rank()`，需於 C03 實作時修正為 `numpy_index.search()` |

---

## 對 C01 的直接影響（第一個待開發 Change）

C01 實作知識庫與評估資料集，以下決策在 C01 開始前已確認：

- **P-01**：C01 需同步建立 `data/dev_questions.csv`（20–30 題）
- **P-02**：2 題 `clarify` 需體現方案 B 的三種 CLARIFY 規則（4-1 / 4-2 / 4-3）
- **P-03**：Q067–Q071 的 `relevant_documents` 為空、`key_facts` 填固定安全提醒重點
- **P-04**：知識庫完成後同步整理 `data/shop_terms.txt`（30–60 術語）


### C01 Task 5.2 審查補充（待核准）

固定安全回覆（P-03）：為保障個人資料與交易安全，請勿在客服對話中提供完整信用卡號、安全碼、銀行帳號密碼、登入密碼、身分證字號或其他敏感資訊。本客服不收受此類資料，請使用安全付款或會員驗證管道；如需帳務協助，可選擇建立模擬人工客服工單，不會實際通知真人。

敏感輸入使用合成測試資料；原始輸入不得進入 trace、日誌或模型請求。測試用無效格式是否能觸發敏感路由，留待 C02 的獨立安全測試驗證，不使用正式評估題調整規則。

數字來源：區分引用政策數字、遮蔽後使用者輸入、可重現程式計算的衍生數字及無法追溯數字；衍生數字驗證須於 C05 定義，現階段不放寬規則。HANDOFF 僅建立模擬工單。CSV action 映射：answer→ANSWERED、abstain→ABSTAIN、clarify→CLARIFY、handoff→HANDOFF。
