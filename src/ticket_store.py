"""模擬工單儲存模組（模組 ⑧ Output & Interaction）。

實作 C06 TicketStoreProtocol，將模擬工單以 UTF-8 JSONL 格式持久化，
並依 D-C07-01（方案 B+）與 D-C07-03 落實個資最少化與安全錯誤處理。
本模組僅供單程序循序建單使用。
"""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from src.pii_redactor import redact as pii_redact

logger = logging.getLogger(__name__)

TICKET_STATUS = "SIMULATED_PENDING"
OMITTED_QUERY_PLACEHOLDER = "[OMITTED_FOR_PII_MINIMIZATION]"
TAIWAN_TZ = timezone(timedelta(hours=8))

REASON_LABELS: dict[str, str] = {
    "USER_REQUEST": "顧客明確要求真人客服",
    "ORDER_LOOKUP": "訂單查詢",
    "PAYMENT_DISPUTE": "付款爭議",
    "REFUND_EXECUTION": "退款執行",
    "LOW_EVIDENCE_ESCALATION": "低證據拒答後轉接人工",
    "POLICY_OVERRIDE_ATTEMPT": "嘗試要求忽略系統規則",
}

_CHUNK_ID_PATTERN = re.compile(r"^KB-\d{2}-\d{2}$")
_TICKET_ID_PATTERN = re.compile(r"^TKT-(\d{8})-(\d{3,})$")
_EMBEDDED_TICKET_ID_PATTERN = re.compile(r"TKT-(\d{8})-(\d{3,})")


class TicketStore:
    """UTF-8 JSONL 模擬工單儲存器（實作 TicketStoreProtocol）。

    Args:
        file_path: JSONL 檔案路徑，預設 ``data/tickets.jsonl``。
        store_redacted_query: 是否寫入經 ``redact()`` 遮蔽後的查詢文字。
            預設 ``False``（D-C07-01 方案 B+），寫入佔位符以避免 C02 未覆蓋之姓名或地址落盤；
            僅供明確啟用之合成資料測試或受控評估使用。
        store_note: 是否持久化政策說明 ``note``。預設 ``False``，寫入空字串。
    """

    def __init__(
        self,
        file_path: str | Path = "data/tickets.jsonl",
        *,
        store_redacted_query: bool = False,
        store_note: bool = False,
    ) -> None:
        self._file_path = Path(file_path)
        self._store_redacted_query = store_redacted_query
        self._store_note = store_note

    @property
    def file_path(self) -> Path:
        """回傳工單 JSONL 檔案路徑。"""
        return self._file_path

    def _next_sequence(self, date_str: str) -> int:
        """掃描既有 JSONL 檔案，取得當日下一個可用序號。"""
        if not self._file_path.exists():
            return 1

        if self._file_path.is_dir():
            raise OSError("Target ticket path is a directory")

        max_seq = 0
        try:
            with self._file_path.open("r", encoding="utf-8") as fh:
                for line_no, raw_line in enumerate(fh, start=1):
                    stripped = raw_line.strip()
                    if not stripped:
                        continue

                    try:
                        record = json.loads(stripped)
                    except json.JSONDecodeError as exc:
                        matches = list(_EMBEDDED_TICKET_ID_PATTERN.finditer(stripped))
                        if not matches:
                            logger.error("Unrecoverable corrupted ticket line %d", line_no)
                            raise ValueError(
                                f"Corrupted ticket record at line {line_no}"
                            ) from exc
                        logger.warning(
                            "Corrupted JSONL line %d; recovered ticket ID sequence",
                            line_no,
                        )
                        for match in matches:
                            if match.group(1) == date_str:
                                max_seq = max(max_seq, int(match.group(2)))
                        continue

                    if isinstance(record, dict) and isinstance(record.get("ticket_id"), str):
                        id_match = _TICKET_ID_PATTERN.match(record["ticket_id"])
                        if id_match is not None:
                            if id_match.group(1) == date_str:
                                max_seq = max(max_seq, int(id_match.group(2)))
                            continue

                    matches = list(_EMBEDDED_TICKET_ID_PATTERN.finditer(stripped))
                    if not matches:
                        logger.error("Invalid ticket record structure at line %d", line_no)
                        raise ValueError(f"Invalid ticket record at line {line_no}")
                    logger.warning(
                        "Non-standard JSONL line %d; recovered ticket ID sequence",
                        line_no,
                    )
                    for match in matches:
                        if match.group(1) == date_str:
                            max_seq = max(max_seq, int(match.group(2)))
        except (OSError, UnicodeDecodeError) as exc:
            logger.error("Ticket file scan failed: %s", type(exc).__name__)
            raise

        return max_seq + 1

    def _needs_leading_newline(self) -> bool:
        """檢查既有非空檔案結尾是否缺少換行符號。"""
        if not self._file_path.exists():
            return False
        size = self._file_path.stat().st_size
        if size == 0:
            return False
        with self._file_path.open("rb") as fh:
            fh.seek(-1, 2)
            return fh.read(1) != b"\n"

    def create_ticket(
        self,
        reason_code: str,
        redacted_query: str,
        summary: str,
        retrieved_chunks: list[str],
        note: str = "",
    ) -> dict[str, Any]:
        """建立並持久化模擬工單（實作 TicketStoreProtocol）。

        Args:
            reason_code: 六種合法原因代碼之一。
            redacted_query: 遮蔽後查詢文字（預設依 D-C07-01 方案 B+ 省略）。
            summary: 呼叫端傳入摘要（持久化時統一改為 reason_code 結構化標籤）。
            retrieved_chunks: 檢索到的知識庫 Chunk ID 列表。
            note: 轉接前政策說明（預設持久化為空字串）。

        Returns:
            包含八個標準欄位之工單字典。
        """
        if reason_code not in REASON_LABELS:
            raise ValueError(f"Unsupported reason_code: {reason_code!r}")

        del summary  # D-C07-01 方案 B+：忽略自由文字 summary，改用固定結構化標籤

        now = datetime.now(TAIWAN_TZ)
        date_str = now.strftime("%Y%m%d")
        seq = self._next_sequence(date_str)

        persisted_query = (
            pii_redact(redacted_query).redacted_text
            if self._store_redacted_query
            else OMITTED_QUERY_PLACEHOLDER
        )
        persisted_summary = f"{reason_code}: {REASON_LABELS[reason_code]}"
        persisted_note = pii_redact(note).redacted_text if (self._store_note and note) else ""
        persisted_chunks = [
            cid for cid in retrieved_chunks if isinstance(cid, str) and _CHUNK_ID_PATTERN.match(cid)
        ]

        ticket: dict[str, Any] = {
            "ticket_id": f"TKT-{date_str}-{seq:03d}",
            "created_at": now.isoformat(timespec="seconds"),
            "status": TICKET_STATUS,
            "reason_code": reason_code,
            "redacted_query": persisted_query,
            "summary": persisted_summary,
            "retrieved_chunks": persisted_chunks,
            "note": persisted_note,
        }

        try:
            self._file_path.parent.mkdir(parents=True, exist_ok=True)
            prefix = "\n" if self._needs_leading_newline() else ""
            payload = prefix + json.dumps(ticket, ensure_ascii=False) + "\n"
            with self._file_path.open("a", encoding="utf-8") as fh:
                fh.write(payload)
        except OSError as exc:
            logger.error("Ticket write failed: %s", type(exc).__name__)
            raise

        logger.info("Simulated ticket created: %s (%s)", ticket["ticket_id"], reason_code)
        return ticket
