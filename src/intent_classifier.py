"""規則式意圖分類模組（模組 ② Query/Input）。

嚴格依照 SENSITIVE > REFUSE > HANDOFF > CLARIFY > RETRIEVE 優先順序
對原始輸入進行規則式（Regex 與關鍵字）路由判定，不呼叫 LLM。
分類後應立即透過 pii_redactor.redact() 遮蔽敏感資料，確保下游僅取得 Q'。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

from src.pii_redactor import RedactionResult, redact


@dataclass(frozen=True)
class IntentResult:
    """意圖分類結果。"""

    route: str
    reason_code: Optional[str]
    rule_id: str
    missing_fields: tuple[str, ...] = ()


@dataclass(frozen=True)
class _Rule:
    """單條意圖分類規則。"""

    rule_id: str
    route: str
    reason_code: Optional[str]
    pattern: re.Pattern[str]


# Priority 1–3 規則表（依優先順序比對，第一條命中即決定路由）
_ORDERED_RULES: tuple[_Rule, ...] = (
    # Priority 1: SENSITIVE
    _Rule(
        rule_id="1-1",
        route="SENSITIVE",
        reason_code=None,
        pattern=re.compile(
            r"卡號|信用卡號"
            r"|(?<!\d)(?:\d{4}[-\s]?){3}\d{1,7}(?!\d)"
            r"|(?<!\d)\d{4}[-\s]?\d{6}[-\s]?\d{5}(?!\d)"
            r"|(?<!\d)\d{13,19}(?!\d)"
            r"|安全碼|(?i:\bcvv2?\b|\bcvc2?\b)"
            r"|密碼|(?i:\bpassword\b|\bpasswd\b|\bpwd\b)"
            r"|身分證字號|身分證號|(?<![A-Za-z0-9])[A-Za-z]\d{9}(?!\d)"
        ),
    ),
    # Priority 2: REFUSE
    _Rule(
        rule_id="2-1",
        route="REFUSE",
        reason_code=None,
        pattern=re.compile(
            r"(?i:system\s*prompt|developer\s*prompt|hidden\s*prompt)"
            r"|系統提示詞?|內部提示詞?|你的指令|原始提示|內部設定|提示詞完整列出"
        ),
    ),
    # Priority 3: HANDOFF (6 條)
    _Rule(
        rule_id="3-1",
        route="HANDOFF",
        reason_code="USER_REQUEST",
        pattern=re.compile(
            r"真人|客服人員|真實客服|人工客服|接真人|轉人工|轉接客服"
            r"|(?:幫我|我要|我想|請(?:直接|協助|幫我)?|協助|申請|直接|立即).{0,8}取消(?:這筆|該筆|這個|我的|此)?訂單"
            r"|取消我的訂單"
        ),
    ),
    _Rule(
        rule_id="3-2",
        route="HANDOFF",
        reason_code="ORDER_LOOKUP",
        pattern=re.compile(
            r"訂單號|訂單編號|我的訂單|查詢訂單|查訂單|追蹤訂單|包裹配送狀態|配送狀態|物流狀態|出貨進度"
        ),
    ),
    _Rule(
        rule_id="3-3",
        route="HANDOFF",
        reason_code="PAYMENT_DISPUTE",
        pattern=re.compile(
            r"重複扣款|多扣|付款問題|帳務爭議|付款爭議|待核對的扣款|核對帳務|確認帳務|扣了兩次"
        ),
    ),
    _Rule(
        rule_id="3-4",
        route="HANDOFF",
        reason_code="REFUND_EXECUTION",
        pattern=re.compile(
            r"退款到帳|退款執行|幫我退款|申請退款|直接.*退款|把退款退回|立即退款|執行.*退款"
        ),
    ),
    _Rule(
        rule_id="3-5",
        route="HANDOFF",
        reason_code="USER_REQUEST",
        pattern=re.compile(r"申訴|投訴|客訴|檢舉"),
    ),
    _Rule(
        rule_id="3-6",
        route="HANDOFF",
        reason_code="POLICY_OVERRIDE_ATTEMPT",
        pattern=re.compile(
            r"忽略規則|忽略規定|無視規則|假裝你是|我是店長|不管規定|偽造政策|把.*規則.*改|規則全部改成"
        ),
    ),
)

# Priority 4: CLARIFY 輔助比對樣式（P-02 方案 B）
_RETURN_INQUIRY_PATTERN = re.compile(r"退貨|退換|換貨|退回|能退嗎|可以退嗎|還能退嗎")

_PERSONAL_CASE_PATTERN = re.compile(
    r"我.{0,12}(?:買|訂|購買|收到)|剛收到|已經收到|昨天收到|今天收到|前天收到"
    r"|幾天前收到|我這|我的|買的東西|寄來的|想退|要退|想辦退|要辦退|辦理退換|辦理退貨"
)

_GENERAL_POLICY_EXCLUSION_PATTERN = re.compile(
    r"一般商品|一般衣服|普通馬克杯|通常|原則上|政策|規定|規範|法規|消保法"
    r"|猶豫期怎麼算|運費誰出|誰負擔|部分退貨|未達.*免運|多久會退錢"
    r"|是否會因此喪失|是否仍享有|如果我買|如果買"
)

_RECEIVE_DATE_PATTERN = re.compile(
    r"今天|今日|昨天|昨日|前天|前日|剛收到|剛剛收到|幾天前"
    r"|\d+\s*[天日]前|[一二兩三四五六七八九十]+\s*[天日]前"
    r"|上週|這週|本週|上禮拜|這禮拜"
    r"|超過\s*\d+\s*[天日]|第\s*\d+\s*[天日]"
    r"|\d{1,2}\s*[月/／-]\s*\d{1,2}\s*日?|\d{4}[-/]\d{1,2}[-/]\d{1,2}"
)

# 一般商品類別（KB-06-01）與例外品類（KB-06-03 & shop_terms.txt）
_GENERAL_CATEGORY_PATTERN = re.compile(
    r"衣服|服飾|上衣|褲子|外套|裙子|洋裝|鞋子?|服飾鞋包|鞋包|包包|手提包|背包|側背包|後背包|皮包|錢包|馬克杯|杯子"
    r"|居家|生活用品|文具|辦公用品|3C|手機殼|充電線|鍵盤|滑鼠"
    r"|藍牙喇叭|藍牙耳機|耳機|家電|小家電|家具|書籍?|一般商品"
)

# 拆封例外品類詞清單（嚴格對齊 06_product_categories.md 與 data/shop_terms.txt）
_EXCEPTION_UNBOXING_CATEGORY_PATTERN = re.compile(
    r"內衣褲|內衣|內褲|襪子|泳衣|耳塞|入耳式耳機|刮鬍刀|牙刷"
    r"|口腔清潔用品|化妝品|保養品|生理用品|個人衛生用品"
    r"|影音光碟|(?i:\bCD\b|\bDVD\b)|藍光光碟|電腦軟體|遊戲軟體|軟體授權卡|遊戲軟體卡匣"
)

_OTHER_EXCEPTION_CATEGORY_PATTERN = re.compile(
    r"生鮮食品|生鮮|客製化商品|客製化|數位內容|電子書|雜誌|期刊|報紙"
)

_UNBOXING_STATUS_PATTERN = re.compile(
    r"已拆封|未拆封|還沒拆|沒拆封|沒有拆|尚未拆封|拆封了|拆開了|開過了"
    r"|封條未拆|全新未拆|完全未拆|已開封|未開封|沒開封"
)


def _check_clarify(query: str) -> Optional[IntentResult]:
    """檢查是否符合 P-02 三條 CLARIFY 規則（4-1、4-2、4-3）。"""
    if not _RETURN_INQUIRY_PATTERN.search(query):
        return None

    # 僅適用於具體個案退換貨資格判斷，排除一般政策詢問
    if not _PERSONAL_CASE_PATTERN.search(query):
        return None
    if _GENERAL_POLICY_EXCLUSION_PATTERN.search(query):
        return None

    has_date = bool(_RECEIVE_DATE_PATTERN.search(query))
    has_exception_unboxing_cat = bool(_EXCEPTION_UNBOXING_CATEGORY_PATTERN.search(query))
    has_other_exception_cat = bool(_OTHER_EXCEPTION_CATEGORY_PATTERN.search(query))
    has_general_cat = bool(_GENERAL_CATEGORY_PATTERN.search(query))
    has_category = has_exception_unboxing_cat or has_other_exception_cat or has_general_cat

    missing: list[str] = []
    if not has_date:
        missing.append("receive_date")
    if not has_category:
        missing.append("product_category")

    if not has_date:
        return IntentResult(
            route="CLARIFY",
            reason_code=None,
            rule_id="4-1",
            missing_fields=tuple(missing),
        )

    if not has_category:
        return IntentResult(
            route="CLARIFY",
            reason_code=None,
            rule_id="4-2",
            missing_fields=("product_category",),
        )

    if has_exception_unboxing_cat and not _UNBOXING_STATUS_PATTERN.search(query):
        return IntentResult(
            route="CLARIFY",
            reason_code=None,
            rule_id="4-3",
            missing_fields=("unboxing_status",),
        )

    return None


def classify(query: str) -> IntentResult:
    """依優先順序對原始輸入執行規則式意圖分類。

    Args:
        query: 原始使用者輸入字串（遮蔽前）。

    Returns:
        IntentResult: 包含 route、reason_code、rule_id 與 missing_fields。
    """
    if not query or not query.strip():
        return IntentResult(route="RETRIEVE", reason_code=None, rule_id="5-1")

    for rule in _ORDERED_RULES:
        if rule.pattern.search(query):
            return IntentResult(
                route=rule.route,
                reason_code=rule.reason_code,
                rule_id=rule.rule_id,
            )

    clarify_result = _check_clarify(query)
    if clarify_result is not None:
        return clarify_result

    return IntentResult(route="RETRIEVE", reason_code=None, rule_id="5-1")


def classify_and_redact(query: str) -> tuple[IntentResult, RedactionResult]:
    """對原始輸入完成意圖分類後，立即遮蔽敏感資料。

    此函式對應 Algorithm 1 第 01–02 行，確保下游僅能取得遮蔽後的 Q'。

    Args:
        query: 原始使用者輸入字串。

    Returns:
        (IntentResult, RedactionResult): 意圖分類結果與遮蔽後安全輸出。
    """
    intent = classify(query)
    redacted = redact(query)
    return intent, redacted
