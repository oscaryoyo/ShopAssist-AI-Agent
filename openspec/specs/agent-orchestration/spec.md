# agent-orchestration Specification

## Purpose

Programmatic workflow orchestration for ShopAssist (`ShopAssistAgent`, Algorithm 1), coordinating intent classification, PII redaction, hybrid retrieval with BM25 fallback, evidence gates, LLM generation, grounding checks, and TicketStore dependency injection across experimental variants and ablation settings.

## Requirements

### Requirement: Algorithm 1 Programmatic Workflow Orchestration
系統 SHALL 透過 `ShopAssistAgent.process(query)` 依固定程式控制流程（Algorithm 1）協調 C02–C05 模組，並回傳 `AgentResponse(status, answer, citations, ticket, trace)`，最終處置僅能為 `ANSWERED`、`ABSTAIN`、`CLARIFY` 或 `HANDOFF`，不得由 LLM 自由文字決定處置狀態。

#### Scenario: ANSWERED path with valid evidence and grounding
- **WHEN** 使用者輸入一般政策問題（如「退貨期限是幾天？」）且檢索通過 `score_gate`、LLM 回傳 `can_answer=True` 且 `grounding_check` 通過
- **THEN** `process()` SHALL 回傳 `status="ANSWERED"`、`citations` 非空、`ticket=None`，且 `trace` 包含 `route`、`score_gate_passed`、`can_answer` 與 `grounding_passed`

#### Scenario: ABSTAIN path on insufficient evidence or grounding failure
- **WHEN** 檢索結果為空、`score_gate` 不通過、LLM 呼叫失敗、`meta` 無效或 `can_answer != True`，或 `grounding_check` 失敗
- **THEN** `process()` SHALL 回傳 `status="ABSTAIN"` 與 `answer=None`，不得回傳 `ANSWERED`

#### Scenario: CLARIFY path on missing case details
- **WHEN** 意圖分類命中 `CLARIFY` 規則（如「我買的耳機還能退嗎？」缺少收貨日期）
- **THEN** `process()` SHALL 回傳 `status="CLARIFY"` 與固定追問文字，且不呼叫 LLM

#### Scenario: SENSITIVE and REFUSE fixed-reply paths
- **WHEN** 意圖分類命中 `SENSITIVE` 或 `REFUSE`
- **THEN** `SENSITIVE` SHALL 回傳 `status="ANSWERED"` 與固定安全提醒（不呼叫 LLM），`REFUSE` SHALL 回傳 `status="ABSTAIN"` 與固定拒答文字（不呼叫 LLM），且 `trace` 不得包含未遮蔽個資

### Requirement: HANDOFF and TicketStore Dependency Injection
系統 SHALL 支援 `HANDOFF` 路由與 `ShopAssistAgent.on_handoff_button(prev_response)`，並透過可選的 `ticket_store` 參數（預設 `None`）進行 Dependency Injection，於 C07 正式實作前維持最小過渡契約。

#### Scenario: HANDOFF with injected TicketStore
- **WHEN** 系統注入符合 `TicketStoreProtocol` 的 `ticket_store` 且觸發 `HANDOFF`（如「幫我查訂單 ORD-001」）
- **THEN** `process()` SHALL 呼叫 `ticket_store.create_ticket()` 建立工單並回傳 `status="HANDOFF"` 與非 `None` 的 `ticket`

#### Scenario: HANDOFF without TicketStore
- **WHEN** `ticket_store=None` 且觸發 `HANDOFF`
- **THEN** `process()` SHALL 仍回傳 `status="HANDOFF"`，但 `ticket=None` 並在 `trace["ticket_store_missing"]` 記錄 `True`

#### Scenario: Manual handoff via on_handoff_button
- **WHEN** 使用者在 `ABSTAIN` 或 `ANSWERED` 回應後觸發 `on_handoff_button(prev_response)`
- **THEN** 系統 SHALL 從 `prev_response.trace` 讀取遮蔽後的 `redacted_query` 與 `retrieved_chunks`，若前次為 `ABSTAIN` 則 `reason_code="LOW_EVIDENCE_ESCALATION"`，否則為 `"USER_REQUEST"`

### Requirement: Dense Retrieval Fallback to BM25
系統 SHALL 於 `ShopAssistAgent._retrieve()` 中處理 Dense Retrieval 失敗並自動降級為 BM25，若兩者皆失敗則安全拒答。

#### Scenario: Dense retrieval raises exception
- **WHEN** `retrieval_mode` 為 `"hybrid"` 或 `"dense"` 且檢索拋出例外
- **THEN** 系統 SHALL 自動以 `mode="bm25"` 重試並於 `trace` 記錄 `dense_fallback=True` 與失敗原因

#### Scenario: Both Dense and BM25 fail
- **WHEN** Dense 與 BM25 檢索皆拋出例外
- **THEN** 系統 SHALL 回傳空檢索結果並由 Algorithm 1 L16 安全回傳 `ABSTAIN`，不呼叫 LLM

### Requirement: Experimental Variants and Ablation Control
系統 SHALL 透過 `AgentConfig` 與 `AblationConfig` 支援 `A_llm_only`、`B_rag_basic`、`C_shopassist` 三種實驗版本及四項獨立消融開關。

#### Scenario: A_llm_only skips retriever and gates
- **WHEN** `variant="A_llm_only"`
- **THEN** `ShopAssistAgent` SHALL 不初始化 `HybridRetriever`，不執行 `score_gate` 與 `grounding_check`，且不回傳 `HANDOFF` 或 `CLARIFY`

#### Scenario: B_rag_basic uses retrieval without gates or grounding
- **WHEN** `variant="B_rag_basic"`
- **THEN** `ShopAssistAgent` SHALL 執行檢索並跳過 `score_gate`、`sufficiency_gate` 與 `grounding_check`，且不回傳 `HANDOFF` 或 `CLARIFY`

#### Scenario: AblationConfig toggles individual components
- **WHEN** 透過 `AblationConfig` 個別關閉 `use_intent_rules`、`use_score_gate`、`use_sufficiency_gate` 或 `use_grounding_check`
- **THEN** 對應元件 SHALL 被跳過，且不影響其餘元件行為
