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
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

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


def get_env_api_key(provider: str) -> str:
    """從環境變數取得 API Key（不寫死於程式碼）。

    Args:
        provider: "openai_compatible" 或 "anthropic"

    Returns:
        API Key 字串，未設定時回傳空字串。
    """
    if provider == "openai_compatible":
        return os.environ.get("OPENAI_API_KEY", "")
    elif provider == "anthropic":
        return os.environ.get("ANTHROPIC_API_KEY", "")
    return ""
