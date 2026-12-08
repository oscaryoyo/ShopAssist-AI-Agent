# ui Specification

## Purpose

定義 ShopAssist 的 Streamlit 客服操作介面，
整合既有 Agent、回覆格式化、模擬工單及安全判定紀錄，
提供 Session 隔離、基本問候、有限式追問接續與退出機制，
並區分 Mock 示範模式與正式模型驗證。

## Requirements

### Requirement: AI Identity Disclosure and Mock Mode Banner
The Streamlit UI MUST display an initial assistant greeting disclosing its AI identity and human-handoff option, and MUST clearly indicate the active execution mode: offline Mock mode by default, or Real mode displaying the active provider and model name without exposing any API key.

#### Scenario: Initial session load
- **WHEN** a user opens a new Streamlit session
- **THEN** the first message discloses that the service is provided by AI rather than a human agent and explains the handoff option, and the UI displays the Mock mode indicator

#### Scenario: Initial session load in Real mode
- **WHEN** Real mode is explicitly enabled with a valid `config/llm_config.yaml` and required API key environment variable
- **THEN** the UI initializes the configured Real provider while preserving C09 `st.session_state` isolation and displays the active mode, provider, and model name without displaying or logging API keys

### Requirement: Single-Turn Chat and Session State Isolation
The UI MUST store per-session `ShopAssistAgent`, conversation history, `prev_response`, `handoff_done`, and `pending_clarification` in `st.session_state`, pass the current query (or a bounded CLARIFY continuation) to `agent.process()`, handle exact pure greetings without invoking the agent, redact displayed user history with `pii_redactor.redact().redacted_text`, and prevent duplicate processing on rerun.

#### Scenario: User submits a query and page reruns
- **WHEN** a user submits a message and Streamlit triggers a rerun
- **THEN** `agent.process()` is invoked only once for that query, user history is stored as redacted plain text without disk persistence, and `format_response()` renders the response

#### Scenario: Bounded CLARIFY continuation
- **WHEN** the agent returns `CLARIFY` and the user supplies a follow-up input
- **THEN** the UI classifies it against `missing_fields` (`VALID_SUPPLEMENT`, `UNKNOWN_INFORMATION`, `INVALID_SUPPLEMENT`, or `NEW_QUERY`), guides on unknown info without repeating the prompt, exits after bounded invalid or repeated attempts, and never overwrites `base_query` or intercepts `NEW_QUERY`

### Requirement: Four-Status Visuals and Safe Trace Expander
The UI MUST visually distinguish `ANSWERED`, `ABSTAIN`, `CLARIFY`, and `HANDOFF`, display citations when present, and render a collapsible expander containing only allowlisted trace fields with unexecuted steps marked as `"未執行"` or `"N/A"`.

#### Scenario: Rendering trace expander safely
- **WHEN** an `AgentResponse` is rendered in the UI
- **THEN** the expander shows only allowlisted fields (`route`, `dense_top`, `coverage`, `score_gate_passed`, `can_answer`, `grounding_passed`, `retrieved_chunks`, `citations`, `dense_fallback`) and never exposes raw sensitive queries, full tickets, or API keys

### Requirement: Manual Handoff After Abstain
When the latest response status is `ABSTAIN` and `handoff_done` is `False`, the UI MUST show a handoff button that invokes `agent.on_handoff_button(prev_response)` once, displays the simulated handoff notice, and handles `ticket=None` without claiming success.

#### Scenario: User clicks handoff after abstain
- **WHEN** the user clicks the handoff button after an `ABSTAIN` response
- **THEN** `on_handoff_button()` creates a `LOW_EVIDENCE_ESCALATION` ticket, sets `handoff_done` to `True` to prevent duplicate tickets on rerun, and displays `"模擬轉接，未通知任何真人客服。"`

### Requirement: Fail-Fast on Invalid Real Mode Configuration
When Real mode is explicitly enabled in Streamlit UI and configuration loading or provider validation fails, the UI MUST display a safe error notice and stop execution without silently falling back to `MockLLMProvider`.

#### Scenario: Real mode misconfiguration in UI
- **WHEN** Real mode is enabled but `llm_config.yaml` is invalid or the required API key is missing
- **THEN** the UI displays a safe configuration error message (containing no secrets) and halts interaction instead of falling back to Mock mode

### Requirement: UI-Layer Lightweight Multi-Turn Context Supplementation
The Streamlit UI (`app/streamlit_app.py`) MUST support limited, PII-redacted context supplementation for short or anaphoric follow-up questions while keeping `ShopAssistAgent.process(query)` single-turn and stateless, without calling any extra LLM Query Rewrite API, concatenating full chat history, or using unverified LLM answers as policy evidence.

#### Scenario: Return policy followed by expiration follow-up
- **WHEN** a user asks a return policy question (e.g.,「一般商品退貨期限是幾天？」) and then sends a short follow-up lacking the subject (e.g.,「那如果已經超過期限呢？」)
- **THEN** the UI supplements the follow-up with the redacted prior topic context before calling `ShopAssistAgent.process()`, enabling accurate retrieval without modifying `ShopAssistAgent` or calling an extra LLM

#### Scenario: Short follow-up under the same topic and topic switch
- **WHEN** a user sends a short follow-up on the same topic or switches to a new policy topic (e.g., from return policy to warranty or payment)
- **THEN** the UI carries over the redacted topic only for same-topic follow-ups and clears/replaces the prior topic upon topic switch

#### Scenario: Ambiguous reference clarification and pending clarification preservation
- **WHEN** `pending_clarification` is active or a follow-up has no resolvable prior topic
- **THEN** existing `pending_clarification` rules take precedence, and unresolvable ambiguous inputs are not forced onto an unrelated topic

#### Scenario: New conversation reset and session isolation
- **WHEN** a user starts a new conversation or multiple users run concurrent Streamlit sessions
- **THEN** general multi-turn topic context is cleared on reset and strictly isolated within each `st.session_state`

#### Scenario: High-priority safety routing and dual security check
- **WHEN** raw user input contains `SENSITIVE` PII, `REFUSE` prompt-injection markers, or `HANDOFF` requests
- **THEN** the UI MUST NOT rewrite or dilute the input with prior context, MUST apply `pii_redact()` and `classify()` to both raw and supplemented queries, and MUST preserve immediate `SENSITIVE`/`REFUSE`/`HANDOFF` routing
