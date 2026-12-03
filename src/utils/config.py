"""ShopAssist C06 設定載入模組。

負責：
- AgentConfig：Agent 執行參數（門檻、top_k、KB 路徑）
- AblationConfig：消融實驗開關（對應 Algorithm 1 四個關閉點）
- 從 config/llm_config.yaml 或環境變數載入 LLM Provider 設定
- 從環境變數讀取敏感設定（API Key 一律不寫死於程式碼）

注意：本模組不直接初始化任何 Provider 或 Retriever，僅提供設定資料。
"""

from __future__ import annotations

import logging
import math
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import yaml

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# AblationConfig：消融實驗控制（對應 Algorithm 1 四個可關閉點）
# ---------------------------------------------------------------------------

@dataclass
class AblationConfig:
    """消融實驗設定。

    各 flag 對應 Algorithm 1 位置：
    - use_intent_rules   → L01（classify 意圖規則）
    - use_score_gate     → L16（生成前分數閘門）
    - use_sufficiency_gate → L19（充分性閘門 meta.can_answer）
    - use_grounding_check → L20（依據檢查 grounding_check）
    - retrieval_mode     → L06/L15（hybrid / bm25 / dense）

    預設值對應 C_shopassist 完整流程。
    """

    use_intent_rules: bool = True
    use_score_gate: bool = True
    use_sufficiency_gate: bool = True
    use_grounding_check: bool = True
    retrieval_mode: str = "hybrid"  # hybrid / bm25 / dense

    def __post_init__(self) -> None:
        valid_modes = {"hybrid", "bm25", "dense"}
        if self.retrieval_mode not in valid_modes:
            raise ValueError(
                f"retrieval_mode 必須為 {valid_modes}，收到：{self.retrieval_mode!r}"
            )


# ---------------------------------------------------------------------------
# AgentConfig：Agent 執行參數
# ---------------------------------------------------------------------------

@dataclass
class AgentConfig:
    """ShopAssistAgent 執行設定。

    Args:
        llm_config: llm_config.yaml 的內容（字典），若為 None 使用 MockLLMProvider。
        ablation: 消融實驗設定，預設為 C_shopassist 完整流程。
        kb_dir: 知識庫目錄路徑（相對或絕對），預設 "data/knowledge_base"。
        top_k: 檢索 Top-k 數量，預設 5。
        tau_high: 分數閘門高門檻，預設 0.60（P-01 方案 A）。
        tau_low: 分數閘門低門檻，預設 0.55（P-01 方案 A）。
        tau_cov: 關鍵詞覆蓋率門檻，預設 0.40（P-01 方案 A）。
        variant: 實驗版本代號（A_llm_only / B_rag_basic / C_shopassist）。
    """

    llm_config: dict[str, Any] | None = None
    ablation: AblationConfig = field(default_factory=AblationConfig)
    kb_dir: str = "data/knowledge_base"
    top_k: int = 5
    tau_high: float = 0.60
    tau_low: float = 0.55
    tau_cov: float = 0.40
    variant: str = "C_shopassist"  # A_llm_only / B_rag_basic / C_shopassist

    def __post_init__(self) -> None:
        valid_variants = {"A_llm_only", "B_rag_basic", "C_shopassist"}
        if self.variant not in valid_variants:
            raise ValueError(
                f"variant 必須為 {valid_variants}，收到：{self.variant!r}"
            )
        if self.tau_low > self.tau_high:
            raise ValueError(
                f"tau_low ({self.tau_low}) 不得大於 tau_high ({self.tau_high})"
            )


# ---------------------------------------------------------------------------
# 預設實驗版本工廠
# ---------------------------------------------------------------------------

def make_a_llm_only_config(llm_config: dict[str, Any] | None = None) -> AgentConfig:
    """建立 A_llm_only 版本設定（無知識庫、無規則、無閘門）。"""
    return AgentConfig(
        llm_config=llm_config,
        ablation=AblationConfig(
            use_intent_rules=False,
            use_score_gate=False,
            use_sufficiency_gate=False,
            use_grounding_check=False,
            retrieval_mode="hybrid",  # 不實際使用，A 模式跳過 Retriever
        ),
        variant="A_llm_only",
    )


def make_b_rag_basic_config(llm_config: dict[str, Any] | None = None) -> AgentConfig:
    """建立 B_rag_basic 版本設定（有檢索、無閘門、無依據檢查）。"""
    return AgentConfig(
        llm_config=llm_config,
        ablation=AblationConfig(
            use_intent_rules=False,
            use_score_gate=False,
            use_sufficiency_gate=False,
            use_grounding_check=False,
            retrieval_mode="hybrid",
        ),
        variant="B_rag_basic",
    )


def make_c_shopassist_config(llm_config: dict[str, Any] | None = None) -> AgentConfig:
    """建立 C_shopassist 版本設定（完整 Algorithm 1 流程）。"""
    return AgentConfig(
        llm_config=llm_config,
        ablation=AblationConfig(),  # 全部預設 True（完整流程）
        variant="C_shopassist",
    )


# ---------------------------------------------------------------------------
# LLM Config 載入
# ---------------------------------------------------------------------------

_DEFAULT_LLM_CONFIG_PATH = Path("config/llm_config.yaml")
_VALID_LLM_MODES = frozenset({"mock", "real"})
_REAL_PROVIDERS = frozenset({"openai_compatible", "anthropic"})


def get_llm_mode(mode: str | None = None) -> str:
    """取得並驗證 LLM 執行模式（mock | real），預設為 mock。"""
    raw = mode if mode is not None else os.environ.get("SHOPASSIST_LLM_MODE", "mock")
    normalized = str(raw).strip().lower()
    if normalized not in _VALID_LLM_MODES:
        raise ValueError(
            f"不支援的 SHOPASSIST_LLM_MODE：{raw!r}，必須為 'mock' 或 'real'"
        )
    return normalized


def resolve_provider_model(config: dict[str, Any], provider_name: str) -> str:
    """統一解析頂層 model 與 provider 子設定 model，避免顯示與實際不一致。"""
    sub_cfg = config.get(provider_name)
    sub_model = ""
    if isinstance(sub_cfg, dict):
        sub_model = str(sub_cfg.get("model", "") or "").strip()
    top_model = str(config.get("model", "") or "").strip()

    if sub_model and top_model and sub_model != top_model:
        raise ValueError(
            f"llm_config.yaml 頂層 model ({top_model!r}) 與 {provider_name}.model ({sub_model!r}) 不一致"
        )
    return sub_model or top_model


_LOCAL_ENDPOINT_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
_MAX_ALLOWED_RETRIES = 10
_ENV_VAR_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _validate_env_var_name(env_var: Any, provider: str) -> str:
    """驗證 API Key 環境變數名稱格式，避免誤填真實金鑰或非法字串。"""
    if not isinstance(env_var, str):
        raise ValueError(f"Real 模式 {provider}.api_key_env 必須為字串")
    normalized = env_var.strip()
    if not _ENV_VAR_NAME_RE.match(normalized):
        raise ValueError(f"Real 模式 {provider}.api_key_env 格式不合法")
    return normalized


def _validate_endpoint_url(endpoint: str) -> str:
    """驗證 Real 模式 endpoint URL（合法 URL、遠端必須 HTTPS、禁止內嵌帳密）。"""
    parsed = urlparse(endpoint)
    scheme = (parsed.scheme or "").lower()
    hostname = (parsed.hostname or "").lower()
    if scheme not in ("http", "https") or not parsed.netloc or not hostname:
        raise ValueError("Real 模式 openai_compatible.endpoint 必須為合法 URL")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("Real 模式 openai_compatible.endpoint 不得內嵌帳號或金鑰")
    if hostname not in _LOCAL_ENDPOINT_HOSTS and scheme != "https":
        raise ValueError("Real 模式遠端 openai_compatible.endpoint 必須使用 HTTPS")
    return endpoint


def _validate_numeric_params(sub_cfg: dict[str, Any], provider: str) -> None:
    """驗證 Real 模式數值參數（不洩漏完整設定值）。"""
    if "timeout" in sub_cfg and sub_cfg["timeout"] is not None:
        timeout = sub_cfg["timeout"]
        if (
            isinstance(timeout, bool)
            or not isinstance(timeout, (int, float))
            or not math.isfinite(float(timeout))
            or float(timeout) <= 0
        ):
            raise ValueError(f"Real 模式 {provider}.timeout 必須為正數")

    if "max_tokens" in sub_cfg and sub_cfg["max_tokens"] is not None:
        max_tokens = sub_cfg["max_tokens"]
        if isinstance(max_tokens, bool) or not isinstance(max_tokens, int) or max_tokens <= 0:
            raise ValueError(f"Real 模式 {provider}.max_tokens 必須為正整數")

    if "max_retries" in sub_cfg and sub_cfg["max_retries"] is not None:
        max_retries = sub_cfg["max_retries"]
        if (
            isinstance(max_retries, bool)
            or not isinstance(max_retries, int)
            or not (0 <= max_retries <= _MAX_ALLOWED_RETRIES)
        ):
            raise ValueError(
                f"Real 模式 {provider}.max_retries 必須為 0 至 {_MAX_ALLOWED_RETRIES} 的整數"
            )

    if "temperature" in sub_cfg and sub_cfg["temperature"] is not None:
        temperature = sub_cfg["temperature"]
        if (
            isinstance(temperature, bool)
            or not isinstance(temperature, (int, float))
            or not math.isfinite(float(temperature))
        ):
            raise ValueError(f"Real 模式 {provider}.temperature 必須為有限數值")


def load_validated_llm_config(
    path: str | Path | None = None,
    *,
    mode: str | None = None,
) -> dict[str, Any] | None:
    """依明確模式載入並驗證 LLM 設定。

    - mock 模式：強制回傳 None（使用 MockLLMProvider，不觸發真實 API）。
    - real 模式：嚴格驗證設定檔與環境變數，失敗時 fail-fast 拋出例外，不靜默降級。
    """
    effective_mode = get_llm_mode(mode)
    if effective_mode == "mock":
        return None

    config_path = Path(path) if path else _DEFAULT_LLM_CONFIG_PATH
    if not config_path.exists():
        raise FileNotFoundError(f"Real 模式找不到 LLM 設定檔：{config_path}")

    try:
        with open(config_path, encoding="utf-8") as f:
            raw_config = yaml.safe_load(f)
    except Exception as exc:
        raise ValueError(f"Real 模式讀取 LLM 設定檔失敗（{type(exc).__name__}）") from exc

    if not isinstance(raw_config, dict):
        raise ValueError("Real 模式 llm_config.yaml 格式異常，必須為 YAML 物件")

    provider = str(raw_config.get("provider", "") or "").strip().lower()
    if provider == "mock" or not provider:
        raise ValueError("Real 模式不允許使用 provider='mock' 或空值")
    if provider not in _REAL_PROVIDERS:
        raise ValueError(f"Real 模式不支援的 provider：{provider!r}")

    raw_sub = raw_config.get(provider)
    if raw_sub is not None and not isinstance(raw_sub, dict):
        raise ValueError(f"Real 模式 {provider} 設定區段必須為物件")
    sub_cfg = dict(raw_sub) if isinstance(raw_sub, dict) else {}

    resolved_model = resolve_provider_model(raw_config, provider)
    if not resolved_model:
        raise ValueError(f"Real 模式缺少 {provider}.model 設定")

    if provider == "openai_compatible":
        endpoint = str(sub_cfg.get("endpoint", "") or "").strip()
        if not endpoint:
            raise ValueError("Real 模式缺少 openai_compatible.endpoint 設定")
        sub_cfg["endpoint"] = _validate_endpoint_url(endpoint)

        raw_api_key_env = sub_cfg.get("api_key_env")
        if raw_api_key_env is not None and str(raw_api_key_env).strip() != "":
            env_var = _validate_env_var_name(raw_api_key_env, provider)
            sub_cfg["api_key_env"] = env_var
        else:
            env_var = "OPENAI_API_KEY"

        if "extra_body" in sub_cfg and sub_cfg["extra_body"] is not None:
            if not isinstance(sub_cfg["extra_body"], dict):
                raise ValueError("Real 模式 openai_compatible.extra_body 必須為物件")
    else:
        env_var = "ANTHROPIC_API_KEY"

    _validate_numeric_params(sub_cfg, provider)

    if not get_env_api_key(provider, api_key_env=env_var):
        raise EnvironmentError(f"Real 模式缺少必要環境變數：{env_var}")

    sub_cfg["model"] = resolved_model
    normalized = dict(raw_config)
    normalized["provider"] = provider
    normalized["model"] = resolved_model
    normalized[provider] = sub_cfg
    return normalized


def describe_llm_config(llm_config: dict[str, Any] | None) -> tuple[str, str, str]:
    """回傳 (mode, provider, model) 供 UI 與紀錄統一顯示。"""
    if llm_config is None:
        return ("mock", "mock", "MockLLMProvider")
    provider = str(llm_config.get("provider", "mock") or "mock").strip().lower()
    if provider == "mock":
        return ("mock", "mock", "MockLLMProvider")
    model = resolve_provider_model(llm_config, provider) or "unknown"
    return ("real", provider, model)


def load_llm_config(path: str | Path | None = None) -> dict[str, Any] | None:
    """從 YAML 檔案載入 LLM Provider 設定。

    Args:
        path: llm_config.yaml 路徑，若為 None 使用預設路徑。

    Returns:
        設定字典，若檔案不存在或讀取失敗則回傳 None（將使用 MockLLMProvider）。
    """
    config_path = Path(path) if path else _DEFAULT_LLM_CONFIG_PATH

    if not config_path.exists():
        logger.debug("llm_config.yaml 不存在（%s），使用 MockLLMProvider", config_path)
        return None

    try:
        with open(config_path, encoding="utf-8") as f:
            config = yaml.safe_load(f)
        if not isinstance(config, dict):
            logger.warning("llm_config.yaml 格式異常，使用 MockLLMProvider")
            return None
        # 確認 provider 為 mock 才繼續（開發期間預設）
        provider = config.get("provider", "mock").lower()
        if provider != "mock":
            logger.info("LLM provider = %s（真實 API，需 API Key）", provider)
        return config
    except Exception as e:
        logger.warning("讀取 llm_config.yaml 失敗：%s，使用 MockLLMProvider", e)
        return None


def get_env_api_key(provider: str, *, api_key_env: str | None = None) -> str:
    """從環境變數取得 API Key（不寫死於程式碼）。

    Args:
        provider: "openai_compatible" 或 "anthropic"
        api_key_env: openai_compatible 選用環境變數名稱，預設 "OPENAI_API_KEY"。

    Returns:
        API Key 字串，未設定時回傳空字串。
    """
    if provider == "openai_compatible":
        env_var = str(api_key_env).strip() if api_key_env is not None and str(api_key_env).strip() else "OPENAI_API_KEY"
        if not _ENV_VAR_NAME_RE.match(env_var):
            return ""
        return os.environ.get(env_var, "")
    elif provider == "anthropic":
        return os.environ.get("ANTHROPIC_API_KEY", "")
    return ""
