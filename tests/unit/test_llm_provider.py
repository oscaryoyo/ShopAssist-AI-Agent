"""C05 — 單元測試：LLM Provider 與 <<ANSWER_META>> 解析。

覆蓋範圍：
- MockLLMProvider 離線生成
- OpenAI-compatible 與 Anthropic 的 Mock response（不觸發真實網路）
- API Key 缺失與 API 例外
- parse_answer_meta：合法 JSON、code fence、巢狀結構、escaped chars
- parse_answer_meta：缺少 marker、非法 JSON、非 dict、多個 marker
- 與 sufficiency_gate 相容性
"""

from __future__ import annotations

import json
import os
from unittest.mock import MagicMock, patch

import pytest

from src.evidence_gate import sufficiency_gate
from src.llm_provider import (
    AnthropicProvider,
    MockLLMProvider,
    OpenAICompatibleProvider,
    _find_last_balanced_json,
    format_evidence,
    get_provider,
    parse_answer_meta,
)

# ---------------------------------------------------------------------------
# 測試固定資料
# ---------------------------------------------------------------------------

SAMPLE_CHUNKS = [
    {"chunk_id": "KB-02-03", "content": "消費者收受商品後七日內，得不附理由退回商品。"},
    {"chunk_id": "KB-02-04", "content": "七日期間自收受商品次日起算。"},
]

VALID_META = {
    "can_answer": True,
    "citations": ["KB-02-03"],
    "missing_info": [],
}

VALID_LLM_OUTPUT = (
    "依據知識庫，退貨期限為七日。[KB-02-03]\n"
    "<<ANSWER_META>>\n"
    '{"can_answer": true, "citations": ["KB-02-03"], "missing_info": []}'
)


# ---------------------------------------------------------------------------
# format_evidence
# ---------------------------------------------------------------------------

class TestFormatEvidence:
    def test_basic(self):
        result = format_evidence(SAMPLE_CHUNKS)
        assert "<evidence>" in result
        assert "[KB-02-03]" in result
        assert "七日" in result

    def test_empty_evidence(self):
        result = format_evidence([])
        assert "<evidence>" in result
        assert "無相關資料" in result

    def test_missing_fields(self):
        result = format_evidence([{"chunk_id": "", "content": "text"}])
        # chunk_id 為空，不應輸出
        assert "[" not in result or "無相關資料" in result


# ---------------------------------------------------------------------------
# _find_last_balanced_json
# ---------------------------------------------------------------------------

class TestFindLastBalancedJson:
    def test_simple(self):
        result = _find_last_balanced_json('{"a": 1}')
        assert result == '{"a": 1}'

    def test_nested(self):
        s = '{"outer": {"inner": 42}}'
        result = _find_last_balanced_json(s)
        assert result == s

    def test_text_before_and_after(self):
        s = 'some text {"key": "val"} trailing text'
        result = _find_last_balanced_json(s)
        assert result == '{"key": "val"}'

    def test_last_of_multiple(self):
        s = '{"first": 1} extra {"second": 2}'
        result = _find_last_balanced_json(s)
        assert result == '{"second": 2}'

    def test_no_braces(self):
        result = _find_last_balanced_json("no braces here")
        assert result is None

    def test_unclosed(self):
        result = _find_last_balanced_json('{"unclosed": ')
        assert result is None

    def test_escaped_chars(self):
        s = '{"key": "value with \\"escaped\\" quotes"}'
        result = _find_last_balanced_json(s)
        assert result is not None
        # 應可正常解析
        parsed = json.loads(result)
        assert parsed["key"] == 'value with "escaped" quotes'


# ---------------------------------------------------------------------------
# parse_answer_meta
# ---------------------------------------------------------------------------

class TestParseAnswerMeta:
    def test_valid_json(self):
        answer, meta = parse_answer_meta(VALID_LLM_OUTPUT)
        assert meta is not None
        assert meta["can_answer"] is True
        assert "KB-02-03" in meta["citations"]
        assert "七日" in answer

    def test_code_fence_stripped(self):
        raw = (
            "回答內容\n"
            "<<ANSWER_META>>\n"
            "```json\n"
            '{"can_answer": true, "citations": ["KB-01-01"], "missing_info": []}\n'
            "```"
        )
        answer, meta = parse_answer_meta(raw)
        assert meta is not None
        assert meta["can_answer"] is True

    def test_code_fence_no_lang(self):
        raw = (
            "回答\n"
            "<<ANSWER_META>>\n"
            "```\n"
            '{"can_answer": false, "citations": [], "missing_info": ["缺少資料"]}\n'
            "```"
        )
        _, meta = parse_answer_meta(raw)
        assert meta is not None
        assert meta["can_answer"] is False

    def test_nested_json(self):
        raw = (
            "回答\n"
            "<<ANSWER_META>>\n"
            '{"can_answer": true, "citations": ["KB-01-01"], '
            '"missing_info": [], "extra": {"nested": true}}'
        )
        _, meta = parse_answer_meta(raw)
        assert meta is not None
        assert meta["extra"]["nested"] is True

    def test_escaped_chars_in_json(self):
        raw = (
            "回答\n"
            "<<ANSWER_META>>\n"
            '{"can_answer": true, "citations": ["KB-01-01"], '
            '"missing_info": ["缺少\\"日期\\""]}'
        )
        _, meta = parse_answer_meta(raw)
        assert meta is not None
        assert "日期" in meta["missing_info"][0]

    def test_no_marker(self):
        raw = "這是一個沒有 ANSWER_META 的回答。"
        answer, meta = parse_answer_meta(raw)
        assert meta is None
        assert answer == raw

    def test_invalid_json(self):
        raw = "回答\n<<ANSWER_META>>\n{invalid json here}"
        answer, meta = parse_answer_meta(raw)
        assert meta is None
        assert answer == raw

    def test_json_root_not_dict(self):
        raw = "回答\n<<ANSWER_META>>\n[1, 2, 3]"
        answer, meta = parse_answer_meta(raw)
        assert meta is None

    def test_missing_can_answer(self):
        raw = (
            "回答\n<<ANSWER_META>>\n"
            '{"citations": ["KB-01-01"], "missing_info": []}'
        )
        _, meta = parse_answer_meta(raw)
        assert meta is None

    def test_can_answer_wrong_type(self):
        raw = (
            "回答\n<<ANSWER_META>>\n"
            '{"can_answer": "true", "citations": [], "missing_info": []}'
        )
        _, meta = parse_answer_meta(raw)
        assert meta is None

    def test_multiple_markers_uses_last(self):
        """多個 ANSWER_META marker 時，取最後一個有效候選。"""
        raw = (
            "第一段\n<<ANSWER_META>>\n"
            '{"can_answer": false, "citations": [], "missing_info": []}\n'
            "第二段\n<<ANSWER_META>>\n"
            '{"can_answer": true, "citations": ["KB-02-03"], "missing_info": []}'
        )
        answer, meta = parse_answer_meta(raw)
        assert meta is not None
        assert meta["can_answer"] is True
        assert "KB-02-03" in meta["citations"]

    def test_unclosed_json(self):
        raw = "回答\n<<ANSWER_META>>\n{\"can_answer\": true"
        _, meta = parse_answer_meta(raw)
        assert meta is None

    def test_text_after_json(self):
        """JSON 後有多餘說明文字仍可解析（取最後平衡 JSON）。"""
        raw = (
            "回答\n"
            "<<ANSWER_META>>\n"
            '{"can_answer": true, "citations": ["KB-02-04"], "missing_info": []}\n'
            "（以上是本次回答）"
        )
        _, meta = parse_answer_meta(raw)
        assert meta is not None
        assert "KB-02-04" in meta["citations"]

    def test_citations_wrong_type(self):
        raw = (
            "回答\n<<ANSWER_META>>\n"
            '{"can_answer": true, "citations": "not-a-list", "missing_info": []}'
        )
        _, meta = parse_answer_meta(raw)
        assert meta is None

    def test_missing_info_wrong_type(self):
        raw = (
            "回答\n<<ANSWER_META>>\n"
            '{"can_answer": false, "citations": [], "missing_info": "string"}'
        )
        _, meta = parse_answer_meta(raw)
        assert meta is None


# ---------------------------------------------------------------------------
# sufficiency_gate 相容性
# ---------------------------------------------------------------------------

class TestSufficiencyGateCompatibility:
    def test_valid_meta_passes(self):
        _, meta = parse_answer_meta(VALID_LLM_OUTPUT)
        assert meta is not None
        assert sufficiency_gate(meta) is True

    def test_none_meta_fails(self):
        assert sufficiency_gate(None) is False

    def test_can_answer_false_fails(self):
        raw = (
            "回答\n<<ANSWER_META>>\n"
            '{"can_answer": false, "citations": [], "missing_info": ["無資料"]}'
        )
        _, meta = parse_answer_meta(raw)
        assert meta is not None
        assert sufficiency_gate(meta) is False


# ---------------------------------------------------------------------------
# MockLLMProvider
# ---------------------------------------------------------------------------

class TestMockLLMProvider:
    def test_offline_generation(self):
        provider = MockLLMProvider(
            fixed_answer="測試回答",
            can_answer=True,
            citations=["KB-01-01"],
        )
        answer, meta = provider.generate(
            system_prompt="test",
            evidence=SAMPLE_CHUNKS,
            query="退貨規定？",
        )
        assert answer == "測試回答"
        assert meta is not None
        assert meta["can_answer"] is True
        assert "KB-01-01" in meta["citations"]

    def test_auto_citations_from_evidence(self):
        provider = MockLLMProvider(citations=[])
        answer, meta = provider.generate(
            system_prompt="test",
            evidence=SAMPLE_CHUNKS,
            query="退貨？",
        )
        # 未指定 citations 時應從 evidence 自動取第一個
        assert meta is not None
        assert "KB-02-03" in meta["citations"]

    def test_can_answer_false(self):
        provider = MockLLMProvider(can_answer=False, missing_info=["缺少日期"])
        _, meta = provider.generate(
            system_prompt="test",
            evidence=[],
            query="退貨嗎？",
        )
        assert meta is not None
        assert meta["can_answer"] is False
        assert "缺少日期" in meta["missing_info"]

    def test_no_api_key_required(self):
        """MockLLMProvider 不應需要任何環境變數。"""
        env_backup = {}
        for k in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY"):
            env_backup[k] = os.environ.pop(k, None)
        try:
            provider = MockLLMProvider()
            answer, meta = provider.generate("test", [], "問題")
            assert meta is not None
        finally:
            for k, v in env_backup.items():
                if v is not None:
                    os.environ[k] = v


# ---------------------------------------------------------------------------
# OpenAICompatibleProvider
# ---------------------------------------------------------------------------

class TestOpenAICompatibleProvider:
    VALID_CONFIG = {
        "endpoint": "https://test.example.com/v1",
        "model": "test-model",
        "timeout": 10,
        "max_tokens": 512,
        "temperature": 0.1,
    }

    def test_missing_endpoint_raises(self):
        with pytest.raises(ValueError, match="endpoint"):
            OpenAICompatibleProvider({"model": "test"})

    def test_missing_model_raises(self):
        with pytest.raises(ValueError, match="model"):
            OpenAICompatibleProvider({"endpoint": "https://test.com"})

    def test_missing_api_key_raises(self):
        """若 openai 未安裝則得 ImportError；若已安裝但無 Key 則得 EnvironmentError。
        兩者皆為預期的失敗路徑，測試確認不會靜默成功。"""
        provider = OpenAICompatibleProvider(self.VALID_CONFIG)
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("OPENAI_API_KEY", None)
            with pytest.raises((EnvironmentError, ImportError)):
                provider.generate("test", [], "問題")

    def test_mock_response(self):
        """使用 Mock 模擬 OpenAI API 回應，不觸發真實網路請求。"""
        provider = OpenAICompatibleProvider(self.VALID_CONFIG)

        fake_content = (
            "依據知識庫回答。[KB-02-03]\n"
            "<<ANSWER_META>>\n"
            '{"can_answer": true, "citations": ["KB-02-03"], "missing_info": []}'
        )

        mock_response = MagicMock()
        mock_response.choices[0].message.content = fake_content

        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = mock_response

        with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}):
            with patch("src.llm_provider.OpenAICompatibleProvider._get_client", return_value=mock_client):
                answer, meta = provider.generate("test", SAMPLE_CHUNKS, "退貨？")

        assert meta is not None
        assert meta["can_answer"] is True

    def test_api_exception_propagates(self):
        """API 例外必須明確向上傳播，不吞例外。"""
        provider = OpenAICompatibleProvider(self.VALID_CONFIG)

        mock_client = MagicMock()
        mock_client.chat.completions.create.side_effect = ConnectionError("網路錯誤")

        with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}):
            with patch("src.llm_provider.OpenAICompatibleProvider._get_client", return_value=mock_client):
                with pytest.raises(ConnectionError):
                    provider.generate("test", SAMPLE_CHUNKS, "退貨？")

    def test_malformed_response(self):
        """API 回傳格式異常（無 <<ANSWER_META>>）應回傳 meta=None。"""
        provider = OpenAICompatibleProvider(self.VALID_CONFIG)

        mock_response = MagicMock()
        mock_response.choices[0].message.content = "只有回答文字，沒有 Metadata"

        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = mock_response

        with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}):
            with patch("src.llm_provider.OpenAICompatibleProvider._get_client", return_value=mock_client):
                answer, meta = provider.generate("test", SAMPLE_CHUNKS, "退貨？")

        assert meta is None


# ---------------------------------------------------------------------------
# AnthropicProvider
# ---------------------------------------------------------------------------

class TestAnthropicProvider:
    VALID_CONFIG = {
        "model": "claude-3-haiku",
        "timeout": 10,
        "max_tokens": 512,
        "temperature": 0.1,
    }

    def test_missing_model_raises(self):
        with pytest.raises(ValueError, match="model"):
            AnthropicProvider({})

    def test_missing_api_key_raises(self):
        """若 anthropic 未安裝則得 ImportError；若已安裝但無 Key 則得 EnvironmentError。
        兩者皆為預期的失敗路徑，測試確認不會靜默成功。"""
        provider = AnthropicProvider(self.VALID_CONFIG)
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("ANTHROPIC_API_KEY", None)
            with pytest.raises((EnvironmentError, ImportError)):
                provider.generate("test", [], "問題")

    def test_mock_response(self):
        """使用 Mock 模擬 Anthropic API 回應，不觸發真實網路請求。"""
        provider = AnthropicProvider(self.VALID_CONFIG)

        fake_content = (
            "回答內容 [KB-02-03]\n"
            "<<ANSWER_META>>\n"
            '{"can_answer": true, "citations": ["KB-02-03"], "missing_info": []}'
        )

        mock_content_block = MagicMock()
        mock_content_block.text = fake_content

        mock_response = MagicMock()
        mock_response.content = [mock_content_block]

        mock_client = MagicMock()
        mock_client.messages.create.return_value = mock_response

        with patch.dict(os.environ, {"ANTHROPIC_API_KEY": "test-key"}):
            with patch("src.llm_provider.AnthropicProvider._get_client", return_value=mock_client):
                answer, meta = provider.generate("test", SAMPLE_CHUNKS, "退貨？")

        assert meta is not None
        assert meta["can_answer"] is True

    def test_api_exception_propagates(self):
        provider = AnthropicProvider(self.VALID_CONFIG)

        mock_client = MagicMock()
        mock_client.messages.create.side_effect = RuntimeError("Anthropic 錯誤")

        with patch.dict(os.environ, {"ANTHROPIC_API_KEY": "test-key"}):
            with patch("src.llm_provider.AnthropicProvider._get_client", return_value=mock_client):
                with pytest.raises(RuntimeError):
                    provider.generate("test", SAMPLE_CHUNKS, "退貨？")


# ---------------------------------------------------------------------------
# get_provider 工廠函式
# ---------------------------------------------------------------------------

class TestGetProvider:
    def test_none_config_returns_mock(self):
        provider = get_provider(None)
        assert isinstance(provider, MockLLMProvider)

    def test_mock_provider(self):
        provider = get_provider({"provider": "mock"})
        assert isinstance(provider, MockLLMProvider)

    def test_unknown_provider_raises(self):
        with pytest.raises(ValueError, match="未知"):
            get_provider({"provider": "unknown_xyz"})

    def test_openai_compatible_factory(self):
        config = {
            "provider": "openai_compatible",
            "openai_compatible": {
                "endpoint": "https://test.com/v1",
                "model": "test-model",
            },
        }
        provider = get_provider(config)
        assert isinstance(provider, OpenAICompatibleProvider)

    def test_anthropic_factory(self):
        config = {
            "provider": "anthropic",
            "anthropic": {
                "model": "claude-haiku",
            },
        }
        provider = get_provider(config)
        assert isinstance(provider, AnthropicProvider)


# ---------------------------------------------------------------------------
# M5 重試、Timeout 與 Token Usage 統計（離線 Stub）
# ---------------------------------------------------------------------------

class _FakeStatusError(Exception):
    def __init__(self, message: str, status_code: int):
        super().__init__(message)
        self.status_code = status_code


class TestM5RetryAndUsage:
    def test_openai_retry_429_succeeds_and_tracks_usage(self):
        provider = OpenAICompatibleProvider(
            {
                "endpoint": "https://test.com/v1",
                "model": "qwen-test",
                "max_retries": 2,
            }
        )
        ok_resp = MagicMock()
        ok_resp.choices[0].message.content = (
            "依據規則 [KB-01-01]\n"
            "<<ANSWER_META>>\n"
            '{"can_answer": true, "citations": ["KB-01-01"], "missing_info": []}'
        )
        ok_resp.usage.prompt_tokens = 120
        ok_resp.usage.completion_tokens = 45

        mock_client = MagicMock()
        mock_client.chat.completions.create.side_effect = [
            _FakeStatusError("rate limited", 429),
            ok_resp,
        ]

        with patch("src.llm_provider.time.sleep") as mock_sleep:
            with patch(
                "src.llm_provider.OpenAICompatibleProvider._get_client",
                return_value=mock_client,
            ):
                _, meta = provider.generate("sys", SAMPLE_CHUNKS, "退貨？")

        assert meta is not None and meta["can_answer"] is True
        mock_sleep.assert_called_once()
        stats = provider.usage_stats
        assert stats["api_calls"] == 2
        assert stats["retries"] == 1
        assert stats["input_tokens"] == 120
        assert stats["output_tokens"] == 45
        assert stats["usage_missing_count"] == 1
        assert provider.last_usage is not None
        assert provider.last_usage["status"] == "ok"

    @pytest.mark.parametrize("status_code", [400, 401])
    def test_openai_400_401_does_not_retry(self, status_code):
        provider = OpenAICompatibleProvider(
            {"endpoint": "https://test.com/v1", "model": "qwen-test", "max_retries": 2}
        )
        mock_client = MagicMock()
        mock_client.chat.completions.create.side_effect = _FakeStatusError("bad", status_code)

        with patch("src.llm_provider.time.sleep") as mock_sleep:
            with patch(
                "src.llm_provider.OpenAICompatibleProvider._get_client",
                return_value=mock_client,
            ):
                with pytest.raises(_FakeStatusError):
                    provider.generate("sys", SAMPLE_CHUNKS, "退貨？")

        mock_sleep.assert_not_called()
        assert provider.usage_stats["api_calls"] == 1
        assert provider.usage_stats["retries"] == 0
        assert provider.usage_stats["usage_missing_count"] == 1

    def test_sdk_clients_disable_auto_retries(self):
        fake_openai_mod = MagicMock()
        fake_anthropic_mod = MagicMock()
        with patch.dict(os.environ, {"OPENAI_API_KEY": "k1", "ANTHROPIC_API_KEY": "k2"}):
            with patch.dict("sys.modules", {"openai": fake_openai_mod, "anthropic": fake_anthropic_mod}):
                OpenAICompatibleProvider(
                    {"endpoint": "https://test.com/v1", "model": "m1", "timeout": 12}
                )._get_client()
                AnthropicProvider({"model": "claude-haiku", "timeout": 15})._get_client()

        _, oa_kwargs = fake_openai_mod.OpenAI.call_args
        _, an_kwargs = fake_anthropic_mod.Anthropic.call_args
        assert oa_kwargs["max_retries"] == 0
        assert an_kwargs["max_retries"] == 0
        assert an_kwargs["timeout"] == 15

    def test_missing_usage_and_snapshot_delta(self):
        from src.llm_provider import compute_usage_delta

        provider = OpenAICompatibleProvider(
            {"endpoint": "https://test.com/v1", "model": "qwen-test", "max_retries": 0}
        )
        no_usage_resp = MagicMock()
        no_usage_resp.choices[0].message.content = (
            '回答\n<<ANSWER_META>>\n{"can_answer": true, "citations": [], "missing_info": []}'
        )
        no_usage_resp.usage = None
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = no_usage_resp

        snap0 = provider.usage_stats
        assert compute_usage_delta(snap0, snap0)["usage_status"] == "none"
        assert compute_usage_delta(snap0, snap0)["input_tokens"] == 0

        with patch(
            "src.llm_provider.OpenAICompatibleProvider._get_client",
            return_value=mock_client,
        ):
            provider.generate("sys", SAMPLE_CHUNKS, "退貨？")

        snap1 = provider.usage_stats
        delta = compute_usage_delta(snap0, snap1)
        assert delta["api_calls"] == 1
        assert delta["usage_missing_count"] == 1
        assert delta["input_tokens"] == "N/A"
        assert delta["usage_status"] == "unknown"

    def test_pre_request_hook_rejects_without_calling_api(self):
        def _reject():
            raise RuntimeError("cap reached")

        provider = OpenAICompatibleProvider(
            {"endpoint": "https://test.com/v1", "model": "qwen-test"},
            pre_request_hook=_reject,
        )
        mock_client = MagicMock()
        with patch(
            "src.llm_provider.OpenAICompatibleProvider._get_client",
            return_value=mock_client,
        ):
            with pytest.raises(RuntimeError, match="cap reached"):
                provider.generate("sys", SAMPLE_CHUNKS, "退貨？")

        mock_client.chat.completions.create.assert_not_called()
        assert provider.usage_stats["api_calls"] == 0

    def test_openai_retry_exhausted_raises_and_logs_safely(self, caplog):
        provider = OpenAICompatibleProvider(
            {
                "endpoint": "https://test.com/v1",
                "model": "qwen-test",
                "max_retries": 1,
            }
        )
        mock_client = MagicMock()
        mock_client.chat.completions.create.side_effect = _FakeStatusError(
            "secret-key-should-not-leak", 429
        )

        with caplog.at_level("ERROR", logger="src.llm_provider"):
            with patch("src.llm_provider.time.sleep"):
                with patch(
                    "src.llm_provider.OpenAICompatibleProvider._get_client",
                    return_value=mock_client,
                ):
                    with pytest.raises(_FakeStatusError):
                        provider.generate("sys", SAMPLE_CHUNKS, "退貨？")

        assert provider.usage_stats["api_calls"] == 2
        assert provider.usage_stats["retries"] == 1
        assert provider.last_usage is not None
        assert provider.last_usage["status"] == "error"
        assert "secret-key-should-not-leak" not in caplog.text

    def test_anthropic_timeout_and_retry_usage(self):
        provider = AnthropicProvider(
            {"model": "claude-haiku", "timeout": 17, "max_retries": 1}
        )
        content_block = MagicMock()
        content_block.text = (
            "依據規則 [KB-01-01]\n"
            "<<ANSWER_META>>\n"
            '{"can_answer": true, "citations": ["KB-01-01"], "missing_info": []}'
        )
        ok_resp = MagicMock()
        ok_resp.content = [content_block]
        ok_resp.usage.input_tokens = 80
        ok_resp.usage.output_tokens = 30

        mock_client = MagicMock()
        mock_client.messages.create.side_effect = [
            TimeoutError("timeout"),
            ok_resp,
        ]

        with patch("src.llm_provider.time.sleep"):
            with patch(
                "src.llm_provider.AnthropicProvider._get_client",
                return_value=mock_client,
            ):
                _, meta = provider.generate("sys", SAMPLE_CHUNKS, "退貨？")

        assert meta is not None and meta["can_answer"] is True
        _, kwargs = mock_client.messages.create.call_args
        assert kwargs["timeout"] == 17
        assert provider.usage_stats["api_calls"] == 2
        assert provider.usage_stats["retries"] == 1
        assert provider.usage_stats["input_tokens"] == 80
        assert provider.usage_stats["output_tokens"] == 30
        assert provider.usage_stats["usage_missing_count"] == 1
