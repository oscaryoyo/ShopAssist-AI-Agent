"""C07 整合測試 — ShopAssistAgent + TicketStore + Output Formatter。

驗證模組 ③（ShopAssistAgent）與模組 ⑧（TicketStore、output_formatter）整合：
- 自動 HANDOFF 與手動 on_handoff_button() 持久化
- 政策說明失敗仍建單
- 寫入失敗時 ticket=None 且 formatter 不顯示假成功訊息
- formatter 不重複呼叫 LLM 或檢索模組
- 工單持久化符合 D-C07-01 方案 B+ 個資最少化
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from src.agent import ShopAssistAgent
from src.llm_provider import MockLLMProvider
from src.output_formatter import SIMULATED_HANDOFF_NOTICE, format_response
from src.ticket_store import OMITTED_QUERY_PLACEHOLDER, REASON_LABELS, TicketStore
from src.utils.config import make_c_shopassist_config


class _StubRetriever:
    """固定前置條件的輕量 Stub Retriever。"""

    def __init__(self, result: dict[str, Any]) -> None:
        self._result = result
        self.call_count = 0

    def retrieve(self, query: str, mode: str = "hybrid", k: int = 5) -> dict[str, Any]:
        del query, mode, k
        self.call_count += 1
        return dict(self._result)


class _CountingMockLLM(MockLLMProvider):
    """計算 generate 呼叫次數並可模擬例外的 MockLLMProvider。"""

    def __init__(self, *, raise_error: Exception | None = None, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._raise_error = raise_error
        self.call_count = 0

    def generate(
        self,
        system_prompt: str,
        evidence: list[dict[str, Any]],
        query: str,
    ) -> tuple[str, dict[str, Any] | None]:
        self.call_count += 1
        if self._raise_error is not None:
            raise self._raise_error
        return super().generate(system_prompt, evidence, query)


def _sample_retrieval(dense_top: float = 0.80, coverage: float = 0.80) -> dict[str, Any]:
    return {
        "chunks": [
            {
                "chunk_id": "KB-02-03",
                "content": "依消保法第19條，七日內可申請退貨。",
                "text": "依消保法第19條，七日內可申請退貨。",
                "title": "退貨政策",
                "section": "七日鑑賞期",
            }
        ],
        "dense_top": dense_top,
        "coverage": coverage,
        "bm25_hits": 2,
        "dense_fallback": False,
    }


def test_auto_handoff_persists_with_pii_minimization_and_no_re_llm(tmp_path: Path) -> None:
    ticket_path = tmp_path / "tickets.jsonl"
    store = TicketStore(ticket_path)
    retriever = _StubRetriever(_sample_retrieval())
    llm = _CountingMockLLM(
        fixed_answer="依消保法第19條，七日內可申請退貨。",
        can_answer=True,
        citations=["KB-02-03"],
    )
    agent = ShopAssistAgent(
        config=make_c_shopassist_config(),
        ticket_store=store,
        llm_provider=llm,
        retriever=retriever,
    )

    resp = agent.process("合成測試者想申請退款到原帳戶")
    assert resp.status == "HANDOFF"
    assert resp.answer == "依消保法第19條，七日內可申請退貨。"
    assert resp.ticket is not None

    llm_calls_before = llm.call_count
    ret_calls_before = retriever.call_count
    formatted = format_response(resp)

    assert llm.call_count == llm_calls_before
    assert retriever.call_count == ret_calls_before
    assert formatted.status == "HANDOFF"
    assert formatted.ticket_id == resp.ticket["ticket_id"]
    assert formatted.ticket_status == "SIMULATED_PENDING"
    assert "依消保法第19條，七日內可申請退貨。" in formatted.message
    assert resp.ticket["ticket_id"] in formatted.message
    assert SIMULATED_HANDOFF_NOTICE in formatted.message

    lines = ticket_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    persisted = json.loads(lines[0])
    assert persisted["reason_code"] == "REFUND_EXECUTION"
    assert persisted["redacted_query"] == OMITTED_QUERY_PLACEHOLDER
    assert persisted["summary"] == f"REFUND_EXECUTION: {REASON_LABELS['REFUND_EXECUTION']}"
    assert persisted["note"] == ""
    assert persisted["retrieved_chunks"] == ["KB-02-03"]


def test_manual_on_handoff_button_persists_ticket(tmp_path: Path) -> None:
    ticket_path = tmp_path / "tickets.jsonl"
    store = TicketStore(ticket_path)
    retriever = _StubRetriever({"chunks": [], "dense_top": 0.1, "coverage": 0.0, "bm25_hits": 0})
    llm = _CountingMockLLM()
    agent = ShopAssistAgent(
        config=make_c_shopassist_config(),
        ticket_store=store,
        llm_provider=llm,
        retriever=retriever,
    )

    prev = agent.process("請問你們有賣生鮮蔬果嗎？")
    assert prev.status == "ABSTAIN"

    handoff_resp = agent.on_handoff_button(prev)
    assert handoff_resp.status == "HANDOFF"
    assert handoff_resp.ticket is not None
    assert handoff_resp.ticket["reason_code"] == "LOW_EVIDENCE_ESCALATION"

    formatted = format_response(handoff_resp)
    assert formatted.ticket_id == handoff_resp.ticket["ticket_id"]
    assert SIMULATED_HANDOFF_NOTICE in formatted.message
    assert len(ticket_path.read_text(encoding="utf-8").splitlines()) == 1


def test_handoff_policy_note_failure_still_persists_ticket(tmp_path: Path) -> None:
    ticket_path = tmp_path / "tickets.jsonl"
    store = TicketStore(ticket_path)
    retriever = _StubRetriever(_sample_retrieval())
    llm = _CountingMockLLM(raise_error=RuntimeError("SYNTHETIC_LLM_ERR"))
    agent = ShopAssistAgent(
        config=make_c_shopassist_config(),
        ticket_store=store,
        llm_provider=llm,
        retriever=retriever,
    )

    resp = agent.process("我要申請退款")
    assert resp.status == "HANDOFF"
    assert resp.answer is None
    assert resp.ticket is not None
    assert resp.trace.get("handoff_llm_error") == "RuntimeError"

    formatted = format_response(resp)
    assert formatted.ticket_id == resp.ticket["ticket_id"]
    assert SIMULATED_HANDOFF_NOTICE in formatted.message
    assert len(ticket_path.read_text(encoding="utf-8").splitlines()) == 1


def test_ticket_write_failure_sets_none_and_formatter_never_claims_success(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ticket_path = tmp_path / "tickets.jsonl"
    store = TicketStore(ticket_path)
    retriever = _StubRetriever(_sample_retrieval())
    llm = _CountingMockLLM(
        fixed_answer="依消保法第19條，七日內可申請退貨。",
        can_answer=True,
        citations=["KB-02-03"],
    )
    agent = ShopAssistAgent(
        config=make_c_shopassist_config(),
        ticket_store=store,
        llm_provider=llm,
        retriever=retriever,
    )

    def _fail_open(*args: object, **kwargs: object) -> object:
        raise OSError("SYNTHETIC_IO_ERR")

    monkeypatch.setattr(Path, "open", _fail_open)

    resp = agent.process("我要申請退款")
    assert resp.status == "HANDOFF"
    assert resp.ticket is None
    assert resp.trace["ticket_creation_failed"] is True

    formatted = format_response(resp)
    assert formatted.ticket_id is None
    assert "工單建立失敗" in formatted.message
    assert "已為您建立" not in formatted.message
    assert SIMULATED_HANDOFF_NOTICE in formatted.message
