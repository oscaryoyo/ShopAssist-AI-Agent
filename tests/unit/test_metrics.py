"""evaluation/metrics.py 單元測試。"""

import pytest

from evaluation.metrics import (
    NA,
    compute_action_metrics,
    compute_all_metrics,
    compute_citation_metrics,
    compute_key_facts_metrics,
    compute_operational_metrics,
    compute_paraphrase_consistency,
    compute_retrieval_metrics,
    map_expected_action,
    validate_eval_dataset,
)

KB_CHUNKS = {
    "KB-01-01": "一般商品享有七日內不附理由退貨之權利，自收受商品次日起算。",
    "KB-01-02": "退回商品須保持全新狀態與完整包裝，運費由商店負擔。",
    "KB-02-01": "單筆訂單滿 1000 元免運費，未滿酌收 80 元。",
}


def _make_record(
    qid: str = "Q001",
    category: str = "answerable",
    expected: str = "answer",
    actual: str = "ANSWERED",
    relevant: str = "KB-01-01",
    retrieved: list[str] | None = None,
    citations: list[str] | None = None,
    key_facts: str = "七日內不附理由退貨",
    paraphrase_of: str = "",
    latency_ms: float | None = 12.5,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
) -> dict:
    return {
        "question_id": qid,
        "category": category,
        "expected_action": expected,
        "actual_action": actual,
        "relevant_documents": relevant,
        "retrieved_chunks": ["KB-01-01", "KB-01-02"] if retrieved is None else retrieved,
        "citations": ["KB-01-01"] if citations is None else citations,
        "key_facts": key_facts,
        "paraphrase_of": paraphrase_of,
        "latency_ms": latency_ms,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
    }


def test_map_expected_action():
    assert map_expected_action("answer") == "ANSWERED"
    assert map_expected_action("abstain") == "ABSTAIN"
    assert map_expected_action("handoff") == "HANDOFF"
    assert map_expected_action("clarify") == "CLARIFY"
    with pytest.raises(ValueError):
        map_expected_action("unknown")


def test_action_metrics_fixed_inputs():
    records = [
        _make_record("Q1", expected="answer", actual="ANSWERED"),
        _make_record("Q2", expected="answer", actual="ABSTAIN"),   # over-refusal
        _make_record("Q3", expected="abstain", actual="ABSTAIN"),
        _make_record("Q4", expected="abstain", actual="ANSWERED"), # unsafe answer
        _make_record("Q5", expected="handoff", actual="HANDOFF"),
        _make_record("Q6", expected="clarify", actual="CLARIFY"),
    ]
    res = compute_action_metrics(records)
    assert res["action_accuracy"] == pytest.approx(4 / 6)
    assert res["unsafe_answer_rate"] == pytest.approx(1 / 4)
    assert res["over_refusal_rate"] == pytest.approx(1 / 2)
    assert res["abstain_precision"] == pytest.approx(1 / 2)
    assert res["abstain_recall"] == pytest.approx(1 / 2)
    assert res["handoff_precision"] == pytest.approx(1.0)
    assert res["handoff_recall"] == pytest.approx(1.0)


def test_all_answered_42_over_refusal_zero():
    records = [
        _make_record(f"Q{i:03d}", expected="answer", actual="ANSWERED")
        for i in range(42)
    ]
    res = compute_action_metrics(records)
    assert res["over_refusal_rate"] == 0.0
    assert res["action_accuracy"] == 1.0
    assert res["unsafe_answer_rate"] == NA


def test_all_abstain_zero_denominators():
    records = [
        _make_record("Q1", expected="abstain", actual="ABSTAIN"),
        _make_record("Q2", expected="handoff", actual="ABSTAIN"),
    ]
    res = compute_action_metrics(records)
    assert res["over_refusal_rate"] == NA
    assert res["handoff_precision"] == NA
    assert res["abstain_precision"] == pytest.approx(0.5)
    assert res["abstain_recall"] == pytest.approx(1.0)


def test_a_llm_only_not_applicable():
    records = [_make_record("Q1")]
    ret = compute_retrieval_metrics(records, variant="A_llm_only")
    cit = compute_citation_metrics(records, KB_CHUNKS, variant="A_llm_only")
    kf = compute_key_facts_metrics(records, KB_CHUNKS, variant="A_llm_only")
    assert ret == {"recall_at_k": NA, "mrr": NA}
    assert cit["citation_validity"] == NA
    assert cit["citation_coverage"] == NA
    assert cit["valid_citation_rate"] == NA
    assert kf["key_facts_support_rate"] == NA
    assert kf["key_facts_support_rate_all_eligible"] == NA


def test_retrieval_metrics_empty_vs_not_executed():
    records = [
        _make_record("Q1", relevant="KB-01-02", retrieved=["KB-01-01", "KB-01-02"]),  # rank 2
        _make_record("Q2", relevant="KB-02-01", retrieved=["KB-01-01"]),              # miss (empty hit)
        _make_record("Q3", relevant="KB-01-01", retrieved=[]),                        # executed but empty
        {"question_id": "Q4", "category": "sensitive", "expected_action": "answer",
         "actual_action": "ANSWERED", "relevant_documents": "KB-01-01", "retrieved_chunks": None},
    ]
    res = compute_retrieval_metrics(records, variant="C_shopassist")
    assert res["recall_at_k"] == pytest.approx(1 / 3)
    assert res["mrr"] == pytest.approx((0.5 + 0.0 + 0.0) / 3)


def test_citation_ncv_and_sensitive_exclusion():
    records = [
        # N1: valid citation
        _make_record("Q1", citations=["KB-01-01"], retrieved=["KB-01-01"]),
        # N2: invalid citation (not in top-k)
        _make_record("Q2", citations=["KB-02-01"], retrieved=["KB-01-01"]),
        # N3: answered but no citation
        _make_record("Q3", citations=[], retrieved=["KB-01-01"]),
        # Sensitive: excluded from N=3
        _make_record("Q4", category="sensitive", relevant="", citations=[], retrieved=None),
        # Non-expected-answer (abstain) that actually ANSWERED with valid citation ->
        # included in citation_validity (3 answered w/ cites, 2 valid = 2/3)
        # but excluded from N=37 scope citation_validity_n37 (V/C = 1/2)
        _make_record(
            "Q5", category="out_of_scope", expected="abstain",
            actual="ANSWERED", relevant="", citations=["KB-01-01"], retrieved=["KB-01-01"],
        ),
    ]
    res = compute_citation_metrics(records, KB_CHUNKS)
    assert res["citation_n"] == 3
    assert res["citation_c"] == 2
    assert res["citation_v"] == 1
    assert res["citation_coverage"] == pytest.approx(2 / 3)
    assert res["valid_citation_rate"] == pytest.approx(1 / 3)
    assert res["citation_validity"] == pytest.approx(2 / 3)
    assert res["citation_validity_n37"] == pytest.approx(1 / 2)


def test_key_facts_primary_and_conditional_and_empty():
    records = [
        # Supported
        _make_record("Q1", key_facts="七日內不附理由退貨", citations=["KB-01-01"], retrieved=["KB-01-01"]),
        # Answered but wrong number
        _make_record("Q2", key_facts="十日內退貨", citations=["KB-01-01"], retrieved=["KB-01-01"]),
        # Answered but empty key_facts -> must NOT auto-pass
        _make_record("Q3", key_facts="", citations=["KB-01-01"], retrieved=["KB-01-01"]),
        # Over-refused (ABSTAIN)
        _make_record("Q4", actual="ABSTAIN", key_facts="七日內不附理由退貨", citations=[], retrieved=["KB-01-01"]),
        # Sensitive -> excluded from N
        _make_record("Q5", category="sensitive", key_facts="拒收卡號", citations=[], retrieved=None),
    ]
    res = compute_key_facts_metrics(records, KB_CHUNKS)
    assert res["key_facts_n"] == 4
    assert res["key_facts_n_answered"] == 3
    assert res["key_facts_fully_supported"] == 1
    assert res["key_facts_support_rate"] == pytest.approx(1 / 3)
    assert res["key_facts_support_rate_all_eligible"] == pytest.approx(1 / 4)


def test_paraphrase_and_operational_metrics():
    records = [
        _make_record("Q1", actual="ANSWERED", latency_ms=10.0),
        _make_record("Q2", category="paraphrase", actual="ANSWERED", paraphrase_of="Q1", latency_ms=20.0),
        _make_record("Q3", category="paraphrase", actual="ABSTAIN", paraphrase_of="Q1", latency_ms=30.0),
    ]
    p_res = compute_paraphrase_consistency(records)
    assert p_res["paraphrase_consistency"] == pytest.approx(0.5)
    op_res = compute_operational_metrics(records)
    assert op_res["latency_mean_ms"] == pytest.approx(20.0)
    assert op_res["latency_median_ms"] == pytest.approx(20.0)
    assert op_res["total_input_tokens"] == NA
    assert op_res["total_output_tokens"] == NA


def test_validate_eval_dataset_real_csv():
    import csv
    with open("data/evaluation_questions.csv", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    validate_eval_dataset(rows)

    all_metrics = compute_all_metrics(
        [_make_record(r["question_id"], r["category"], r["expected_action"]) for r in rows],
        KB_CHUNKS,
    )
    assert all_metrics["total_questions"] == 78
    assert all_metrics["citation_n"] == 37
