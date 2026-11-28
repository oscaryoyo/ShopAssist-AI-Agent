"""個資與敏感資料遮蔽模組（模組 ② Query/Input）。

依 PCI DSS 與台灣個人資料保護法規範，在問題進入檢索、LLM、工單或日誌前，
即時遮蔽信用卡號、安全碼（CVV/CVC）、密碼、身分證字號、手機號碼與 Email。
本模組絕不將原始敏感字串寫入日誌或回傳結構中。
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RedactionResult:
    """個資遮蔽結果（僅包含遮蔽後文字與遮蔽類型標籤）。"""

    redacted_text: str
    redacted_types: tuple[str, ...]

    @property
    def has_redactions(self) -> bool:
        """是否偵測並遮蔽任何敏感資料。"""
        return bool(self.redacted_types)


# 遮蔽規則依序套用：Email 與卡號優先，避免長數字被手機規則誤切
_REDACTION_PATTERNS: tuple[tuple[str, re.Pattern[str], str], ...] = (
    (
        "EMAIL",
        re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
        "[EMAIL_REDACTED]",
    ),
    (
        "CARD",
        re.compile(
            r"(?<!\d)(?:\d{4}[-\s]?){3}\d{1,7}(?!\d)"
            r"|(?<!\d)\d{4}[-\s]?\d{6}[-\s]?\d{5}(?!\d)"
            r"|(?<!\d)\d{13,19}(?!\d)"
        ),
        "[CARD_REDACTED]",
    ),
    (
        "CVV",
        re.compile(
            r"(?:(?i:cvv2?|cvc2?)|安全碼|卡片背面末三碼|背面末三碼)"
            r"\s*(?:是|為|[:：=])?\s*\d{3,4}(?!\d)"
        ),
        "[CVV_REDACTED]",
    ),
    (
        "PASSWORD",
        re.compile(
            r"(?:登入密碼|帳號密碼|提款密碼|交易密碼|密碼|(?i:password|passwd|pwd|pin))"
            r"(?:\s*[:：=]\s*|\s+(?:是|為)?\s*|(?:是|為)\s*)"
            r"[^\s，。；;！？]+"
        ),
        "[PASSWORD_REDACTED]",
    ),
    (
        "ID",
        re.compile(r"(?<![A-Za-z0-9])[A-Za-z]\d{9}(?!\d)"),
        "[ID_REDACTED]",
    ),
    (
        "PHONE",
        re.compile(r"(?<!\d)09\d{2}[-\s]?\d{3}[-\s]?\d{3}(?!\d)"),
        "[PHONE_REDACTED]",
    ),
)


def redact(query: str) -> RedactionResult:
    """遮蔽使用者輸入中的敏感資料與個資。

    Args:
        query: 原始使用者輸入字串。

    Returns:
        RedactionResult: 僅包含遮蔽後文字與遮蔽類型標籤（不含任何原始敏感值）。
    """
    if not query:
        return RedactionResult(redacted_text="", redacted_types=())

    redacted_text = query
    found_types: list[str] = []

    for pii_type, pattern, replacement in _REDACTION_PATTERNS:
        new_text, count = pattern.subn(replacement, redacted_text)
        if count > 0:
            redacted_text = new_text
            found_types.append(pii_type)

    if found_types:
        # 僅記錄遮蔽類型，嚴禁記錄原始輸入或敏感字串
        logger.debug("Redacted sensitive types: %s", ",".join(found_types))

    return RedactionResult(
        redacted_text=redacted_text,
        redacted_types=tuple(found_types),
    )
