# llm-grounding Delta Spec (M5 Real Model Integration)

## MODIFIED Requirements

### Requirement: OpenAI Compatible Provider
系統 SHALL 提供 `OpenAICompatibleProvider` 呼叫 OpenAI 相容端點。初始化時 SHALL 驗證 `endpoint` 與 `model` 非空，`timeout` 預設 30 秒且停用 SDK 自動重試（`max_retries=0`）。呼叫 `generate()` 時 SHALL 延遲匯入 `openai` 並從環境變數讀取 `OPENAI_API_KEY`，暫時性錯誤執行有限指數退避重試（預設最多 2 次），失敗時安全記錄並向上傳播，維持回傳 `(answer_text, meta_dict)` 與 `usage_stats` 紀錄。

#### Scenario: 缺少必要設定或環境變數
- **WHEN** 初始化 `OpenAICompatibleProvider` 時缺少 `endpoint` 或 `model`（拋出 `ValueError`），或呼叫 `generate()` 時未設定 `OPENAI_API_KEY`（拋出 `EnvironmentError`）或未安裝 `openai`（拋出 `ImportError`）
- **THEN** 立即拋出對應例外，不得靜默成功

#### Scenario: 正常呼叫與例外傳播
- **WHEN** `OpenAICompatibleProvider` 取得有效 API 回應或底層 API 拋出例外
- **THEN** 成功時透過 `parse_answer_meta` 回傳 `(answer, meta)`；API 失敗時將例外向上傳播供上層（C06）處理

#### Scenario: 暫時性錯誤有限重試與 Token Usage 紀錄
- **WHEN** `OpenAICompatibleProvider.generate()` 遭遇 HTTP 429 後於重試內成功取得回應
- **THEN** 透過 `parse_answer_meta` 回傳 `(answer, meta)`，並於 provider `usage_stats` 記錄實際呼叫次數、重試次數與 Token 用量（支援前後快照差值）；日誌與錯誤訊息中不得出現 API Key 或原始例外內容

#### Scenario: 超過重試上限仍失敗與未提供用量處理
- **WHEN** `OpenAICompatibleProvider.generate()` 連續遭遇逾時或 API 失敗且超過重試上限，或成功回應未附帶 Token 用量
- **THEN** 失敗時保留 `api_calls`/`retries` 紀錄且不臆造 Token 用量並向上傳播例外；回應缺用量時累計 `usage_missing_count`

### Requirement: Anthropic Provider
系統 SHALL 提供 `AnthropicProvider` 呼叫 Anthropic Messages API。初始化時 SHALL 驗證 `model` 非空（否則拋出 `ValueError`），`timeout` 預設為有限秒數（30 秒）並實際傳遞至底層 SDK 呼叫，且停用 SDK 自動重試（`max_retries=0`）。呼叫 `generate()` 時 SHALL 延遲匯入 `anthropic` 並從環境變數 `ANTHROPIC_API_KEY` 讀取金鑰（缺失拋出 `EnvironmentError`、未安裝拋出 `ImportError`）；暫時性錯誤 SHALL 執行有限次數之指數退避重試（預設最多 2 次），失敗時將例外向上傳播且不得偽造回答或記錄 API Key／原始例外訊息，並維持 `(answer_text, meta_dict)` 回傳介面與 `usage_stats` 紀錄。

#### Scenario: 缺少 model 設定或 API Key
- **WHEN** 初始化 `AnthropicProvider` 時缺少 `model`，或呼叫 `generate()` 時未設定 `ANTHROPIC_API_KEY`
- **THEN** 分別拋出 `ValueError` 或 `EnvironmentError`（若 `anthropic` 未安裝則拋出 `ImportError`）

#### Scenario: 正常呼叫與例外傳播
- **WHEN** `AnthropicProvider` 取得 API 回應或底層 API 拋出例外
- **THEN** 成功時透過 `parse_answer_meta` 回傳 `(answer, meta)`；API 失敗時將例外向上傳播

#### Scenario: 傳遞有限 timeout 並記錄用量
- **WHEN** `AnthropicProvider.generate()` 呼叫 Anthropic Messages API
- **THEN** 底層請求明確帶入設定之 `timeout` 與 `max_retries=0`，成功時回傳 `(answer, meta)` 並更新 `usage_stats`

## ADDED Requirements

### Requirement: Explicit Mock and Real Mode Configuration
`src/utils/config.py` MUST 預設採用 `SHOPASSIST_LLM_MODE=mock`，僅在明確設定 `SHOPASSIST_LLM_MODE=real` 時啟用真實 Provider（非法模式值拋出 `ValueError`）。Real 模式下 SHALL 統一解析頂層 `model` 與 provider 子設定 `model` 之優先順序，且若 `llm_config.yaml` 缺失、格式錯誤、`provider` 為 `mock` 或非法值、缺少必要模型／端點設定或缺少對應 API Key 環境變數，MUST 立即拋出明確錯誤並停止，嚴禁靜默降級至 `MockLLMProvider` 或在錯誤訊息輸出秘密。

#### Scenario: Real 模式設定不完整時禁止降級
- **WHEN** 使用者明確啟用 `SHOPASSIST_LLM_MODE=real` 但 `config/llm_config.yaml` 缺少 `model`、`provider` 為 `mock` 或環境變數未設定對應 API Key
- **THEN** 設定載入與驗證流程立即拋出明確安全錯誤，不得靜默回傳 `None` 或降級為 `MockLLMProvider`

### Requirement: Provider Pre-Request Check Interface
`LLMProvider` SHALL 提供可選之請求前檢查介面（`pre_request_hook`），於每次實際外部 API 嘗試前呼叫，以便未來 Generator 與 Judge 共用呼叫上限保護。

#### Scenario: 請求前檢查攔截超限呼叫
- **WHEN** 已設定 `pre_request_hook` 且於呼叫前拒絕本次嘗試
- **THEN** Provider 不得發出該次外部 API 請求並向上傳播拒絕例外
