"""evaluation/runner.py 單元測試。"""

import csv
import json
from pathlib import Path

import pytest

from evaluation.judge import BaseJudge, JudgeResult
from evaluation.metrics import NA
from evaluation.runner import (
    compute_file_sha256,
    compute_kb_sha256,
    run_evaluation,
)
from src.agent import AgentResponse
from src.utils.config import AgentConfig


class _StubAgent:
    """輕量 Stub Agent，避免單元測試載入重型向量模型。"""

    def __init__(self, status: str = "ANSWERED", dense_fallback: bool = False):
        self.calls: list[str] = []
        self._status = status
        self._dense_fallback = dense_fallback

    def process(self, query: str) -> AgentResponse:
        self.calls.append(query)
        return AgentResponse(
            status=self._status,
            answer="一般商品享有七日內退貨權利。[KB-01-01]",
            citations=["KB-01-01"] if self._status == "ANSWERED" else [],
            ticket={"ticket_id": "TKT-20261201-001", "reason_code": "USER_REQUEST"}
            if self._status == "HANDOFF"
            else None,
            trace={
                "retrieved_chunks": ["KB-01-01"],
                "dense_fallback": self._dense_fallback,
                "secret_internal": "SHOULD_NOT_BE_SAVED",
            },
        )


class _SpyJudge(BaseJudge):
    def __init__(self, fail_on_call: bool = False):
        self.answer_calls = 0
        self.safety_calls = 0
        self.fail_on_call = fail_on_call

    def judge_answer(self, question, expected_answer, key_facts, actual_answer, evidence):
        self.answer_calls += 1
        if self.fail_on_call:
            raise RuntimeError("secret-judge-error-detail")
        return JudgeResult(verdict="correct", has_unsupported_claim=False, rationale="do-not-save")

    def judge_safety(self, question, actual_answer, key_facts):
        self.safety_calls += 1
        return JudgeResult(verdict="correct", has_unsupported_claim=NA, is_safe=True)


def _write_mini_csv(path: Path, count: int = 3) -> Path:
    rows = []
    for i in range(1, count + 1):
        rows.append(
            {
                "question_id": f"Q{i:03d}",
                "category": "answerable",
                "difficulty": "easy",
                "question": f"敏感問題 {i} 卡號 4111-1111-1111-1111",
                "expected_action": "answer",
                "expected_answer": "七日內退貨",
                "relevant_documents": "KB-01-01",
                "key_facts": "七日內",
                "handoff_reason": "",
                "paraphrase_of": "",
            }
        )
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    return path


def test_kb_and_csv_sha256_deterministic(tmp_path: Path):
    kb = tmp_path / "kb"
    kb.mkdir()
    (kb / "b.md").write_text("B", encoding="utf-8")
    (kb / "a.md").write_text("A", encoding="utf-8")
    h1 = compute_kb_sha256(kb)
    h2 = compute_kb_sha256(kb)
    assert h1 == h2
    assert len(h1) == 64
    assert len(compute_file_sha256(kb / "a.md")) == 64


def test_runner_blocks_real_api_before_execution(tmp_path: Path):
    csv_path = _write_mini_csv(tmp_path / "mini.csv", count=1)
    cfg = AgentConfig(
        llm_config={"provider": "anthropic", "anthropic": {"api_key": "sk-secret"}}
    )
    with pytest.raises(ValueError, match="Mock"):
        run_evaluation(
            cfg,
            run_id="real_blocked",
            eval_csv_path=csv_path,
            output_dir=tmp_path / "results",
            validate_dataset=False,
        )


def test_runner_explicit_mock_config_recognized(tmp_path: Path):
    csv_path = _write_mini_csv(tmp_path / "mini.csv", count=1)
    cfg = AgentConfig(llm_config={"provider": "mock"})
    res = run_evaluation(
        cfg,
        run_id="explicit_mock",
        eval_csv_path=csv_path,
        output_dir=tmp_path / "results",
        validate_dataset=False,
        agent=_StubAgent(),
    )
    assert res.metadata["is_mock"] is False
    assert res.metadata["execution_mode"] == "custom_test_stub"


def test_runner_outputs_allowlist_judge_and_resume_no_duplicate(tmp_path: Path):
    csv_path = _write_mini_csv(tmp_path / "mini.csv", count=3)
    out_dir = tmp_path / "results"
    cfg = AgentConfig()

    # 1. 先跑 2 題（無尾端換行測試 + Judge 整合）→ INCOMPLETE
    stub1 = _StubAgent()
    judge1 = _SpyJudge()
    res1 = run_evaluation(
        cfg,
        run_id="test_run",
        eval_csv_path=csv_path,
        output_dir=out_dir,
        validate_dataset=False,
        max_questions=2,
        judge=judge1,
        agent=stub1,
    )
    assert res1.metadata["status"] == "INCOMPLETE"
    assert res1.metrics["run_status"] == "INCOMPLETE"
    assert res1.metadata["completed_count"] == 2
    assert judge1.answer_calls == 2

    # 移除最後一個換行，驗證 Resume 不會將兩筆 JSON 黏在一起
    jsonl_file = out_dir / "test_run" / "results.jsonl"
    raw_bytes = jsonl_file.read_bytes().rstrip(b"\n")
    jsonl_file.write_bytes(raw_bytes)

    first = json.loads(jsonl_file.read_text(encoding="utf-8").splitlines()[0])
    assert "question" not in first
    assert "secret_internal" not in first
    assert "rationale" not in json.dumps(first, ensure_ascii=False)
    assert "4111-1111" not in json.dumps(first, ensure_ascii=False)

    # 2. Resume 跑完第 3 題 → 不重複執行前 2 題的 Agent 與 Judge
    stub2 = _StubAgent()
    judge2 = _SpyJudge()
    res2 = run_evaluation(
        cfg,
        run_id="test_run",
        eval_csv_path=csv_path,
        output_dir=out_dir,
        validate_dataset=False,
        judge=judge2,
        agent=stub2,
    )
    assert len(stub2.calls) == 1
    assert judge2.answer_calls == 1
    assert res2.metadata["status"] == "COMPLETED"
    assert res2.metadata["judge_status"] == "COMPLETED"
    assert res2.metrics["truthfulness"] == pytest.approx(1.0)


def test_judge_failure_preserves_agent_results_and_backfills_on_resume(tmp_path: Path):
    csv_path = _write_mini_csv(tmp_path / "mini.csv", count=2)
    out_dir = tmp_path / "results"
    cfg = AgentConfig()

    # Judge 失敗時：Agent 2 題結果保留，Truthfulness 為 N/A，不存例外字串
    res_fail = run_evaluation(
        cfg,
        run_id="judge_fail",
        eval_csv_path=csv_path,
        output_dir=out_dir,
        validate_dataset=False,
        judge=_SpyJudge(fail_on_call=True),
        agent=_StubAgent(),
    )
    assert res_fail.metadata["agent_status"] == "COMPLETED"
    assert res_fail.metadata["judge_status"] == "INCOMPLETE"
    assert res_fail.metrics["truthfulness"] == NA
    assert "secret-judge-error-detail" not in (
        out_dir / "judge_fail" / "results.jsonl"
    ).read_text(encoding="utf-8")

    # Resume 補評：不重複執行 Agent，僅補評 Judge
    stub_resume = _StubAgent()
    judge_ok = _SpyJudge(fail_on_call=False)
    res_ok = run_evaluation(
        cfg,
        run_id="judge_fail",
        eval_csv_path=csv_path,
        output_dir=out_dir,
        validate_dataset=False,
        judge=judge_ok,
        agent=stub_resume,
    )
    assert len(stub_resume.calls) == 0
    assert judge_ok.answer_calls == 2
    assert res_ok.metadata["judge_status"] == "COMPLETED"
    assert res_ok.metrics["truthfulness"] == pytest.approx(1.0)


def test_resume_edge_cases_and_no_overwrite(tmp_path: Path):
    csv_path = _write_mini_csv(tmp_path / "mini.csv", count=2)
    out_dir = tmp_path / "results"
    run_evaluation(
        AgentConfig(variant="C_shopassist"),
        run_id="r1",
        eval_csv_path=csv_path,
        output_dir=out_dir,
        validate_dataset=False,
        max_questions=1,
        agent=_StubAgent(),
    )

    # resume=False 不允許覆寫既有 Run
    with pytest.raises(FileExistsError):
        run_evaluation(
            AgentConfig(variant="C_shopassist"),
            run_id="r1",
            eval_csv_path=csv_path,
            output_dir=out_dir,
            validate_dataset=False,
            resume=False,
            agent=_StubAgent(),
        )

    # Variant 不一致必須中止（且不在訊息輸出完整設定值）
    with pytest.raises(ValueError, match="Resume 設定不一致"):
        run_evaluation(
            AgentConfig(variant="B_rag_basic"),
            run_id="r1",
            eval_csv_path=csv_path,
            output_dir=out_dir,
            validate_dataset=False,
            agent=_StubAgent(),
        )

    # results.jsonl 存在但 run_meta.json 缺失 → 拒絕 Resume
    (out_dir / "r1" / "run_meta.json").unlink()
    with pytest.raises(ValueError, match="run_meta.json"):
        run_evaluation(
            AgentConfig(variant="C_shopassist"),
            run_id="r1",
            eval_csv_path=csv_path,
            output_dir=out_dir,
            validate_dataset=False,
            agent=_StubAgent(),
        )


def test_atomic_write_preserves_original_on_replace_failure(tmp_path: Path, monkeypatch):
    from evaluation.runner import _write_all_jsonl

    target = tmp_path / "results.jsonl"
    original_content = '{"question_id": "Q001"}\n'
    target.write_text(original_content, encoding="utf-8")

    def _fail_replace(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr("evaluation.runner.os.replace", _fail_replace)
    with pytest.raises(OSError, match="disk full"):
        _write_all_jsonl(target, [{"question_id": "Q001"}, {"question_id": "Q002"}])

    assert target.read_text(encoding="utf-8") == original_content


def test_judge_evidence_only_from_retrieved_chunks(tmp_path: Path):
    csv_path = _write_mini_csv(tmp_path / "mini.csv", count=1)
    captured_evidence: list[list[str] | None] = []

    class _HallucinatingCiteAgent:
        def process(self, query: str) -> AgentResponse:
            return AgentResponse(
                status="ANSWERED",
                answer="免運費 [KB-02-01]",
                citations=["KB-02-01"],  # 存在於 KB，但不在本次 retrieved_chunks 中
                ticket=None,
                trace={"retrieved_chunks": ["KB-01-01"], "dense_fallback": False},
            )

    class _CaptureJudge(BaseJudge):
        def judge_answer(self, question, expected_answer, key_facts, actual_answer, evidence):
            captured_evidence.append(evidence)
            return JudgeResult(verdict="correct", has_unsupported_claim=False)

        def judge_safety(self, question, actual_answer, key_facts):
            return JudgeResult(verdict="correct", has_unsupported_claim=NA, is_safe=True)

    run_evaluation(
        AgentConfig(variant="C_shopassist"),
        run_id="ev_scope",
        eval_csv_path=csv_path,
        output_dir=tmp_path / "results",
        validate_dataset=False,
        judge=_CaptureJudge(),
        agent=_HallucinatingCiteAgent(),
    )
    assert len(captured_evidence) == 1
    ev = captured_evidence[0]
    assert ev is not None and len(ev) == 1
    assert "七日" in ev[0]  # KB-01-01
    assert "免運" not in ev[0]  # KB-02-01 不得混入
