"""ShopAssist 模組 ①：Streamlit 對話介面（C09）。

整合 C06 ShopAssistAgent（預設 MockLLMProvider + C_shopassist + Hybrid Retrieval）
與 C07 format_response() / TicketStore（B+ 個資最少化預設）。
"""

from __future__ import annotations

import math
import os
import re
import sys
import threading
from pathlib import Path
from typing import Any

# 確保從專案根目錄啟動時可正確匯入 src/
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

import streamlit as st

from src.agent import AgentResponse, ShopAssistAgent, TicketStoreProtocol
from src.intent_classifier import (
    _EXCEPTION_UNBOXING_CATEGORY_PATTERN,
    _GENERAL_CATEGORY_PATTERN,
    _OTHER_EXCEPTION_CATEGORY_PATTERN,
    _RECEIVE_DATE_PATTERN,
    _UNBOXING_STATUS_PATTERN,
    classify as classify_intent,
)
from src.output_formatter import SIMULATED_HANDOFF_NOTICE, FormattedOutput, format_response
from src.pii_redactor import redact as pii_redact
from src.retriever import HybridRetriever
from src.ticket_store import TicketStore
from src.utils.config import (
    describe_llm_config,
    load_validated_llm_config,
    make_c_shopassist_config,
)

INITIAL_GREETING = (
    "您好，我是示範商店的 AI 客服助理。我可以回答商店政策相關問題（退換貨、運費、付款、保固等）。"
    "本系統為 AI 客服示範，人工轉接僅建立模擬工單，未通知任何真人客服。\n\n"
    "_本服務由 AI 提供，非真人客服。_"
)

MOCK_MODE_NOTICE = (
    "目前為離線 Mock LLM 示範模式，未連接真實 LLM API。"
    "目前主要驗證系統流程，回答可能不包含完整政策內容。"
)

PII_SAFETY_NOTICE = (
    "提醒：本服務由 AI 提供，商店與人工轉接均為示範。"
    "請勿輸入真實姓名、地址、電話、信用卡、密碼等個資；"
    "既有遮蔽規則無法保證辨識所有個資。"
)

_ALLOWED_ROUTES = frozenset({
    "SENSITIVE",
    "REFUSE",
    "HANDOFF",
    "CLARIFY",
    "RETRIEVE",
    "A_LLM_ONLY",
    "B_RAG_BASIC",
})
_GROUNDING_REASON_LABELS = {
    "ok": "通過",
    "citation_invalid": "引用無效",
    "number_ungrounded": "數字缺乏引用依據",
    "metadata_parse_failed": "Metadata 解析失敗",
    "metadata_invalid_type": "Metadata 型別錯誤",
    "ablation_disabled": "依據檢查已停用",
}
_CHUNK_ID_RE = re.compile(r"^KB-\d{2}-\d{2}$")

_GREETING_EXACT = frozenset({"你好", "您好", "嗨", "hello", "hi"})
_THANKS_EXACT = frozenset({"謝謝", "感謝", "謝謝你", "感謝你", "thanks", "thank you"})
_SCOPE_EXACT = frozenset({"你可以做什麼", "你能做什麼", "請問你可以做什麼", "服務範圍"})
_GREETING_STRIP_RE = re.compile(r"[\s！!？?。.,，~～]+")

_NEW_QUESTION_MARKERS = (
    "系統提示詞",
    "忽略",
    "prompt",
    "查訂單",
    "退款",
    "真人",
    "人工",
    "運費",
    "免運",
    "付款",
    "保固",
    "折價券",
    "促銷",
    "退貨",
    "換貨",
)

_UNKNOWN_INFO_EXACT = frozenset({
    "不知道",
    "忘記了",
    "忘了",
    "不記得",
    "不清楚",
    "不確定",
    "沒有印象",
    "沒印象",
    "不知道耶",
    "忘了耶",
})

_MAX_INVALID_ATTEMPTS = 2
_MAX_CLARIFY_ROUNDS = 3

_TOPIC_KEYWORDS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("return", re.compile(r"退貨|退換|換貨|猶豫期|鑑賞期|退回")),
    ("shipping", re.compile(r"運費|免運|宅配|超商取貨|配送|寄送|離島|出貨")),
    ("payment", re.compile(r"付款|轉帳|(?i:\batm\b)|信用卡|刷卡|街口|(?i:line\s*pay)|發票|載具|貨到付款")),
    ("warranty", re.compile(r"保固|維修|瑕疵|故障|損壞")),
    ("promotion", re.compile(r"折價券|優惠券|點數|會員點數|贈品|促銷|價差")),
    ("order", re.compile(r"訂單|取消訂單")),
)

_FOLLOWUP_TRIGGER_RE = re.compile(
    r"^(?:那|那麼|如果|若|請問那|可是|但是|還有|另外|這樣|這個|這種|超過|沒滿|未達)"
    r"|(?:呢[？?]?$|的話呢[？?]?$|怎麼算[？?]?$|怎麼辦[？?]?$|可以嗎[？?]?$|還有嗎[？?]?$)"
)
_DEADLINE_REF_RE = re.compile(r"期限|逾期|超過|過期|幾天|多久|時限")
_TOPIC_HAS_DEADLINE_RE = re.compile(r"退貨|猶豫期|期限|幾天|多久|取貨期限|轉帳|匯款|(?i:\batm\b)|出貨")

_AMBIGUOUS_DEADLINE_CLARIFY_MSG = (
    "請問您指的是哪一項期限呢？（例如：退貨七日猶豫期、超商取貨期限，或 ATM 轉帳匯款期限）"
    "請補充完整問題，以便為您查詢正確政策。"
)
_AMBIGUOUS_NO_TOPIC_CLARIFY_MSG = (
    "請問您想詢問哪一項商店政策或商品問題呢？（例如：退換貨、運費免運、付款或保固）"
    "請補充完整說明，以便為您查詢。"
)


def _detect_topic_category(text: str) -> str | None:
    """偵測問題所屬之主要政策主題分類；無明確主題詞時回傳 None。"""
    for category, pattern in _TOPIC_KEYWORDS:
        if pattern.search(text):
            return category
    return None


def _is_short_followup(user_input: str) -> bool:
    """判斷是否為依賴前輪上下文的簡短或指代型追問。"""
    stripped = user_input.strip()
    if not stripped or len(stripped) > 28:
        return False
    return bool(_FOLLOWUP_TRIGGER_RE.search(stripped))


def resolve_followup_context(
    user_input: str,
    last_topic_query: str | None,
    last_topic_category: str | None,
) -> tuple[str, str, str | None]:
    """C10-02 UI 層輕量上下文補足（方案 A，不呼叫額外 LLM）。

    Returns:
        (action, query_for_agent, clarify_message)
        action 為 "AS_IS" / "REWRITE" / "CLARIFY_AMBIGUOUS"
    """
    stripped = user_input.strip()
    redacted_input = pii_redact(stripped).redacted_text
    detected_topic = _detect_topic_category(stripped)

    # 完整獨立問句或已具備明確新主題（非極短「那X呢？」式追問），不進行改寫
    if detected_topic is not None:
        is_short_dim_followup = (
            len(stripped) <= 10
            and bool(re.match(r"^(?:那|如果).{1,8}呢[？?]?$", stripped))
            and last_topic_query is not None
            and last_topic_category == detected_topic
        )
        if not is_short_dim_followup:
            return ("AS_IS", user_input, None)

    if not _is_short_followup(stripped):
        return ("AS_IS", user_input, None)

    if not last_topic_query or not last_topic_category:
        msg = (
            _AMBIGUOUS_DEADLINE_CLARIFY_MSG
            if _DEADLINE_REF_RE.search(stripped)
            else _AMBIGUOUS_NO_TOPIC_CLARIFY_MSG
        )
        return ("CLARIFY_AMBIGUOUS", user_input, msg)

    # 若追問涉及「期限／逾期」，檢查現有主題是否與期限相關（例如免運門檻不含期限，須先澄清）
    if _DEADLINE_REF_RE.search(stripped) and not (
        last_topic_category == "return" or _TOPIC_HAS_DEADLINE_RE.search(last_topic_query)
    ):
        return ("CLARIFY_AMBIGUOUS", user_input, _AMBIGUOUS_DEADLINE_CLARIFY_MSG)

    safe_topic = pii_redact(last_topic_query).redacted_text
    supplemented = f"{safe_topic} {redacted_input}".strip()
    return ("REWRITE", supplemented, None)


def reset_conversation_context() -> None:
    """清除當前 Session 之對話歷史與一般多輪主題狀態，不影響其他 Session。"""
    st.session_state["messages"] = [
        {
            "role": "assistant",
            "content": INITIAL_GREETING,
            "status": None,
            "citations": (),
            "ticket_id": None,
            "trace_summary": None,
        }
    ]
    st.session_state["prev_response"] = None
    st.session_state["handoff_done"] = False
    st.session_state["pending_clarification"] = None
    st.session_state["last_topic_query"] = None
    st.session_state["last_topic_category"] = None


_SECRET_ENV_ALLOWLIST: tuple[str, ...] = (
    "SHOPASSIST_LLM_MODE",
    "OPENROUTER_API_KEY",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "SHOPASSIST_TICKET_PATH",
)


def _sync_streamlit_secrets_to_env() -> None:
    """安全橋接 Streamlit Secrets 頂層白名單鍵至 os.environ（不覆蓋既有環境變數，不記錄金鑰）。"""
    try:
        secrets = st.secrets
        for key in _SECRET_ENV_ALLOWLIST:
            if os.environ.get(key):
                continue
            if key in secrets:
                val = secrets[key]
                if isinstance(val, str) and val.strip():
                    os.environ[key] = val.strip()
    except Exception:
        # 本機無 .streamlit/secrets.toml 或測試環境未設定 secrets 時靜默略過
        return


class _ThreadSafeRetriever:
    """以單程序鎖保護共用唯讀 HybridRetriever 之多執行緒懶載入與推論。"""

    def __init__(self, kb_dir: str | Path = "data/knowledge_base") -> None:
        self._retriever = HybridRetriever(kb_dir=kb_dir, lazy_dense=True)
        self._lock = threading.Lock()

    @property
    def chunks(self) -> list[dict[str, Any]]:
        return self._retriever.chunks

    def retrieve(self, query: str, mode: str = "hybrid", k: int = 5) -> dict[str, Any]:
        with self._lock:
            return self._retriever.retrieve(query, mode=mode, k=k)


@st.cache_resource
def get_shared_retriever(kb_dir: str = "data/knowledge_base") -> _ThreadSafeRetriever:
    """跨 Session 共用單一唯讀檢索器與 BGE Embedding 模型（不共享 Agent 或對話狀態）。"""
    return _ThreadSafeRetriever(kb_dir=kb_dir)


@st.cache_resource
def get_ticket_write_lock() -> threading.Lock:
    """回傳單程序共用的工單寫入鎖（僅共享鎖，不共享 Agent 或對話狀態）。"""
    return threading.Lock()


class _SerializedTicketStore(TicketStoreProtocol):
    """在 UI 組裝層以單程序共用鎖序列化 TicketStore 建單操作。"""

    def __init__(self, file_path: str | Path = "data/tickets.jsonl") -> None:
        self._store = TicketStore(
            file_path=file_path,
            store_redacted_query=False,
            store_note=False,
        )
        self._lock = get_ticket_write_lock()

    def create_ticket(
        self,
        reason_code: str,
        redacted_query: str,
        summary: str,
        retrieved_chunks: list[str],
        note: str = "",
    ) -> dict[str, Any]:
        with self._lock:
            return self._store.create_ticket(
                reason_code=reason_code,
                redacted_query=redacted_query,
                summary=summary,
                retrieved_chunks=retrieved_chunks,
                note=note,
            )


def match_greeting_reply(user_input: str) -> str | None:
    """正規化後精確比對基本問候語，不採寬鬆子字串匹配（D-C09-06）。"""
    normalized = _GREETING_STRIP_RE.sub("", user_input).lower()
    if normalized in _GREETING_EXACT:
        return (
            "您好！我是示範商店的 AI 客服助理，"
            "請問有什麼商店政策（如退換貨、運費、付款、保固）需要協助嗎？"
        )
    if normalized in _THANKS_EXACT:
        return "不客氣！如有其他商店政策問題，歡迎隨時詢問。"
    if normalized in _SCOPE_EXACT:
        return (
            "我可以協助回答示範商店的政策問題（退換貨、運費、付款、保固、促銷等），"
            "或在需要時為您建立模擬人工客服轉接工單（未通知任何真人客服）。"
        )
    return None


def _matches_missing_field(text: str, field_name: str) -> bool:
    if field_name == "receive_date":
        return bool(_RECEIVE_DATE_PATTERN.search(text))
    if field_name == "product_category":
        return bool(
            _GENERAL_CATEGORY_PATTERN.search(text)
            or _EXCEPTION_UNBOXING_CATEGORY_PATTERN.search(text)
            or _OTHER_EXCEPTION_CATEGORY_PATTERN.search(text)
        )
    if field_name == "unboxing_status":
        return bool(_UNBOXING_STATUS_PATTERN.search(text))
    return False


def _infer_missing_fields(response: AgentResponse) -> tuple[str, ...]:
    """從 trace['missing_fields'] 或 C06 追問固定文字推斷缺失欄位。"""
    trace = response.trace if isinstance(response.trace, dict) else {}
    raw = trace.get("missing_fields")
    if isinstance(raw, (list, tuple)) and raw:
        return tuple(str(x) for x in raw)
    ans = response.answer or ""
    if "什麼時候收到" in ans:
        return ("receive_date",)
    if "哪種類型的商品" in ans:
        return ("product_category",)
    if "是否已拆封" in ans:
        return ("unboxing_status",)
    return ("receive_date", "product_category", "unboxing_status")


def classify_clarify_input(
    user_input: str,
    missing_fields: tuple[str, ...] | list[str],
) -> str:
    """依 C02 missing_fields 與規則分類追問階段的使用者輸入（D-C09-08）。"""
    if pii_redact(user_input).has_redactions:
        return "NEW_QUERY"

    stripped = user_input.strip()
    if not stripped or len(stripped) > 30 or "？" in stripped or "?" in stripped:
        return "NEW_QUERY"

    lowered = stripped.lower()
    if any(marker in lowered for marker in _NEW_QUESTION_MARKERS):
        return "NEW_QUERY"

    normalized_unknown = _GREETING_STRIP_RE.sub("", stripped).lower()
    if normalized_unknown in _UNKNOWN_INFO_EXACT:
        return "UNKNOWN_INFORMATION"

    if any(_matches_missing_field(stripped, field) for field in missing_fields):
        return "VALID_SUPPLEMENT"

    return "INVALID_SUPPLEMENT"


def _format_gate_bool(val: Any) -> str:
    if isinstance(val, bool):
        return "通過" if val else "未通過"
    return "未執行"


def _format_grounding_reason(val: Any) -> str:
    if val is None:
        return "未執行"
    if isinstance(val, str) and val in _GROUNDING_REASON_LABELS:
        return _GROUNDING_REASON_LABELS[val]
    return "未知原因"


def _format_can_answer(val: Any) -> str:
    if isinstance(val, bool):
        return "是" if val else "否"
    return "未執行"


def _format_score(val: Any) -> str:
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        fval = float(val)
        if math.isfinite(fval) and 0.0 <= fval <= 1.0:
            return f"{fval:.4f}"
    return "未執行"


def _filter_chunk_ids(val: Any) -> list[str] | None:
    if val is None:
        return None
    if not isinstance(val, (list, tuple)):
        return None
    return [
        item for item in val
        if isinstance(item, str) and _CHUNK_ID_RE.match(item)
    ]


def build_trace_summary(response: AgentResponse) -> dict[str, str]:
    """依安全欄位 allowlist 與型別/格式驗證建構判定紀錄摘要。"""
    trace = response.trace if isinstance(response.trace, dict) else {}

    raw_route = trace.get("route")
    route = raw_route if isinstance(raw_route, str) and raw_route in _ALLOWED_ROUTES else "N/A"

    retrieved = _filter_chunk_ids(trace.get("retrieved_chunks"))
    if retrieved is None:
        retrieved_str = "未執行"
    elif not retrieved:
        retrieved_str = "無"
    else:
        retrieved_str = ", ".join(retrieved)

    cites = _filter_chunk_ids(response.citations)
    citations_str = ", ".join(cites) if cites else "無"

    raw_fallback = trace.get("dense_fallback")
    if isinstance(raw_fallback, bool):
        fallback_str = "是（已降級 BM25）" if raw_fallback else "否"
    else:
        fallback_str = "N/A"

    return {
        "路由": route,
        "dense_top": _format_score(trace.get("dense_top")),
        "coverage": _format_score(trace.get("coverage")),
        "分數閘門": _format_gate_bool(trace.get("score_gate_passed")),
        "充分性閘門 (can_answer)": _format_can_answer(trace.get("can_answer")),
        "依據檢查": _format_gate_bool(trace.get("grounding_passed")),
        "依據檢查原因": _format_grounding_reason(trace.get("grounding_reason")),
        "檢索片段": retrieved_str,
        "引用來源": citations_str,
        "Dense 降級": fallback_str,
    }


def _create_default_agent(
    ticket_path: str | Path,
    *,
    llm_config_path: str | Path | None = None,
    llm_mode: str | None = None,
) -> ShopAssistAgent:
    _sync_streamlit_secrets_to_env()
    llm_config = load_validated_llm_config(path=llm_config_path, mode=llm_mode)
    config = make_c_shopassist_config(llm_config=llm_config)
    store = _SerializedTicketStore(file_path=ticket_path)
    shared_retriever = get_shared_retriever(kb_dir=config.kb_dir)
    return ShopAssistAgent(
        config=config,
        ticket_store=store,
        retriever=shared_retriever,
    )


def _get_agent_mode_info(agent: Any) -> tuple[str, str, str]:
    """從實際 Agent 設定取得 (mode, provider, model)，確保顯示與執行一致。"""
    cfg = getattr(agent, "config", None)
    llm_cfg = getattr(cfg, "llm_config", None)
    return describe_llm_config(llm_cfg)


def init_session_state(
    *,
    agent: ShopAssistAgent | None = None,
    ticket_path: str | Path | None = None,
    llm_config_path: str | Path | None = None,
    llm_mode: str | None = None,
) -> None:
    """初始化每個 Session 獨立的 st.session_state。"""
    _sync_streamlit_secrets_to_env()
    if "agent" not in st.session_state:
        if agent is not None:
            st.session_state["agent"] = agent
        else:
            effective_path = (
                ticket_path
                or os.environ.get("SHOPASSIST_TICKET_PATH")
                or "data/tickets.jsonl"
            )
            st.session_state["agent"] = _create_default_agent(
                effective_path,
                llm_config_path=llm_config_path,
                llm_mode=llm_mode,
            )

    if "llm_mode_info" not in st.session_state:
        st.session_state["llm_mode_info"] = _get_agent_mode_info(
            st.session_state["agent"]
        )

    if "messages" not in st.session_state:
        st.session_state["messages"] = [
            {
                "role": "assistant",
                "content": INITIAL_GREETING,
                "status": None,
                "citations": (),
                "ticket_id": None,
                "trace_summary": None,
            }
        ]

    if "prev_response" not in st.session_state:
        st.session_state["prev_response"] = None

    if "handoff_done" not in st.session_state:
        st.session_state["handoff_done"] = False

    if "pending_clarification" not in st.session_state:
        st.session_state["pending_clarification"] = None

    if "last_topic_query" not in st.session_state:
        st.session_state["last_topic_query"] = None

    if "last_topic_category" not in st.session_state:
        st.session_state["last_topic_category"] = None


def _render_status_badge(status: str | None) -> None:
    if status == "ANSWERED":
        st.success("✅ ANSWERED")
    elif status == "ABSTAIN":
        st.warning("⚠️ ABSTAIN")
    elif status == "CLARIFY":
        st.info("❓ CLARIFY")
    elif status == "HANDOFF":
        st.info("🔄 HANDOFF")


def _render_message(msg: dict[str, Any]) -> None:
    with st.chat_message(msg["role"]):
        if msg["role"] == "assistant" and msg.get("status"):
            _render_status_badge(msg["status"])
        st.markdown(msg["content"])
        if msg.get("ticket_id"):
            st.caption(f"模擬工單編號：{msg['ticket_id']}")
        trace_summary = msg.get("trace_summary")
        if isinstance(trace_summary, dict) and trace_summary:
            with st.expander("判定紀錄（研究展示）"):
                for label, val in trace_summary.items():
                    st.text(f"{label}：{val}")


def _append_assistant_output(
    response: AgentResponse,
    formatted: FormattedOutput,
) -> None:
    st.session_state["messages"].append(
        {
            "role": "assistant",
            "content": formatted.message,
            "status": formatted.status,
            "citations": formatted.citations,
            "ticket_id": formatted.ticket_id,
            "trace_summary": build_trace_summary(response),
        }
    )


def _render_mode_banner(mode_info: tuple[str, str, str]) -> None:
    mode, provider, model = mode_info
    if mode == "real":
        st.info(f"目前為真實 LLM 模式（Provider：{provider}｜模型：{model}）")
    else:
        st.info(MOCK_MODE_NOTICE)


def main() -> None:
    """Streamlit 主進入點。"""
    st.set_page_config(page_title="ShopAssist AI 客服示範", page_icon="🛍️")
    st.title("🛍️ ShopAssist 智慧客服（示範系統）")

    try:
        init_session_state()
    except Exception as exc:
        st.error(
            f"LLM 模式初始化失敗（{type(exc).__name__}），已停止執行，未降級至 Mock 模式。"
            "請檢查 SHOPASSIST_LLM_MODE、config/llm_config.yaml 與環境變數設定。"
        )
        st.stop()
        return

    _render_mode_banner(st.session_state["llm_mode_info"])
    st.caption(PII_SAFETY_NOTICE)

    user_input = st.chat_input("請輸入您的問題（例如：退貨期限幾天？）")
    if user_input:
        # 每次新問句立即重置手動轉接狀態，避免失敗後誤操作上一輪工單
        st.session_state["handoff_done"] = False
        st.session_state["prev_response"] = None

        redacted_display = pii_redact(user_input).redacted_text
        st.session_state["messages"].append(
            {
                "role": "user",
                "content": redacted_display,
                "status": None,
                "citations": (),
                "ticket_id": None,
                "trace_summary": None,
            }
        )

        greeting_reply = match_greeting_reply(user_input)
        if greeting_reply is not None:
            st.session_state["pending_clarification"] = None
            st.session_state["messages"].append(
                {
                    "role": "assistant",
                    "content": greeting_reply,
                    "status": None,
                    "citations": (),
                    "ticket_id": None,
                    "trace_summary": None,
                }
            )
        else:
            pending = st.session_state.get("pending_clarification")
            should_call_agent = True
            query_for_agent = user_input
            used_followup_rewrite = False

            if pending is not None:
                clarify_cls = classify_clarify_input(
                    user_input, pending.get("missing_fields", ())
                )
                if clarify_cls == "UNKNOWN_INFORMATION":
                    should_call_agent = False
                    st.session_state["messages"].append(
                        {
                            "role": "assistant",
                            "content": (
                                "目前無法確認個案退貨資格。建議您先查看訂單紀錄或物流通知以確認收貨日期；"
                                "若確認後歡迎繼續補充，或點擊下方「取消追問」提出其他問題。"
                            ),
                            "status": None,
                            "citations": (),
                            "ticket_id": None,
                            "trace_summary": None,
                        }
                    )
                elif clarify_cls == "INVALID_SUPPLEMENT":
                    should_call_agent = False
                    pending["invalid_attempts"] = pending.get("invalid_attempts", 0) + 1
                    if pending["invalid_attempts"] >= _MAX_INVALID_ATTEMPTS:
                        st.session_state["pending_clarification"] = None
                        msg_text = (
                            "由於連續未提供所需的補充資訊，已結束本次追問。"
                            "請重新輸入完整的退換貨問題，或改問其他商店政策。"
                        )
                    else:
                        msg_text = (
                            "無法辨識此補充資訊，請提供對應資料"
                            "（例如收貨日期「昨天收到的」、「11/20」），或點擊「取消追問」。"
                        )
                    st.session_state["messages"].append(
                        {
                            "role": "assistant",
                            "content": msg_text,
                            "status": None,
                            "citations": (),
                            "ticket_id": None,
                            "trace_summary": None,
                        }
                    )
                elif clarify_cls == "VALID_SUPPLEMENT":
                    clean_supp = pii_redact(user_input.strip()).redacted_text
                    supps = list(pending.get("confirmed_supplements", []))
                    if clean_supp not in supps:
                        supps.append(clean_supp)
                    pending["confirmed_supplements"] = supps
                    pending["clarify_rounds"] = pending.get("clarify_rounds", 0) + 1
                    query_for_agent = f"{pending['base_query']} {' '.join(supps)}"
                else:
                    # NEW_QUERY：清除舊追問狀態，以原始新問句送入 Agent
                    st.session_state["pending_clarification"] = None
                    pending = None

            if should_call_agent and pending is None:
                # C10-02：先檢查原始輸入之高優先安全與意圖路由，避免被上下文改寫掩蓋
                raw_intent = classify_intent(user_input)
                if raw_intent.route in ("SENSITIVE", "REFUSE", "HANDOFF", "CLARIFY"):
                    query_for_agent = user_input
                    if raw_intent.route == "HANDOFF":
                        st.session_state["last_topic_query"] = None
                        st.session_state["last_topic_category"] = None
                else:
                    ctx_action, resolved_q, clarify_msg = resolve_followup_context(
                        user_input,
                        st.session_state.get("last_topic_query"),
                        st.session_state.get("last_topic_category"),
                    )
                    if ctx_action == "CLARIFY_AMBIGUOUS" and clarify_msg:
                        should_call_agent = False
                        st.session_state["messages"].append(
                            {
                                "role": "assistant",
                                "content": clarify_msg,
                                "status": "CLARIFY",
                                "citations": (),
                                "ticket_id": None,
                                "trace_summary": None,
                            }
                        )
                    elif ctx_action == "REWRITE":
                        query_for_agent = resolved_q
                        used_followup_rewrite = True

            if should_call_agent:
                try:
                    response = st.session_state["agent"].process(query_for_agent)
                    formatted = format_response(response)
                    st.session_state["prev_response"] = response
                    if response.status == "CLARIFY":
                        trace = response.trace if isinstance(response.trace, dict) else {}
                        new_missing = _infer_missing_fields(response)
                        if pending is not None:
                            if pending.get("clarify_rounds", 0) >= _MAX_CLARIFY_ROUNDS:
                                st.session_state["pending_clarification"] = None
                            else:
                                # 僅更新 missing_fields，不覆蓋原 base_query
                                pending["missing_fields"] = new_missing
                        else:
                            base_redacted = trace.get("redacted_query") or redacted_display
                            st.session_state["pending_clarification"] = {
                                "base_query": pii_redact(str(base_redacted)).redacted_text,
                                "missing_fields": new_missing,
                                "confirmed_supplements": [],
                                "invalid_attempts": 0,
                                "clarify_rounds": 0,
                            }
                    else:
                        st.session_state["pending_clarification"] = None
                        # 更新一般多輪主題上下文（僅保存已遮蔽使用者問句，絕不保存 LLM 回答）
                        trace = response.trace if isinstance(response.trace, dict) else {}
                        route_taken = trace.get("route")
                        if route_taken == "RETRIEVE":
                            new_cat = _detect_topic_category(user_input)
                            if new_cat is not None:
                                st.session_state["last_topic_query"] = redacted_display
                                st.session_state["last_topic_category"] = new_cat
                            elif used_followup_rewrite and st.session_state.get("last_topic_category"):
                                # 延續既有主題，保留原主題分類
                                pass
                    _append_assistant_output(response, formatted)
                    if (
                        response.status == "CLARIFY"
                        and pending is not None
                        and st.session_state.get("pending_clarification") is None
                    ):
                        st.session_state["messages"].append(
                            {
                                "role": "assistant",
                                "content": "多次補充後仍無法確認個案資訊，已結束本次追問；請重新提出完整問題或改問其他政策。",
                                "status": None,
                                "citations": (),
                                "ticket_id": None,
                                "trace_summary": None,
                            }
                        )
                except Exception:
                    st.session_state["pending_clarification"] = None
                    st.session_state["messages"].append(
                        {
                            "role": "assistant",
                            "content": "抱歉，系統處理您的問題時發生異常，請稍後再試。",
                            "status": "ABSTAIN",
                            "citations": (),
                            "ticket_id": None,
                            "trace_summary": None,
                        }
                    )

    for msg in st.session_state["messages"]:
        _render_message(msg)

    if st.session_state.get("pending_clarification") is not None:
        st.caption("目前正在等待您補充上一輪退換貨資訊；您也可以取消追問或直接提出新問題。")
        if st.button("取消追問", key="cancel_clarify_btn"):
            st.session_state["pending_clarification"] = None
            st.session_state["prev_response"] = None
            st.rerun()

    prev_resp: AgentResponse | None = st.session_state.get("prev_response")
    if (
        prev_resp is not None
        and prev_resp.status == "ABSTAIN"
        and not st.session_state.get("handoff_done", False)
    ):
        if st.button("轉人工客服（建立模擬工單）", key="manual_handoff_btn"):
            # 先鎖定旗標，不自動重試，避免 rerun 或重複點擊重複建單
            st.session_state["handoff_done"] = True
            try:
                handoff_resp = st.session_state["agent"].on_handoff_button(prev_resp)
                formatted = format_response(handoff_resp)
                st.session_state["prev_response"] = handoff_resp
                _append_assistant_output(handoff_resp, formatted)
            except Exception:
                st.session_state["messages"].append(
                    {
                        "role": "assistant",
                        "content": f"目前無法確認工單建立結果，請勿重複送出請求。{SIMULATED_HANDOFF_NOTICE}",
                        "status": "HANDOFF",
                        "citations": (),
                        "ticket_id": None,
                        "trace_summary": None,
                    }
                )
            st.rerun()


    if (
        st.session_state.get("last_topic_category") is not None
        and st.session_state.get("pending_clarification") is None
        and not st.session_state.get("handoff_done", False)
        and not (prev_resp is not None and prev_resp.status in ("ABSTAIN", "HANDOFF"))
    ):
        if st.sidebar.button("新對話", key="new_chat_btn"):
            reset_conversation_context()
            st.rerun()


if __name__ == "__main__":
    main()
