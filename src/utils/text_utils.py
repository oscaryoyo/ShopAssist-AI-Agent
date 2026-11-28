"""繁體中文斷詞、數字正規化與詞彙覆蓋率計算工具。"""

from __future__ import annotations

import re
from pathlib import Path

import jieba

_DICT_INITIALIZED = False

_CHINESE_DIGITS = {
    "零": 0,
    "〇": 0,
    "一": 1,
    "二": 2,
    "兩": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
}

_CHINESE_UNITS = {
    "十": 10,
    "百": 100,
    "千": 1000,
    "萬": 10000,
}

_NUM_UNIT_PATTERN = re.compile(
    r"([零〇一二兩三四五六七八九十百千萬]+)(?=(?:個?月|日|天|小時|年|元|塊|張|次|件|%|％))"
)

_PUNCT_PATTERN = re.compile(r"^[\s\W_]+$", re.UNICODE)

_STOPWORDS = frozenset({
    "的", "了", "嗎", "呢", "啊", "吧", "呀", "是", "在", "有", "和", "與",
    "及", "或", "我", "你", "他", "她", "它", "我們", "你們", "請問", "想",
    "要", "會", "能", "可以", "嗎", "什麼", "怎麼", "多少", "哪", "這", "那",
    "如果", "若", "就", "都", "也", "還", "很", "太", "把", "被", "給", "跟",
})


def load_jieba_dict(
    shop_terms_path: str | Path = "data/shop_terms.txt",
    big_dict_path: str | Path | None = None,
) -> None:
    """載入繁體字典（dict.txt.big）與商店自訂詞典（shop_terms.txt）。"""
    global _DICT_INITIALIZED
    if _DICT_INITIALIZED:
        return

    if big_dict_path and Path(big_dict_path).exists():
        jieba.set_dictionary(str(big_dict_path))
    else:
        jieba_dir = Path(jieba.__file__).resolve().parent
        candidate = jieba_dir / "dict.txt.big"
        if candidate.exists():
            jieba.set_dictionary(str(candidate))

    terms_file = Path(shop_terms_path)
    if terms_file.exists():
        jieba.load_userdict(str(terms_file))

    _DICT_INITIALIZED = True


def _chinese_to_int(cn: str) -> int | None:
    """將中文數字字串轉為整數，無法解析時回傳 None。"""
    if not cn:
        return None
    total = 0
    section = 0
    number = 0
    has_digit = False

    for ch in cn:
        if ch in _CHINESE_DIGITS:
            number = _CHINESE_DIGITS[ch]
            has_digit = True
        elif ch in _CHINESE_UNITS:
            unit = _CHINESE_UNITS[ch]
            if unit == 10000:
                section = (section + number) * unit
                total += section
                section = 0
            else:
                if number == 0 and not has_digit:
                    number = 1
                section += number * unit
            number = 0
            has_digit = True
        else:
            return None

    return total + section + number


def normalize_chinese_numbers(text: str) -> str:
    """將帶政策單位的中文數字轉為阿拉伯數字，避免破壞一般詞彙語意。"""
    def _replace(match: re.Match[str]) -> str:
        val = _chinese_to_int(match.group(1))
        return str(val) if val is not None else match.group(0)

    return _NUM_UNIT_PATTERN.sub(_replace, text)


def tokenize(text: str, mode: str = "search") -> list[str]:
    """對輸入文字進行數字正規化與 jieba 斷詞，過濾空白與純標點。"""
    load_jieba_dict()
    normalized = normalize_chinese_numbers(text)
    if mode == "search":
        raw_tokens = jieba.cut_for_search(normalized)
    else:
        raw_tokens = jieba.cut(normalized)

    return [
        tok.strip().lower()
        for tok in raw_tokens
        if tok.strip() and not _PUNCT_PATTERN.match(tok.strip())
    ]


def compute_coverage(query: str, chunks: list[dict]) -> float:
    """計算查詢去除虛詞後，出現在 Top-k chunk 文字中的詞彙比例。"""
    query_tokens = [
        tok for tok in tokenize(query, mode="default")
        if tok not in _STOPWORDS
    ]
    if not query_tokens:
        return 0.0

    unique_tokens = set(query_tokens)
    combined_text = " ".join(
        f"{c.get('title', '')} {c.get('content', '')}" for c in chunks
    )
    normalized_text = normalize_chinese_numbers(combined_text).lower()
    chunk_tokens = set(tokenize(combined_text, mode="search"))

    hits = sum(
        1 for tok in unique_tokens
        if tok in chunk_tokens or tok in normalized_text
    )
    return hits / len(unique_tokens)
