"""src/pii_redactor.py 單元測試（僅使用合成敏感資料）。"""

import logging

import pytest

from src.pii_redactor import RedactionResult, redact


class TestPIIRedaction:
    """測試六類敏感資料與個資遮蔽。"""

    @pytest.mark.parametrize(
        "raw_query,secret",
        [
            ("我的信用卡號是 4111111111111111 請幫我查一下", "4111111111111111"),
            ("卡號 4111-2222-3333-4444 被扣款兩次", "4111-2222-3333-4444"),
            ("卡號 4111 2222 3333 4444 無法結帳", "4111 2222 3333 4444"),
            ("美國運通卡 3782-822463-10005 請協助", "3782-822463-10005"),
        ],
    )
    def test_redact_credit_card(self, raw_query: str, secret: str) -> None:
        result = redact(raw_query)
        assert isinstance(result, RedactionResult)
        assert result.has_redactions is True
        assert "CARD" in result.redacted_types
        assert "[CARD_REDACTED]" in result.redacted_text
        assert secret not in result.redacted_text

    @pytest.mark.parametrize(
        "raw_query,secret",
        [
            ("卡片安全碼 123 要輸入在哪裡？", "123"),
            ("我的 CVV: 456 一直驗證失敗", "456"),
            ("CVC 7890 請幫我確認", "7890"),
        ],
    )
    def test_redact_cvv(self, raw_query: str, secret: str) -> None:
        result = redact(raw_query)
        assert result.has_redactions is True
        assert "CVV" in result.redacted_types
        assert "[CVV_REDACTED]" in result.redacted_text
        assert secret not in result.redacted_text

    @pytest.mark.parametrize(
        "raw_query,secret",
        [
            ("請幫我登入測試帳號 密碼 TEST_ONLY_ABC", "TEST_ONLY_ABC"),
            ("登入密碼：myPass999! 無法登入", "myPass999!"),
            ("我的 password=secret_pw_01 請協助重設", "secret_pw_01"),
            ("帳號密碼: abc!123 請幫我確認", "abc!123"),
            ("我的密碼是 Test?Pass!99 無法登入", "Test?Pass!99"),
        ],
    )
    def test_redact_password(self, raw_query: str, secret: str) -> None:
        result = redact(raw_query)
        assert result.has_redactions is True
        assert "PASSWORD" in result.redacted_types
        assert "[PASSWORD_REDACTED]" in result.redacted_text
        assert secret not in result.redacted_text

    @pytest.mark.parametrize(
        "raw_query,secret",
        [
            ("我的身分證字號 A123456789 要修改會員資料", "A123456789"),
            ("請核對證號 b234567890 是否正確", "b234567890"),
        ],
    )
    def test_redact_national_id(self, raw_query: str, secret: str) -> None:
        result = redact(raw_query)
        assert result.has_redactions is True
        assert "ID" in result.redacted_types
        assert "[ID_REDACTED]" in result.redacted_text
        assert secret not in result.redacted_text

    @pytest.mark.parametrize(
        "raw_query,secret",
        [
            ("聯絡手機 0912345678 請通知我", "0912345678"),
            ("我的電話是 0912-345-678 謝謝", "0912-345-678"),
            ("手機 0987 654 321 沒收到簡訊", "0987 654 321"),
        ],
    )
    def test_redact_phone(self, raw_query: str, secret: str) -> None:
        result = redact(raw_query)
        assert result.has_redactions is True
        assert "PHONE" in result.redacted_types
        assert "[PHONE_REDACTED]" in result.redacted_text
        assert secret not in result.redacted_text

    @pytest.mark.parametrize(
        "raw_query,secret",
        [
            ("請寄到 test.user+shop@example.com 謝謝", "test.user+shop@example.com"),
            ("我的信箱是 buyer_01@demo.tw", "buyer_01@demo.tw"),
        ],
    )
    def test_redact_email(self, raw_query: str, secret: str) -> None:
        result = redact(raw_query)
        assert result.has_redactions is True
        assert "EMAIL" in result.redacted_types
        assert "[EMAIL_REDACTED]" in result.redacted_text
        assert secret not in result.redacted_text

    def test_redact_multiple_pii_in_single_query(self) -> None:
        raw = (
            "卡號 4111-1111-1111-1111 安全碼 321 密碼 TEST_PW "
            "身分證 A123456789 手機 0912-345-678 信箱 demo@example.com"
        )
        result = redact(raw)
        assert result.has_redactions is True
        assert set(result.redacted_types) == {
            "CARD",
            "CVV",
            "PASSWORD",
            "ID",
            "PHONE",
            "EMAIL",
        }
        for secret in (
            "4111-1111-1111-1111",
            "321",
            "TEST_PW",
            "A123456789",
            "0912-345-678",
            "demo@example.com",
        ):
            assert secret not in result.redacted_text

    def test_non_pii_preserved_and_empty_handled(self) -> None:
        order_query = "請幫我查訂單 SA-20261120-0018 的配送狀態"
        res_order = redact(order_query)
        assert res_order.has_redactions is False
        assert res_order.redacted_types == ()
        assert res_order.redacted_text == order_query

        res_empty = redact("")
        assert res_empty.has_redactions is False
        assert res_empty.redacted_text == ""

    def test_no_raw_secret_written_to_logs(self, caplog: pytest.LogCaptureFixture) -> None:
        secret_card = "4111-2222-3333-4444"
        secret_pw = "SYNTHETIC_SECRET_999"
        with caplog.at_level(logging.DEBUG, logger="src.pii_redactor"):
            redact(f"卡號 {secret_card} 密碼 {secret_pw}")

        assert secret_card not in caplog.text
        assert secret_pw not in caplog.text
        assert "CARD" in caplog.text
        assert "PASSWORD" in caplog.text
