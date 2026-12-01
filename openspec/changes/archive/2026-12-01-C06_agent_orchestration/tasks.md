# C06 Tasks — Agent Orchestration

## Phase 1：Config 與基礎架構
- [x] 建立 `src/utils/config.py`（`AgentConfig`、`AblationConfig`、實驗版本工廠函式、`load_llm_config`、`get_env_api_key`）
- [x] 建立 `.env.example`（不含真實 API Key）
- [x] 通過 Config 單元/整合測試（`TestConfig` 7 passed）

## Phase 2：Agent 核心流程
- [x] 建立 `src/agent.py`（`ShopAssistAgent`、`AgentResponse`、`TicketStoreProtocol`）
- [x] 實作 Algorithm 1 完整流程（`SENSITIVE`、`REFUSE`、`HANDOFF`、`CLARIFY`、`RETRIEVE`）與 `on_handoff_button()`
- [x] 實作三種實驗模式（`A_llm_only`、`B_rag_basic`、`C_shopassist`）與 `AblationConfig` 控制
- [x] 實作 `TicketStore` Dependency Injection（D-C06-01 方案 B）

## Phase 3：例外處理與整合測試
- [x] 實作 Dense 失敗降級 BM25 與雙重失敗安全 `ABSTAIN`（D-C06-04）
- [x] 建立 `tests/integration/test_agent.py`（51 題整合測試，涵蓋四種處置各 ≥ 2 題、三模式、消融、降級、例外、DI、個資安全）
- [x] 執行 C06 Integration Tests：`51 passed`
- [x] 執行全專案 Regression：`260 passed`
- [x] 執行 Coverage：`src/agent.py` 91%、`src/utils/config.py` 67%、合計 86%

## Phase 4：文件同步與最終驗收
- [x] 補齊 C06 `specs/agent-orchestration/spec.md`、`design.md`、`tasks.md`
- [x] 同步 `PROJECT_CONTEXT.md`、`DESIGN.md`、`README.md` 與 C06 `proposal.md`
- [x] 執行 `openspec validate C06_agent_orchestration --strict` 通過
- [ ] 人工審查（REVIEW → 待核准後才可 Archive）
