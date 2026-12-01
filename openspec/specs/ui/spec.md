# ui Specification

## Purpose

定義 ShopAssist 的 Streamlit 客服操作介面，
整合既有 Agent、回覆格式化、模擬工單及安全判定紀錄，
提供 Session 隔離、基本問候、有限式追問接續與退出機制，
並區分 Mock 示範模式與正式模型驗證。

## Requirements

### Requirement: AI Identity Disclosure and Mock Mode Banner
The Streamlit UI MUST display an initial assistant greeting disclosing its AI identity and human-handoff option, and MUST clearly indicate when running in offline Mock mode.

#### Scenario: Initial session load
- **WHEN** a user opens a new Streamlit session
- **THEN** the first message discloses that the service is provided by AI rather than a human agent and explains the handoff option, and the UI displays the Mock mode indicator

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
