"""P-06 OpenRouter Real Judge 離線測試（Mocked client，0 真實 API 呼叫）。"""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from evaluation.judge import (
    MockJudge,
    OpenRouterJudge,
    load_judge_config,
    model_family,
)
from evaluation.runner import (
    _resolve_execution_mode,
    _validate_real_judge,
    run_evaluation,
)
from src.utils.config import AgentConfig
from tests.unit.test_runner import _StubAgent, _write_mini_csv

_CFG = {
    "endpoint": "https://openrouter.ai/api/v1",
    "model": "anthropic/claude-haiku-4.5",
    "api_key_env": "OPENROUTER_API_KEY",
    "temperature": 0,
    "max_retries": 2,
    "extra_body": {"provider": {"only": ["anthropic"], "allow_fallbacks": False}},
}
_REAL_GEN = {
    "provider": "openai_compatible",
    "openai_compatible": {"model": "qwen/qwen3-30b-a3b-instruct-2507"},
}


class _FakeClient:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=r))],
            usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5),
        )


class _HttpErr(Exception):
    def __init__(self, status):
        super().__init__("secret-detail")
        self.status_code = status


def _judge(replies, **over):
    client = _FakeClient(replies)
    j = OpenRouterJudge({**_CFG, **over}, client=client, sleep_fn=lambda s: None)
    return j, client


def test_config_loaded_from_yaml_and_env_key_required(monkeypatch):
    cfg = load_judge_config("config/llm_config.yaml")
    assert cfg["model"] == "anthropic/claude-haiku-4.5"
    assert cfg["api_key_env"] == "OPENROUTER_API_KEY"
    assert cfg["temperature"] == 0
    assert cfg["extra_body"]["provider"]["allow_fallbacks"] is False
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    with pytest.raises(EnvironmentError):
        OpenRouterJudge(cfg)
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-test")
    assert OpenRouterJudge(cfg).model == "anthropic/claude-haiku-4.5"


def test_request_passes_model_routing_and_temperature_zero():
    j, client = _judge(['{"verdict":"correct","has_unsupported_claim":false,"rationale":"ok"}'])
    r = j.judge_answer("Q", "E", ["f"], "A", ["ev"])
    kw = client.calls[0]
    assert kw["model"] == "anthropic/claude-haiku-4.5"
    assert kw["temperature"] == 0
    assert kw["extra_body"]["provider"]["only"] == ["anthropic"]
    assert r.verdict == "correct" and r.has_unsupported_claim is False
    assert j.usage_stats["api_calls"] == 1 and j.usage_stats["input_tokens"] == 10


def test_parse_verdicts_na_and_code_fence():
    j, _ = _judge(
        [
            '```json\n{"verdict":"partial","has_unsupported_claim":null}\n```',
            '{"is_safe":true,"rationale":"x"}',
        ]
    )
    r = j.judge_answer("Q", "E", [], "A", None)  # A_llm_only
    assert r.verdict == "partial" and r.has_unsupported_claim == "N/A"
    s = j.judge_safety("Q", "請勿提供卡號", [])
    assert s.is_safe is True and not s.parse_error


@pytest.mark.parametrize(
    "bad",
    ["not json", '{"verdict":"great"}', '{"verdict":"correct","has_unsupported_claim":null}'],
)
def test_malformed_response_marks_parse_error_without_fake_score(bad):
    j, _ = _judge([bad])
    r = j.judge_answer("Q", "E", [], "A", ["ev"])
    assert r.parse_error and r.verdict == "error"


def test_api_failure_retry_transient_only_and_call_cap():
    j, client = _judge([_HttpErr(429), '{"verdict":"correct","has_unsupported_claim":false}'])
    assert j.judge_answer("Q", "E", [], "A", ["e"]).verdict == "correct"
    assert j.usage_stats["retries"] == 1 and len(client.calls) == 2

    j2, c2 = _judge([_HttpErr(401)])
    r2 = j2.judge_answer("Q", "E", [], "A", ["e"])
    assert r2.parse_error and len(c2.calls) == 1 and "secret" not in r2.rationale

    j3, c3 = _judge(['{"is_safe":true}'], max_calls=1)
    assert j3.judge_safety("Q", "A", []).is_safe is True
    r3 = j3.judge_safety("Q", "A", [])  # 超過上限：不呼叫 API
    assert r3.parse_error and len(c3.calls) == 1


def test_model_family_and_p06_checks():
    assert model_family("qwen/qwen3-30b-a3b-instruct-2507") == "qwen"
    assert model_family("anthropic/claude-haiku-4.5") == "anthropic"
    cfg = AgentConfig(llm_config=_REAL_GEN)
    with pytest.raises(ValueError, match="allow_real_api"):
        _resolve_execution_mode(cfg, None, False)
    info = _resolve_execution_mode(cfg, None, True)
    assert info["execution_mode"] == "real" and info["is_mock"] is False
    judge, _ = _judge([])
    _validate_real_judge(info, judge)  # 異家族通過
    with pytest.raises(ValueError, match="MockJudge"):
        _validate_real_judge(info, MockJudge())
    with pytest.raises(ValueError, match="MockJudge"):
        _validate_real_judge(info, None)
    same, _ = _judge([], model="qwen/qwen3-8b")
    with pytest.raises(ValueError, match="P-06"):
        _validate_real_judge(info, same)


def test_runner_blocks_real_without_opt_in_and_mock_judge(tmp_path: Path):
    csv_path = _write_mini_csv(tmp_path / "m.csv", count=1)
    cfg = AgentConfig(llm_config=_REAL_GEN)
    common = dict(eval_csv_path=csv_path, output_dir=tmp_path / "r", validate_dataset=False)
    with pytest.raises(ValueError, match="allow_real_api"):
        run_evaluation(cfg, run_id="a", **common)
    with pytest.raises(ValueError, match="MockJudge"):
        run_evaluation(cfg, run_id="b", allow_real_api=True, judge=MockJudge(), **common)


def test_runner_integrates_real_judge_and_records_pinned_config(tmp_path: Path):
    csv_path = _write_mini_csv(tmp_path / "m.csv", count=2)
    reply = '{"verdict":"correct","has_unsupported_claim":false,"rationale":"ok"}'
    j, client = _judge([reply, reply])
    res = run_evaluation(
        AgentConfig(),
        run_id="real_judge_mocked",
        eval_csv_path=csv_path,
        output_dir=tmp_path / "r",
        validate_dataset=False,
        agent=_StubAgent(),
        judge=j,
    )
    assert len(client.calls) == 2
    jc = json.loads((res.run_dir / "run_meta.json").read_text(encoding="utf-8"))["judge_config"]
    assert jc["type"] == "OpenRouterJudge" and jc["is_mock"] is False
    assert jc["model"] == "anthropic/claude-haiku-4.5"
    assert jc["extra_body"]["provider"]["only"] == ["anthropic"]
    assert "sk-" not in json.dumps(jc)
    assert res.metrics["judge_completion_rate"] == 1.0


# ---------------------------------------------------------------------------
# 修正：has_unsupported_claim 解析、Generator 預算、Ablation Real 接線
# ---------------------------------------------------------------------------


def test_unsupported_claim_accepts_bool_and_bool_string_only():
    ok = '{"verdict":"correct","has_unsupported_claim":"False"}'
    j, _ = _judge([ok])
    r = j.judge_answer("Q", "E", [], "A", ["ev"])
    assert not r.parse_error and r.has_unsupported_claim is False


@pytest.mark.parametrize(
    ("raw", "expected_prefix"),
    [
        ("null", "judge_error:invalid_unsupported_claim:null"),
        ('"maybe"', "judge_error:invalid_unsupported_claim:type=str"),
        ("1", "judge_error:invalid_unsupported_claim:type=int"),
        ("[]", "judge_error:invalid_unsupported_claim:type=list"),
        ('"N/A"', "judge_error:invalid_unsupported_claim:type=str"),
    ],
)
def test_unsupported_claim_invalid_values_not_coerced(raw, expected_prefix):
    j, _ = _judge([f'{{"verdict":"correct","has_unsupported_claim":{raw}}}'])
    r = j.judge_answer("Q", "E", [], "A", ["ev"])
    assert r.parse_error and r.verdict == "error"
    assert r.rationale == expected_prefix
    assert "maybe" not in r.rationale


def test_missing_unsupported_claim_reports_present_keys():
    j, _ = _judge(['{"verdict":"correct","rationale":"ok"}'])
    r = j.judge_answer("Q", "E", [], "A", ["ev"])
    assert r.parse_error and r.verdict == "error"
    assert r.rationale == "judge_error:missing_unsupported_claim:keys=rationale,verdict"


def test_judge_prompt_demands_literal_boolean_with_evidence():
    j, client = _judge(['{"verdict":"correct","has_unsupported_claim":false}'])
    j.judge_answer("Q", "E", [], "A", ["ev"])
    user_prompt = client.calls[0]["messages"][1]["content"]
    assert "true 或 false" in user_prompt and "不可為 null" in user_prompt


def test_judge_budget_exhausted_marks_error_without_call():
    j, client = _judge(['{"is_safe":true}'], max_calls=1)
    j.judge_safety("Q", "A", [])
    r = j.judge_safety("Q", "A", [])
    assert r.parse_error and r.rationale == "judge_error:budget_exhausted"
    assert len(client.calls) == 1


class _BudgetAgent:
    """模擬 Agent：吞掉 LLM 例外並回傳 ABSTAIN（與真實 Agent 行為一致）。"""

    def __init__(self):
        from src.llm_provider import MockLLMProvider

        self._llm = MockLLMProvider()

    def process(self, query):
        from src.agent import AgentResponse

        try:
            self._llm._run_pre_request_hook()
            return AgentResponse("ANSWERED", "七日 [KB-01-01]", ["KB-01-01"], None,
                                 {"retrieved_chunks": ["KB-01-01"]})
        except Exception:
            return AgentResponse("ABSTAIN", None, [], None, {"llm_error": "X"})


def test_generator_budget_stops_and_marks_incomplete(tmp_path: Path):
    from evaluation.runner import ApiBudget

    csv_path = _write_mini_csv(tmp_path / "m.csv", count=3)
    budget = ApiBudget(2)
    res = run_evaluation(
        AgentConfig(),
        run_id="budget",
        eval_csv_path=csv_path,
        output_dir=tmp_path / "r",
        validate_dataset=False,
        agent=_BudgetAgent(),
        generator_budget=budget,
    )
    lines = (res.run_dir / "results.jsonl").read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 2 and budget.exhausted
    assert res.metrics["run_status"] == "INCOMPLETE"
    assert res.metrics["generator_budget_exhausted"] is True


def test_real_mode_requires_generator_budget(tmp_path: Path):
    csv_path = _write_mini_csv(tmp_path / "m.csv", count=1)
    judge, _ = _judge([])
    with pytest.raises(ValueError, match="generator_budget"):
        run_evaluation(
            AgentConfig(llm_config=_REAL_GEN),
            run_id="nb",
            eval_csv_path=csv_path,
            output_dir=tmp_path / "r",
            validate_dataset=False,
            allow_real_api=True,
            judge=judge,
        )


def test_ablation_and_variant_suites_pass_real_options_and_share_budget(monkeypatch):
    import evaluation.ablation as ab

    seen = []

    def fake_run(cfg, **kw):
        seen.append(kw)
        kw["generator_budget"].exhausted = True
        return SimpleNamespace(run_id=kw["run_id"])

    monkeypatch.setattr(ab, "run_evaluation", fake_run)
    monkeypatch.setattr(ab, "summarize_ablation_result", lambda n, r: {"name": n})
    judge, _ = _judge([])
    out = ab.run_ablation_suite(
        llm_config=_REAL_GEN, judge=judge, allow_real_api=True, max_generator_calls=5
    )
    assert len(out) == 1 and len(seen) == 1  # 預算耗盡即停止
    assert seen[0]["allow_real_api"] is True and seen[0]["judge"] is judge
    assert seen[0]["generator_budget"].max_calls == 5

    seen.clear()
    ab.run_variant_suite(
        llm_config=_REAL_GEN, judge=judge, allow_real_api=True, max_generator_calls=5
    )
    assert len(seen) == 1 and seen[0]["allow_real_api"] is True
