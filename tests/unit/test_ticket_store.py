"""TicketStore 單元測試（模組 ⑧ Output & Interaction）。"""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime
from pathlib import Path

import pytest

from src.agent import TicketStoreProtocol
from src.ticket_store import (
    OMITTED_QUERY_PLACEHOLDER,
    REASON_LABELS,
    TAIWAN_TZ,
    TICKET_STATUS,
    TicketStore,
)

EXPECTED_KEYS = {
    "ticket_id",
    "created_at",
    "status",
    "reason_code",
    "redacted_query",
    "summary",
    "retrieved_chunks",
    "note",
}


def test_implements_protocol(tmp_path: Path) -> None:
    store = TicketStore(tmp_path / "tickets.jsonl")
    assert isinstance(store, TicketStoreProtocol)


def test_jsonl_creation_append_and_fields(tmp_path: Path) -> None:
    target = tmp_path / "nested" / "tickets.jsonl"
    store = TicketStore(target)

    t1 = store.create_ticket(
        reason_code="REFUND_EXECUTION",
        redacted_query="合成測試查詢一",
        summary="自由文字摘要應被忽略",
        retrieved_chunks=["KB-02-03", "INVALID-CHUNK", "KB-02-04"],
        note="合成政策說明",
    )
    t2 = store.create_ticket(
        reason_code="ORDER_LOOKUP",
        redacted_query="合成測試查詢二",
        summary="自由文字摘要二",
        retrieved_chunks=["KB-01-01"],
    )

    assert target.exists()
    lines = target.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2

    parsed = [json.loads(line) for line in lines]
    assert set(parsed[0].keys()) == EXPECTED_KEYS
    assert set(parsed[1].keys()) == EXPECTED_KEYS
    assert parsed[0] == t1
    assert parsed[1] == t2
    assert parsed[0]["retrieved_chunks"] == ["KB-02-03", "KB-02-04"]


@pytest.mark.parametrize("reason_code", list(REASON_LABELS.keys()))
def test_all_six_reason_codes(tmp_path: Path, reason_code: str) -> None:
    store = TicketStore(tmp_path / "tickets.jsonl")
    ticket = store.create_ticket(
        reason_code=reason_code,
        redacted_query="合成測試查詢",
        summary="ignored",
        retrieved_chunks=[],
    )
    assert ticket["reason_code"] == reason_code
    assert ticket["summary"] == f"{reason_code}: {REASON_LABELS[reason_code]}"


def test_invalid_reason_code_raises(tmp_path: Path) -> None:
    store = TicketStore(tmp_path / "tickets.jsonl")
    with pytest.raises(ValueError, match="Unsupported reason_code"):
        store.create_ticket(
            reason_code="UNKNOWN_REASON",
            redacted_query="合成測試",
            summary="ignored",
            retrieved_chunks=[],
        )


def test_ticket_id_uniqueness_and_restart_sequence(tmp_path: Path) -> None:
    path = tmp_path / "tickets.jsonl"
    store_first = TicketStore(path)
    t1 = store_first.create_ticket("USER_REQUEST", "q1", "s1", [])
    t2 = store_first.create_ticket("ORDER_LOOKUP", "q2", "s2", [])

    # 模擬程式重新啟動（建立新實例）
    store_restarted = TicketStore(path)
    t3 = store_restarted.create_ticket("PAYMENT_DISPUTE", "q3", "s3", [])

    today = datetime.now(TAIWAN_TZ).strftime("%Y%m%d")
    assert t1["ticket_id"] == f"TKT-{today}-001"
    assert t2["ticket_id"] == f"TKT-{today}-002"
    assert t3["ticket_id"] == f"TKT-{today}-003"
    assert len({t1["ticket_id"], t2["ticket_id"], t3["ticket_id"]}) == 3


def test_taiwan_timezone_and_fixed_status(tmp_path: Path) -> None:
    store = TicketStore(tmp_path / "tickets.jsonl")
    ticket = store.create_ticket("USER_REQUEST", "q", "s", [])

    assert ticket["status"] == TICKET_STATUS
    assert ticket["created_at"].endswith("+08:00")
    parsed_dt = datetime.fromisoformat(ticket["created_at"])
    assert parsed_dt.utcoffset() == TAIWAN_TZ.utcoffset(None)
    assert re.match(r"^TKT-\d{8}-\d{3}$", ticket["ticket_id"])


def test_pii_minimization_defaults_and_opt_in(tmp_path: Path) -> None:
    synthetic_query = "合成使用者測試字樣與電話0900000000"
    synthetic_note = "合成政策說明內容"

    default_store = TicketStore(tmp_path / "default.jsonl")
    t_default = default_store.create_ticket(
        reason_code="REFUND_EXECUTION",
        redacted_query=synthetic_query,
        summary="包含合成自由文字之摘要",
        retrieved_chunks=["KB-02-01", "not_a_chunk"],
        note=synthetic_note,
    )
    assert t_default["redacted_query"] == OMITTED_QUERY_PLACEHOLDER
    assert t_default["summary"] == f"REFUND_EXECUTION: {REASON_LABELS['REFUND_EXECUTION']}"
    assert t_default["note"] == ""
    assert t_default["retrieved_chunks"] == ["KB-02-01"]

    opt_in_store = TicketStore(tmp_path / "opt_in.jsonl", store_redacted_query=True, store_note=True)
    t_opt_in = opt_in_store.create_ticket(
        reason_code="REFUND_EXECUTION",
        redacted_query=synthetic_query,
        summary="自由文字仍應忽略",
        retrieved_chunks=[],
        note=synthetic_note,
    )
    assert "[PHONE_REDACTED]" in t_opt_in["redacted_query"]
    assert "0900000000" not in t_opt_in["redacted_query"]
    assert t_opt_in["summary"] == f"REFUND_EXECUTION: {REASON_LABELS['REFUND_EXECUTION']}"
    assert t_opt_in["note"] == synthetic_note


def test_corrupted_line_with_recoverable_ticket_id(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    path = tmp_path / "tickets.jsonl"
    today = datetime.now(TAIWAN_TZ).strftime("%Y%m%d")
    corrupted_secret = "SYNTHETIC_CORRUPT_MARKER_DO_NOT_LOG"
    path.write_text(
        f'{{"ticket_id": "TKT-{today}-004", "{corrupted_secret}": \n',
        encoding="utf-8",
    )

    store = TicketStore(path)
    with caplog.at_level(logging.WARNING):
        ticket = store.create_ticket("USER_REQUEST", "q", "s", [])

    assert ticket["ticket_id"] == f"TKT-{today}-005"
    assert corrupted_secret not in caplog.text


def test_unrecoverable_corrupted_line_raises_and_no_raw_log(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    path = tmp_path / "tickets.jsonl"
    corrupted_secret = "SYNTHETIC_UNRECOVERABLE_RAW_CONTENT"
    path.write_text(f"{corrupted_secret}\n", encoding="utf-8")

    store = TicketStore(path)
    with caplog.at_level(logging.ERROR):
        with pytest.raises(ValueError, match="Corrupted ticket record"):
            store.create_ticket("USER_REQUEST", "q", "s", [])

    assert corrupted_secret not in caplog.text


def test_missing_trailing_newline_before_append(tmp_path: Path) -> None:
    path = tmp_path / "tickets.jsonl"
    today = datetime.now(TAIWAN_TZ).strftime("%Y%m%d")
    existing = {
        "ticket_id": f"TKT-{today}-001",
        "created_at": "2026-12-01T09:00:00+08:00",
        "status": TICKET_STATUS,
        "reason_code": "USER_REQUEST",
        "redacted_query": OMITTED_QUERY_PLACEHOLDER,
        "summary": "USER_REQUEST: 顧客明確要求真人客服",
        "retrieved_chunks": [],
        "note": "",
    }
    # 刻意不加結尾換行符號
    path.write_text(json.dumps(existing, ensure_ascii=False), encoding="utf-8")

    store = TicketStore(path)
    t2 = store.create_ticket("ORDER_LOOKUP", "q2", "s2", [])

    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    assert json.loads(lines[0])["ticket_id"] == f"TKT-{today}-001"
    assert json.loads(lines[1])["ticket_id"] == t2["ticket_id"]


def test_write_failure_raises_and_logs_only_type(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    path = tmp_path / "tickets.jsonl"
    store = TicketStore(path)
    secret_msg = "SENSITIVE_DISK_PATH_MSG"

    def _fail_open(*args: object, **kwargs: object) -> object:
        raise PermissionError(secret_msg)

    monkeypatch.setattr(Path, "open", _fail_open)

    with caplog.at_level(logging.ERROR):
        with pytest.raises(PermissionError):
            store.create_ticket("USER_REQUEST", "合成查詢", "s", [])

    assert "PermissionError" in caplog.text
    assert secret_msg not in caplog.text


def test_file_path_property_empty_file_and_blank_lines(tmp_path: Path) -> None:
    path = tmp_path / "tickets.jsonl"
    path.write_text("\n   \n", encoding="utf-8")
    store = TicketStore(path)
    assert store.file_path == path

    ticket = store.create_ticket("USER_REQUEST", "q", "s", [])
    assert ticket["ticket_id"].endswith("-001")


def test_directory_target_and_non_utf8_file_raise(tmp_path: Path) -> None:
    dir_path = tmp_path / "as_dir"
    dir_path.mkdir()
    with pytest.raises(OSError):
        TicketStore(dir_path).create_ticket("USER_REQUEST", "q", "s", [])

    bad_utf8 = tmp_path / "bad_utf8.jsonl"
    bad_utf8.write_bytes(b"\xff\xfe\xfd\n")
    with pytest.raises(UnicodeDecodeError):
        TicketStore(bad_utf8).create_ticket("USER_REQUEST", "q", "s", [])


def test_valid_json_non_dict_with_and_without_id(tmp_path: Path) -> None:
    today = datetime.now(TAIWAN_TZ).strftime("%Y%m%d")
    p1 = tmp_path / "list_with_id.jsonl"
    p1.write_text(f'["TKT-{today}-002"]\n', encoding="utf-8")
    t = TicketStore(p1).create_ticket("USER_REQUEST", "q", "s", [])
    assert t["ticket_id"] == f"TKT-{today}-003"

    p2 = tmp_path / "dict_no_id.jsonl"
    p2.write_text('{"status": "SIMULATED_PENDING"}\n', encoding="utf-8")
    with pytest.raises(ValueError, match="Invalid ticket record"):
        TicketStore(p2).create_ticket("USER_REQUEST", "q", "s", [])


def test_corrupted_line_with_multiple_candidate_ids_uses_max(tmp_path: Path) -> None:
    today = datetime.now(TAIWAN_TZ).strftime("%Y%m%d")
    path = tmp_path / "multi_corrupt.jsonl"
    path.write_text(
        f'{{"ticket_id": "TKT-{today}-002", "broken": "TKT-{today}-007"\n',
        encoding="utf-8",
    )
    ticket = TicketStore(path).create_ticket("USER_REQUEST", "q", "s", [])
    assert ticket["ticket_id"] == f"TKT-{today}-008"

