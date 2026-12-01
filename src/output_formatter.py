"""顧客可見回覆格式化模組（模組 ⑧ Output & Interaction）。

將 C06 ShopAssistAgent 回傳之 AgentResponse 轉換為統一、對顧客友善的輸出結構，
嚴格隔離內部 trace 與完整 ticket dict，不修改 AgentResponse 評估語意，
亦不重新呼叫 Retrieval、LLM、Score Gate 或 Grounding Checker。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from src.agent import AgentResponse

SIMULATED_HANDOFF_NOTICE = "模擬轉接，未通知任何真人客服。"

DEFAULT_ABSTAIN_REPLY = (
    "很抱歉，目前知識庫中找不到足夠的相關資訊來回答您的問題。"
    "如需進一步協助，您可以選擇轉接模擬人工客服（不會實際通知真人）。"
)

DEFAULT_CLARIFY_REPLY = "請提供更多資訊以便為您服務。"


@dataclass(frozen=True)
class FormattedOutput:
    """格式化後的顧客可見輸出。"""

    status: str
    message: str
    citations: tuple[str, ...]
    ticket_id: str | None
    ticket_status: str | None
    is_simulated_handoff: bool


def _format_answered(response: AgentResponse) -> FormattedOutput:
    route = response.trace.get("route")
    answer_text = (response.answer or "").strip()

    if route == "SENSITIVE":
        return FormattedOutput(
            status="ANSWERED",
            message=answer_text,
            citations=(),
            ticket_id=None,
            ticket_status=None,
            is_simulated_handoff=False,
        )

    citations = tuple(c for c in response.citations if isinstance(c, str) and c)
    if citations:
        citation_line = f"參考來源：{', '.join(citations)}"
        message = f"{answer_text}\n\n{citation_line}" if answer_text else citation_line
    else:
        message = answer_text

    return FormattedOutput(
        status="ANSWERED",
        message=message,
        citations=citations,
        ticket_id=None,
        ticket_status=None,
        is_simulated_handoff=False,
    )


def _format_abstain(response: AgentResponse) -> FormattedOutput:
    answer_text = (response.answer or "").strip()
    message = answer_text if answer_text else DEFAULT_ABSTAIN_REPLY
    return FormattedOutput(
        status="ABSTAIN",
        message=message,
        citations=(),
        ticket_id=None,
        ticket_status=None,
        is_simulated_handoff=False,
    )


def _format_clarify(response: AgentResponse) -> FormattedOutput:
    answer_text = (response.answer or "").strip()
    message = answer_text if answer_text else DEFAULT_CLARIFY_REPLY
    return FormattedOutput(
        status="CLARIFY",
        message=message,
        citations=(),
        ticket_id=None,
        ticket_status=None,
        is_simulated_handoff=False,
    )


def _format_handoff(response: AgentResponse) -> FormattedOutput:
    parts: list[str] = []
    policy_note = (response.answer or "").strip()
    if policy_note:
        parts.append(policy_note)

    ticket = response.ticket
    if isinstance(ticket, dict):
        raw_id = ticket.get("ticket_id")
        raw_status = ticket.get("status")
        ticket_id = str(raw_id) if raw_id else None
        ticket_status = str(raw_status) if raw_status else None
        if ticket_id and ticket_status:
            handoff_line = (
                f"已為您建立模擬轉接工單（工單編號：{ticket_id}，狀態：{ticket_status}）。"
                f"{SIMULATED_HANDOFF_NOTICE}"
            )
        else:
            handoff_line = f"目前未取得完整工單資訊。{SIMULATED_HANDOFF_NOTICE}"
    else:
        ticket_id = None
        ticket_status = None
        if response.trace.get("ticket_creation_failed") is True:
            handoff_line = f"工單建立失敗，暫時無法取得工單編號。{SIMULATED_HANDOFF_NOTICE}"
        elif response.trace.get("ticket_store_missing") is True:
            handoff_line = f"目前未啟用工單儲存服務，未取得工單編號。{SIMULATED_HANDOFF_NOTICE}"
        else:
            handoff_line = f"目前未取得工單編號。{SIMULATED_HANDOFF_NOTICE}"

    parts.append(handoff_line)
    return FormattedOutput(
        status="HANDOFF",
        message="\n\n".join(parts),
        citations=(),
        ticket_id=ticket_id,
        ticket_status=ticket_status,
        is_simulated_handoff=True,
    )


def format_response(response: AgentResponse) -> FormattedOutput:
    """依 AgentResponse 處置狀態產生統一顧客可見輸出。"""
    if response.status == "ANSWERED":
        return _format_answered(response)
    if response.status == "ABSTAIN":
        return _format_abstain(response)
    if response.status == "CLARIFY":
        return _format_clarify(response)
    if response.status == "HANDOFF":
        return _format_handoff(response)

    return FormattedOutput(
        status=response.status,
        message=DEFAULT_ABSTAIN_REPLY,
        citations=(),
        ticket_id=None,
        ticket_status=None,
        is_simulated_handoff=False,
    )


def format_reply_text(response: AgentResponse) -> str:
    """便利函式：直接回傳顧客可見回覆文字。"""
    return format_response(response).message
