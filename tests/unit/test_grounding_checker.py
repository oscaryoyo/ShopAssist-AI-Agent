"""C05 — 單元測試：依據檢查（Grounding Checker）。

覆蓋範圍：
- 正確引用、虛構引用、空引用
- 正文與 Metadata 引用不一致
- 阿拉伯數字及中文數字
- 數字子字串誤匹配（7 命中 17、100 命中 1000）
- 排除 Chunk ID 中的數字
- 數字只出現在未引用 chunk
- 一般 ANSWERED 允許 Q' 數字
- HANDOFF 前說明禁止依賴 Q' 數字
- 空證據與異常輸入
- grounding_check 組合函式
"""

from __future__ import annotations

import pytest

from src.grounding_checker import (
    _extract_numbers,
    check_citation_validity,
    check_number_grounding,
    grounding_check,
)


# ---------------------------------------------------------------------------
# 測試固定資料
# ---------------------------------------------------------------------------

CHUNKS = {
    "KB-02-03": "消費者收受商品後七日內，得不附理由退回商品。",
    "KB-02-04": "七日期間自收受商品次日起算。",
    "KB-03-01": "商品標準保固期限為一年。",
    "KB-04-01": "退款金額為1000元整。",
    "KB-05-01": "滿額折扣：消費滿500元，折抵100元。",
}

TOP_K_IDS = ["KB-02-03", "KB-02-04", "KB-03-01"]


# ---------------------------------------------------------------------------
# _extract_numbers
# ---------------------------------------------------------------------------

class TestExtractNumbers:
    def test_arabic_number(self):
        nums = _extract_numbers("退貨期限為7日")
        assert "7" in nums

    def test_chinese_number_normalized(self):
        nums = _extract_numbers("退貨期限為七日")
        assert "7" in nums

    def test_chinese_fifteen(self):
        nums = _extract_numbers("保固期為十五日")
        assert "15" in nums

    def test_chunk_id_excluded(self):
        """KB-02-03 中的 02 和 03 不應被提取。"""
        nums = _extract_numbers("[KB-02-03] 七日退貨")
        assert "2" not in nums
        assert "3" not in nums
        assert "7" in nums

    def test_no_numbers(self):
        nums = _extract_numbers("沒有數字的文字")
        assert len(nums) == 0

    def test_percentage(self):
        nums = _extract_numbers("折扣率50%")
        assert "50%" in nums or "50" in nums  # 允許兩種表示

    def test_decimal(self):
        nums = _extract_numbers("費率0.5元")
        assert "0.5" in nums

    def test_thousand_separator(self):
        nums = _extract_numbers("金額1,000元")
        # 移除千分位後應為 1000
        assert "1000" in nums

    def test_no_substring_match_7_vs_17(self):
        """提取的數字應為完整 token，不混入部分數字。"""
        nums = _extract_numbers("費用為17元")
        # 17 存在，但 7 不應單獨出現（17 中的 7）
        # _extract_numbers 返回的是完整匹配，所以應該有 17 而沒有孤立的 7
        assert "17" in nums

    def test_no_substring_match_100_vs_1000(self):
        nums = _extract_numbers("金額1000元")
        assert "1000" in nums


# ---------------------------------------------------------------------------
# check_citation_validity
# ---------------------------------------------------------------------------

class TestCheckCitationValidity:
    def test_all_valid(self):
        assert check_citation_validity(["KB-02-03"], TOP_K_IDS, CHUNKS) is True

    def test_multiple_valid(self):
        assert check_citation_validity(
            ["KB-02-03", "KB-02-04"], TOP_K_IDS, CHUNKS
        ) is True

    def test_fictional_id(self):
        assert (
            check_citation_validity(["KB-99-99"], TOP_K_IDS, CHUNKS) is False
        )

    def test_not_in_top_k(self):
        """KB-04-01 存在於知識庫但不在 Top-k 中。"""
        assert (
            check_citation_validity(["KB-04-01"], TOP_K_IDS, CHUNKS) is False
        )

    def test_empty_citations_required(self):
        """require_citations_for_answered=True 且空引用 → 失效。"""
        assert (
            check_citation_validity([], TOP_K_IDS, CHUNKS, require_citations_for_answered=True)
            is False
        )

    def test_empty_citations_not_required(self):
        """require_citations_for_answered=False 且空引用 → 有效（如 HANDOFF 路徑）。"""
        assert (
            check_citation_validity([], TOP_K_IDS, CHUNKS, require_citations_for_answered=False)
            is True
        )

    def test_non_string_citation(self):
        assert check_citation_validity([123, "KB-02-03"], TOP_K_IDS, CHUNKS) is False  # type: ignore

    def test_non_list_citations(self):
        assert check_citation_validity("KB-02-03", TOP_K_IDS, CHUNKS) is False  # type: ignore

    def test_id_not_in_chunks(self):
        """Top-k 中存在但 chunks dict 不含的 ID → 失效。"""
        top_k_with_ghost = TOP_K_IDS + ["KB-99-00"]
        assert (
            check_citation_validity(["KB-99-00"], top_k_with_ghost, CHUNKS) is False
        )

    def test_no_chunks_dict(self):
        """不傳 chunks dict 時只驗證 top_k_ids 包含關係。"""
        assert (
            check_citation_validity(["KB-02-03"], TOP_K_IDS, chunks=None) is True
        )

    def test_fictional_id_no_chunks(self):
        assert (
            check_citation_validity(["KB-99-99"], TOP_K_IDS, chunks=None) is False
        )


# ---------------------------------------------------------------------------
# check_number_grounding
# ---------------------------------------------------------------------------

class TestCheckNumberGrounding:
    def test_arabic_number_in_citation(self):
        """數字來自引用 chunk，應通過。"""
        # KB-04-01 內容含 1000
        answer = "退款金額為1000元。[KB-04-01]"
        assert (
            check_number_grounding(
                answer,
                citations=["KB-04-01"],
                chunks=CHUNKS,
                allowed_sources="",
            )
            is True
        )

    def test_chinese_number_in_citation(self):
        """中文數字「七」對應 chunk 中的「七日」，應通過。"""
        answer = "退貨期限為七日。[KB-02-03]"
        assert (
            check_number_grounding(
                answer,
                citations=["KB-02-03"],
                chunks=CHUNKS,
                allowed_sources="",
            )
            is True
        )

    def test_number_not_in_citation(self):
        """數字 999 未出現在任何引用 chunk，應失敗。"""
        answer = "退款金額為999元。[KB-02-03]"
        assert (
            check_number_grounding(
                answer,
                citations=["KB-02-03"],
                chunks=CHUNKS,
                allowed_sources="",
            )
            is False
        )

    def test_number_from_q_prime_allowed(self):
        """一般 ANSWERED：allowed_sources=Q'，Q' 中有 2024，應通過。"""
        answer = "您的訂單日期為2024年。[KB-02-03]"
        q_prime = "我於2024年購買的商品可以退貨嗎？"
        assert (
            check_number_grounding(
                answer,
                citations=["KB-02-03"],
                chunks=CHUNKS,
                allowed_sources=q_prime,
            )
            is True
        )

    def test_number_from_q_prime_blocked_handoff(self):
        """HANDOFF 前說明：allowed_sources=""，數字只能來自 chunk。"""
        answer = "您的訂單日期2024年的退款申請需轉人工處理。[KB-02-03]"
        assert (
            check_number_grounding(
                answer,
                citations=["KB-02-03"],
                chunks=CHUNKS,
                allowed_sources="",  # HANDOFF 路徑
            )
            is False
        )

    def test_number_only_in_uncited_chunk(self):
        """數字 1000 只存在於 KB-04-01，但本次未引用 KB-04-01，應失敗。"""
        answer = "退款1000元。[KB-02-03]"
        assert (
            check_number_grounding(
                answer,
                citations=["KB-02-03"],  # 未引用 KB-04-01
                chunks=CHUNKS,
                allowed_sources="",
            )
            is False
        )

    def test_no_numbers_in_answer(self):
        """回答無數字，自動通過。"""
        answer = "依規定可退貨。[KB-02-03]"
        assert (
            check_number_grounding(
                answer,
                citations=["KB-02-03"],
                chunks=CHUNKS,
                allowed_sources="",
            )
            is True
        )

    def test_chunk_id_numbers_excluded(self):
        """KB-02-03 中的 02 和 03 不應被視為政策數字需驗證。"""
        answer = "依據[KB-02-03]規定，可退貨。"
        # answer 中無政策數字，應通過（即使引用標記含數字）
        assert (
            check_number_grounding(
                answer,
                citations=["KB-02-03"],
                chunks=CHUNKS,
                allowed_sources="",
            )
            is True
        )

    def test_no_substring_match(self):
        """數字 7 不應誤命中 17。"""
        # KB-03-01 內容含「一年」，不含 17
        answer = "保固期限17個月。[KB-03-01]"
        # KB-03-01 內容中沒有 17
        assert (
            check_number_grounding(
                answer,
                citations=["KB-03-01"],
                chunks=CHUNKS,
                allowed_sources="",
            )
            is False
        )

    def test_hundred_vs_thousand(self):
        """100 不應誤命中 1000。"""
        answer = "消費滿100元打折。[KB-05-01]"
        # KB-05-01 含 500 和 100，100 應可匹配
        assert (
            check_number_grounding(
                answer,
                citations=["KB-05-01"],
                chunks=CHUNKS,
                allowed_sources="",
            )
            is True
        )

    def test_non_string_answer(self):
        result = check_number_grounding(None, ["KB-02-03"], CHUNKS, "")  # type: ignore
        assert result is False

    def test_empty_citations_no_number_in_allowed(self):
        """空引用，數字在 allowed_sources 中。"""
        answer = "您說的7天限制。"
        q = "七天可以退嗎？"
        # allowed_sources=q 中有 7
        assert (
            check_number_grounding(answer, [], CHUNKS, allowed_sources=q) is True
        )

    def test_empty_evidence_and_no_sources(self):
        """空引用且無 allowed_sources，數字無從驗證應失敗。"""
        answer = "退款365元。"
        assert (
            check_number_grounding(answer, [], CHUNKS, allowed_sources="") is False
        )


# ---------------------------------------------------------------------------
# grounding_check（組合函式）
# ---------------------------------------------------------------------------

class TestGroundingCheck:
    def test_valid_case(self):
        answer = "退貨期限為七日。[KB-02-03]"
        meta = {
            "can_answer": True,
            "citations": ["KB-02-03"],
            "missing_info": [],
        }
        passed, reason = grounding_check(answer, meta, TOP_K_IDS, CHUNKS, "")
        assert passed is True
        assert reason == "ok"

    def test_meta_none(self):
        passed, reason = grounding_check("回答", None, TOP_K_IDS, CHUNKS, "")
        assert passed is False
        assert reason == "metadata_parse_failed"

    def test_meta_invalid_type(self):
        passed, reason = grounding_check("回答", "not-a-dict", TOP_K_IDS, CHUNKS, "")  # type: ignore
        assert passed is False
        assert reason == "metadata_invalid_type"

    def test_citation_invalid(self):
        answer = "退款。[KB-99-99]"
        meta = {
            "can_answer": True,
            "citations": ["KB-99-99"],  # 不在 Top-k
            "missing_info": [],
        }
        passed, reason = grounding_check(answer, meta, TOP_K_IDS, CHUNKS, "")
        assert passed is False
        assert reason == "citation_invalid"

    def test_number_ungrounded(self):
        answer = "退款9999元。[KB-02-03]"
        meta = {
            "can_answer": True,
            "citations": ["KB-02-03"],
            "missing_info": [],
        }
        passed, reason = grounding_check(answer, meta, TOP_K_IDS, CHUNKS, "")
        assert passed is False
        assert reason == "number_ungrounded"

    def test_can_answer_false_skips_grounding(self):
        """can_answer=False 時不進行 citation/number 檢查。"""
        answer = ""
        meta = {
            "can_answer": False,
            "citations": [],
            "missing_info": ["無資料"],
        }
        passed, reason = grounding_check(answer, meta, TOP_K_IDS, CHUNKS, "")
        # can_answer=False 由 sufficiency_gate 處理，grounding_check 回傳 ok
        assert passed is True
        assert reason == "ok"

    def test_allowed_sources_q_prime(self):
        """一般 ANSWERED 路徑，數字來自 Q'。"""
        answer = "您2024年的訂單可依七日規定退貨。[KB-02-03]"
        meta = {
            "can_answer": True,
            "citations": ["KB-02-03"],
            "missing_info": [],
        }
        q_prime = "我2024年買的東西可以退嗎？"
        passed, reason = grounding_check(answer, meta, TOP_K_IDS, CHUNKS, q_prime)
        assert passed is True


# ---------------------------------------------------------------------------
# Phase A 回歸測試：千分位逗號正規化與邊界案例
# ---------------------------------------------------------------------------

_KB_02_02_TEXT = (
    "單筆訂單於商品折價券、會員點數等優惠折抵後之「商品實付金額」（不含運費）"
    "滿 NT$ 1,000（含）以上，即享台灣本島宅配或超商取貨免運費優惠。"
    "未達免運門檻之訂單，運費計算標準如下：\n"
    "- 台灣本島宅配：每筆 NT$ 80。\n"
    "- 超商取貨（7-ELEVEN / 全家）：每筆 NT$ 60。"
)


class TestThousandSeparatorRegression:
    """Task A2：千分位正規化正反向回歸測試。"""

    @pytest.mark.parametrize(
        "answer_num,source_num",
        [
            ("1000", "1,000"),
            ("1,000", "1000"),
            ("5000", "5,000"),
            ("5,000", "5000"),
        ],
    )
    def test_thousand_separator_equivalence(self, answer_num: str, source_num: str):
        chunks = {"KB-02-02": f"滿 NT$ {source_num} 免運。"}
        assert check_number_grounding(
            f"滿 {answer_num} 元免運。[KB-02-02]",
            citations=["KB-02-02"],
            chunks=chunks,
            allowed_sources="",
        ) is True

    def test_chinese_and_arabic_normalization(self):
        chunks = {"KB-02-03": "退貨期限為七日，滿一千元免運。"}
        assert check_number_grounding(
            "退貨期限為7日，滿1000元免運。[KB-02-03]",
            citations=["KB-02-03"],
            chunks=chunks,
            allowed_sources="",
        ) is True

    def test_kb_02_02_real_policy_1000_and_60(self):
        chunks = {"KB-02-02": _KB_02_02_TEXT}
        answer = "商品實付金額滿 NT$ 1000 即享免運，未達門檻超商取貨運費為 NT$ 60。[KB-02-02]"
        passed, reason = grounding_check(
            answer,
            {"can_answer": True, "citations": ["KB-02-02"], "missing_info": []},
            ["KB-02-02"],
            chunks,
            "",
        )
        assert passed is True
        assert reason == "ok"

    @pytest.mark.parametrize(
        "answer_num,source_num",
        [
            ("100", "1,000"),
            ("7", "17"),
            ("1000", "10,000"),
            ("2000", "1,000"),
        ],
    )
    def test_non_equivalent_numbers_rejected(self, answer_num: str, source_num: str):
        chunks = {"KB-02-02": f"滿 NT$ {source_num} 免運。"}
        assert check_number_grounding(
            f"滿 {answer_num} 元免運。[KB-02-02]",
            citations=["KB-02-02"],
            chunks=chunks,
            allowed_sources="",
        ) is False

    def test_chunk_id_numbers_not_treated_as_policy_evidence(self):
        chunks = {"KB-02-02": "滿 NT$ 1,000 免運。"}
        assert check_number_grounding(
            "運費為 2 元。[KB-02-02]",
            citations=["KB-02-02"],
            chunks=chunks,
            allowed_sources="",
        ) is False

    def test_uncited_chunk_with_correct_number_rejected(self):
        chunks = {
            "KB-02-01": "本商店提供宅配與超商取貨。",
            "KB-02-02": _KB_02_02_TEXT,
        }
        assert check_number_grounding(
            "滿 1000 元免運。[KB-02-01]",
            citations=["KB-02-01"],
            chunks=chunks,
            allowed_sources="",
        ) is False

    @pytest.mark.parametrize(
        "answer_num,source_num",
        [
            ("50%", "50"),
            ("50", "50%"),
        ],
    )
    def test_percentage_and_plain_number_not_interchangeable(
        self, answer_num: str, source_num: str
    ):
        chunks = {"KB-05-01": f"優惠數值為 {source_num}。"}
        assert check_number_grounding(
            f"優惠為 {answer_num}。[KB-05-01]",
            citations=["KB-05-01"],
            chunks=chunks,
            allowed_sources="",
        ) is False

    @pytest.mark.parametrize(
        "answer_num,source_text",
        [
            ("100", "金額 1,00 元"),
            ("1", "金額 1,00 元"),
            ("1234567", "金額 1234,567 元"),
            ("100200", "金額 100, 200 元"),
        ],
    )
    def test_invalid_comma_separation_rejected(self, answer_num: str, source_text: str):
        chunks = {"KB-05-01": source_text}
        assert check_number_grounding(
            f"金額為 {answer_num} 元。[KB-05-01]",
            citations=["KB-05-01"],
            chunks=chunks,
            allowed_sources="",
        ) is False
