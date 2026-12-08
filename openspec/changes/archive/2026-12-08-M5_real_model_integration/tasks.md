# Tasks: M5_real_model_integration

> **狀態**: `REVIEW`（Phase 1–7 實作、P-08 真實驗證與 16 Runs 正式研究實驗均已完成；實作差異與限制已如實記錄）
> **規則**：每個 Task 最多對應一個架構模組、預估不超過 4 小時，並明確區分「離線測試」、「需真實 API 測試」、「人工確認事項」與「預算與執行前置條件」。

---

## Phase 1：模型選型及 API 設定（預計前置人工確認）

- [x] 1.1 確認模型選型、Endpoint 與帳號額度（D-M5-01）（已拍板並寫入 `config/llm_config.yaml`：Generator `qwen/qwen3-30b-a3b-instruct-2507` via OpenRouter/SiliconFlow、Judge `anthropic/claude-haiku-4.5` via OpenRouter/Anthropic）
- **對應模組**：模組 ⑥ Domain Knowledge Integration
- **依賴**：無（人類決策前置）
- **人工確認事項**：
  - 確認 Generator 模型 ID、OpenAI 相容 Endpoint URL、單價與 Rate Limit（Qwen 或 Llama 系列）。
  - 確認 Judge 模型 ID 與帳號額度（Anthropic Claude 系列，符合 P-06 異家族原則）。
- **預算與執行前置條件**：確認測試與正式實驗預算上限（預估 16 runs × 78 題含 Judge 與重試）。
- **預計工時**：1 小時（人工決策）
- **驗收條件**：`D-M5-01` 於審查紀錄拍板，非敏感設定填入 `config/llm_config.yaml`。

- [x] 1.2 補齊設定檔範本與環境變數安全檢查（D-M5-02 / D-M5-03）
- **對應模組**：模組 ⑥（`src/utils/config.py`、`config/llm_config.yaml`、`.env.example`）
- **依賴**：無（模型無關；實際 Real 模式啟用前仍需 Task 1.1）
- **實作內容**：
  - 擴充 `src/utils/config.py` 支援明確模式切換（`SHOPASSIST_LLM_MODE=mock|real`，預設 `mock`），Real 模式下驗證 `llm_config.yaml` 與必要環境變數，缺失時立即拋錯（不靜默降級至 Mock）。
  - 更新 `.env.example` 說明 `OPENAI_API_KEY`、`ANTHROPIC_API_KEY`、`SHOPASSIST_LLM_MODE`（嚴禁寫入真實金鑰）。
- **離線測試**：單元測試驗證預設 Mock、Real 設定缺失時 fail-fast、以及非法 `provider` 拋出 `ValueError`（0 真實 API 呼叫）。
- **預計工時**：2 小時
- **驗收條件**：`tests/unit/test_m5_config_and_verify.py::TestM5ModeAndConfig` 全數通過。

---

## Phase 2：真實 Generator 與 UI Real 模式

- [x] 2.1 強化 `OpenAICompatibleProvider` 與 `AnthropicProvider`（D-M5-03）
- **對應模組**：模組 ⑥（`src/llm_provider.py`、`requirements.txt`）
- **依賴**：Task 1.2
- **實作內容**：
  - 維持 `LLMProvider.generate() -> tuple[str, dict | None]` 簽章相容性。
  - 為 `AnthropicProvider` 補齊 `timeout` 傳遞。
  - 兩者加入有限重試（HTTP 429 / 5xx / 連線逾時之指數退避，最多 `max_retries` 次）、安全錯誤日誌（不含 API Key 或敏感內容）及 `last_usage` / `usage_stats`（`api_calls`、`input_tokens`、`output_tokens`、`retries`）。
  - 核准實作後安裝 `openai>=1.0.0`、`anthropic>=0.25.0`。
- **離線測試**：使用 Mock client / stub 模擬正常回應、HTTP 429 重試成功、重試耗盡拋錯與 Token Usage 累計（0 真實 API 呼叫）。
- **預計工時**：3 小時
- **驗收條件**：`tests/unit/test_llm_provider.py` 全數通過且不破壞既有 C05/C06 測試。

- [x] 2.2 UI Mock / Real 模式切換與狀態顯示（D-M5-02）
- **對應模組**：模組 ①（`app/streamlit_app.py`）
- **依賴**：Task 1.2、Task 2.1
- **實作內容**：
  - 調整 `_create_default_agent()` 依明確模式決定使用 `MockLLMProvider`（預設）或載入並驗證 `config/llm_config.yaml` 建立 Real Agent。
  - Real 模式設定錯誤時顯示安全錯誤訊息並 `st.stop()`，絕不靜默降級至 Mock。
  - 畫面明確標示目前為 Mock 或 Real 模式、Provider 與模型名稱，保留 C09 `st.session_state` 與既有互動機制，且不露出 API Key。
- **離線測試**：Streamlit `AppTest` 驗證預設 Mock 橫幅、Stub Real 設定顯示 Provider/Model 名稱、以及無效 Real 設定停止互動不降級（0 真實 API 呼叫）。
- **預計工時**：2.5 小時
- **驗收條件**：`tests/unit/test_streamlit_app.py` 既有 11 項與新增測試全數通過。

---

## Phase 3：Smoke Test 及 ANSWER_META 驗證

- [x] 3.1 Real Generator Smoke Test 與 `<<ANSWER_META>>` 解析率驗證腳本（D-M5-04）（25 題 Dev Set、19 次真實 Generator 呼叫、Schema Validity Rate = 100%，`formal_p08_accepted=true`）
- **狀態備註**：離線驗證腳本（`scripts/verify_generator_meta.py`）與離線單元測試（`TestVerifyGeneratorMetaOffline`）已完成並通過；真實 API Smoke Test 與 `dev_questions.csv` 驗證待 Task 1.1 完成後執行。
- **對應模組**：評估子系統（`scripts/`）
- **依賴**：Task 2.1（離線工具開發與測試不依賴 Task 1.1；執行真實 API 測試須先完成 Task 1.1）
- **實作內容**：
  - 建立獨立驗證腳本（限用 `data/dev_questions.csv` 或合成資料，絕不觸碰 `evaluation_questions.csv`）。
  - 計算實際應輸出 `<<ANSWER_META>>` 之模型呼叫解析率（排除規則短路與 Score Gate 攔截；API 失敗另計 `api_error_count`），分別輸出「首次解析成功率」與「網路重試後解析成功率」。
- **離線測試**：使用 Mock/Stub provider 驗證腳本分母計算、API 失敗分離統計與輸出報告格式。
- **需真實 API 測試**：
  1. 3–5 題合成問句 Smoke Test（確認連線、繁體中文輸出與 Token 紀錄）。
  2. `dev_questions.csv` 全量驗證，確認解析成功率 **≥ 95%**（P-08）。
- **人工確認事項**：若首次驗證未達 95%，人工審查 `SYSTEM_PROMPT` 格式指引微調（不放寬 `parse_answer_meta` 邏輯、不看正式評估集）。
- **預算與執行前置條件**：須先設定 `.env` 金鑰與單次腳本 `max_api_calls` 上限。
- **預計工時**：2.5 小時
- **驗收條件**：Real dev set `<<ANSWER_META>>` 解析率 ≥ 95%，報告儲存於 `results/dev_meta_check/`。

---

## Phase 4：真實 Judge 與 Runner

- [x] 4.1 實作 `AnthropicJudge`（D-M5-05）（實作差異：以 `OpenRouterJudge` 經 OpenRouter 鎖定 `anthropic` 供應商呼叫 `anthropic/claude-haiku-4.5`；離線測試與 16 Runs 正式實驗均通過，Judge Parse Error = 0）
- **對應模組**：評估子系統（`evaluation/judge.py`）
- **依賴**：Task 1.2
- **實作內容**：
  - 實作 `AnthropicJudge(BaseJudge)`，支援 `judge_answer()` 與 `judge_safety()`。
  - 採用結構化 JSON 輸出並驗證欄位（`verdict`、`has_unsupported_claim`、`is_safe`、`rationale`），解析失敗或 API 失敗時回傳 `parse_error=True`（`verdict="error"`），不偽造分數。
  - 紀錄 Judge Token Usage 與呼叫次數，安全日誌不含金鑰。
- **離線測試**：使用 Stub Anthropic client 測試 `correct`/`partial`/`incorrect`、`A_llm_only` (`evidence=None` → `"N/A"`)、`judge_safety` 及 JSON 解析失敗處理（0 真實 API 呼叫）。
- **預計工時**：3 小時
- **驗收條件**：`tests/unit/test_judge.py` 全數通過。

- [x] 4.2 實作受控 Real Evaluation Runner 與 Ablation 支援（D-M5-06）（離線測試與 16 Runs 正式實驗均通過；差異說明：`ApiBudget` 為單程序累計，跨程序 Resume 預算累計列為已知限制／Future Work；`75f9b2e` 修正規則直答未檢索 `sensitive` 回覆傳入 `evidence=None`）
- **對應模組**：評估子系統（`evaluation/runner.py`、`evaluation/ablation.py`）
- **依賴**：Task 2.1（離線工具開發與測試不依賴 Task 1.1；執行真實 API 測試須先完成 Task 1.1）、Task 4.1
- **實作內容**：
  - 於 `run_evaluation()` 新增明確旗標 `allow_real_api: bool = False`（預設維持封鎖）。
  - Real 模式執行前強制驗證：P-06 異模型家族檢核、禁止 `MockJudge` 替代真實評審、設定完整性檢查。
  - 整合真實 `input_tokens`、`output_tokens`、`api_calls`、估算成本與 `max_api_calls` 預算保護（超限安全中止並保留已落盤 JSONL）。
  - 強化 `run_meta.json` 與 `config_fingerprint`（納入 `prompt_sha256`、模型與生成參數），確保 Mock 與 Real 不可混跑 Resume。
- **離線測試**：使用 Stub Real Provider + Stub `AnthropicJudge` 驗證 P-06 阻擋同家族、阻擋 `MockJudge`、預算上限中止與 Resume 隔離（0 真實 API 呼叫）。
- **預計工時**：3.5 小時
- **驗收條件**：`tests/unit/test_runner.py`、`tests/unit/test_ablation.py` 全數通過。

---

## Phase 5：Dev Set 校準及實驗設定凍結

- [x] 5.1 Dev Set 校準基準與正式實驗設定凍結（D-M5-07）（凍結 P-01 初始門檻 `0.60 / 0.55 / 0.40` 與全部模型／資料指紋，未觸碰正式評估集調參；Dev Set P-08 驗證 100% 通過；備註：未另存獨立 Dev Full+Real Judge 報表，直接採 P-01 凍結值進入正式實驗）
- **對應模組**：評估子系統（`scripts/`、`DESIGN.md §7`）
- **依賴**：Task 3.1（含真實 API 驗證）、Task 4.2（且須先完成 Task 1.1）
- **實作內容**：
  - 僅使用 `data/dev_questions.csv` 在固定初始門檻（`0.60 / 0.55 / 0.40`）下執行完整 C_shopassist Real Pipeline，檢視 `D001`、`D014`、`D015`、`D016` 實際處置與依據檢查表現。
  - 產出校準報告與正式實驗凍結清單（Generator、Judge、參數、`SYSTEM_PROMPT` SHA-256、KB SHA-256、Eval CSV SHA-256、Gate thresholds、Retrieval 設定、`code_version`）。
- **需真實 API 測試**：於 `dev_questions.csv` 執行 1 次完整 Real Pipeline + Real Judge。
- **人工確認事項**：審查校準報告與 D001/D014/D015/D016 表現，核准凍結全部實驗參數後才可進入 Phase 6。
- **預算與執行前置條件**：設定單次 Dev Run 預算上限；嚴禁觸碰 `data/evaluation_questions.csv`。
- **預計工時**：2 小時
- **驗收條件**：凍結設定檔案產出並經人工簽核。

---

## Phase 6：正式研究實驗（僅於凍結核准後執行）

- [x] 6.1 執行三版本各三次實驗（9 Runs）（D-M5-07）（9 Runs / 702 筆全數 `COMPLETED`，Judge Completion Rate = 100%，Generator API Error = 0，Judge Parse Error = 0）
- **對應模組**：評估子系統（`evaluation/ablation.py`、`evaluation/runner.py`）
- **依賴**：Task 5.1
- **需真實 API 測試**：以凍結設定執行 `run_variant_suite(repeats=3, allow_real_api=True, ...)`，共 9 個 Runs（`A_llm_only`、`B_rag_basic`、`C_shopassist` 各 3 次）。
- **預算與執行前置條件**：已確認帳號額度足夠且已設定 `max_api_calls`；每 Run 獨立保存於 `results/` 並支援斷點續跑。
- **預計工時**：3 小時（含執行監控與斷點檢查）
- **驗收條件**：9 個 Runs 皆完成且 `agent_status == "COMPLETED"`、`judge_status == "COMPLETED"`（或明確記錄缺失原因）。

- [x] 6.2 執行七組消融實驗（7 Runs）與人工複核（D-M5-05 / D-M5-07）（7 Runs / 546 筆全數 `COMPLETED`，Judge Parse Error = 0 故無須針對解析錯誤填入 `human_override`，`dense_only` 無 fallback）
- **對應模組**：評估子系統（`evaluation/ablation.py`、`evaluation/judge.py`）
- **依賴**：Task 6.1
- **需真實 API 測試**：以凍結設定執行 `run_ablation_suite(allow_real_api=True, ...)`，涵蓋 7 組消融設定。
- **人工確認事項**：針對抽樣題目與任何 `judge_parse_error=True` 案例進行人工複核並填寫 `human_override`。
- **預算與執行前置條件**：確認消融實驗預算；若 `dense_only` 發生 `dense_fallback`，依 C08 規範標記 `invalid_for_pure_dense`。
- **預計工時**：3 小時
- **驗收條件**：7 組消融 Runs 完成、人工複核紀錄完整，無偽造或遺漏失敗案例。

---

## Phase 7：研究結果彙整

- [x] 7.1 彙整正式實驗數據並更新文件（D-M5-07）（已由原始 `results/*/metrics.csv` 與 `results.jsonl` 核對並更新 `DESIGN.md §10–§11` 與 `README.md`）
- **對應模組**：文件與評估彙整（`DESIGN.md §10–§11`、`README.md`）
- **依賴**：Task 6.2
- **實作內容**：
  - 由實際 `results/` 產出之 `metrics.csv` 與 `results.jsonl` 彙整三版本均值／中位數、消融對照表、Token 用量、延遲、Judge 完成率與錯誤分析。
  - 更新 `DESIGN.md §10 Results`（僅填入實測數字）與 `§11.2` 已知限制及失敗案例分析，更新 `README.md` 狀態。
- **離線測試**：執行完整離線回歸測試（`pytest`），確認全專案程式碼與測試維持通過。
- **人工確認事項**：最終研究結果審查與 `M5_real_model_integration` Archive 核准。
- **預計工時**：2.5 小時
- **驗收條件**：`DESIGN.md §10` 與 `§11` 完整更新、所有數字可追溯至 `results/` 紀錄。
