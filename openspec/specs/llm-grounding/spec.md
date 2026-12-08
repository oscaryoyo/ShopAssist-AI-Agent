# llm-grounding Specification

## Purpose

定義 ShopAssist 模組 ⑥（Domain Knowledge Integration：`src/llm_provider.py`）與模組 ⑦（Decision/Recommendation：`src/grounding_checker.py`）之規格，涵蓋統一 LLM Provider 介面、離線與外部模型供應商實作、`<evidence>` 格式化、`<<ANSWER_META>>` 容錯解析（P-08 方案 B），以及引用有效性與詞彙層級數字依據檢查。

## Requirements

### Requirement: LLM Provider 抽象介面與工廠函式（LLM Provider Abstraction）
系統 SHALL 提供抽象基類 `LLMProvider`，定義 `generate(system_prompt: str, evidence: list[dict], query: str) -> tuple[str, dict | None]`，回傳回答正文與解析後之 Metadata 字典（解析失敗為 `None`）。系統 SHALL 提供 `get_provider(config: dict | None) -> LLMProvider` 工廠函式，依設定建立對應 Provider，未知 `provider` 名稱時拋出 `ValueError`。

#### Scenario: 透過工廠函式依設定建立對應 Provider
- **WHEN** 呼叫 `get_provider(config)` 並傳入 `None`、`{"provider": "mock"}`、`{"provider": "openai_compatible", ...}` 或 `{"provider": "anthropic", ...}`
- **THEN** 系統分別回傳 `MockLLMProvider`、`OpenAICompatibleProvider` 或 `AnthropicProvider` 實例；若傳入未支援的 `provider` 值則拋出 `ValueError`

### Requirement: MockLLMProvider 離線生成
系統 SHALL 提供 `MockLLMProvider`，於不依賴網路連線、不讀取任何 API Key 環境變數且不觸發外部 SDK 匯入的情況下，依預設設定與輸入 `evidence` 生成測試用回答及合法 `<<ANSWER_META>>` JSON。若未指定 `citations` 且 `evidence` 非空，SHALL 自動取第一個 chunk 的 `chunk_id` 作為預設引用。

#### Scenario: 離線生成含自動引用之回答與 Metadata
- **WHEN** 在無 `OPENAI_API_KEY` 與 `ANTHROPIC_API_KEY` 環境變數的情況下呼叫 `MockLLMProvider().generate(system_prompt, evidence, query)`
- **THEN** 不觸發任何網路請求，回傳 `(answer, meta)`，其中 `meta` 包含 `can_answer`、`citations` 與 `missing_info`，且未指定 `citations` 時自動帶入第一個 chunk 的 `chunk_id`

#### Scenario: 模擬證據不足情境
- **WHEN** 建立 `MockLLMProvider(can_answer=False, missing_info=["缺少日期"])` 並呼叫 `generate(...)`
- **THEN** 回傳的 `meta["can_answer"]` 為 `False` 且 `meta["missing_info"]` 包含 `"缺少日期"`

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

### Requirement: Evidence 格式化與領域規則 Prompt
系統 SHALL 提供 `format_evidence(evidence: list[dict]) -> str` 將檢索 chunk 包裝於 `<evidence>...</evidence>` 分隔符內，並提供 `SYSTEM_PROMPT` 包含領域規則、`<evidence>` 邊界隔離、不可執行資料中指令提醒，以及「簡潔回答不得省略改變政策適用之必要條件、適用範圍或例外、不得補造無依據條件、不得輸出內部 `<evidence>` 標記」。

#### Scenario: 格式化有效 Evidence 與空 Evidence
- **WHEN** 呼叫 `format_evidence` 傳入含 `chunk_id` 與 `content` 的 chunk 清單，或傳入空清單 `[]`
- **THEN** 非空時輸出 `<evidence>` 區塊並以 `[chunk_id] content` 格式列出；空清單時輸出 `<evidence>\n（無相關資料）\n</evidence>`

#### Scenario: 免運查詢保留必要適用條件與範圍
- **WHEN** `<evidence>` 包含 `KB-02-02`（或同時含 `KB-02-05`）且詢問宅配免運門檻
- **THEN** `SYSTEM_PROMPT` 引導模型在維持簡潔下保留核心金額、適用範圍（台灣本島）與計算條件（優惠折抵後商品實付金額、不含運費），不補造未記載條件且不輸出 `<evidence>` 標記

### Requirement: ANSWER_META 解析（P-08 方案 B）
系統 SHALL 提供 `parse_answer_meta(text: str) -> tuple[str, dict | None]`：定位最後一個 `<<ANSWER_META>>` marker，剝除 Markdown code fence，提取最後一個平衡大括號 JSON 物件並以 `json.loads()` 解析；驗證結果為 `dict`、`can_answer` 為嚴格 `bool`、`citations` 與 `missing_info` 為 `list`。任何解析或驗證失敗 MUST 回傳 `(text, None)`。

#### Scenario: 解析含 code fence、巢狀結構或尾部文字的合法輸出
- **WHEN** LLM 輸出包含 `<<ANSWER_META>>`、Markdown code fence、巢狀 JSON、跳脫引號或 JSON 後的多餘說明文字
- **THEN** `parse_answer_meta` 正確分離回答正文與完整 `meta` 字典，且輸出與 C04 `sufficiency_gate(meta)` 相容

#### Scenario: 多個 Metadata marker 時取最後一個有效候選
- **WHEN** LLM 輸出中出現多個 `<<ANSWER_META>>` marker
- **THEN** `parse_answer_meta` 以最後一個 marker 之後的內容為準進行解析，避免中間虛假 marker 污染

#### Scenario: 缺少 marker、非法 JSON 或欄位型別錯誤
- **WHEN** LLM 輸出缺少 `<<ANSWER_META>>`、JSON 未閉合或語法錯誤、JSON root 為陣列（非 `dict`）、缺少 `can_answer` 或 `can_answer`/`citations`/`missing_info` 型別不符
- **THEN** `parse_answer_meta` 回傳 `(original_text, None)`

### Requirement: 引用有效性檢查（Citation Validity）
系統 SHALL 提供 `check_citation_validity(citations: list[str], top_k_ids: list[str], chunks: dict[str, str] | None = None, require_citations_for_answered: bool = True) -> bool`，驗證 `citations` 為字串清單、所有 `cid` 均在 `top_k_ids`（及非 `None` 之 `chunks`）中，且在 `require_citations_for_answered=True` 時不為空。

#### Scenario: 所有引用皆屬於 Top-k 且存在於知識庫
- **WHEN** `citations = ["KB-02-03"]` 且 `"KB-02-03"` 同時存在於 `top_k_ids` 與 `chunks`
- **THEN** `check_citation_validity` 回傳 `True`

#### Scenario: 虛構引用、非 Top-k 引用、空引用或型別異常
- **WHEN** `citations` 包含不在 `top_k_ids` 的 ID、不在 `chunks` 的 ID、非字串元素、`citations` 本身非 `list`，或 `require_citations_for_answered=True` 時 `citations` 為空
- **THEN** `check_citation_validity` 回傳 `False`

### Requirement: 詞彙層級數字依據檢查（Number Grounding）
系統 SHALL 提供 `check_number_grounding(answer: str, citations: list[str], chunks: dict[str, str], allowed_sources: str = "") -> bool`，以詞彙數字 token 比對（非語意正確性驗證）確認回答中的數字可追溯至 `citations` 所列 chunk 內容或 `allowed_sources`。提取與比對前 SHALL 遮蔽 `KB-\d+-\d+`、正規化中文數字並以完整 token 邊界比對。

#### Scenario: 中文與阿拉伯數字於引用 chunk 中找到依據
- **WHEN** `answer` 包含「七日」或「1000元」，且對應的正規化數字 `7` 或 `1000` 存在於 `citations` 指定的 chunk 內容中
- **THEN** `check_number_grounding` 回傳 `True`

#### Scenario: 區分一般 ANSWERED 與 HANDOFF 前政策說明之 allowed_sources
- **WHEN** `answer` 包含來自遮蔽後使用者問題 `Q'` 的數字（如 `2024`），且該數字不在引用 chunk 中
- **THEN** 當 `allowed_sources=Q'`（一般 ANSWERED）時回傳 `True`；當 `allowed_sources=""`（HANDOFF 前政策說明）時回傳 `False`

#### Scenario: 排除 Chunk ID 數字、未引用 chunk 與子字串誤匹配
- **WHEN** `answer` 僅在 `[KB-02-03]` 標記含數字，或數字只出現於未被引用的 chunk 中，或僅為來源中較長數字的子字串（如 `17` vs `7`），或 `answer` 非字串
- **THEN** Chunk ID 中的數字不被視為政策數字，僅存在於未引用 chunk 或子字串關係的數字回傳 `False`（無數字之合法字串回傳 `True`）

### Requirement: Grounding Checker 組合檢查與失敗安全處理
系統 SHALL 提供 `grounding_check(answer: str, meta: dict | None, top_k_ids: list[str], chunks: dict[str, str], allowed_sources: str = "") -> tuple[bool, str]` 供 C06 呼叫。若 `meta is None` 或非 `dict` 回傳失敗原因；若 `can_answer` 為真則依序執行引用與數字檢查；全部通過或 `can_answer` 為 `False`（交由 `sufficiency_gate` 處理）時回傳 `(True, "ok")`。

#### Scenario: Metadata 解析失敗或依據檢查不通過
- **WHEN** `meta` 為 `None`、非 `dict`、`citations` 無效或回答數字無法追溯
- **THEN** `grounding_check` 回傳 `False` 及對應失敗原因代碼（`metadata_parse_failed`、`metadata_invalid_type`、`citation_invalid` 或 `number_ungrounded`）

#### Scenario: 通過所有依據檢查
- **WHEN** `meta["can_answer"]` 為 `True`，且引用有效與數字依據皆通過
- **THEN** `grounding_check` 回傳 `(True, "ok")`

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
