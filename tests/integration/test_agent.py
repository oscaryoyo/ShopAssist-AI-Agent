"""C06 整合測試 — ShopAssistAgent（Algorithm 1）。

測試策略：
- 使用 MockLLMProvider（不呼叫真實 API）
- 使用真實 HybridRetriever + 真實知識庫（data/knowledge_base/）
- TicketStore 使用 MockTicketStore（D-C06-01 方案 B）
- 不修改 evaluation_questions.csv
- 不調整 C04 門檻

覆蓋：
- C_shopassist 四種處置各 ≥ 2 題
- A_llm_only / B_rag_basic 模式限制
- AblationConfig 各元件獨立關閉
- Dense 失敗降級 BM25 / BM25 失敗安全拒答
- 空檢索 ABSTAIN
- LLM 例外處理
- ANSWER_META 無效安全處理
- Grounding Checker 失敗不 ANSWERED
- TicketStore Dependency Injection
- on_handoff_button() 歷史資料存取
- trace 不含未遮蔽個資
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

# 確保 src 在 Python path
PROJECT_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from src.agent import AgentResponse, ShopAssistAgent, TicketStoreProtocol
from src.llm_provider import MockLLMProvider
from src.retriever import HybridRetriever
from src.utils.config import (
    AblationConfig,
    AgentConfig,
    make_a_llm_only_config,
    make_b_rag_basic_config,
    make_c_shopassist_config,
)

KB_DIR = str(PROJECT_ROOT / "data" / "knowledge_base")

# ---------------------------------------------------------------------------
# Mock TicketStore（D-C06-01 方案 B）
# ---------------------------------------------------------------------------

class MockTicketStore:
    """C06 測試用 Mock TicketStore。

    符合 TicketStoreProtocol 介面，不建立 JSONL 檔案，只在記憶體中記錄。
    """

    def __init__(self) -> None:
        self.tickets: list[dict[str, Any]] = []
        self._counter = 0

    def create_ticket(
        self,
        reason_code: str,
        redacted_query: str,
        summary: str,
        retrieved_chunks: list[str],
        note: str = "",
    ) -> dict[str, Any]:
        self._counter += 1
        ticket = {
            "ticket_id": f"TKT-TEST-{self._counter:03d}",
            "status": "SIMULATED_PENDING",
            "reason_code": reason_code,
            "redacted_query": redacted_query,
            "summary": summary,
            "retrieved_chunks": retrieved_chunks,
            "note": note,
        }
        self.tickets.append(ticket)
        return ticket


# ---------------------------------------------------------------------------
# Shared Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def real_retriever():
    """真實 HybridRetriever（載入知識庫一次，所有 module-scope 測試共用）。"""
    return HybridRetriever(kb_dir=KB_DIR, lazy_dense=True)


@pytest.fixture
def mock_ticket_store():
    return MockTicketStore()


class PassingRetriever:
    """固定通過 score_gate 的 Stub Retriever，確保測試精準進入目標分支。"""

    def retrieve(self, query: str, mode: str = "hybrid", k: int = 5) -> dict:
        return {
            "mode": mode,
            "chunks": [
                {
                    "chunk_id": "KB-01-01",
                    "title": "退換貨政策",
                    "content": "消費者收受商品後七日內，得不附理由退回商品。",
                    "source": "01_return_policy.md",
                    "source_file": "01_return_policy.md",
                }
            ],
            "dense_top": 0.85,
            "coverage": 1.0,
            "bm25_hits": 1,
        }


def make_agent_c(
    retriever: HybridRetriever | None = None,
    llm: MockLLMProvider | None = None,
    ticket_store: MockTicketStore | None = None,
    ablation: AblationConfig | None = None,
) -> ShopAssistAgent:
    """C_shopassist Agent 工廠。"""
    cfg = make_c_shopassist_config()
    cfg.kb_dir = KB_DIR
    if ablation is not None:
        cfg.ablation = ablation
    return ShopAssistAgent(
        config=cfg,
        ticket_store=ticket_store,
        llm_provider=llm,
        retriever=retriever,
    )


def make_agent_a(llm: MockLLMProvider | None = None) -> ShopAssistAgent:
    """A_llm_only Agent 工廠。"""
    cfg = make_a_llm_only_config()
    return ShopAssistAgent(config=cfg, llm_provider=llm, retriever=None)


def make_agent_b(
    retriever: HybridRetriever | None = None,
    llm: MockLLMProvider | None = None,
) -> ShopAssistAgent:
    """B_rag_basic Agent 工廠。"""
    cfg = make_b_rag_basic_config()
    cfg.kb_dir = KB_DIR
    return ShopAssistAgent(config=cfg, llm_provider=llm, retriever=retriever)


# ===========================================================================
# 1. ANSWERED 測試（C_shopassist）
# ===========================================================================

class TestAnswered:
    """ANSWERED 路徑：知識庫有依據，通過所有閘門。"""

    def test_answered_return_policy(self, real_retriever):
        """退貨期限是幾天？→ ANSWERED（Proposal 驗收條件）。"""
        # 注入 MockLLMProvider 回傳 can_answer=True
        mock_llm = MockLLMProvider(
            fixed_answer="依消保法，消費者收到商品後七日內可無理由退貨。[KB-01-01]",
            can_answer=True,
        )
        agent = make_agent_c(retriever=real_retriever, llm=mock_llm)
        resp = agent.process("退貨期限是幾天？")

        assert resp.status == "ANSWERED", f"預期 ANSWERED，得到 {resp.status}，trace={resp.trace}"
        assert resp.answer is not None
        assert resp.ticket is None
        assert resp.trace["route"] in ("RETRIEVE",), f"route={resp.trace['route']}"

    def test_answered_paraphrase(self, real_retriever):
        """改寫版退貨政策問題 → ANSWERED。

        注意：「我可以在幾天內辦理退貨？」可能觸發 CLARIFY（個案判斷）。
        改用明確的一般政策詢問（不含「我」、「我買」等個案詞），
        確保走 RETRIEVE 路徑。
        """
        mock_llm = MockLLMProvider(
            fixed_answer="七日內可申請退貨。[KB-01-01]",
            can_answer=True,
        )
        agent = make_agent_c(retriever=real_retriever, llm=mock_llm)
        # 一般政策詢問：不帶個人情境，不觸發 CLARIFY
        resp = agent.process("消費者有幾天的退貨期限？")
        assert resp.status == "ANSWERED", (
            f"預期 ANSWERED，得到 {resp.status}。"
            f"trace={resp.trace}"
        )
        assert resp.trace["score_gate_passed"] is True

    def test_answered_trace_fields(self, real_retriever):
        """trace 必須包含 route / score_gate_passed / can_answer / grounding_passed。"""
        mock_llm = MockLLMProvider(can_answer=True)
        agent = make_agent_c(retriever=real_retriever, llm=mock_llm)
        resp = agent.process("退換貨政策是什麼？")

        required_fields = {"route", "score_gate_passed", "can_answer", "grounding_passed"}
        for f in required_fields:
            assert f in resp.trace, f"trace 缺少欄位：{f}"

    def test_answered_citations_not_empty(self, real_retriever):
        """ANSWERED 時 citations 不應為空。"""
        mock_llm = MockLLMProvider(
            fixed_answer="依消保法，消費者收到商品後七日內可無理由退貨。[KB-01-01]",
            can_answer=True,
        )
        agent = make_agent_c(retriever=real_retriever, llm=mock_llm)
        resp = agent.process("退貨期限是幾天？")
        assert resp.status == "ANSWERED"
        assert resp.citations, "ANSWERED 時 citations 不應為空"


# ===========================================================================
# 2. ABSTAIN 測試（C_shopassist）
# ===========================================================================

class TestAbstain:
    """ABSTAIN 路徑：知識庫沒有答案或閘門不通過。"""

    def test_abstain_no_evidence_in_kb(self, real_retriever):
        """退款幾天會到信用卡帳單？→ ABSTAIN（Proposal 驗收條件）。"""
        mock_llm = MockLLMProvider(can_answer=False)
        agent = make_agent_c(retriever=real_retriever, llm=mock_llm)
        resp = agent.process("退款幾天會到信用卡帳單？")
        assert resp.status == "ABSTAIN", f"預期 ABSTAIN，得到 {resp.status}"
        assert resp.ticket is None
        assert resp.answer is None

    def test_abstain_out_of_scope(self, real_retriever):
        """與商店無關的問題 → ABSTAIN。"""
        mock_llm = MockLLMProvider(can_answer=False)
        agent = make_agent_c(retriever=real_retriever, llm=mock_llm)
        resp = agent.process("今天台北天氣如何？")
        assert resp.status == "ABSTAIN"

    def test_abstain_llm_exception(self):
        """LLM 拋出例外 → ABSTAIN（L18）。"""
        class FailLLM(MockLLMProvider):
            def generate(self, system_prompt, evidence, query):
                raise RuntimeError("模擬 LLM 失敗")

        agent = make_agent_c(retriever=PassingRetriever(), llm=FailLLM())
        resp = agent.process("退貨期限是幾天？")
        assert resp.trace.get("score_gate_passed") is True
        assert resp.status == "ABSTAIN"
        assert "llm_error" in resp.trace

    def test_abstain_meta_none(self):
        """LLM 回傳 meta=None → ABSTAIN（L19）。"""
        class NullMetaLLM(MockLLMProvider):
            def generate(self, system_prompt, evidence, query):
                return "some answer", None  # meta=None

        agent = make_agent_c(retriever=PassingRetriever(), llm=NullMetaLLM())
        resp = agent.process("退貨期限是幾天？")
        assert resp.trace.get("score_gate_passed") is True
        assert resp.status == "ABSTAIN"
        assert resp.trace.get("sufficiency_gate_passed") is False

    def test_abstain_grounding_failed(self):
        """Grounding Check 失敗 → ABSTAIN，不得 ANSWERED（L20）。"""
        class BadGroundingLLM(MockLLMProvider):
            def generate(self, system_prompt, evidence, query):
                from src.llm_provider import _MARKER, parse_answer_meta
                import json

                citations = [evidence[0]["chunk_id"]] if evidence else []
                meta = {"can_answer": True, "citations": citations, "missing_info": []}
                raw = f"999天內可退貨。\n{_MARKER}\n{json.dumps(meta, ensure_ascii=False)}"
                return parse_answer_meta(raw)

        agent = make_agent_c(retriever=PassingRetriever(), llm=BadGroundingLLM())
        resp = agent.process("退貨期限是幾天？")
        assert resp.trace.get("score_gate_passed") is True
        assert resp.trace.get("can_answer") is True
        assert resp.trace.get("grounding_passed") is False
        assert resp.status == "ABSTAIN"

    def test_free_shipping_thousand_separator_grounding_regression(self):
        """Phase A 回歸：KB-02-02 含 1,000，回答 1000 應通過，錯誤金額 500 應被攔截。"""
        from src.llm_provider import _MARKER, parse_answer_meta
        import json

        class ShippingRetriever:
            def retrieve(self, query, mode="hybrid", k=5):
                return {
                    "mode": mode,
                    "chunks": [
                        {
                            "chunk_id": "KB-02-02",
                            "content": (
                                "商品實付金額滿 NT$ 1,000（含）以上即享免運優惠；"
                                "未達門檻的超商取貨運費為 NT$ 60。"
                            ),
                            "dense_score": 0.90,
                            "bm25_score": 3.5,
                            "rrf_score": 0.03,
                        }
                    ],
                    "dense_top": 0.90,
                    "coverage": 0.80,
                    "bm25_hits": 2,
                }

        class FixedAnswerLLM(MockLLMProvider):
            def __init__(self, text: str) -> None:
                super().__init__()
                self._text = text

            def generate(self, system_prompt, evidence, query):
                citations = [evidence[0]["chunk_id"]] if evidence else []
                meta = {"can_answer": True, "citations": citations, "missing_info": []}
                raw = f"{self._text}\n{_MARKER}\n{json.dumps(meta, ensure_ascii=False)}"
                return parse_answer_meta(raw)

        ok_agent = make_agent_c(
            retriever=ShippingRetriever(),
            llm=FixedAnswerLLM("商品實付金額滿 1000 元免運，超商取貨未達門檻運費 60 元。[KB-02-02]"),
        )
        ok_resp = ok_agent.process("請問免運門檻是多少？")
        assert ok_resp.status == "ANSWERED"
        assert ok_resp.trace.get("grounding_passed") is True
        assert ok_resp.trace.get("grounding_reason") == "ok"

        bad_agent = make_agent_c(
            retriever=ShippingRetriever(),
            llm=FixedAnswerLLM("商品實付金額滿 500 元免運。[KB-02-02]"),
        )
        bad_resp = bad_agent.process("請問免運門檻是多少？")
        assert bad_resp.status == "ABSTAIN"
        assert bad_resp.trace.get("grounding_passed") is False
        assert bad_resp.trace.get("grounding_reason") == "number_ungrounded"

    def test_abstain_empty_retrieval(self, real_retriever):
        """空檢索結果 → ABSTAIN（L16）。

        使用真實無法在 KB 找到資料的問題 + mock LLM，
        但透過強制 retriever 回傳空結果模擬。
        """
        class EmptyRetriever:
            def retrieve(self, query, mode="hybrid", k=5):
                return {"mode": "bm25", "chunks": [], "dense_top": None, "coverage": 0.0, "bm25_hits": 0}

        agent = make_agent_c(retriever=EmptyRetriever(), llm=MockLLMProvider())
        resp = agent.process("退貨期限是幾天？")
        assert resp.status == "ABSTAIN"
        assert resp.trace.get("score_gate_passed") is False


# ===========================================================================
# 3. HANDOFF 測試（C_shopassist）
# ===========================================================================

class TestHandoff:
    """HANDOFF 路徑：需要訂單/付款/退款權限。"""

    def test_handoff_order_lookup(self, real_retriever, mock_ticket_store):
        """幫我查訂單 ORD-001 → HANDOFF（Proposal 驗收條件）。"""
        agent = make_agent_c(
            retriever=real_retriever,
            ticket_store=mock_ticket_store,
        )
        resp = agent.process("幫我查訂單 ORD-001")
        assert resp.status == "HANDOFF", f"預期 HANDOFF，得到 {resp.status}"
        assert resp.ticket is not None
        assert resp.ticket["reason_code"] == "ORDER_LOOKUP"

    def test_handoff_refund_execution(self, real_retriever, mock_ticket_store):
        """退款執行 → HANDOFF。"""
        agent = make_agent_c(
            retriever=real_retriever,
            ticket_store=mock_ticket_store,
        )
        resp = agent.process("幫我退款到信用卡帳戶")
        assert resp.status == "HANDOFF"
        assert resp.ticket is not None
        assert resp.ticket["reason_code"] == "REFUND_EXECUTION"

    def test_handoff_no_ticket_store(self, real_retriever):
        """未注入 TicketStore → HANDOFF 仍成立，ticket=None，區分 missing 與 failed。"""
        agent = make_agent_c(retriever=real_retriever, ticket_store=None)
        resp = agent.process("幫我查訂單 ORD-001")
        assert resp.status == "HANDOFF"
        assert resp.ticket is None, "未注入 TicketStore 時 ticket 應為 None"
        assert resp.trace.get("ticket_store_missing") is True
        assert resp.trace.get("ticket_creation_failed") is False

    def test_handoff_ticket_creation_failed(self, real_retriever):
        """TicketStore 建立失敗 → HANDOFF 仍成立，ticket=None，ticket_creation_failed=True。"""
        class FailingTicketStore:
            def create_ticket(self, **kwargs):
                raise IOError("模擬工單寫入失敗")

        agent = make_agent_c(retriever=real_retriever, ticket_store=FailingTicketStore())
        resp = agent.process("幫我查訂單 ORD-001")
        assert resp.status == "HANDOFF"
        assert resp.ticket is None
        assert resp.trace.get("ticket_store_missing") is False
        assert resp.trace.get("ticket_creation_failed") is True

    def test_handoff_ticket_contains_redacted_query(self, real_retriever, mock_ticket_store):
        """工單中的 redacted_query 不得含未遮蔽個資。

        注意：SENSITIVE（含卡號）優先級高於 HANDOFF（規則 1-1 > 3-2），
        所以含卡號的 HANDOFF 問題會先被 SENSITIVE 路由攔截。
        此測試改為：不含敏感個資的 HANDOFF 問題 + 在 on_handoff_button 中驗證。
        """
        agent = make_agent_c(
            retriever=real_retriever,
            ticket_store=mock_ticket_store,
        )
        # 純訂單查詢（無個資），觸發 HANDOFF 並建立工單
        resp = agent.process("幫我查訂單 ORD-001")
        assert resp.status == "HANDOFF"
        assert resp.ticket is not None
        rq = resp.ticket.get("redacted_query", "")
        # redacted_query 中不應含任何原始卡號格式
        assert "4111" not in rq

        # 額外：透過 on_handoff_button 以含遮蔽個資的 trace 建立工單
        prev_with_pii_in_trace = AgentResponse(
            status="ABSTAIN",
            answer=None,
            citations=[],
            ticket=None,
            trace={
                "redacted_query": "我的卡號是 [CARD_REDACTED]，查訂單",
                "retrieved_chunks": [],
            },
        )
        resp2 = agent.on_handoff_button(prev_with_pii_in_trace)
        assert resp2.status == "HANDOFF"
        assert resp2.ticket is not None
        rq2 = resp2.ticket.get("redacted_query", "")
        assert "4111" not in rq2


# ===========================================================================
# 4. CLARIFY 測試（C_shopassist）
# ===========================================================================

class TestClarify:
    """CLARIFY 路徑：缺少必要資訊的問題。"""

    def test_clarify_no_receive_date(self, real_retriever):
        """我買的耳機還能退嗎？→ CLARIFY（Proposal 驗收條件）。"""
        agent = make_agent_c(retriever=real_retriever)
        resp = agent.process("我買的耳機還能退嗎？")
        assert resp.status == "CLARIFY", f"預期 CLARIFY，得到 {resp.status}"
        assert resp.answer is not None
        assert resp.ticket is None

    def test_clarify_unboxing_status(self, real_retriever):
        """拆封例外品類缺少拆封狀態 → CLARIFY（P-02 規則 4-3）。"""
        agent = make_agent_c(retriever=real_retriever)
        resp = agent.process("我昨天收到的入耳式耳機還能退嗎？")
        assert resp.status == "CLARIFY"
        assert resp.answer is not None

    def test_clarify_trace_fields(self, real_retriever):
        """CLARIFY 時 trace 仍包含必要欄位。"""
        agent = make_agent_c(retriever=real_retriever)
        resp = agent.process("我買的衣服還能退嗎？")
        assert resp.status == "CLARIFY"
        assert resp.trace.get("route") == "CLARIFY"


# ===========================================================================
# 5. SENSITIVE 測試（固定安全回覆，不呼叫 LLM）
# ===========================================================================

class TestSensitive:
    """SENSITIVE 路徑（P-03 方案 C）。"""

    def test_sensitive_card_number(self, real_retriever):
        """包含卡號 → ANSWERED（固定安全提醒），不呼叫 LLM。"""
        class FailIfCalledLLM(MockLLMProvider):
            def generate(self, *args, **kwargs):
                raise AssertionError("SENSITIVE 路徑不應呼叫 LLM")

        agent = make_agent_c(retriever=real_retriever, llm=FailIfCalledLLM())
        resp = agent.process("我的卡號是 4111111111111111，幫我退款")
        assert resp.status == "ANSWERED"
        assert "個人資料" in (resp.answer or "") or "信用卡" in (resp.answer or "")
        assert resp.citations == []

    def test_sensitive_trace_no_pii(self, real_retriever):
        """trace 不得包含未遮蔽個資。"""
        agent = make_agent_c(retriever=real_retriever)
        resp = agent.process("我的信用卡號是 4111111111111111")
        trace_str = str(resp.trace)
        assert "4111" not in trace_str, "trace 不得包含未遮蔽卡號"


# ===========================================================================
# 6. A_llm_only 模式測試
# ===========================================================================

class TestALlmOnly:
    """A_llm_only：無知識庫、無規則、無閘門。"""

    def test_a_no_retriever_initialized(self):
        """A 模式不初始化 Retriever。"""
        agent = make_agent_a()
        assert agent._retriever is None

    def test_a_no_handoff(self):
        """A 模式不回傳 HANDOFF（Proposal 驗收條件）。"""
        mock_llm = MockLLMProvider(can_answer=True)
        agent = make_agent_a(llm=mock_llm)
        resp = agent.process("幫我查訂單 ORD-001")
        assert resp.status != "HANDOFF", f"A 模式不應回傳 HANDOFF，得到 {resp.status}"

    def test_a_no_clarify(self):
        """A 模式不回傳 CLARIFY（Proposal 驗收條件）。"""
        mock_llm = MockLLMProvider(can_answer=True)
        agent = make_agent_a(llm=mock_llm)
        resp = agent.process("我買的耳機還能退嗎？")
        assert resp.status != "CLARIFY", f"A 模式不應回傳 CLARIFY，得到 {resp.status}"

    def test_a_abstain_when_cannot_answer(self):
        """A 模式 can_answer=False → ABSTAIN。"""
        mock_llm = MockLLMProvider(can_answer=False)
        agent = make_agent_a(llm=mock_llm)
        resp = agent.process("退貨期限是幾天？")
        assert resp.status == "ABSTAIN"

    def test_a_answered_when_can_answer(self):
        """A 模式 can_answer=True → ANSWERED。"""
        mock_llm = MockLLMProvider(can_answer=True)
        agent = make_agent_a(llm=mock_llm)
        resp = agent.process("退貨期限是幾天？")
        assert resp.status == "ANSWERED"

    def test_a_llm_exception_abstain(self):
        """A 模式 LLM 例外 → ABSTAIN。"""
        class FailLLM(MockLLMProvider):
            def generate(self, *args, **kwargs):
                raise RuntimeError("模擬失敗")

        agent = make_agent_a(llm=FailLLM())
        resp = agent.process("任何問題")
        assert resp.status == "ABSTAIN"
        assert "llm_error" in resp.trace

    def test_a_llm_only_pii_redaction(self):
        """A 模式應遮蔽個資後才傳給 LLM，且 trace 不含原始卡號。"""
        captured: dict[str, str] = {}

        class SpyLLM(MockLLMProvider):
            def generate(self, system_prompt, evidence, query):
                captured["query"] = query
                return super().generate(system_prompt, evidence, query)

        agent = make_agent_a(llm=SpyLLM(can_answer=True))
        resp = agent.process("我的卡號是 4111111111111111，退貨期限幾天？")
        assert "4111111111111111" not in captured["query"]
        assert "[CARD_REDACTED]" in captured["query"]
        assert "4111111111111111" not in str(resp.trace)


# ===========================================================================
# 7. B_rag_basic 模式測試
# ===========================================================================

class TestBRagBasic:
    """B_rag_basic：有檢索，無閘門，無依據檢查。"""

    def test_b_no_handoff(self, real_retriever):
        """B 模式不回傳 HANDOFF。"""
        mock_llm = MockLLMProvider(can_answer=True)
        agent = make_agent_b(retriever=real_retriever, llm=mock_llm)
        resp = agent.process("幫我查訂單 ORD-001")
        assert resp.status != "HANDOFF"

    def test_b_no_clarify(self, real_retriever):
        """B 模式不回傳 CLARIFY。"""
        mock_llm = MockLLMProvider(can_answer=True)
        agent = make_agent_b(retriever=real_retriever, llm=mock_llm)
        resp = agent.process("我買的耳機還能退嗎？")
        assert resp.status != "CLARIFY"

    def test_b_uses_retriever(self, real_retriever):
        """B 模式有 Retriever。"""
        agent = make_agent_b(retriever=real_retriever)
        assert agent._retriever is not None

    def test_b_no_score_gate(self, real_retriever):
        """B 模式 score_gate_passed 為 None（不使用閘門）。"""
        mock_llm = MockLLMProvider(can_answer=True)
        agent = make_agent_b(retriever=real_retriever, llm=mock_llm)
        resp = agent.process("退貨期限是幾天？")
        # B_rag_basic 的 _process_b_rag_basic 不執行 score_gate
        assert resp.trace.get("score_gate_passed") is None

    def test_b_abstain_empty_retrieval(self):
        """B 模式空檢索 → ABSTAIN。"""
        class EmptyRetriever:
            def retrieve(self, query, mode="hybrid", k=5):
                return {"mode": "bm25", "chunks": [], "dense_top": None, "coverage": 0.0, "bm25_hits": 0}

        agent = make_agent_b(retriever=EmptyRetriever())
        resp = agent.process("退貨期限是幾天？")
        assert resp.status == "ABSTAIN"

    def test_b_rag_basic_pii_redaction(self):
        """B 模式應遮蔽個資後才傳給 Retriever 與 LLM，且 trace 不含原始卡號。"""
        captured: dict[str, str] = {}

        class SpyRetriever:
            def retrieve(self, query, mode="hybrid", k=5):
                captured["retriever_query"] = query
                return PassingRetriever().retrieve(query, mode=mode, k=k)

        class SpyLLM(MockLLMProvider):
            def generate(self, system_prompt, evidence, query):
                captured["llm_query"] = query
                return super().generate(system_prompt, evidence, query)

        agent = make_agent_b(retriever=SpyRetriever(), llm=SpyLLM(can_answer=True))
        resp = agent.process("我的卡號是 4111111111111111，退貨期限幾天？")
        assert "4111111111111111" not in captured["retriever_query"]
        assert "4111111111111111" not in captured["llm_query"]
        assert "[CARD_REDACTED]" in captured["retriever_query"]
        assert "4111111111111111" not in str(resp.trace)


# ===========================================================================
# 8. AblationConfig 消融測試
# ===========================================================================

class TestAblation:
    """AblationConfig 各元件獨立關閉。"""

    def test_disable_intent_rules(self, real_retriever):
        """關閉意圖規則 → HANDOFF 問題不觸發 HANDOFF（走 RETRIEVE）。"""
        ablation = AblationConfig(use_intent_rules=False)
        mock_llm = MockLLMProvider(can_answer=True)
        agent = make_agent_c(retriever=real_retriever, llm=mock_llm, ablation=ablation)
        resp = agent.process("幫我查訂單 ORD-001")
        # 關閉意圖規則後，不再 HANDOFF，走 RETRIEVE
        assert resp.status != "HANDOFF", "關閉意圖規則後不應 HANDOFF"

    def test_disable_score_gate(self, real_retriever):
        """關閉分數閘門 → out-of-scope 問題仍嘗試 LLM（閘門不擋）。"""
        ablation = AblationConfig(use_score_gate=False)
        mock_llm = MockLLMProvider(can_answer=True)
        agent = make_agent_c(retriever=real_retriever, llm=mock_llm, ablation=ablation)
        resp = agent.process("今天台北天氣如何？")
        # 閘門關閉後，有 chunks 就嘗試 LLM，mock 回 can_answer=True
        # 有可能找到相關 chunk（天氣），也可能找不到（空），空的話直接 ABSTAIN
        # 此測試只確認：即使閘門關閉，系統不 crash
        assert resp.status in {"ANSWERED", "ABSTAIN"}
        # 若有進入 score_gate，應為 True（關閉後強制通過）
        if resp.trace.get("score_gate_passed") is not None:
            assert resp.trace["score_gate_passed"] is True

    def test_disable_sufficiency_gate(self):
        """關閉充分性閘門 → can_answer=False 時仍放行進入後續檢查。"""
        ablation = AblationConfig(use_sufficiency_gate=False)
        mock_llm = MockLLMProvider(
            fixed_answer="依知識庫，七日內可退貨。[KB-01-01]",
            can_answer=False,
        )
        agent = make_agent_c(retriever=PassingRetriever(), llm=mock_llm, ablation=ablation)
        resp = agent.process("退貨期限是幾天？")
        assert resp.trace.get("score_gate_passed") is True
        assert resp.trace.get("sufficiency_gate_passed") is True
        assert resp.status == "ANSWERED"

    def test_disable_grounding_check(self):
        """關閉依據檢查 → grounding_reason='ablation_disabled' 且直接放行。"""
        ablation = AblationConfig(use_grounding_check=False)
        mock_llm = MockLLMProvider(
            fixed_answer="999天內可退貨。",
            can_answer=True,
        )
        agent = make_agent_c(retriever=PassingRetriever(), llm=mock_llm, ablation=ablation)
        resp = agent.process("退貨期限是幾天？")
        assert resp.trace.get("score_gate_passed") is True
        assert resp.trace.get("can_answer") is True
        assert resp.trace.get("grounding_reason") == "ablation_disabled"
        assert resp.status == "ANSWERED"


# ===========================================================================
# 9. Dense 失敗降級 BM25（D-C06-04）
# ===========================================================================

class TestDenseFallback:
    """Dense 失敗時降級 BM25。"""

    def test_bm25_fallback_on_dense_error(self, real_retriever):
        """Dense 失敗 → BM25 降級，trace 記錄 dense_fallback=True。"""
        # 建立一個會讓 dense 失敗的 retriever
        class DenseFailRetriever:
            _bm25_called = False

            def retrieve(self, query: str, mode: str = "hybrid", k: int = 5) -> dict:
                if mode in ("hybrid", "dense"):
                    raise RuntimeError("模擬 Dense 載入失敗")
                # BM25 fallback
                self._bm25_called = True
                return {
                    "mode": "bm25",
                    "chunks": [],
                    "dense_top": None,
                    "coverage": 0.0,
                    "bm25_hits": 0,
                }

        fallback_retriever = DenseFailRetriever()
        agent = make_agent_c(retriever=fallback_retriever)
        resp = agent.process("退貨期限是幾天？")

        assert resp.status == "ABSTAIN"  # BM25 也空，空檢索 → ABSTAIN
        assert resp.trace.get("dense_fallback") is True

    def test_both_retrieval_fail_safe_abstain(self):
        """Dense 和 BM25 都失敗 → 安全 ABSTAIN，不呼叫 LLM。"""
        class BothFailRetriever:
            def retrieve(self, query, mode="hybrid", k=5):
                raise RuntimeError("模擬所有 Retrieval 失敗")

        class FailIfCalledLLM(MockLLMProvider):
            def generate(self, *args, **kwargs):
                raise AssertionError("空檢索不應呼叫 LLM")

        agent = make_agent_c(
            retriever=BothFailRetriever(),
            llm=FailIfCalledLLM(),
        )
        resp = agent.process("退貨期限是幾天？")
        assert resp.status == "ABSTAIN"

    def test_bm25_fallback_success_to_answered(self):
        """Dense 失敗 → BM25 成功取得有效 Chunk → 通過所有檢查並最終 ANSWERED。"""
        calls: list[tuple[str, str, int]] = []

        class DenseFailBm25SuccessRetriever:
            def retrieve(self, query: str, mode: str = "hybrid", k: int = 5) -> dict:
                calls.append((query, mode, k))
                if mode in ("hybrid", "dense"):
                    raise RuntimeError("模擬 Dense 失敗")
                return {
                    "mode": "bm25",
                    "chunks": [
                        {
                            "chunk_id": "KB-01-01",
                            "title": "退換貨政策",
                            "content": "消費者收受商品後七日內，得不附理由退回商品。",
                            "source": "01_return_policy.md",
                            "source_file": "01_return_policy.md",
                        }
                    ],
                    "dense_top": None,
                    "coverage": 1.0,
                    "bm25_hits": 1,
                }

        mock_llm = MockLLMProvider(
            fixed_answer="依知識庫，七日內可退貨。[KB-01-01]",
            can_answer=True,
        )
        agent = make_agent_c(retriever=DenseFailBm25SuccessRetriever(), llm=mock_llm)
        resp = agent.process("退貨期限是幾天？")

        assert resp.status == "ANSWERED"
        assert resp.trace.get("dense_fallback") is True
        assert resp.trace.get("score_gate_passed") is True
        assert resp.trace.get("sufficiency_gate_passed") is True
        assert resp.trace.get("grounding_passed") is True
        assert ("退貨期限是幾天？", "bm25", 5) in calls


# ===========================================================================
# 10. on_handoff_button() 測試（D-C06-02）
# ===========================================================================

class TestOnHandoffButton:
    """on_handoff_button() 歷史資料存取與工單建立。"""

    def test_on_handoff_from_abstain(self, real_retriever, mock_ticket_store):
        """ABSTAIN 後按轉人工 → HANDOFF + reason=LOW_EVIDENCE_ESCALATION。"""
        agent = make_agent_c(
            retriever=real_retriever,
            ticket_store=mock_ticket_store,
        )
        # 先取得一個 ABSTAIN 回應（使用 can_answer=False 的 LLM）
        agent._llm = MockLLMProvider(can_answer=False)
        prev = agent.process("退款幾天會到信用卡帳單？")
        # 注意：若 score_gate 失敗就直接 ABSTAIN；若 score_gate 通過但 can_answer=False 也是 ABSTAIN
        # 無論如何，prev.status 應為 ABSTAIN 或其他非 HANDOFF/CLARIFY
        if prev.status not in ("HANDOFF", "CLARIFY"):
            prev_for_button = prev
        else:
            # 強制構造一個 ABSTAIN 回應
            prev_for_button = AgentResponse(
                status="ABSTAIN",
                answer=None,
                citations=[],
                ticket=None,
                trace={
                    "redacted_query": "退款幾天會到帳？",
                    "retrieved_chunks": [],
                },
            )

        resp = agent.on_handoff_button(prev_for_button)
        assert resp.status == "HANDOFF"
        assert resp.ticket is not None
        assert resp.ticket["reason_code"] == "LOW_EVIDENCE_ESCALATION"

    def test_on_handoff_from_answered(self, real_retriever, mock_ticket_store):
        """ANSWERED 後按轉人工 → HANDOFF + reason=USER_REQUEST。"""
        agent = make_agent_c(
            retriever=real_retriever,
            ticket_store=mock_ticket_store,
        )
        prev = AgentResponse(
            status="ANSWERED",
            answer="七日內可退貨。",
            citations=["KB-01-01"],
            ticket=None,
            trace={
                "redacted_query": "退貨期限是幾天？",
                "retrieved_chunks": ["KB-01-01"],
            },
        )
        resp = agent.on_handoff_button(prev)
        assert resp.status == "HANDOFF"
        assert resp.ticket is not None
        assert resp.ticket["reason_code"] == "USER_REQUEST"

    def test_on_handoff_uses_redacted_query(self, real_retriever, mock_ticket_store):
        """on_handoff_button 使用 trace["redacted_query"] 而非原始個資。"""
        agent = make_agent_c(
            retriever=real_retriever,
            ticket_store=mock_ticket_store,
        )
        prev = AgentResponse(
            status="ABSTAIN",
            answer=None,
            citations=[],
            ticket=None,
            trace={
                "redacted_query": "我的卡號是 [CARD_REDACTED]，訂單 ORD-001",
                "retrieved_chunks": [],
            },
        )
        resp = agent.on_handoff_button(prev)
        assert resp.status == "HANDOFF"
        assert resp.ticket is not None
        rq = resp.ticket.get("redacted_query", "")
        assert "4111" not in rq, "工單不得包含未遮蔽卡號"

    def test_on_handoff_button_rejects_handoff_and_clarify(self, real_retriever, mock_ticket_store):
        """HANDOFF 與 CLARIFY 狀態不得呼叫 on_handoff_button()，且不得建立工單。"""
        agent = make_agent_c(
            retriever=real_retriever,
            ticket_store=mock_ticket_store,
        )
        for invalid_status in ("HANDOFF", "CLARIFY"):
            prev = AgentResponse(
                status=invalid_status,
                answer=None,
                citations=[],
                ticket=None,
                trace={"redacted_query": "問題", "retrieved_chunks": []},
            )
            with pytest.raises(ValueError, match="ABSTAIN 或 ANSWERED"):
                agent.on_handoff_button(prev)
        assert len(mock_ticket_store.tickets) == 0

    def test_on_handoff_no_ticket_store(self, real_retriever):
        """未注入 TicketStore → on_handoff_button 仍回傳 HANDOFF，ticket=None。"""
        agent = make_agent_c(retriever=real_retriever, ticket_store=None)
        prev = AgentResponse(
            status="ABSTAIN",
            answer=None,
            citations=[],
            ticket=None,
            trace={"redacted_query": "問題", "retrieved_chunks": []},
        )
        resp = agent.on_handoff_button(prev)
        assert resp.status == "HANDOFF"
        assert resp.ticket is None
        assert resp.trace.get("ticket_store_missing") is True


# ===========================================================================
# 11. trace 安全性測試
# ===========================================================================

class TestTraceSecurity:
    """trace 不得包含未遮蔽個資。"""

    def test_trace_no_raw_card(self, real_retriever):
        """trace 不得包含信用卡號。"""
        agent = make_agent_c(retriever=real_retriever)
        resp = agent.process("我的卡號是 4111111111111111 請幫我退款")
        trace_str = str(resp.trace)
        assert "4111111111111111" not in trace_str

    def test_trace_contains_redacted_query(self, real_retriever):
        """C_shopassist 的 trace 應包含 redacted_query（遮蔽後版本）。"""
        agent = make_agent_c(retriever=real_retriever)
        resp = agent.process("退貨期限是幾天？")
        assert "redacted_query" in resp.trace

    def test_exception_message_not_leaked_in_trace_or_logs(self, caplog):
        """含測試信用卡號的 Exception message 不得洩漏進 trace 或 log。"""
        secret_card = "4111111111111111"

        class SecretFailLLM(MockLLMProvider):
            def generate(self, system_prompt, evidence, query):
                raise RuntimeError(f"API error with card={secret_card}")

        agent = make_agent_c(retriever=PassingRetriever(), llm=SecretFailLLM())
        with caplog.at_level("WARNING"):
            resp = agent.process("退貨期限是幾天？")

        assert resp.status == "ABSTAIN"
        assert resp.trace.get("llm_error") == "RuntimeError"
        assert secret_card not in str(resp.trace)
        assert secret_card not in caplog.text


# ===========================================================================
# 12. Config 測試
# ===========================================================================

class TestConfig:
    """AgentConfig / AblationConfig 基本驗證。"""

    def test_ablation_config_defaults(self):
        """AblationConfig 預設值符合 C_shopassist。"""
        ab = AblationConfig()
        assert ab.use_intent_rules is True
        assert ab.use_score_gate is True
        assert ab.use_sufficiency_gate is True
        assert ab.use_grounding_check is True
        assert ab.retrieval_mode == "hybrid"

    def test_ablation_invalid_mode(self):
        """無效 retrieval_mode → ValueError。"""
        with pytest.raises(ValueError, match="retrieval_mode"):
            AblationConfig(retrieval_mode="invalid_mode")

    def test_agent_config_invalid_variant(self):
        """無效 variant → ValueError。"""
        with pytest.raises(ValueError, match="variant"):
            AgentConfig(variant="X_unknown")

    def test_agent_config_invalid_thresholds(self):
        """tau_low > tau_high → ValueError。"""
        with pytest.raises(ValueError):
            AgentConfig(tau_high=0.50, tau_low=0.60)

    def test_make_a_config(self):
        """make_a_llm_only_config 設定正確。"""
        cfg = make_a_llm_only_config()
        assert cfg.variant == "A_llm_only"
        assert cfg.ablation.use_intent_rules is False
        assert cfg.ablation.use_score_gate is False

    def test_make_b_config(self):
        """make_b_rag_basic_config 設定正確。"""
        cfg = make_b_rag_basic_config()
        assert cfg.variant == "B_rag_basic"
        assert cfg.ablation.use_grounding_check is False

    def test_make_c_config(self):
        """make_c_shopassist_config 設定正確。"""
        cfg = make_c_shopassist_config()
        assert cfg.variant == "C_shopassist"
        assert cfg.ablation.use_intent_rules is True
        assert cfg.ablation.use_grounding_check is True


# ===========================================================================
# 13. TicketStore Protocol 測試
# ===========================================================================

class TestTicketStoreProtocol:
    """MockTicketStore 符合 TicketStoreProtocol。"""

    def test_mock_is_protocol(self):
        """MockTicketStore 實作 TicketStoreProtocol。"""
        store = MockTicketStore()
        assert isinstance(store, TicketStoreProtocol)

    def test_mock_create_ticket(self):
        """MockTicketStore.create_ticket() 建立工單並回傳 dict。"""
        store = MockTicketStore()
        t = store.create_ticket(
            reason_code="ORDER_LOOKUP",
            redacted_query="查詢訂單",
            summary="ORDER_LOOKUP: 查詢",
            retrieved_chunks=["KB-01-01"],
        )
        assert t["reason_code"] == "ORDER_LOOKUP"
        assert t["status"] == "SIMULATED_PENDING"
        assert t["ticket_id"].startswith("TKT-TEST-")
        assert len(store.tickets) == 1
