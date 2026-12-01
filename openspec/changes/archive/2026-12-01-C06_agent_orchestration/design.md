# C06 Design — Agent Orchestration (Algorithm 1)

## 1. Agent 架構

C06 實作架構模組 ③（Planner & Reasoning Agent），核心檔案如下：

- `src/agent.py`：`ShopAssistAgent`、`AgentResponse`、`TicketStoreProtocol`
- `src/utils/config.py`：`AgentConfig`、`AblationConfig`、實驗版本工廠函式、`load_llm_config()`、`get_env_api_key()`
- `.env.example`：環境變數範本（不含真實 API Key）
- `tests/integration/test_agent.py`：51 題整合測試

## 2. Algorithm 1 執行流程

`ShopAssistAgent.process(query)` 依 `config.variant` 分流，其中 `C_shopassist` 嚴格遵循 Algorithm 1：

1. **L01–L02**：呼叫 C02 `classify_and_redact(query)` 取得 `IntentResult` 與遮蔽後 `Q'`（若 `use_intent_rules=False` 則僅執行 `redact(query)` 並走 `RETRIEVE`）。
2. **L03 (`SENSITIVE`)**：直接回傳 `ANSWERED` 與固定安全提醒 `_FIXED_PRIVACY_REPLY`，不呼叫 LLM。
3. **L04 (`REFUSE`)**：直接回傳 `ABSTAIN` 與固定拒答 `_FIXED_REFUSAL_REPLY`，不呼叫 LLM。
4. **L05–L13 (`HANDOFF`)**：嘗試檢索與 LLM 生成政策說明 `note`（`grounding_check(..., allowed_sources="")`），再透過 `_create_ticket()` 建立工單，回傳 `HANDOFF`。
5. **L14 (`CLARIFY`)**：依 `missing_fields` 回傳固定追問文字，不呼叫 LLM。
6. **L15–L21 (`RETRIEVE`)**：執行 `_retrieve(Q')` → 空檢索或 `score_gate` 失敗回 `ABSTAIN` → `llm.generate()` 例外或 `sufficiency_gate` 失敗回 `ABSTAIN` → `grounding_check(..., allowed_sources=Q')` 失敗回 `ABSTAIN` → 全部通過回 `ANSWERED`。

`on_handoff_button(prev_response)` 實作 L21–L24：從 `prev_response.trace` 讀取 `redacted_query` 與 `retrieved_chunks`，依 `prev_response.status == "ABSTAIN"` 決定 `LOW_EVIDENCE_ESCALATION` 或 `USER_REQUEST`，並呼叫 `_create_ticket()`。

## 3. 三種實驗模式

- `A_llm_only`：不初始化 `HybridRetriever`（D-C06-03），不執行意圖規則、閘門與依據檢查，僅依 `meta.can_answer` 回傳 `ANSWERED` 或 `ABSTAIN`。
- `B_rag_basic`：執行 `HybridRetriever` Top-k 檢索，不使用意圖規則、兩道閘門與依據檢查，空檢索或 `can_answer != True` 回 `ABSTAIN`，其餘回 `ANSWERED`。
- `C_shopassist`：完整 Algorithm 1 流程。

## 4. AblationConfig

`AblationConfig` 提供四個獨立開關（預設皆為 `True`）與 `retrieval_mode`（`hybrid` / `bm25` / `dense`）：
- `use_intent_rules`（L01）
- `use_score_gate`（L16）
- `use_sufficiency_gate`（L19）
- `use_grounding_check`（L20）

## 5. TicketStore Dependency Injection（D-C06-01 方案 B）

- `ShopAssistAgent.__init__` 接受可選 `ticket_store: TicketStoreProtocol | None = None`。
- C06 不建立正式 `src/ticket_store.py` 與 JSONL 持久化（保留至 C07）。
- 注入時：`HANDOFF` 呼叫 `ticket_store.create_ticket(...)` 並回傳 `ticket` dict。
- 未注入時：`HANDOFF` 仍成立，`ticket=None`，`trace["ticket_store_missing"] = True`。

## 6. Dense Retrieval 失敗降級 BM25（D-C06-04）

`ShopAssistAgent._retrieve(query)` 捕捉 `hybrid` / `dense` 檢索例外後，自動以 `mode="bm25"` 重試並於 `trace` 記錄 `dense_fallback=True` 與 `dense_fallback_reason`。若 BM25 亦失敗，回傳空結果並由 L16 安全回傳 `ABSTAIN`，不呼叫 LLM。

## 7. 例外處理與資料安全

- LLM 呼叫例外、`parse_answer_meta` 失敗（`meta=None`）或 `grounding_check` 失敗，皆安全回傳 `ABSTAIN`。
- `trace` 與 `ticket` 僅儲存遮蔽後的 `redacted_query`（D-C06-02），不寫入原始個資。

## 8. C07 介面交接

C07 僅需實作符合 `TicketStoreProtocol.create_ticket(reason_code, redacted_query, summary, retrieved_chunks, note="") -> dict[str, Any]` 的類別並注入 `ShopAssistAgent(config, ticket_store=...)`，即可無縫接手正式工單儲存。
