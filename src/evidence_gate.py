"""ShopAssist 模組 ⑤：證據閘門（Evidence Gate）。

提供兩道程式化閘門以控制拒答邊界：
1. score_gate：生成前依檢索訊號（dense_top、coverage、bm25_hits）過濾明顯無關問題。
2. sufficiency_gate：生成後依 C05 解析之 Metadata 判斷證據是否足以回答。
"""

from __future__ import annotations

from typing import Any

DEFAULT_TAU_HIGH: float = 0.60
DEFAULT_TAU_LOW: float = 0.55
DEFAULT_TAU_COV: float = 0.40


def score_gate(
    dense_top: float | None,
    coverage: float,
    bm25_hits: int,
    tau_high: float = DEFAULT_TAU_HIGH,
    tau_low: float = DEFAULT_TAU_LOW,
    tau_cov: float = DEFAULT_TAU_COV,
) -> bool:
    """生成前分數閘門。

    Args:
        dense_top: Top-k 中最高的原始 cosine similarity（範圍 [-1.0, 1.0]），
            若 Dense 不可用或為 BM25-only 模式則為 None。不得傳入 RRF 分數。
        coverage: 問題關鍵詞出現在 Top-k chunk 中的比例（0.0–1.0）。
        bm25_hits: Top-k 中 BM25 分數大於 0 的命中筆數。
        tau_high: Dense 高門檻（預設 0.60）。
        tau_low: Dense 低門檻（預設 0.55），須滿足 tau_low <= tau_high。
        tau_cov: 關鍵詞覆蓋率門檻（預設 0.40）。

    Returns:
        bool: True 表示通過閘門進入生成階段；False 表示證據不足應拒答。
    """
    if tau_low > tau_high:
        raise ValueError(f"無效門檻設定：tau_low ({tau_low}) 不得大於 tau_high ({tau_high})")

    if dense_top is None:
        return bm25_hits >= 1 and coverage >= tau_cov

    if dense_top >= tau_high:
        return True

    if tau_low <= dense_top < tau_high and coverage >= tau_cov:
        return True

    return False


def sufficiency_gate(meta: dict[str, Any] | None) -> bool:
    """生成後充分性閘門。

    Args:
        meta: C05 解析 <<ANSWER_META>> 後傳入的字典；若解析失敗或缺失則為 None。

    Returns:
        bool: 僅當 meta 為字典且 meta.get("can_answer") is True（嚴格布林 True）時回傳 True。
    """
    if not isinstance(meta, dict):
        return False
    return meta.get("can_answer") is True
