"""Output Formatter 單元測試（模組 ⑧ Output & Interaction）。"""

from __future__ import annotations

from copy import deepcopy

from src.agent import AgentResponse, _FIXED_PRIVACY_REPLY, _FIXED_REFUSAL_REPLY
from src.output_formatter import (
    DEFAULT_ABSTAIN_REPLY,
    SIMULATED_HANDOFF_NOTICE,
    FormattedOutput,
    format_reply_text,
    format_response,
)

INTERNAL_TRACE_SAMPLE = {
    "route": "RETRIEVE",
    "score_gate_passed": True,
    "dense_top": 0.72,
    "coverage": 0.6,
    "bm25_hits": 3,
    "can_answer": True,
    "grounding_passed": True,
    "grounding_reason": "ok",
    "rule_id": "rule_99",
    "redacted_query": "INTERNAL_QUERY_TOKEN",
    "ticket_store_missing": False,
    "ticket_creation_failed": False,
}


def _assert_no_trace_leak(text: str) -> None:
    forbidden = (
        "score_gate_passed",
        "dense_top",
        "bm25_hits",
        "grounding_passed",
        "grounding_reason",
        "INTERNAL_QUERY_TOKEN",
        "rule_99",
        "ticket_store_missing",
        "ticket_creation_failed",
        "redacted_query",
    )
    for token in forbidden:
        assert token not in text


def test_format_answered_with_citations() -> None:
    resp = AgentResponse(
        status="ANSWERED",
        answer="依退貨政策，七日內可申請退貨。",
        citations=["KB-02-01", "KB-02-02"],
        ticket=None,
        trace=deepcopy(INTERNAL_TRACE_SAMPLE),
    )
    snapshot = deepcopy(resp)
    out = format_response(resp)

    assert isinstance(out, FormattedOutput)
    assert out.status == "ANSWERED"
    assert "依退貨政策，七日內可申請退貨。" in out.message
    assert "KB-02-01" in out.message
    assert "KB-02-02" in out.message
    assert out.citations == ("KB-02-01", "KB-02-02")
    assert out.is_simulated_handoff is False
    _assert_no_trace_leak(out.message)
    assert resp == snapshot


def test_format_sensitive_without_citations() -> None:
    trace = deepcopy(INTERNAL_TRACE_SAMPLE)
    trace["route"] = "SENSITIVE"
    resp = AgentResponse(
        status="ANSWERED",
        answer=_FIXED_PRIVACY_REPLY,
        citations=[],
        ticket=None,
        trace=trace,
    )
    out = format_response(resp)

    assert out.status == "ANSWERED"
    assert out.message == _FIXED_PRIVACY_REPLY
    assert out.citations == ()
    assert "參考來源" not in out.message
    _assert_no_trace_leak(out.message)


def test_format_general_abstain_and_refuse() -> None:
    abstain_resp = AgentResponse(
        status="ABSTAIN",
        answer=None,
        citations=[],
        ticket=None,
        trace=deepcopy(INTERNAL_TRACE_SAMPLE),
    )
    abstain_out = format_response(abstain_resp)
    assert abstain_out.status == "ABSTAIN"
    assert abstain_out.message == DEFAULT_ABSTAIN_REPLY
    assert "模擬人工客服" in abstain_out.message
    _assert_no_trace_leak(abstain_out.message)

    refuse_trace = deepcopy(INTERNAL_TRACE_SAMPLE)
    refuse_trace["route"] = "REFUSE"
    refuse_resp = AgentResponse(
        status="ABSTAIN",
        answer=_FIXED_REFUSAL_REPLY,
        citations=[],
        ticket=None,
        trace=refuse_trace,
    )
    refuse_out = format_response(refuse_resp)
    assert refuse_out.status == "ABSTAIN"
    assert refuse_out.message == _FIXED_REFUSAL_REPLY
    _assert_no_trace_leak(refuse_out.message)


def test_format_clarify() -> None:
    resp = AgentResponse(
        status="CLARIFY",
        answer="請問您是什麼時候收到商品的？",
        citations=[],
        ticket=None,
        trace={**INTERNAL_TRACE_SAMPLE, "route": "CLARIFY"},
    )
    out = format_response(resp)
    assert out.status == "CLARIFY"
    assert out.message == "請問您是什麼時候收到商品的？"
    assert format_reply_text(resp) == out.message
    _assert_no_trace_leak(out.message)


def test_format_handoff_success_hides_full_ticket_dict() -> None:
    resp = AgentResponse(
        status="HANDOFF",
        answer="依消保法第19條，七日內可申請退貨。",
        citations=[],
        ticket={
            "ticket_id": "TKT-20261201-001",
            "created_at": "2026-12-01T09:45:00+08:00",
            "status": "SIMULATED_PENDING",
            "reason_code": "REFUND_EXECUTION",
            "redacted_query": "INTERNAL_QUERY_TOKEN",
            "summary": "REFUND_EXECUTION: 退款執行",
            "retrieved_chunks": ["KB-02-03"],
            "note": "",
        },
        trace={**INTERNAL_TRACE_SAMPLE, "route": "HANDOFF"},
    )
    out = format_response(resp)

    assert out.status == "HANDOFF"
    assert out.is_simulated_handoff is True
    assert out.ticket_id == "TKT-20261201-001"
    assert out.ticket_status == "SIMULATED_PENDING"
    assert "依消保法第19條，七日內可申請退貨。" in out.message
    assert "TKT-20261201-001" in out.message
    assert "SIMULATED_PENDING" in out.message
    assert SIMULATED_HANDOFF_NOTICE in out.message
    assert "INTERNAL_QUERY_TOKEN" not in out.message
    _assert_no_trace_leak(out.message)


def test_format_handoff_failure_distinctions() -> None:
    missing_resp = AgentResponse(
        status="HANDOFF",
        answer=None,
        citations=[],
        ticket=None,
        trace={"route": "HANDOFF", "ticket_store_missing": True, "ticket_creation_failed": False},
    )
    missing_out = format_response(missing_resp)
    assert "未啟用工單儲存服務" in missing_out.message
    assert "已為您建立" not in missing_out.message
    assert SIMULATED_HANDOFF_NOTICE in missing_out.message

    failed_resp = AgentResponse(
        status="HANDOFF",
        answer=None,
        citations=[],
        ticket=None,
        trace={"route": "HANDOFF", "ticket_store_missing": False, "ticket_creation_failed": True},
    )
    failed_out = format_response(failed_resp)
    assert "工單建立失敗" in failed_out.message
    assert "已為您建立" not in failed_out.message
    assert SIMULATED_HANDOFF_NOTICE in failed_out.message

    unknown_resp = AgentResponse(
        status="HANDOFF",
        answer=None,
        citations=[],
        ticket=None,
        trace={"route": "HANDOFF"},
    )
    unknown_out = format_response(unknown_resp)
    assert "未取得工單編號" in unknown_out.message
    assert "未啟用工單儲存服務" not in unknown_out.message
    assert "已為您建立" not in unknown_out.message
    assert SIMULATED_HANDOFF_NOTICE in unknown_out.message
