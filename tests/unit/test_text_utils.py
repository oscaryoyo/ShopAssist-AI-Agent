"""text_utils 單元測試。"""

from src.utils.text_utils import (
    compute_coverage,
    normalize_chinese_numbers,
    tokenize,
)


def test_normalize_chinese_numbers_with_units():
    assert normalize_chinese_numbers("七日猶豫期") == "7日猶豫期"
    assert normalize_chinese_numbers("十五日內退款") == "15日內退款"
    assert normalize_chinese_numbers("四十八小時內轉帳") == "48小時內轉帳"
    assert normalize_chinese_numbers("滿一千元免運") == "滿1000元免運"


def test_normalize_chinese_numbers_preserves_non_numeric_words():
    text = "一般商品統一規定一定可以退貨"
    assert normalize_chinese_numbers(text) == text


def test_tokenize_keeps_shop_terms():
    tokens = tokenize("七日猶豫期內超商取貨可以退貨嗎", mode="search")
    assert "猶豫期" in tokens
    assert "超商取貨" in tokens
    assert "7" in tokens or "7日" in tokens


def test_compute_coverage():
    chunks = [{"title": "宅配運費", "content": "單筆訂單滿 NT$ 1,000 免運，本島宅配運費 NT$ 80。"}]
    cov = compute_coverage("請問宅配運費免運？", chunks)
    assert 0.5 <= cov <= 1.0
    assert compute_coverage("？", chunks) == 0.0
