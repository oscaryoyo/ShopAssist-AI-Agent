# OpenSpec Change Proposal: M5_real_model_integration

- **Change ID**: `M5_real_model_integration`
- **狀態**: `IN PROGRESS`（僅實作 Phase 1–2 模型無關部分與 Phase 3 離線驗證工具；Phase 4–7 與真實 API 尚未執行）
- **架構涵蓋模組**：
  - 模組 ① UI（`app/streamlit_app.py`）
  - 模組 ⑥ Domain Knowledge Integration（`src/llm_provider.py`、`src/utils/config.py`、`config/llm_config.yaml`）
  - 評估子系統（`evaluation/judge.py`、`evaluation/runner.py`、`evaluation/ablation.py`）
- **前置依賴**: C01–C09 已完成並通過離線全量回歸測試（336 passed），`C09_ui` 已歸檔。

---

## 1. 背景與動機（Why）

目前 ShopAssist 系統的 C01–C09 核心模組皆已實作並完成離線驗證，但開發與測試階段全面使用 `MockLLMProvider` 與 `MockJudge`。為達成研究目標並完成正式實驗，M5 需要沿用既有 C01–C09 架構，安全且受控地接入真實生成模型與真實評審模型，完成以下工作：

1. 啟用真實生成模型（`OpenAICompatibleProvider` / `AnthropicProvider`），補齊 timeout、有限重試、HTTP 429／API 失敗處理、安全日誌與實際 Token Usage 紀錄。
2. 提供明確的 Mock / Real 模式切換（保留 Mock 為預設，支援 UI 與評估流程切換）。
3. 實作真實 LLM Judge（Anthropic Claude 系列，實作 `BaseJudge`），進行結構化輸出解析、失敗處理與人工複核整合。
4. 建立受控真實評估模式（`evaluation/runner.py`），包含 P-06 異模型家族檢核、Resume 隔離、Token／成本估算與預算保護。
5. 驗證真實模型 `<<ANSWER_META>>` 解析率（P-08 目標 ≥ 95%，僅使用 `dev_questions.csv` 或合成資料）。
6. 使用 `data/dev_questions.csv` 完成完整 Pipeline 校準與參數凍結，再執行正式研究實驗（三版本各三次＋七組消融）與結果彙整。

**不變更項目**：不重新設計 C01–C09 架構；不修改已歸檔之 C01–C09 規格；不修改 `data/knowledge_base/` 與 `data/evaluation_questions.csv`；不修改 P-01 初始閘門門檻（`0.60 / 0.55 / 0.40`）。

---

## 2. 變更範圍（What）

### 2.1 預計修改與新增範圍

| 模組 / 檔案 | 架構編號 | 規劃變更內容 |
|------------|---------|-------------|
| `src/llm_provider.py` | ⑥ | 補齊 `AnthropicProvider` `timeout` 傳遞、有限重試、HTTP 429/API 失敗處理、安全日誌、`last_usage` Token/Call 紀錄（維持 `generate()` 回傳介面相容） |
| `src/utils/config.py` | ③ / ⑥ | 支援 `SHOPASSIST_MODE` 等明確 Mock/Real 模式解析、Real 設定完整性驗證（不靜默降級）、P-06 異家族檢核輔助 |
| `config/llm_config.yaml` / `.env.example` | ⑥ | 補充真實模型設定欄位與環境變數範本（不含真實金鑰） |
| `app/streamlit_app.py` | ① | 依明確設定切換 Mock / Real 模式，Real 模式讀取已驗證 `llm_config.yaml`，顯示實際模式／Provider／模型名稱，設定錯誤時明確停止（不靜默降級至 Mock） |
| `evaluation/judge.py` | 評估 | 新增 `AnthropicJudge(BaseJudge)`，支援 `judge_answer()` 與 `judge_safety()`、結構化輸出解析、失敗標記與安全日誌 |
| `evaluation/runner.py` | 評估 | 解除對受控 Real 模式的硬性封鎖，改為明確旗標啟用；加入 P-06 異家族檢核、禁止 Real Run 使用 `MockJudge`、Token/Call/成本紀錄與預算上限保護、Mock/Real Resume 隔離 |
| `evaluation/ablation.py` | 評估 | 支援受控 Real 模式與 Judge／預算參數傳遞 |
| `requirements.txt` | 環境 | 取消註解或明確標記真實執行所需 SDK（`openai`、`anthropic`）— 規劃於核准實作後安裝 |
| `scripts/`（新增驗證／校準腳本） | 評估 | Real Smoke Test、`<<ANSWER_META>>` 解析率統計腳本、Dev Set Pipeline 校準與設定凍結腳本 |
| `tests/` | 測試 | 對應單元測試與離線整合測試（Stub/Mock HTTP 回應），確保 0 真實 API 呼叫下可驗證所有新邏輯 |

---

## 3. 待確認與已審查設計決策

| 決策編號 | 主題 | 狀態 | 審查結論與待確認重點 |
|---------|------|------|-----------|
| `D-M5-01` | 模型選型 | **Pending** | Generator（Qwen/Llama OpenAI 相容端點）與 Judge（Anthropic Claude）具體模型 ID、API Endpoint、價格與額度待確認（不阻擋模型無關之離線整合開發） |
| `D-M5-02` | Mock / Real 模式 | **Accepted** | 接受 `SHOPASSIST_LLM_MODE=mock\|real`（預設 `mock`）；Real 模式載入並驗證 `llm_config.yaml`，設定無效 fail-fast 不降級 |
| `D-M5-03` | Provider 與 API 安全 | **Accepted** | 維持 `generate()` 介面相容；停用 SDK 自動重試，實作有限重試（預設 2 次）、安全錯誤資訊、`usage_stats`（區分 0 / N/A / 失敗）與請求前檢查介面 |
| `D-M5-04` | ANSWER_META 驗證 | **Accepted** | 明確區分 API 成功率、格式解析率與端到端成功率；分開統計首次與重試後解析率；零分母回傳 `N/A`；預設禁止真實 API |
| `D-M5-05` | 真實 Judge | **Accepted（僅規格）** | 模型輸出 `has_unsupported_claim` 採 `bool\|null` 由 adapter 轉為 `JudgeResult` 相容值；評審輸入視為不可信資料；人工複核保留原始判定、修正值與原因 |
| `D-M5-06` | 真實 Evaluation Runner | **Accepted（僅規格）** | 預設 `allow_real_api=False`；每次實際 API 嘗試前檢查呼叫上限；Resume 保留累計用量；預算耗盡安全停止；模型家族不得僅依 Provider 名稱推斷 |
| `D-M5-07` | Dev Set 校準與正式實驗 | **Accepted（僅規格）** | 保留 `0.60/0.55/0.40`；僅用 Dev Set；門檻調整須人工核准；區分 Agent completed、Judge completed 與正式研究結果有效性 |

---

## 4. 驗收條件（Acceptance Criteria）

- [ ] 七項設計決策（`D-M5-01` 至 `D-M5-07`）經人工審查確認。
- [ ] 離線單元測試與整合測試全數通過（Mock 模式與 Stub 測試不觸發真實網路呼叫）。
- [ ] Real 模式 Smoke Test 與 `<<ANSWER_META>>` dev set 解析率驗證達標（≥ 95%，P-08）。
- [ ] `data/dev_questions.csv` 完整 Pipeline 校準完成並凍結設定（確認 D001、D014、D015、D016 表現）。
- [ ] 正式研究實驗（3 版本 × 3 次＋7 組消融）於受控 Real 模式下完成，有效評審完成率與失敗案例完整記錄於 `DESIGN.md §10` 與 `§11`。
