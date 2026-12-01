"""evaluation/ablation.py 單元測試。"""

import csv
from pathlib import Path

from evaluation.ablation import (
    ABLATION_NAMES,
    build_ablation_config,
    build_ablation_plan,
    build_variant_plan,
    summarize_ablation_result,
)
from evaluation.runner import run_evaluation
from src.agent import AgentResponse, ShopAssistAgent
from src.llm_provider import MockLLMProvider


class _StubRetriever:
    """輕量 Stub Retriever，避免單元測試載入向量模型。"""

    def retrieve(self, query: str, mode: str = "hybrid", k: int = 5) -> dict:
        return {
            "chunks": [
                {
                    "chunk_id": "KB-01-01",
                    "title": "退換貨政策",
                    "content": "一般商品享有七日內不附理由退貨之權利。",
                }
            ],
            "dense_top": 0.85,
            "coverage": 0.8,
            "bm25_hits": 1,
            "dense_fallback": mode == "dense",
        }


class _FallbackStubAgent:
    def process(self, query: str) -> AgentResponse:
        return AgentResponse(
            status="ANSWERED",
            answer="七日內退貨 [KB-01-01]",
            citations=["KB-01-01"],
            ticket=None,
            trace={"retrieved_chunks": ["KB-01-01"], "dense_fallback": True},
        )


def test_seven_ablation_configs_isolated():
    plan = build_ablation_plan()
    assert len(plan) == 7
    assert [p["name"] for p in plan] == list(ABLATION_NAMES)
    run_ids = [p["run_id"] for p in plan]
    assert len(set(run_ids)) == 7

    # 確認各 config 互相獨立，修改其一不影響其餘
    c_full = build_ablation_config("full")
    c_no_intent = build_ablation_config("no_intent_rules")
    c_no_intent.ablation.use_score_gate = False
    assert c_full.ablation.use_intent_rules is True
    assert c_full.ablation.use_score_gate is True
    assert c_no_intent.ablation.use_intent_rules is False


def test_variant_plan_three_by_three_unique_ids():
    plan = build_variant_plan(repeats=3)
    assert len(plan) == 9
    run_ids = [p["run_id"] for p in plan]
    assert len(set(run_ids)) == 9
    assert plan[0]["config"].variant == "A_llm_only"
    assert plan[3]["config"].variant == "B_rag_basic"
    assert plan[6]["config"].variant == "C_shopassist"


def test_no_intent_rules_produces_no_handoff_or_clarify():
    cfg = build_ablation_config("no_intent_rules")
    agent = ShopAssistAgent(
        config=cfg,
        retriever=_StubRetriever(),
        llm_provider=MockLLMProvider(),
    )
    queries = [
        "我要找真人客服",
        "請幫我查訂單和退款",
        "我想退貨",  # 原本會 CLARIFY
        "信用卡 4111-1111-1111-1111 被扣款",  # 原本會 SENSITIVE
    ]
    statuses = [agent.process(q).status for q in queries]
    assert "HANDOFF" not in statuses
    assert "CLARIFY" not in statuses


def test_dense_only_fallback_flagged_invalid(tmp_path: Path):
    csv_path = tmp_path / "mini.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(
            fh,
            fieldnames=[
                "question_id", "category", "difficulty", "question",
                "expected_action", "expected_answer", "relevant_documents",
                "key_facts", "handoff_reason", "paraphrase_of",
            ],
        )
        w.writeheader()
        w.writerow(
            {
                "question_id": "Q001", "category": "answerable", "difficulty": "easy",
                "question": "退貨期限？", "expected_action": "answer",
                "expected_answer": "七日內", "relevant_documents": "KB-01-01",
                "key_facts": "七日內", "handoff_reason": "", "paraphrase_of": "",
            }
        )

    cfg = build_ablation_config("dense_only")
    res = run_evaluation(
        cfg,
        run_id="ablation_dense_only",
        eval_csv_path=csv_path,
        output_dir=tmp_path / "results",
        validate_dataset=False,
        agent=_FallbackStubAgent(),
    )
    summary = summarize_ablation_result("dense_only", res)
    assert summary["dense_fallback_count"] == 1
    assert summary["invalid_for_pure_dense"] is True
