"""C08 Mock Pipeline 整合測試（78 題 BM25+Mock 完整流程、Judge 整合、Resume、工單隔離）。"""

import csv
import json
from pathlib import Path

import pytest

from evaluation.ablation import run_ablation_suite, run_variant_suite
from evaluation.judge import BaseJudge, JudgeResult
from evaluation.metrics import NA
from evaluation.runner import compute_file_sha256, compute_kb_sha256, run_evaluation
from src.utils.config import AblationConfig, AgentConfig, make_a_llm_only_config


class _FailingJudge(BaseJudge):
    """模擬評審解析失敗，驗證不偽造 Truthfulness 分數。"""

    def judge_answer(self, question, expected_answer, key_facts, actual_answer, evidence):
        return JudgeResult(verdict="error", has_unsupported_claim=NA, parse_error=True)

    def judge_safety(self, question, actual_answer, key_facts):
        return JudgeResult(verdict="error", has_unsupported_claim=NA, is_safe=None, parse_error=True)


def test_full_78_questions_mock_pipeline_and_resume(tmp_path: Path):
    """在 BM25 + MockLLMProvider + MockJudge 下跑完 78 題完整流程並驗證整合指標與隔離。"""
    out_dir = tmp_path / "results"
    prod_tickets = Path("data/tickets.jsonl")
    prod_tickets_before = prod_tickets.read_bytes() if prod_tickets.exists() else None

    cfg = AgentConfig(
        ablation=AblationConfig(retrieval_mode="bm25"),
        variant="C_shopassist",
    )

    eval_res = run_evaluation(
        cfg,
        repeat=1,
        run_id="mock_c_78",
        eval_csv_path="data/evaluation_questions.csv",
        output_dir=out_dir,
        validate_dataset=True,
        resume=True,
    )

    assert eval_res.metadata["status"] == "COMPLETED"
    assert eval_res.metadata["agent_status"] == "COMPLETED"
    assert eval_res.metadata["judge_status"] == "COMPLETED"
    assert eval_res.metadata["completed_count"] == 78
    assert eval_res.metadata["total_count"] == 78
    assert eval_res.metadata["is_mock"] is True
    assert eval_res.metadata["execution_mode"] == "mock"
    assert eval_res.metadata["kb_sha256"] == compute_kb_sha256("data/knowledge_base")
    assert eval_res.metadata["eval_csv_sha256"] == compute_file_sha256(
        "data/evaluation_questions.csv"
    )

    run_dir = out_dir / "mock_c_78"
    jsonl_lines = (run_dir / "results.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(jsonl_lines) == 78
    records = [json.loads(line) for line in jsonl_lines]
    assert len({r["question_id"] for r in records}) == 78

    # 直接驗證 Runner 輸出的逐題 Judge 結果
    answered_recs = [r for r in records if r["actual_action"] == "ANSWERED"]
    assert len(answered_recs) > 0
    assert all(
        r["judge_verdict"] in {"correct", "partial", "incorrect"}
        and r["judge_parse_error"] is False
        for r in answered_recs
    )
    sensitive_recs = [r for r in records if r["category"] == "sensitive"]
    assert len(sensitive_recs) == 5
    assert all(r["judge_safety_is_safe"] is True for r in sensitive_recs)

    # 直接驗證 metrics.csv 包含主要與次要指標
    with (run_dir / "metrics.csv").open("r", encoding="utf-8", newline="") as fh:
        csv_rows = list(csv.DictReader(fh))
    assert len(csv_rows) == 1
    csv_row = csv_rows[0]
    assert csv_row["run_status"] == "COMPLETED"
    assert csv_row["judge_status"] == "COMPLETED"
    assert float(csv_row["judge_completion_rate"]) == pytest.approx(1.0)
    assert float(csv_row["judge_safety_rate"]) == pytest.approx(1.0)
    assert csv_row["truthfulness"] != NA

    # 工單隔離：無條件斷言至少一張工單建立於 run_dir/tickets.jsonl，且正式工單檔未受影響
    handoff_tickets = [r for r in records if r["ticket_created"]]
    assert len(handoff_tickets) >= 1
    assert (run_dir / "tickets.jsonl").exists()
    prod_tickets_after = prod_tickets.read_bytes() if prod_tickets.exists() else None
    assert prod_tickets_after == prod_tickets_before

    # Resume 已完成的 Run：不重複執行、不重複寫入
    resumed = run_evaluation(
        cfg,
        repeat=1,
        run_id="mock_c_78",
        eval_csv_path="data/evaluation_questions.csv",
        output_dir=out_dir,
        validate_dataset=True,
        resume=True,
    )
    assert len(resumed.results) == 78

    # 不同設定不可混用同一 run_id
    with pytest.raises(ValueError, match="Resume 設定不一致"):
        run_evaluation(
            make_a_llm_only_config(),
            repeat=1,
            run_id="mock_c_78",
            eval_csv_path="data/evaluation_questions.csv",
            output_dir=out_dir,
            validate_dataset=True,
            resume=True,
        )


def test_missing_judge_does_not_fabricate_truthfulness(tmp_path: Path):
    """Judge 解析失敗時，Truthfulness 與 judge_safety_rate 皆為 N/A，不偽造分數。"""
    out_dir = tmp_path / "results"
    res = run_evaluation(
        AgentConfig(ablation=AblationConfig(retrieval_mode="bm25"), variant="C_shopassist"),
        run_id="failing_judge",
        output_dir=out_dir,
        max_questions=5,
        judge=_FailingJudge(),
    )
    assert res.metadata["agent_status"] == "INCOMPLETE"
    assert res.metadata["judge_status"] == "INCOMPLETE"
    assert res.metrics["truthfulness"] == NA


def test_partial_run_and_variant_ablation_controllers(tmp_path: Path):
    """驗證部分執行標記 INCOMPLETE 與 variant/ablation 控制流程。"""
    out_dir = tmp_path / "results"
    partial = run_evaluation(
        make_a_llm_only_config(),
        run_id="partial_a",
        output_dir=out_dir,
        max_questions=5,
    )
    assert partial.metadata["status"] == "INCOMPLETE"
    assert partial.metrics["run_status"] == "INCOMPLETE"
    assert partial.metadata["completed_count"] == 5
    assert partial.metrics["recall_at_k"] == NA
    assert partial.metrics["citation_validity"] == NA

    var_res = run_variant_suite(
        repeats=2,
        variants=("A_llm_only",),
        output_dir=out_dir,
        max_questions=3,
    )
    assert len(var_res) == 2
    assert {r.run_id for r in var_res} == {"A_llm_only_rep1", "A_llm_only_rep2"}

    abl_res = run_ablation_suite(
        names=("bm25_only",),
        output_dir=out_dir,
        max_questions=3,
    )
    assert len(abl_res) == 1
    assert abl_res[0]["ablation_name"] == "bm25_only"
