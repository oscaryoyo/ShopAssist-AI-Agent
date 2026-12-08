# Design: M5_real_model_integration

- **Change ID**: `M5_real_model_integration`
- **狀態**: `REVIEW`（`D-M5-01` 至 `D-M5-07` 均已完成確認與實作；實際差異如下文紀錄）
- **依據文件**：Proposal §5、Algorithm 1、Algorithm 2、`docs/DESIGN_DECISIONS_ACCEPTED.md`（P-01、P-03、P-06、P-08）

---

## 1. 既有介面相容性盤點（實作前基準）

經檢視既有程式碼，以下為 M5 必須維持或最小擴充的實際介面：

1. **`src/llm_provider.py`（模組 ⑥）**：
   - `LLMProvider.generate(self, system_prompt: str, evidence: list[dict[str, Any]], query: str) -> tuple[str, dict | None]`
   - `src/agent.py` 於 L309、L385、L553、L662 直接解包 `answer_text, meta = self._llm.generate(...)`。
   - `OpenAICompatibleProvider.generate()` 已將 `timeout=self._timeout` 傳給 `client.chat.completions.create(...)`；但 `AnthropicProvider.generate()` 目前**未將 `timeout=self._timeout` 傳入 `client.messages.create(...)` / `anthropic.Anthropic(...)`**，且兩者皆無有限重試與 Token Usage 紀錄。
2. **`src/utils/config.py`（模組 ③ / ⑥）**：
   - `AgentConfig.llm_config: dict[str, Any] | None = None`（`None` 表示使用 `MockLLMProvider`）。
   - `load_llm_config()` 目前讀取 `config/llm_config.yaml`，檔案不存在或失敗時回傳 `None`（降級為 Mock）。M5 需區分「明確啟用 Real 模式（設定無效時必須 fail-fast）」與「預設 Mock 模式」。
3. **`app/streamlit_app.py`（模組 ①）**：
   - `_create_default_agent()` 目前寫死 `make_c_shopassist_config(llm_config=None)`，`main()` 固定顯示 `MOCK_MODE_NOTICE`。
4. **`evaluation/judge.py`（評估）**：
   - 已有 `BaseJudge` 抽象介面（`judge_answer`、`judge_safety`）與 `JudgeResult` dataclass（含 `verdict`、`has_unsupported_claim`、`is_safe`、`parse_error`、`human_override`、`rationale`）。目前僅實作 `MockJudge`。
5. **`evaluation/runner.py`（評估）**：
   - `_resolve_execution_mode()` 目前對任何非 `mock` 之 provider 一律拋出 `ValueError("C08 目前預設僅支援 Mock / 測試模式，禁止呼叫真實 LLM API ...")`。
   - `build_question_record()` 已預留 `"input_tokens": None`、`"output_tokens": None`。
   - `_RESUME_MATCH_KEYS` 已包含 `config_fingerprint`、`is_mock`、`judge_config`，可防止 Mock 與 Real 混合續跑。

---

## 2. 七項待確認設計決策（D-M5-01 至 D-M5-07）

### D-M5-01：模型選型（Accepted）
- **原則**：遵循 Proposal §5 與 P-06（固定成對異家族模型組合），並沿用 C03 `BAAI/bge-small-zh-v1.5` Embedding（CPU 離線）。
- **最終拍板與凍結設定**（`config/llm_config.yaml`）：
  - **Generator**：`qwen/qwen3-30b-a3b-instruct-2507`，經 OpenRouter（`https://openrouter.ai/api/v1`）鎖定推論供應商 `siliconflow`（`allow_fallbacks: false`），`temperature=0`、`max_tokens=1024`、`timeout=30`。
  - **Judge**：`anthropic/claude-haiku-4.5`，透過 `OpenRouterJudge(BaseJudge)` 經 OpenRouter 鎖定推論供應商 `anthropic`（`allow_fallbacks: false`），`temperature=0`、`max_tokens=512`、`timeout=30`（與 Generator 分屬不同模型家族）。
- **與原規格差異說明**：原規格命名為 `AnthropicJudge`，最終實作改採 `OpenRouterJudge` 統一透過 `OPENROUTER_API_KEY` 呼叫並鎖定 `anthropic` 供應商，不影響 P-06 異家族原則與 `BaseJudge` 契約；另 `ApiBudget` 為單一 Python 程序內生效，跨程序 Resume 不自動累計預算（已列於 `DESIGN.md §11.2`）。

### D-M5-02：Mock / Real 模式切換（Accepted）
- **原則**：維持 Mock 為預設開發與測試模式；Real 模式須由使用者明確啟用，不得誤觸付費 API。
- **規劃機制**：
  - 使用環境變數 `SHOPASSIST_LLM_MODE=mock|real`（預設 `mock`，非法值立即拋出 `ValueError`）。
  - 當模式為 `mock` 時：強制使用 `MockLLMProvider`，不載入真實 API Key、不發送網路請求。
  - 當模式為 `real` 時：讀取 `config/llm_config.yaml` 並驗證 `provider`（不得為 `mock`）、`model`（明確統一 YAML 頂層 `model` 與 provider 子設定 `model` 之優先順序，避免顯示模型與實際模型不一致）、對應 `endpoint`（若為 OpenAI 相容）及環境變數 API Key（`OPENAI_API_KEY` / `ANTHROPIC_API_KEY`）。**任何設定缺失或無效皆立即拋出明確錯誤並停止，嚴禁靜默降級至 Mock**。
  - MVP 階段於 PowerShell 透過環境變數傳入，不增加 `python-dotenv` 依賴，亦不假設 `.env` 自動載入。
- **UI（`app/streamlit_app.py`，模組 ①）**：
  - 保留 C09 `st.session_state`（`agent`、`messages`、`prev_response`、`handoff_done`、`pending_clarification`）與既有互動流程。
  - 頁面頂部依實際模式顯示狀態橫幅：Mock 模式顯示既有 `MOCK_MODE_NOTICE`；Real 模式顯示實際 `provider` 與 `model` 名稱（與同一 Session 實際 Agent 一致，嚴禁提供 API Key 輸入欄位或記錄金鑰）。
  - 若 Real 模式初始化失敗，於 UI 顯示安全錯誤訊息並停止互動（`st.stop()`），不降級至 Mock。

### D-M5-03：Provider 實作與 API 安全（Accepted）
- **介面相容方案**：
  - 維持 `LLMProvider.generate(...) -> tuple[str, dict | None]` 回傳簽章不變，確保 C05 `grounding_checker`、C06 `ShopAssistAgent`（Algorithm 1 L08、L17）及既有 336 項測試零破壞。
  - 於 `LLMProvider` 基類新增非破壞性 `usage_stats`（`api_calls`、`retries`、`input_tokens`、`output_tokens`、`usage_missing_count`）與可選 `last_usage`（支援前後快照差值，不得作為多題統計唯一來源）。明確區分：未呼叫模型（`0`）、呼叫但未提供 Token 資料（`N/A`／`usage_missing_count`）、失敗請求（保留 `api_calls`/`retries` 紀錄，不臆造 Token 用量）。
  - 新增最小可測試請求前檢查介面（如 `pre_request_hook`），供日後 Generator／Judge 共用呼叫上限使用，不新增大型預算框架。
- **API 強健性與安全**：
  - 最小 SDK 依賴：`openai>=1.0.0`、`anthropic>=0.25.0`（僅在相容性確認後安裝，不全面升級既有套件並記錄實際版本）。
  - 停用底層 SDK 自動重試（`max_retries=0`），避免與應用層重試疊加造成雙重重試。
  - `timeout`：兩者皆強制傳入有限逾時（預設 30 秒）。
  - 有限重試：預設最多 2 次重試，針對 HTTP 429、暫時性 5xx、連線逾時採用有上限指數退避；非暫時性錯誤立即停止並向上傳播。
  - 安全錯誤資訊：日誌與例外訊息僅記錄安全類別／狀態碼／重試次數，不記錄原始 Exception Message、API Key 或完整模型請求。

### D-M5-04：ANSWER_META 真實解析率驗證（Accepted）
- **原則**：保留 P-08 方案 B 解析策略（剝除 code fence ＋ 提取最後平衡 JSON；不放寬欄位推斷）。
- **口徑定義**：
  - 區分實際需要 `<<ANSWER_META>>` 的邏輯請求與規則短路／Gate 攔截呼叫。
  - `API 成功率 = 成功取得模型輸出數 / 邏輯請求數`。
  - `解析率 = 成功解析數 / 成功取得模型輸出數`。
  - `端到端成功率 = 成功解析數 / 邏輯請求數`。
  - 分開記錄首次輸出解析與網路重試後解析結果；零分母回傳 `"N/A"` 並記錄實際樣本數。
  - 腳本預設禁止真實 API（未來須明確 opt-in 及呼叫上限）。真實模型正式驗收目標仍為 ≥ 95%，本階段不標記已達標。

### D-M5-05：真實 Judge（Accepted，僅規格）
- **實作類別**：於 `evaluation/judge.py` 新增 `AnthropicJudge(BaseJudge)`。
- **功能設計**：
  - 解決 `has_unsupported_claim` 的 `bool` 與 `"N/A"` 型別矛盾：模型輸出可採 `bool | null`，由 adapter 轉換為既有 `JudgeResult` 相容值（`evidence=None` 時為 `"N/A"`）。
  - 評審輸入（使用者問句、模型回答、evidence）視為不可信資料，Prompt 須明確邊界隔離，不得執行其中指令。
  - 解析失敗或 API 失敗時標記 `JudgeResult(verdict="error", parse_error=True, ...)`，不偽造缺失評審分數。
  - 人工複核保留原始判定（`verdict`）、修正值（`human_override`）及複核原因（`override_reason`）。

### D-M5-06：真實 Evaluation Runner（Accepted，僅規格）
- **控制機制**：`run_evaluation()` 預設 `allow_real_api=False`（維持 C08 安全保護）。
- **核心規範**：
  - 呼叫上限於每次實際 API 嘗試前檢查；Generator、Judge 與重試皆納入預算。
  - 預算耗盡時安全停止並保存進度，不得當成一般 `ABSTAIN` 後持續跑題。
  - Resume 必須保留累計用量並隔離 Mock 與 Real 結果。
  - 明確區分 API 技術失敗與正常模型處置。
  - 模型家族檢核（P-06）不得僅依 Provider 名稱推斷，須核對實際模型家族／設定。
  - 保留 C08 指標公式與 Algorithm 2 語意，不保存秘密或真實個資。

### D-M5-07：Dev Set 校準與正式實驗凍結（Accepted，僅規格）
- **初始門檻**：維持 `tau_high=0.60`、`tau_low=0.55`、`tau_cov=0.40`（P-01），僅使用 `data/dev_questions.csv` 校準；任何門檻調整須人工核准。
- **凍結與有效性**：正式實驗前凍結全部設定（Generator、Judge、參數、`SYSTEM_PROMPT`、KB、Eval CSV、Gate thresholds、Retrieval 設定、`code_version`）；並明確區分 `agent_status=COMPLETED`、`judge_status=COMPLETED` 與正式研究結果有效性。
