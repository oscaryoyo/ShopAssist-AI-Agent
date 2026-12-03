# ShopAssist M5_real_model_integration Handoff

## 已完成修正與離線進度
- Task 1.2 (`[x]`), 2.1 (`[x]`), 2.2 (`[x]`), 3.1 離線工具：全部完成（0 真實 API 呼叫）。
- `src/utils/config.py`：強化 Real 模式 URL/HTTPS/禁內嵌帳密/數值參數驗證與安全錯誤訊息。
- `src/llm_provider.py`：失敗嘗試皆累計 `usage_missing_count`；`compute_usage_delta` 區分 `none/unknown/partial/complete`。
- `scripts/verify_generator_meta.py`：新增 `verify_pipeline_meta`（`--mode pipeline`）、`validate_answer_meta_schema`、`INCOMPLETE / CALL_CAP_EXCEEDED` 部分結果保留與 `pre_request_hook` 還原。
- `openspec/changes/M5_real_model_integration/specs/llm-grounding/spec.md` 與 `tasks.md` 已同步。

## 驗證結果（0 真實 API 呼叫）
- Full Regression：`.venv\Scripts\python.exe -m pytest -q` → **367 passed**（28.50s）。
- OpenSpec：`openspec validate M5_real_model_integration --strict` exit 0；`--specs --strict` 7/7 passed。
- Git：`git diff --check` 通過，未 Archive、未 Commit，未改動 Algorithm 1/2、KB、資料集與 Gate 門檻。

## 尚存限制與待辦
1. **Task 1.1（Pending）**：人工確認 Generator/Judge 模型選型、Endpoint 與預算，填入 `config/llm_config.yaml`。
2. **PowerShell 環境變數**：程式不自動載入 `.env`，啟用 Real 模式前請於 PowerShell 設定 `$env:SHOPASSIST_LLM_MODE="real"`、`$env:OPENAI_API_KEY`、`$env:ANTHROPIC_API_KEY`。
3. **Parser 差異**：`src/llm_provider.py` 之 `parse_answer_meta()` 仍允許缺少 `citations`/`missing_info` 或非字串陣列元素（未修改 Parser）；正式 P-08 驗收須以 `verify_generator_meta.py` 之 `schema_validity_rate >= 0.95`（`COMPLETED`）為準。
4. **Task 3.1（Real API）與 Phase 4–7**：待 Task 1.1 拍板後執行。
