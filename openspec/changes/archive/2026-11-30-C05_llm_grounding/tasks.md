# C05 — 任務清單

## 狀態：REVIEW

## Task 5.1 — 建立 config/llm_config.yaml
- [x] 建立 config 目錄與 llm_config.yaml
- [x] 包含 provider、model、timeout、endpoint 欄位
- [x] API Key 不寫入設定檔，僅標注環境變數名稱

## Task 5.2 — 實作 src/llm_provider.py
- [x] 抽象基類 `LLMProvider` 與 `generate()` 介面
- [x] `MockLLMProvider`（離線，不觸發真實 API）
- [x] `OpenAICompatibleProvider`（呼叫 OpenAI 相容端點）
- [x] `AnthropicProvider`（呼叫 Anthropic API）
- [x] `parse_answer_meta(text)` — P-08 解析邏輯（含 code fence 剝除 + 最後平衡 JSON）
- [x] `get_provider(config)` 工廠函式

## Task 5.3 — 建立 System Prompt
- [x] 五項領域規則（Proposal §5.⑥）
- [x] Evidence 格式（`<evidence>` 邊界）
- [x] `<<ANSWER_META>>` 格式說明
- [x] Boundary Awareness + Explicit Reminder 防禦（BIPIA）

## Task 5.4 — 實作 src/grounding_checker.py
- [x] `check_citation_validity(citations, top_k_ids, chunks)` — 加強版
- [x] `check_number_grounding(answer, citations, chunks, allowed_sources)` — 加強版
- [x] `grounding_check(answer, meta, top_k_ids, chunks, allowed_sources)` — 組合函式
- [x] 排除 Chunk ID 格式數字
- [x] 完整 token 邊界比對

## Task 5.5 — 單元測試
- [x] tests/unit/test_llm_provider.py（含 Parser 測試）
- [x] tests/unit/test_grounding_checker.py
- [x] 覆蓋率 ≥ 90%

## Task 5.6 — 更新文件
- [x] 更新 requirements.txt
- [x] 更新 DESIGN.md
- [x] 更新 README.md
- [x] 更新 PROJECT_CONTEXT.md
- [x] 更新 proposal.md 驗收條件勾選

## Task 5.7 — OpenSpec Validation
- [x] 建立 `specs/llm-grounding/spec.md`（Delta 規格）
- [x] 執行 `openspec validate C05_llm_grounding --strict`（通過）

## 延後驗收項目（Post C01–C09）
- [ ] 真實 LLM API 整合測試與真實模型 `<<ANSWER_META>>` 解析率驗證（≥ 95%，待 C01–C09 完成後視驗收需求執行；不阻礙 C05 REVIEW 與 C06–C09 開發）
