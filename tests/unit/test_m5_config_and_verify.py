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
    main as verify_cli_main,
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


class TestM5OpenRouterIntegrationAndBoundaries:
    def test_openrouter_api_key_env_and_no_cross_fallback(self, tmp_path: Path):
        cfg = tmp_path / "openrouter.yaml"
        cfg.write_text(
            'provider: "openai_compatible"\n'
            "openai_compatible:\n"
            '  endpoint: "https://openrouter.ai/api/v1"\n'
            '  model: "qwen/qwen3-30b-a3b-instruct-2507"\n'
            '  api_key_env: "OPENROUTER_API_KEY"\n'
            "  temperature: 0\n",
            encoding="utf-8",
        )
        # 即使 OPENAI_API_KEY 存在，指定 OPENROUTER_API_KEY 缺失時仍必須報錯
        with patch.dict(
            os.environ,
            {"SHOPASSIST_LLM_MODE": "real", "OPENAI_API_KEY": "sk-openai-only"},
            clear=False,
        ):
            os.environ.pop("OPENROUTER_API_KEY", None)
            with pytest.raises(EnvironmentError, match="OPENROUTER_API_KEY"):
                load_validated_llm_config(cfg)

        # 正確設定 OPENROUTER_API_KEY 時成功載入
        with patch.dict(
            os.environ,
            {"SHOPASSIST_LLM_MODE": "real", "OPENROUTER_API_KEY": "sk-or-secret"},
            clear=False,
        ):
            loaded = load_validated_llm_config(cfg)
        assert loaded is not None
        assert loaded["openai_compatible"]["api_key_env"] == "OPENROUTER_API_KEY"
        assert loaded["openai_compatible"]["endpoint"] == "https://openrouter.ai/api/v1"
        assert loaded["openai_compatible"]["model"] == "qwen/qwen3-30b-a3b-instruct-2507"

    def test_rejects_invalid_api_key_env_name_and_extra_body_type(self, tmp_path: Path):
        bad_env_cfg = tmp_path / "bad_env.yaml"
        bad_env_cfg.write_text(
            'provider: "openai_compatible"\n'
            "openai_compatible:\n"
            '  endpoint: "https://openrouter.ai/api/v1"\n'
            '  model: "qwen/qwen3-30b-a3b-instruct-2507"\n'
            '  api_key_env: "sk-or-v1-secret"\n',
            encoding="utf-8",
        )
        with pytest.raises(ValueError, match="api_key_env"):
            load_validated_llm_config(bad_env_cfg, mode="real")

        bad_extra_cfg = tmp_path / "bad_extra.yaml"
        bad_extra_cfg.write_text(
            'provider: "openai_compatible"\n'
            "openai_compatible:\n"
            '  endpoint: "https://openrouter.ai/api/v1"\n'
            '  model: "qwen/qwen3-30b-a3b-instruct-2507"\n'
            '  extra_body: "not-a-dict"\n',
            encoding="utf-8",
        )
        with pytest.raises(ValueError, match="extra_body"):
            load_validated_llm_config(bad_extra_cfg, mode="real")

    def test_openrouter_provider_passes_base_url_model_and_optional_extra_body(self):
        mock_openai_module = MagicMock()
        mock_client = MagicMock()
        mock_resp = MagicMock()
        mock_resp.choices[0].message.content = (
            '回答 [KB-01-01]\n<<ANSWER_META>>\n'
            '{"can_answer": true, "citations": ["KB-01-01"], "missing_info": []}'
        )
        mock_resp.usage = MagicMock(prompt_tokens=13, completion_tokens=2)
        mock_client.chat.completions.create.return_value = mock_resp
        mock_openai_module.OpenAI.return_value = mock_client

        # 1. 有設定 extra_body 時應傳入
        provider_with_extra = OpenAICompatibleProvider(
            {
                "endpoint": "https://openrouter.ai/api/v1",
                "model": "qwen/qwen3-30b-a3b-instruct-2507",
                "api_key_env": "OPENROUTER_API_KEY",
                "temperature": 0,
                "extra_body": {"provider": {"allow_fallbacks": False}},
            }
        )
        with patch.dict(os.environ, {"OPENROUTER_API_KEY": "sk-or-test"}, clear=False):
            with patch.dict("sys.modules", {"openai": mock_openai_module}):
                _, meta = provider_with_extra.generate("sys", [], "q")

        assert meta is not None
        mock_openai_module.OpenAI.assert_called_with(
            api_key="sk-or-test",
            base_url="https://openrouter.ai/api/v1",
            timeout=30,
            max_retries=0,
        )
        call_kwargs = mock_client.chat.completions.create.call_args.kwargs
        assert call_kwargs["model"] == "qwen/qwen3-30b-a3b-instruct-2507"
        assert call_kwargs["temperature"] == 0.0
        assert call_kwargs["extra_body"] == {"provider": {"allow_fallbacks": False}}

        # 2. 未設定 extra_body 時不應傳入 extra_body
        mock_client.chat.completions.create.reset_mock()
        provider_no_extra = OpenAICompatibleProvider(
            {
                "endpoint": "https://openrouter.ai/api/v1",
                "model": "qwen/qwen3-30b-a3b-instruct-2507",
                "api_key_env": "OPENROUTER_API_KEY",
            }
        )
        with patch.dict(os.environ, {"OPENROUTER_API_KEY": "sk-or-test"}, clear=False):
            with patch.dict("sys.modules", {"openai": mock_openai_module}):
                provider_no_extra.generate("sys", [], "q")
        call_kwargs_no_extra = mock_client.chat.completions.create.call_args.kwargs
        assert "extra_body" not in call_kwargs_no_extra

    def test_schema_validation_rejects_bad_missing_info_element_type(self):
        assert (
            validate_answer_meta_schema(
                {"can_answer": False, "citations": [], "missing_info": [999]}
            )
            is False
        )

    def test_cli_allow_real_api_never_falls_back_to_mock(self, tmp_path: Path):
        # 即使未設定 SHOPASSIST_LLM_MODE=real，--allow-real-api 仍必須嘗試載入 Real 設定並失敗，不得退回 Mock
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("SHOPASSIST_LLM_MODE", None)
            os.environ.pop("OPENROUTER_API_KEY", None)
            os.environ.pop("OPENAI_API_KEY", None)
            with pytest.raises(EnvironmentError):
                verify_cli_main(
                    ["--allow-real-api", "--max-api-calls", "1", "--output", str(tmp_path / "r.json")]
                )

    def test_provider_only_and_partial_or_incomplete_runs_are_not_formal_acceptance(self, tmp_path: Path):
        real_provider = OpenAICompatibleProvider(
            {"endpoint": "https://openrouter.ai/api/v1", "model": "qwen/qwen3-30b-a3b-instruct-2507", "max_retries": 0}
        )
        ok_resp = MagicMock()
        ok_resp.choices[0].message.content = (
            '七日內可退貨 [KB-02-03]\n<<ANSWER_META>>\n'
            '{"can_answer": true, "citations": ["KB-02-03"], "missing_info": []}'
        )
        ok_resp.usage = MagicMock(prompt_tokens=15, completion_tokens=8)
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = ok_resp

        # 1. Provider-only 空證據不可視為正式驗收
        with patch("src.llm_provider.OpenAICompatibleProvider._get_client", return_value=mock_client):
            provider_report = verify_generator_meta(
                [{"id": "D1", "query": "一般商品退貨期限是幾天？", "needs_answer_meta": True, "evidence": []}],
                provider=real_provider,
                allow_real_api=True,
                max_api_calls=3,
            )
        assert provider_report["verification_scope"] == "provider_format_only"
        assert provider_report["formal_p08_eligible"] is False
        assert provider_report["formal_p08_accepted"] is False

        # 2. Pipeline 模式 + 部分資料集（is_partial_dataset=True）不可視為正式驗收
        with patch("src.llm_provider.OpenAICompatibleProvider._get_client", return_value=mock_client):
            partial_pipeline = verify_pipeline_meta(
                [{"id": "P-RET", "query": "一般商品退貨期限是幾天？"}],
                provider=real_provider,
                allow_real_api=True,
                max_api_calls=3,
                ticket_path=tmp_path / "tickets1.jsonl",
                is_partial_dataset=True,
            )
        assert partial_pipeline["provider_class"] == "OpenAICompatibleProvider"
        assert partial_pipeline["is_partial_dataset"] is True
        assert partial_pipeline["formal_p08_eligible"] is False
        assert partial_pipeline["formal_p08_accepted"] is False

        # 3. 人工單筆 cases 即使 is_partial_dataset=False（或冒傳 dataset_source）也不得取得正式驗收資格
        with patch("src.llm_provider.OpenAICompatibleProvider._get_client", return_value=mock_client):
            manual_pipeline = verify_pipeline_meta(
                [{"id": "P-RET", "query": "一般商品退貨期限是幾天？"}],
                provider=real_provider,
                allow_real_api=True,
                max_api_calls=3,
                ticket_path=tmp_path / "tickets2.jsonl",
                is_partial_dataset=False,
            )
        assert manual_pipeline["provider_class"] == "OpenAICompatibleProvider"
        assert manual_pipeline["dataset_kind"] == "manual_cases"
        assert manual_pipeline["formal_p08_eligible"] is False
        assert manual_pipeline["formal_p08_accepted"] is False

        with patch("src.llm_provider.OpenAICompatibleProvider._get_client", return_value=mock_client):
            spoofed_pipeline = verify_pipeline_meta(
                [{"id": "D001", "query": "一般商品退貨期限是幾天？"}],
                provider=real_provider,
                allow_real_api=True,
                max_api_calls=3,
                ticket_path=tmp_path / "tickets3.jsonl",
                dataset_source="data/dev_questions.csv",
                is_partial_dataset=False,
            )
        assert spoofed_pipeline["is_complete_canonical_dev"] is False
        assert spoofed_pipeline["formal_p08_eligible"] is False
        assert spoofed_pipeline["formal_p08_accepted"] is False

    def test_synthetic_partial_dev_and_alternate_csv_cannot_pass_formal_acceptance(self, tmp_path: Path):
        real_provider = OpenAICompatibleProvider(
            {"endpoint": "https://openrouter.ai/api/v1", "model": "qwen/qwen3-30b-a3b-instruct-2507", "max_retries": 0}
        )
        ok_resp = MagicMock()
        ok_resp.choices[0].message.content = (
            '七日內可退貨 [KB-02-03]\n<<ANSWER_META>>\n'
            '{"can_answer": true, "citations": ["KB-02-03"], "missing_info": []}'
        )
        ok_resp.usage = MagicMock(prompt_tokens=15, completion_tokens=8)
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = ok_resp

        # 1. Synthetic pipeline 即使 schema_validity_rate=1.0 也不能正式驗收
        with patch("src.llm_provider.OpenAICompatibleProvider._get_client", return_value=mock_client):
            syn_report = verify_pipeline_meta(
                DEFAULT_SYNTHETIC_CASES,
                provider=real_provider,
                allow_real_api=True,
                max_api_calls=5,
                ticket_path=tmp_path / "t_syn.jsonl",
                dataset_source="synthetic",
                is_partial_dataset=False,
            )
        assert syn_report["schema_validity_rate"] == pytest.approx(1.0)
        assert syn_report["dataset_kind"] == "synthetic"
        assert syn_report["formal_p08_eligible"] is False
        assert syn_report["formal_p08_accepted"] is False

        # 2. 部分 Dev Set 不得正式驗收
        partial_dev = load_dev_cases("data/dev_questions.csv", limit=5)
        with patch("src.llm_provider.OpenAICompatibleProvider._get_client", return_value=mock_client):
            partial_report = verify_pipeline_meta(
                partial_dev,
                provider=real_provider,
                allow_real_api=True,
                max_api_calls=10,
                ticket_path=tmp_path / "t_part.jsonl",
                dataset_source="data/dev_questions.csv",
                is_partial_dataset=False,  # 即使呼叫者誤傳 False，仍應偵測筆數不足
            )
        assert partial_report["dataset_kind"] == "partial_dev"
        assert partial_report["formal_p08_eligible"] is False
        assert partial_report["formal_p08_accepted"] is False

        # 3. 替代 CSV 不得冒充完整 Dev Set
        alt_csv = tmp_path / "alt_dev.csv"
        alt_csv.write_text(
            "question_id,question,category,expected_action\n"
            "D001,一般商品退貨期限是幾天？,return,answer\n",
            encoding="utf-8",
        )
        alt_cases = load_dev_cases(alt_csv)
        with patch("src.llm_provider.OpenAICompatibleProvider._get_client", return_value=mock_client):
            alt_report = verify_pipeline_meta(
                alt_cases,
                provider=real_provider,
                allow_real_api=True,
                max_api_calls=5,
                ticket_path=tmp_path / "t_alt.jsonl",
                dataset_source=str(alt_csv),
                is_partial_dataset=False,
            )
        assert alt_report["dataset_kind"] == "alternate_csv"
        assert alt_report["formal_p08_eligible"] is False
        assert alt_report["formal_p08_accepted"] is False

    def test_complete_canonical_dev_pipeline_formal_acceptance_and_incomplete_rejection(self, tmp_path: Path):
        real_provider = OpenAICompatibleProvider(
            {"endpoint": "https://openrouter.ai/api/v1", "model": "qwen/qwen3-30b-a3b-instruct-2507", "max_retries": 0}
        )
        ok_resp = MagicMock()
        ok_resp.choices[0].message.content = (
            '依據商店政策說明 [KB-02-03]\n<<ANSWER_META>>\n'
            '{"can_answer": true, "citations": ["KB-02-03"], "missing_info": []}'
        )
        ok_resp.usage = MagicMock(prompt_tokens=20, completion_tokens=10)
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = ok_resp

        full_dev = load_dev_cases("data/dev_questions.csv")
        assert len(full_dev) == 25

        # 1. 可信完整 Dev Set + Real Provider Mocked Client + COMPLETED + schema >= 0.95 -> 通過正式驗收
        with patch("src.llm_provider.OpenAICompatibleProvider._get_client", return_value=mock_client):
            full_report = verify_pipeline_meta(
                full_dev,
                provider=real_provider,
                allow_real_api=True,
                max_api_calls=50,
                ticket_path=tmp_path / "t_full.jsonl",
                dataset_source="data/dev_questions.csv",
            )
        assert full_report["run_status"] == "COMPLETED"
        assert full_report["dataset_kind"] == "canonical_dev"
        assert full_report["is_complete_canonical_dev"] is True
        assert full_report["schema_validity_rate"] == pytest.approx(1.0)
        assert full_report["formal_p08_eligible"] is True
        assert full_report["formal_p08_accepted"] is True

        # 2. 即使為完整 Dev Set，若中途達 max_api_calls 導致 INCOMPLETE，仍不得正式驗收
        with patch("src.llm_provider.OpenAICompatibleProvider._get_client", return_value=mock_client):
            incomplete_report = verify_pipeline_meta(
                full_dev,
                provider=real_provider,
                allow_real_api=True,
                max_api_calls=1,
                ticket_path=tmp_path / "t_inc.jsonl",
                dataset_source="data/dev_questions.csv",
            )
        assert incomplete_report["run_status"] == "INCOMPLETE"
        assert incomplete_report["stop_reason"] == "CALL_CAP_EXCEEDED"
        assert incomplete_report["formal_p08_eligible"] is False
        assert incomplete_report["formal_p08_accepted"] is False
