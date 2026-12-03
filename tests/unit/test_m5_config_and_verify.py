"""M5 Phase 1 & Phase 3 離線單元測試：模式切換、設定驗證與 ANSWER_META 驗證腳本。"""

from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from scripts.verify_generator_meta import (
    DEFAULT_SYNTHETIC_CASES,
    CallCapExceededError,
    load_dev_cases,
    validate_answer_meta_schema,
    verify_generator_meta,
    verify_pipeline_meta,
)
from src.llm_provider import MockLLMProvider, OpenAICompatibleProvider
from src.utils.config import (
    describe_llm_config,
    get_llm_mode,
    load_validated_llm_config,
)


class TestM5ModeAndConfig:
    def test_default_mode_is_mock(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("SHOPASSIST_LLM_MODE", None)
            assert get_llm_mode() == "mock"
            assert load_validated_llm_config() is None
            assert describe_llm_config(None) == ("mock", "mock", "MockLLMProvider")

    def test_invalid_mode_raises(self):
        with patch.dict(os.environ, {"SHOPASSIST_LLM_MODE": "production"}):
            with pytest.raises(ValueError, match="SHOPASSIST_LLM_MODE"):
                get_llm_mode()

    def test_real_mode_rejects_mock_provider(self, tmp_path: Path):
        cfg_path = tmp_path / "llm_config.yaml"
        cfg_path.write_text('provider: "mock"\n', encoding="utf-8")
        with patch.dict(os.environ, {"SHOPASSIST_LLM_MODE": "real"}):
            with pytest.raises(ValueError, match="mock"):
                load_validated_llm_config(cfg_path)

    def test_real_mode_missing_file_fails_fast(self, tmp_path: Path):
        missing = tmp_path / "missing.yaml"
        with patch.dict(os.environ, {"SHOPASSIST_LLM_MODE": "real"}):
            with pytest.raises(FileNotFoundError):
                load_validated_llm_config(missing)

    def test_real_mode_missing_api_key_fails_without_leaking(self, tmp_path: Path):
        cfg_path = tmp_path / "llm_config.yaml"
        cfg_path.write_text(
            'provider: "openai_compatible"\n'
            "openai_compatible:\n"
            '  endpoint: "https://example.invalid/v1"\n'
            '  model: "qwen-test"\n',
            encoding="utf-8",
        )
        with patch.dict(os.environ, {"SHOPASSIST_LLM_MODE": "real"}, clear=False):
            os.environ.pop("OPENAI_API_KEY", None)
            with pytest.raises(EnvironmentError, match="OPENAI_API_KEY"):
                load_validated_llm_config(cfg_path)

    def test_real_mode_conflicting_top_and_sub_model_raises(self, tmp_path: Path):
        cfg_path = tmp_path / "llm_config.yaml"
        cfg_path.write_text(
            'provider: "openai_compatible"\n'
            'model: "top-model"\n'
            "openai_compatible:\n"
            '  endpoint: "https://example.invalid/v1"\n'
            '  model: "sub-model"\n',
            encoding="utf-8",
        )
        with patch.dict(
            os.environ,
            {"SHOPASSIST_LLM_MODE": "real", "OPENAI_API_KEY": "sk-secret-value"},
        ):
            with pytest.raises(ValueError, match="不一致") as exc_info:
                load_validated_llm_config(cfg_path)
            assert "sk-secret-value" not in str(exc_info.value)

    def test_real_mode_valid_config_normalizes_model(self, tmp_path: Path):
        cfg_path = tmp_path / "llm_config.yaml"
        cfg_path.write_text(
            'provider: "openai_compatible"\n'
            'model: "qwen-72b"\n'
            "openai_compatible:\n"
            '  endpoint: "https://example.invalid/v1"\n'
            '  model: ""\n',
            encoding="utf-8",
        )
        with patch.dict(
            os.environ,
            {"SHOPASSIST_LLM_MODE": "real", "OPENAI_API_KEY": "sk-secret-value"},
        ):
            cfg = load_validated_llm_config(cfg_path)
        assert cfg is not None
        assert cfg["openai_compatible"]["model"] == "qwen-72b"
        assert describe_llm_config(cfg) == ("real", "openai_compatible", "qwen-72b")


class TestVerifyGeneratorMetaOffline:
    def test_rejects_evaluation_questions_csv(self):
        with pytest.raises(ValueError, match="evaluation_questions.csv"):
            load_dev_cases("data/evaluation_questions.csv")

    def test_loads_dev_questions_csv(self):
        cases = load_dev_cases("data/dev_questions.csv", limit=5)
        assert len(cases) == 5

    def test_blocks_real_provider_by_default(self):
        real_provider = OpenAICompatibleProvider(
            {"endpoint": "https://example.invalid/v1", "model": "test-model"}
        )
        with pytest.raises(ValueError, match="allow_real_api"):
            verify_generator_meta(DEFAULT_SYNTHETIC_CASES, provider=real_provider)

    def test_mock_synthetic_metrics_and_denominator_separation(self):
        report = verify_generator_meta(DEFAULT_SYNTHETIC_CASES, provider=MockLLMProvider())
        assert report["is_mock"] is True
        assert report["total_samples"] == 3
        assert report["skipped_non_meta_count"] == 1
        assert report["logical_requests"] == 2
        assert report["api_success_count"] == 2
        assert report["api_success_rate"] == 1.0
        assert report["parse_rate"] == 1.0
        assert report["end_to_end_success_rate"] == 1.0
        assert report["p08_target_met"] == "N/A (offline)"

    def test_zero_denominator_returns_na(self):
        cases = [{"id": "S1", "query": "卡號 4111", "needs_answer_meta": False}]
        report = verify_generator_meta(cases, provider=MockLLMProvider())
        assert report["logical_requests"] == 0
        assert report["api_success_rate"] == "N/A"
        assert report["parse_rate"] == "N/A"
        assert report["end_to_end_success_rate"] == "N/A"

    def test_separates_api_failure_and_post_retry_parse(self):
        real_provider = OpenAICompatibleProvider(
            {"endpoint": "https://example.invalid/v1", "model": "test-model", "max_retries": 1}
        )
        ok_first = MagicMock()
        ok_first.choices[0].message.content = (
            '回答 [KB-01-01]\n<<ANSWER_META>>\n{"can_answer": true, "citations": ["KB-01-01"], "missing_info": []}'
        )
        ok_first.usage = MagicMock(prompt_tokens=10, completion_tokens=5)

        bad_json = MagicMock()
        bad_json.choices[0].message.content = "無格式輸出"
        bad_json.usage = MagicMock(prompt_tokens=10, completion_tokens=5)

        err_429 = RuntimeError("SECRET_RATE_LIMIT")
        err_429.status_code = 429  # type: ignore[attr-defined]
        err_400 = ValueError("SECRET_BAD_REQUEST")
        err_400.status_code = 400  # type: ignore[attr-defined]

        mock_client = MagicMock()
        # Case 1: first attempt ok + valid parse
        # Case 2: 429 retry -> ok API + malformed parse
        # Case 3: 400 -> API failure
        mock_client.chat.completions.create.side_effect = [
            ok_first,
            err_429,
            bad_json,
            err_400,
        ]

        cases = [
            {"id": "C1", "query": "q1", "needs_answer_meta": True, "evidence": []},
            {"id": "C2", "query": "q2", "needs_answer_meta": True, "evidence": []},
            {"id": "C3", "query": "q3", "needs_answer_meta": True, "evidence": []},
        ]
        with patch("src.llm_provider.OpenAICompatibleProvider._get_client", return_value=mock_client):
            with patch("src.llm_provider.time.sleep"):
                report = verify_generator_meta(
                    cases,
                    provider=real_provider,
                    allow_real_api=True,
                    max_api_calls=10,
                )

        assert report["logical_requests"] == 3
        assert report["api_success_count"] == 2
        assert report["api_failure_count"] == 1
        assert report["api_attempts"] == 4
        assert report["network_retries"] == 1
        assert report["first_attempt_parse_rate"] == 1.0
        assert report["post_retry_parse_rate"] == 0.0
        assert report["parse_rate"] == pytest.approx(0.5)
        assert report["end_to_end_success_rate"] == pytest.approx(1 / 3)

    def test_enforces_max_api_calls_cap_and_preserves_partial_results(self):
        sentinel_hook = lambda: None
        real_provider = OpenAICompatibleProvider(
            {"endpoint": "https://example.invalid/v1", "model": "test-model", "max_retries": 0},
            pre_request_hook=sentinel_hook,
        )
        ok_resp = MagicMock()
        ok_resp.choices[0].message.content = (
            '回答\n<<ANSWER_META>>\n{"can_answer": true, "citations": [], "missing_info": []}'
        )
        ok_resp.usage = MagicMock(prompt_tokens=5, completion_tokens=5)
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = ok_resp

        cases = [
            {"id": "C1", "query": "q1", "needs_answer_meta": True, "evidence": []},
            {"id": "C2", "query": "q2", "needs_answer_meta": True, "evidence": []},
        ]
        with patch("src.llm_provider.OpenAICompatibleProvider._get_client", return_value=mock_client):
            report = verify_generator_meta(
                cases,
                provider=real_provider,
                allow_real_api=True,
                max_api_calls=1,
            )

        assert mock_client.chat.completions.create.call_count == 1
        assert report["run_status"] == "INCOMPLETE"
        assert report["stop_reason"] == "CALL_CAP_EXCEEDED"
        assert report["p08_target_met"] is False
        assert len(report["results"]) == 2
        assert report["results"][0]["status"] == "ok"
        assert report["results"][1]["status"] == "aborted_call_cap"
        assert report["usage_summary"]["api_calls"] == 1
        assert report["usage_summary"]["input_tokens"] == 5
        assert real_provider._pre_request_hook is sentinel_hook

    def test_schema_validity_rejects_missing_fields_and_bad_element_types(self):
        assert validate_answer_meta_schema({"can_answer": True, "citations": ["KB-01"], "missing_info": []}) is True
        assert validate_answer_meta_schema({"can_answer": True, "citations": []}) is False
        assert validate_answer_meta_schema({"can_answer": True, "citations": [123], "missing_info": []}) is False

        real_provider = OpenAICompatibleProvider(
            {"endpoint": "https://example.invalid/v1", "model": "test-model", "max_retries": 0}
        )
        r_missing_key = MagicMock()
        r_missing_key.choices[0].message.content = (
            '回答1\n<<ANSWER_META>>\n{"can_answer": true, "citations": []}'
        )
        r_missing_key.usage = MagicMock(prompt_tokens=10, completion_tokens=5)

        r_bad_elem = MagicMock()
        r_bad_elem.choices[0].message.content = (
            '回答2\n<<ANSWER_META>>\n{"can_answer": true, "citations": [123], "missing_info": []}'
        )
        r_bad_elem.usage = MagicMock(prompt_tokens=10, completion_tokens=5)

        mock_client = MagicMock()
        mock_client.chat.completions.create.side_effect = [r_missing_key, r_bad_elem]

        cases = [
            {"id": "S1", "query": "q1", "needs_answer_meta": True, "evidence": []},
            {"id": "S2", "query": "q2", "needs_answer_meta": True, "evidence": []},
        ]
        with patch("src.llm_provider.OpenAICompatibleProvider._get_client", return_value=mock_client):
            report = verify_generator_meta(
                cases,
                provider=real_provider,
                allow_real_api=True,
                max_api_calls=5,
            )

        assert report["verification_scope"] == "provider_format_only"
        assert report["parser_success_rate"] == pytest.approx(1.0)
        assert report["schema_validity_rate"] == pytest.approx(0.0)
        assert report["end_to_end_success_rate"] == pytest.approx(0.0)
        assert report["p08_target_met"] is False

    def test_pipeline_mode_excludes_rule_short_circuits_and_uses_real_evidence(self, tmp_path: Path):
        real_provider = OpenAICompatibleProvider(
            {"endpoint": "https://example.invalid/v1", "model": "test-model", "max_retries": 0}
        )
        ok_resp = MagicMock()
        ok_resp.choices[0].message.content = (
            '七日內可退貨 [KB-02-03]\n<<ANSWER_META>>\n'
            '{"can_answer": true, "citations": ["KB-02-03"], "missing_info": []}'
        )
        ok_resp.usage = MagicMock(prompt_tokens=20, completion_tokens=10)
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = ok_resp

        cases = [
            {"id": "P-SENS", "query": "我的信用卡號 4111-2222-3333-4444 被重複扣款"},
            {"id": "P-CLARIFY", "query": "我想退貨"},
            {"id": "P-RET", "query": "一般商品退貨期限是幾天？"},
        ]
        with patch("src.llm_provider.OpenAICompatibleProvider._get_client", return_value=mock_client):
            report = verify_pipeline_meta(
                cases,
                provider=real_provider,
                allow_real_api=True,
                max_api_calls=5,
                ticket_path=tmp_path / "tickets.jsonl",
            )

        assert report["verification_scope"] == "full_pipeline"
        assert report["run_status"] == "COMPLETED"
        assert report["skipped_non_meta_count"] == 2
        assert report["logical_requests"] == 1
        assert report["api_success_count"] == 1
        assert report["schema_validity_rate"] == pytest.approx(1.0)
        ret_case = [r for r in report["results"] if r["id"] == "P-RET"][0]
        assert ret_case["route"] == "RETRIEVE"
        assert ret_case["evidence_count"] > 0


class TestM5ConfigHardening:
    @pytest.mark.parametrize(
        "bad_endpoint",
        [
            "not-a-url",
            "http://api.example.com/v1",
            "https://user:secret-token@api.example.com/v1",
        ],
    )
    def test_rejects_invalid_or_insecure_endpoint_without_leaking(self, tmp_path: Path, bad_endpoint: str):
        cfg = tmp_path / "llm.yaml"
        cfg.write_text(
            f"provider: openai_compatible\nopenai_compatible:\n  endpoint: {bad_endpoint}\n  model: m1\n",
            encoding="utf-8",
        )
        with patch.dict(os.environ, {"OPENAI_API_KEY": "k1"}):
            with pytest.raises(ValueError) as exc_info:
                load_validated_llm_config(cfg, mode="real")
        assert "secret-token" not in str(exc_info.value)
        assert bad_endpoint not in str(exc_info.value)

    def test_allows_localhost_http_and_validates_numeric_params(self, tmp_path: Path):
        cfg = tmp_path / "llm_ok.yaml"
        cfg.write_text(
            "provider: openai_compatible\n"
            "openai_compatible:\n"
            "  endpoint: http://localhost:11434/v1\n"
            "  model: qwen2.5\n"
            "  timeout: 30\n"
            "  max_tokens: 512\n"
            "  max_retries: 2\n"
            "  temperature: 0.1\n",
            encoding="utf-8",
        )
        with patch.dict(os.environ, {"OPENAI_API_KEY": "k1"}):
            loaded = load_validated_llm_config(cfg, mode="real")
        assert loaded is not None

        for bad_line in ("timeout: 0", "max_tokens: -5", "max_retries: -1", "temperature: .nan"):
            bad_cfg = tmp_path / "llm_bad.yaml"
            bad_cfg.write_text(
                "provider: anthropic\nanthropic:\n  model: claude-test\n  " + bad_line + "\n",
                encoding="utf-8",
            )
            with patch.dict(os.environ, {"ANTHROPIC_API_KEY": "k2"}):
                with pytest.raises(ValueError):
                    load_validated_llm_config(bad_cfg, mode="real")
