# Streamlit UI Delta Spec (M5 Real Model Integration)

## MODIFIED Requirements

### Requirement: AI Identity Disclosure and Mock Mode Banner
The Streamlit UI MUST display an initial assistant greeting disclosing its AI identity and human-handoff option, and MUST clearly indicate the active execution mode: offline Mock mode by default, or Real mode displaying the active provider and model name without exposing any API key.

#### Scenario: Initial session load
- **WHEN** a user opens a new Streamlit session
- **THEN** the first message discloses that the service is provided by AI rather than a human agent and explains the handoff option, and the UI displays the Mock mode indicator

#### Scenario: Initial session load in Real mode
- **WHEN** Real mode is explicitly enabled with a valid `config/llm_config.yaml` and required API key environment variable
- **THEN** the UI initializes the configured Real provider while preserving C09 `st.session_state` isolation and displays the active mode, provider, and model name without displaying or logging API keys

## ADDED Requirements

### Requirement: Fail-Fast on Invalid Real Mode Configuration
When Real mode is explicitly enabled in Streamlit UI and configuration loading or provider validation fails, the UI MUST display a safe error notice and stop execution without silently falling back to `MockLLMProvider`.

#### Scenario: Real mode misconfiguration in UI
- **WHEN** Real mode is enabled but `llm_config.yaml` is invalid or the required API key is missing
- **THEN** the UI displays a safe configuration error message (containing no secrets) and halts interaction instead of falling back to Mock mode
