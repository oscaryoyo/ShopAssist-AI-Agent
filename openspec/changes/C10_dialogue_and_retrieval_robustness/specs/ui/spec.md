# Streamlit UI Delta Spec (C10 Dialogue and Retrieval Robustness)

## ADDED Requirements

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
