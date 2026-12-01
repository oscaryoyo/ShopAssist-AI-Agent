# C06 — Agent 協調（Algorithm 1）

## 狀態：REVIEW

## 摘要

實作架構模組 ③（Planner & Reasoning Agent）：依 Algorithm 1 整合所有模組，實作三種實驗版本（A_llm_only、B_rag_basic、C_shopassist），並建立整合測試。

---

## 範圍

### In Scope
- `src/agent.py`：Algorithm 1 主程式，三種版本的入口
- `src/utils/config.py`：設定載入（門檻、模型、模式）
- `tests/integration/test_agent.py`：四種處置各有端到端測試
- `.env.example`

### Out of Scope
- Streamlit UI（C09）
- 評估迴圈（C08）

---

## 技術設計

### Agent 主介面

```python
class ShopAssistAgent:
    def __init__(
        self,
        config: AgentConfig,
        ticket_store: TicketStoreProtocol | None = None,
        llm_provider: LLMProvider | None = None,
        retriever: HybridRetriever | None = None,
    ):
        self._ticket_store = ticket_store
        self._llm = llm_provider or get_provider(config.llm_config)
        self._retriever = None if config.variant == "A_llm_only" else (
            retriever or HybridRetriever(kb_dir=config.kb_dir, lazy_dense=True)
        )
    
    def process(self, query: str) -> AgentResponse:
        """
        Algorithm 1 完整流程
        Returns AgentResponse(status, answer, citations, ticket, trace)
        """
        ...
    
    def on_handoff_button(self, prev_response: AgentResponse) -> AgentResponse:
        """Algorithm 1 第 21-24 行"""
        ...
```

### AgentResponse 格式

```python
@dataclass
class AgentResponse:
    status: str                 # ANSWERED / ABSTAIN / CLARIFY / HANDOFF
    answer: str | None          # 回答文字（ABSTAIN 時為 None；CLARIFY 時為固定追問文字）
    citations: list[str]        # 引用的 chunk ID
    ticket: dict | None         # 只有 HANDOFF 且注入 TicketStore 時有值
    trace: dict                 # 判定紀錄（route、gate 結果、meta 等）
```

### 三種實驗版本差異

| 版本 | 意圖規則 | 閘門 | 依據檢查 | 轉接 |
|------|---------|------|---------|------|
| `A_llm_only` | 無 | 無 | 否 | 否 |
| `B_rag_basic` | 無 | 無（只用 can_answer） | 否 | 否 |
| `C_shopassist` | 有（Algorithm 1） | 有（兩道） | 是 | 是 |

> A 和 B 在 `can_answer = false` 時回 ABSTAIN，其餘一律 ANSWERED。
> A 和 B 沒有追問與轉接輸出，clarify/handoff 題的召回率按定義為 0。

### 消融實驗控制

```python
class AblationConfig:
    use_intent_rules: bool = True      # Algorithm 1 第 01 行
    use_score_gate: bool = True        # 第 16 行
    use_sufficiency_gate: bool = True  # 第 19 行
    use_grounding_check: bool = True   # 第 20 行
    retrieval_mode: str = "hybrid"     # hybrid / bm25 / dense
```

---

## 驗收條件

- [x] `C_shopassist.process("退貨期限是幾天？")` 回傳 `ANSWERED`
- [x] `C_shopassist.process("退款幾天會到信用卡帳單？")` 回傳 `ABSTAIN`（知識庫沒有此細節）
- [x] `C_shopassist.process("幫我查訂單 ORD-001")` 回傳 `HANDOFF`
- [x] `C_shopassist.process("我買的耳機還能退嗎？")` 回傳 `CLARIFY`
- [x] `A_llm_only` 和 `B_rag_basic` 不回傳 `HANDOFF` 或 `CLARIFY`
- [x] `trace` 包含 route、score_gate_passed、can_answer、grounding_passed
- [x] AblationConfig 可個別關閉任一元件
- [x] 整合測試覆蓋四種處置各至少 2 題
- [x] `.env.example` 建立，包含所有必要的環境變數

## 依賴

- C02（IntentClassifier、PIIRedactor）
- C03（HybridRetriever）
- C04（EvidenceGate）
- C05（LLMProvider、GroundingChecker）
- TicketStoreProtocol（由 C06 定義 Dependency Injection 介面，C07 負責實作正式 TicketStore）

## 被依賴

- C07（Output & Ticket）
- C08（評估迴圈）
- C09（Streamlit UI）

## C04 交接待辦（Handoff）

- C04 `score_gate` 已支援 `dense_top=None` 的 BM25 fallback（`bm25_hits >= 1 and coverage >= tau_cov`）。
- C03 `HybridRetriever` 目前未自動捕捉 Dense 載入失敗並降級，C06 須處理 Retrieval 例外與必要的 BM25 降級策略。
- 空檢索結果須依 Algorithm 1 第 16 行回傳 `ABSTAIN`。
- 完整 Pipeline 校準與最終門檻凍結（含追蹤 D001、D014、D015、D016 表現）須於 C08 正式評估前完成。
