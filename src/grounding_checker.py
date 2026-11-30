"""ShopAssist 模組 ⑦：依據檢查（Grounding Checker）。

提供兩種詞彙比對層次的依據檢查：
1. check_citation_validity：引用有效性（Chunk ID 存在於 Top-k）
2. check_number_grounding：數字依據（回答中的數字必須能追溯至引用 chunk 或 Q'）
3. grounding_check：組合函式，供 C06 Agent 呼叫

已知限制：
- 詞彙比對無法偵測語意矛盾（如「七日」→「十日」）
- 數字存在不代表語意正確
- 使用者輸入的數字（Q'）不保證是有效商店政策數字
"""

from __future__ import annotations

import logging
import re
from typing import Any

from src.utils.text_utils import normalize_chinese_numbers

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 常數
# ---------------------------------------------------------------------------

# 匹配 Chunk ID 格式（如 KB-01-02、KB-02-03）中的數字，用於排除
_CHUNK_ID_RE = re.compile(r"\bKB-\d+-\d+\b")

# 匹配阿拉伯數字（含千分位逗號、小數點、百分比）
# 使用前後邊界避免子字串誤匹配（如 7 命中 17、100 命中 1000）
_ARABIC_NUM_RE = re.compile(
    r"(?<![0-9,.])"          # 前面不是數字/逗號/小數點
    r"(\d{1,3}(?:,\d{3})*"  # 千分位格式（如 1,000）
    r"(?:\.\d+)?"            # 可選小數
    r"(?:%|％)?"             # 可選百分比
    r"|\d+(?:\.\d+)?(?:%|％)?)"  # 一般數字
    r"(?![0-9,.])"           # 後面不是數字/逗號/小數點
)

# 中文數字與單位的正則（僅含數量意義的數字詞）
_CHINESE_NUM_PATTERN = re.compile(
    r"[零〇一二兩三四五六七八九十百千萬]+"
    r"(?=(?:個?月|日|天|小時|年|元|塊|張|次|件|%|％)?)"
)


def _mask_chunk_ids(text: str) -> str:
    """將 Chunk ID 格式（KB-xx-xx）遮蔽，避免其中的數字被誤判為政策數字。"""
    return _CHUNK_ID_RE.sub("KB-MASKED", text)


def _extract_numbers(text: str) -> set[str]:
    """從文字中提取數字 token 集合。

    流程：
    1. 遮蔽 Chunk ID 格式，排除引用標記中的數字
    2. 中文數字正規化（七→7、十五→15）
    3. 提取阿拉伯數字（含千分位、小數、百分比）

    Returns:
        數字字串集合（已正規化為阿拉伯數字字串）。
    """
    masked = _mask_chunk_ids(text)
    normalized = normalize_chinese_numbers(masked)

    numbers: set[str] = set()

    # 提取阿拉伯數字（含原始文字中的數字與中文轉換後的數字）
    for match in _ARABIC_NUM_RE.finditer(normalized):
        num_str = match.group(0)
        # 移除千分位逗號以統一格式
        clean = num_str.replace(",", "")
        numbers.add(clean)

    return numbers


def _build_source_text(
    citations: list[str],
    chunks: dict[str, str],
    allowed_sources: str,
) -> str:
    """建立數字比對的來源文字。

    只使用實際引用 chunk 的內容（不包含未引用的 Top-k chunk）。
    """
    parts: list[str] = []
    for cid in citations:
        content = chunks.get(cid, "")
        if content:
            parts.append(content)
    if allowed_sources:
        parts.append(allowed_sources)
    return " ".join(parts)


def _number_in_source(num: str, source_normalized: str) -> bool:
    """使用完整 token 邊界比對，避免 7 命中 17、100 命中 1000。"""
    pattern = re.compile(
        r"(?<![0-9,.])" + re.escape(num) + r"(?![0-9,.])"
    )
    return bool(pattern.search(source_normalized))


# ---------------------------------------------------------------------------
# 引用有效性
# ---------------------------------------------------------------------------

def check_citation_validity(
    citations: list[str],
    top_k_ids: list[str],
    chunks: dict[str, str] | None = None,
    require_citations_for_answered: bool = True,
) -> bool:
    """檢查所有引用的 Chunk ID 是否屬於本次 Top-k 檢索結果。

    增強版安全檢查：
    - 引用型別異常（非字串）不得放行
    - 不存在於 chunks dict 的 chunk_id 不得放行
    - 若 require_citations_for_answered=True 且引用為空，視為失效

    Args:
        citations: LLM 回傳的引用 Chunk ID list。
        top_k_ids: 本次檢索的 Top-k Chunk ID list。
        chunks: 知識庫 chunk dict（chunk_id → content），用於驗證 ID 存在性。
            若為 None，只驗證 top_k_ids 包含關係。
        require_citations_for_answered: 若為 True，空 citations 視為無效。

    Returns:
        bool: True 表示所有引用均有效；False 表示有無效引用。
    """
    # 型別檢查
    if not isinstance(citations, list):
        logger.warning("check_citation_validity: citations 型別異常（%s）", type(citations))
        return False

    # 空引用檢查
    if require_citations_for_answered and not citations:
        logger.warning("check_citation_validity: citations 為空，視為引用無效")
        return False

    # 若引用為空且不要求必填（如 HANDOFF 路徑），視為有效
    if not citations:
        return True

    top_k_set = set(top_k_ids)

    for cid in citations:
        # 型別異常
        if not isinstance(cid, str):
            logger.warning("check_citation_validity: 引用元素型別異常（%s）", type(cid))
            return False

        # 不在 Top-k 中
        if cid not in top_k_set:
            logger.warning("check_citation_validity: 引用 %s 不在 Top-k 中", cid)
            return False

        # 不存在於 chunks dict
        if chunks is not None and cid not in chunks:
            logger.warning("check_citation_validity: 引用 %s 不存在於知識庫", cid)
            return False

    return True


# ---------------------------------------------------------------------------
# 數字依據
# ---------------------------------------------------------------------------

def check_number_grounding(
    answer: str,
    citations: list[str],
    chunks: dict[str, str],
    allowed_sources: str = "",
) -> bool:
    """檢查回答中所有政策數字均有依據。

    數字來源：
    - 實際引用 chunk 的內容（citations 指定）
    - allowed_sources（通常為 Q'，遮蔽後的使用者問題）

    兩種呼叫情境（Proposal §5.⑦）：
    - 一般 ANSWERED：allowed_sources = Q'（允許顧客問題中的日期）
    - HANDOFF 前政策說明：allowed_sources = ""（數字只能來自 chunk）

    Args:
        answer: LLM 回答正文（已從 parse_answer_meta 分離）。
        citations: LLM 回傳的引用 Chunk ID list。
        chunks: 知識庫 chunk dict（chunk_id → content）。
        allowed_sources: 允許的額外數字來源（通常為 Q'）。

    Returns:
        bool: True 表示所有數字均有依據；False 表示有數字無法追溯。
    """
    if not isinstance(answer, str):
        return False

    # 提取回答中的數字
    answer_numbers = _extract_numbers(answer)

    if not answer_numbers:
        return True  # 無數字，自動通過

    # 建立來源文字
    source_text = _build_source_text(citations, chunks, allowed_sources)
    # 對來源文字也進行相同的正規化
    source_normalized = normalize_chinese_numbers(_mask_chunk_ids(source_text))

    for num in answer_numbers:
        if not _number_in_source(num, source_normalized):
            logger.warning("check_number_grounding: 數字 '%s' 無法追溯至引用來源", num)
            return False

    return True


# ---------------------------------------------------------------------------
# 組合函式（供 C06 使用）
# ---------------------------------------------------------------------------

def grounding_check(
    answer: str,
    meta: dict[str, Any] | None,
    top_k_ids: list[str],
    chunks: dict[str, str],
    allowed_sources: str = "",
) -> tuple[bool, str]:
    """組合引用有效性與數字依據檢查，供 C06 Agent 呼叫。

    若 meta 為 None（解析失敗），直接回傳 False（應 ABSTAIN）。

    Args:
        answer: LLM 回答正文。
        meta: parse_answer_meta 解析後的 Metadata dict，或 None。
        top_k_ids: 本次檢索的 Top-k Chunk ID list。
        chunks: 知識庫 chunk dict（chunk_id → content）。
        allowed_sources: 允許的額外數字來源（一般 ANSWERED 傳 Q'，HANDOFF 前傳 ""）。

    Returns:
        (passed: bool, reason: str) — passed=True 表示通過所有依據檢查。
    """
    if meta is None:
        return False, "metadata_parse_failed"

    if not isinstance(meta, dict):
        return False, "metadata_invalid_type"

    citations: list[str] = meta.get("citations", [])
    can_answer: bool = meta.get("can_answer", False)

    # can_answer=False 的情況由 sufficiency_gate 處理，grounding_check 不重複判斷
    # 但若 can_answer=True，則必須通過 citation validity
    if can_answer:
        if not check_citation_validity(citations, top_k_ids, chunks):
            return False, "citation_invalid"

        if not check_number_grounding(answer, citations, chunks, allowed_sources):
            return False, "number_ungrounded"

    return True, "ok"
