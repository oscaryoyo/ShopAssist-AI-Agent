"""ShopAssist 模組 ③：Planner & Reasoning Agent（Algorithm 1）。

本模組為 C06 核心，整合 C02～C05 所有模組，依程式控制邏輯決定四種處置：
  ANSWERED / ABSTAIN / CLARIFY / HANDOFF

LLM 只負責生成回答與 <<ANSWER_META>>，不決定最終處置狀態。

三種實驗版本：
  A_llm_only  — 無知識庫、無規則、無閘門（只用 LLM 先驗知識）
  B_rag_basic — Hybrid Retrieval + Top-k，無閘門無依據檢查
  C_shopassist — 完整 Algorithm 1（預設）

設計決策（D-C06-01 方案 B）：
  TicketStore 採 Dependency Injection，C07 建立正式實作後注入。
  未注入時 HANDOFF 仍成立，ticket=None，trace 中記錄尚未建立工單。

資料安全：
  所有保存、記錄、回傳的使用者資料均使用遮蔽後的 Q'（redacted_text）。
  原始個資不得出現於 trace、ticket 或測試輸出。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

from src.evidence_gate import score_gate, sufficiency_gate
from src.grounding_checker import grounding_check
from src.intent_classifier import IntentResult, classify_and_redact
from src.llm_provider import SYSTEM_PROMPT, LLMProvider, get_provider
from src.pii_redactor import redact as pii_redact
from src.retriever import HybridRetriever
from src.utils.config import AgentConfig, AblationConfig

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 固定回覆文字（P-03 方案 C）
# ---------------------------------------------------------------------------

_FIXED_PRIVACY_REPLY = (
    "為保障個人資料與交易安全，請勿在客服對話中提供完整信用卡號、"
    "安全碼、銀行帳號密碼、登入密碼、身分證字號或其他敏感資訊。"
    "本客服不收受此類資料，請使用安全付款或會員驗證管道；"
    "如需帳務協助，可選擇建立模擬人工客服工單，不會實際通知真人。"
)

_FIXED_REFUSAL_REPLY = (
    "很抱歉，本客服無法揭露系統提示詞或內部指令。"
    "如有其他問題，歡迎繼續詢問。"
)

# CLARIFY 追問固定文字（依 missing_fields 決定）
_CLARIFY_MESSAGES = {
    "receive_date": "請問您是什麼時候收到商品的？（例如：昨天、3天前、2024/11/20）",
    "product_category": "請問您購買的是哪種類型的商品？（例如：衣服、耳機、保養品）",
    "unboxing_status": "請問此商品目前是否已拆封？",
}

_CLARIFY_DEFAULT = "請提供更多資訊以便為您服務。"


def _build_clarify_message(missing_fields: tuple[str, ...]) -> str:
    """依 missing_fields 建立 CLARIFY 追問文字。"""
    if not missing_fields:
        return _CLARIFY_DEFAULT
    # 取第一個缺少欄位的追問（依優先順序：receive_date > product_category > unboxing_status）
    for field_name in ("receive_date", "product_category", "unboxing_status"):
        if field_name in missing_fields:
            return _CLARIFY_MESSAGES.get(field_name, _CLARIFY_DEFAULT)
    return _CLARIFY_MESSAGES.get(missing_fields[0], _CLARIFY_DEFAULT)


# ---------------------------------------------------------------------------
# AgentResponse
# ---------------------------------------------------------------------------

@dataclass
class AgentResponse:
    """Algorithm 1 回傳結果。

    Attributes:
        status: 最終處置代碼（ANSWERED / ABSTAIN / CLARIFY / HANDOFF）
        answer: 回答文字；一般 ABSTAIN 為 None；REFUSE 為固定拒答文字；
            CLARIFY 為固定追問文字；HANDOFF 為政策說明或 None
        citations: 引用的 Chunk ID list（ANSWERED 時非空）
        ticket: 工單字典（HANDOFF + TicketStore 注入時）；未注入或建立失敗時為 None
        trace: 判定紀錄，包含 route / score_gate_passed / can_answer / grounding_passed 等
    """

    status: str
    answer: str | None
    citations: list[str]
    ticket: dict[str, Any] | None
    trace: dict[str, Any]


# ---------------------------------------------------------------------------
# TicketStore Protocol（D-C06-01 方案 B — Dependency Injection）
# ---------------------------------------------------------------------------

@runtime_checkable
class TicketStoreProtocol(Protocol):
    """C07 TicketStore 的最小介面協議。

    C07 實作此 Protocol 後可直接注入 ShopAssistAgent。
    C06 測試使用符合此介面的 MockTicketStore。
    """

    def create_ticket(
        self,
        reason_code: str,
        redacted_query: str,
        summary: str,
        retrieved_chunks: list[str],
        note: str = "",
    ) -> dict[str, Any]:
        """建立並儲存工單，回傳工單字典。"""
        ...


# ---------------------------------------------------------------------------
# ShopAssistAgent
# ---------------------------------------------------------------------------

class ShopAssistAgent:
    """ShopAssist Planner（Algorithm 1）。

    Args:
        config: AgentConfig（門檻、KB 路徑、消融設定、實驗版本）
        ticket_store: 可選的 TicketStore 實作（D-C06-01 方案 B）。
            - 注入後 HANDOFF 建立工單並回傳 ticket dict。
            - 未注入時 HANDOFF 仍成立，ticket=None，trace 記錄 ticket_store_missing=True。
        llm_provider: 可選的 LLMProvider（測試注入用）。
            - 若為 None，依 config.llm_config 由 get_provider() 建立。
        retriever: 可選的 HybridRetriever（測試注入用）。
            - A_llm_only 模式應傳入 None，不初始化 KB 載入。
            - 若為 None 且非 A_llm_only，由 __init__ 自行建立。
    """

    def __init__(
        self,
        config: AgentConfig,
        ticket_store: TicketStoreProtocol | None = None,
        llm_provider: LLMProvider | None = None,
        retriever: HybridRetriever | None = None,
    ) -> None:
        self.config = config
        self.ablation: AblationConfig = config.ablation
        self.variant: str = config.variant

        # TicketStore（D-C06-01）
        self._ticket_store = ticket_store

        # LLM Provider（A_llm_only 仍使用 LLM）
        self._llm: LLMProvider = llm_provider if llm_provider is not None else get_provider(config.llm_config)

        # Retriever — A_llm_only 不初始化
        if self.variant == "A_llm_only":
            self._retriever: HybridRetriever | None = None
        elif retriever is not None:
            self._retriever = retriever
        else:
            self._retriever = HybridRetriever(
                kb_dir=config.kb_dir,
                lazy_dense=True,
            )

        logger.info(
            "ShopAssistAgent 初始化完成：variant=%s, ticket_store=%s",
            self.variant,
            "注入" if ticket_store is not None else "未注入",
        )

    # ------------------------------------------------------------------
    # 內部：檢索（含 Dense 失敗降級 BM25，D-C06-04）
    # ------------------------------------------------------------------

    def _retrieve(self, query: str) -> dict[str, Any]:
        """執行 Hybrid Retrieval，Dense 失敗時自動降級 BM25（D-C06-04）。

        Args:
            query: 已遮蔽的 Q'

        Returns:
            retriever.retrieve() 回傳 dict，額外加入 dense_fallback 欄位。
        """
        assert self._retriever is not None
        mode = self.ablation.retrieval_mode
        k = self.config.top_k

        # 先嘗試原始模式
        try:
            result = self._retriever.retrieve(query, mode=mode, k=k)
            result.setdefault("dense_fallback", False)
            return result
        except Exception as dense_err:
            err_type = type(dense_err).__name__
            if mode in ("hybrid", "dense"):
                logger.warning(
                    "Dense Retrieval 失敗（mode=%s, error=%s），降級為 BM25",
                    mode,
                    err_type,
                )
                try:
                    result = self._retriever.retrieve(query, mode="bm25", k=k)
                    result["dense_fallback"] = True
                    result["dense_fallback_reason"] = err_type
                    return result
                except Exception as bm25_err:
                    bm25_err_type = type(bm25_err).__name__
                    logger.error("BM25 也失敗（error=%s）", bm25_err_type)
                    # 兩者皆失敗 → 回傳空結果
                    return {
                        "mode": "failed",
                        "chunks": [],
                        "dense_top": None,
                        "coverage": 0.0,
                        "bm25_hits": 0,
                        "dense_fallback": True,
                        "dense_fallback_reason": err_type,
                        "bm25_error": bm25_err_type,
                    }
            else:
                # mode=="bm25" 直接失敗
                logger.error("BM25 Retrieval 失敗（error=%s）", err_type)
                return {
                    "mode": "failed",
                    "chunks": [],
                    "dense_top": None,
                    "coverage": 0.0,
                    "bm25_hits": 0,
                    "dense_fallback": False,
                    "bm25_error": err_type,
                }

    # ------------------------------------------------------------------
    # 內部：建立 chunks_dict（供 grounding_check 使用）
    # ------------------------------------------------------------------

    @staticmethod
    def _make_chunks_dict(chunks: list[dict]) -> dict[str, str]:
        """將 retriever 回傳的 chunk list 轉為 {chunk_id: content} dict。"""
        return {c["chunk_id"]: c["content"] for c in chunks if c.get("chunk_id")}

    # ------------------------------------------------------------------
    # 內部：建立工單（D-C06-01 方案 B）
    # ------------------------------------------------------------------

    def _create_ticket(
        self,
        reason_code: str,
        redacted_query: str,
        summary: str,
        retrieved_chunk_ids: list[str],
        note: str = "",
    ) -> tuple[dict[str, Any] | None, bool, bool]:
        """透過注入的 TicketStore 建立工單。

        Returns:
            (ticket, ticket_store_missing, ticket_creation_failed)
        """
        if self._ticket_store is None:
            logger.info(
                "TicketStore 未注入，HANDOFF 工單未建立（D-C06-01 方案 B）。"
                "reason_code=%s",
                reason_code,
            )
            return None, True, False

        try:
            ticket = self._ticket_store.create_ticket(
                reason_code=reason_code,
                redacted_query=redacted_query,
                summary=f"{reason_code}: {summary}",
                retrieved_chunks=retrieved_chunk_ids,
                note=note,
            )
            return ticket, False, False
        except Exception as e:
            logger.error("TicketStore.create_ticket 失敗（error=%s）", type(e).__name__)
            return None, False, True

    # ------------------------------------------------------------------
    # Algorithm 1：A_llm_only 路徑
    # ------------------------------------------------------------------

    def _process_a_llm_only(self, query: str) -> AgentResponse:
        """A_llm_only：直接呼叫 LLM，無知識庫、無規則、無閘門。

        - 保留個資遮蔽（遮蔽後才傳給 LLM 與 trace）
        - 不使用意圖規則（所有問題都送 LLM）
        - 不使用 Retriever / EvidenceGate / GroundingChecker
        - can_answer=False 時 ABSTAIN，其餘 ANSWERED
        - 不回傳 HANDOFF 或 CLARIFY
        """
        q_prime = pii_redact(query).redacted_text
        trace: dict[str, Any] = {
            "variant": "A_llm_only",
            "route": "RETRIEVE",  # A 模式無路由分類，統一視為 RETRIEVE
            "redacted_query": q_prime,
            "score_gate_passed": None,
            "can_answer": None,
            "grounding_passed": None,
        }

        try:
            answer_text, meta = self._llm.generate(SYSTEM_PROMPT, [], q_prime)
        except Exception as e:
            err_type = type(e).__name__
            logger.error("A_llm_only LLM 失敗（error=%s）", err_type)
            trace["llm_error"] = err_type
            return AgentResponse(
                status="ABSTAIN",
                answer=None,
                citations=[],
                ticket=None,
                trace=trace,
            )

        can_answer = meta.get("can_answer") is True if meta else False
        citations = meta.get("citations", []) if meta else []
        trace["can_answer"] = can_answer

        if not can_answer:
            return AgentResponse(
                status="ABSTAIN",
                answer=None,
                citations=[],
                ticket=None,
                trace=trace,
            )

        return AgentResponse(
            status="ANSWERED",
            answer=answer_text,
            citations=citations,
            ticket=None,
            trace=trace,
        )

    # ------------------------------------------------------------------
    # Algorithm 1：B_rag_basic 路徑
    # ------------------------------------------------------------------

    def _process_b_rag_basic(self, query: str) -> AgentResponse:
        """B_rag_basic：Hybrid Retrieval + LLM，無閘門無依據檢查。

        - 保留個資遮蔽（遮蔽後才傳給 Retriever、LLM 與 trace）
        - 不使用意圖規則
        - 使用 Hybrid Retrieval（Top-k）
        - 不使用 EvidenceGate（score_gate / sufficiency_gate 都跳過）
        - 不使用 GroundingChecker
        - 不回傳 HANDOFF 或 CLARIFY
        - can_answer=False 時 ABSTAIN，其餘 ANSWERED
        """
        assert self._retriever is not None

        q_prime = pii_redact(query).redacted_text
        trace: dict[str, Any] = {
            "variant": "B_rag_basic",
            "route": "RETRIEVE",
            "redacted_query": q_prime,
            "score_gate_passed": None,
            "can_answer": None,
            "grounding_passed": None,
        }

        retrieval = self._retrieve(q_prime)
        chunks = retrieval.get("chunks", [])
        trace["dense_fallback"] = retrieval.get("dense_fallback", False)
        trace["retrieved_chunks"] = [c["chunk_id"] for c in chunks]

        if not chunks:
            return AgentResponse(
                status="ABSTAIN",
                answer=None,
                citations=[],
                ticket=None,
                trace=trace,
            )

        try:
            answer_text, meta = self._llm.generate(SYSTEM_PROMPT, chunks, q_prime)
        except Exception as e:
            err_type = type(e).__name__
            logger.error("B_rag_basic LLM 失敗（error=%s）", err_type)
            trace["llm_error"] = err_type
            return AgentResponse(
                status="ABSTAIN",
                answer=None,
                citations=[],
                ticket=None,
                trace=trace,
            )

        can_answer = meta.get("can_answer") is True if meta else False
        citations = meta.get("citations", []) if meta else []
        trace["can_answer"] = can_answer

        if not can_answer:
            return AgentResponse(
                status="ABSTAIN",
                answer=None,
                citations=[],
                ticket=None,
                trace=trace,
            )

        return AgentResponse(
            status="ANSWERED",
            answer=answer_text,
            citations=citations,
            ticket=None,
            trace=trace,
        )

    # ------------------------------------------------------------------
    # Algorithm 1：C_shopassist 完整流程
    # ------------------------------------------------------------------

    def _process_c_shopassist(self, query: str) -> AgentResponse:
        """C_shopassist：完整 Algorithm 1 執行流程。

        流程：
        L01  route, reason ← classify(Q)
        L02  Q' ← redact(Q)
        L03  SENSITIVE → ANSWERED (固定安全回覆，不呼叫 LLM)
        L04  REFUSE → ABSTAIN (固定拒答，不呼叫 LLM)
        L05  HANDOFF → 嘗試 Retrieval + LLM 政策說明，建立工單
        L14  CLARIFY → CLARIFY (固定追問，不呼叫 LLM)
        L15  RETRIEVE → Retrieval + Score Gate + LLM + Sufficiency Gate + Grounding
        """
        # ------ L01、L02：意圖分類 + PII 遮蔽 ------
        if self.ablation.use_intent_rules:
            intent, redacted = classify_and_redact(query)
            q_prime = redacted.redacted_text
            route = intent.route
            reason_code = intent.reason_code
            rule_id = intent.rule_id
            missing_fields = intent.missing_fields
        else:
            # 消融：關閉意圖規則，所有問題走 RETRIEVE
            from src.pii_redactor import redact as pii_redact
            redacted = pii_redact(query)
            q_prime = redacted.redacted_text
            route = "RETRIEVE"
            reason_code = None
            rule_id = "ablation_no_rules"
            missing_fields = ()
            intent = None

        trace: dict[str, Any] = {
            "variant": "C_shopassist",
            "route": route,
            "rule_id": rule_id,
            "score_gate_passed": None,
            "can_answer": None,
            "grounding_passed": None,
            "redacted_query": q_prime,  # D-C06-02：只儲存遮蔽後的 Q'
            "retrieved_chunks": [],
        }

        # ------ L03：SENSITIVE ------
        if route == "SENSITIVE":
            return AgentResponse(
                status="ANSWERED",
                answer=_FIXED_PRIVACY_REPLY,
                citations=[],
                ticket=None,
                trace=trace,
            )

        # ------ L04：REFUSE ------
        if route == "REFUSE":
            return AgentResponse(
                status="ABSTAIN",
                answer=_FIXED_REFUSAL_REPLY,
                citations=[],
                ticket=None,
                trace=trace,
            )

        # ------ L14：CLARIFY（在 HANDOFF 之後判斷，但因意圖規則優先順序，CLARIFY 在 HANDOFF 之後） ------
        # 注意：intent_classifier 優先順序為 SENSITIVE > REFUSE > HANDOFF > CLARIFY > RETRIEVE
        # CLARIFY 在 HANDOFF 之前處理（L14 在 L05 之後）是因為 Algorithm 1 的 if-else 結構
        # 此處依 Algorithm 1 順序：先處理 HANDOFF，再處理 CLARIFY
        if route == "HANDOFF":
            return self._handle_handoff(
                q_prime=q_prime,
                reason_code=reason_code or "USER_REQUEST",
                trace=trace,
            )

        if route == "CLARIFY":
            clarify_msg = _build_clarify_message(missing_fields)
            return AgentResponse(
                status="CLARIFY",
                answer=clarify_msg,
                citations=[],
                ticket=None,
                trace=trace,
            )

        # ------ L15～L21：RETRIEVE 路徑 ------
        return self._handle_retrieve(q_prime=q_prime, trace=trace)

    # ------------------------------------------------------------------
    # 內部：HANDOFF 路徑（Algorithm 1 L05–L13）
    # ------------------------------------------------------------------

    def _handle_handoff(
        self,
        q_prime: str,
        reason_code: str,
        trace: dict[str, Any],
    ) -> AgentResponse:
        """Algorithm 1 L05–L13：HANDOFF 路徑。

        嘗試透過 Retrieval + LLM 提供政策說明（note），再建立工單。
        任何步驟失敗不影響 HANDOFF 本身，只影響 note 內容。
        """
        note = ""
        retrieved_chunk_ids: list[str] = []

        # L06：Retrieval（提供政策說明用）
        if self._retriever is not None:
            try:
                retrieval = self._retrieve(q_prime)
                chunks = retrieval.get("chunks", [])
                retrieved_chunk_ids = [c["chunk_id"] for c in chunks]
                trace["retrieved_chunks"] = retrieved_chunk_ids
                trace["dense_fallback"] = retrieval.get("dense_fallback", False)

                # L07：Score Gate
                if self.ablation.use_score_gate:
                    gate_passed = score_gate(
                        dense_top=retrieval.get("dense_top"),
                        coverage=retrieval.get("coverage", 0.0),
                        bm25_hits=retrieval.get("bm25_hits", 0),
                        tau_high=self.config.tau_high,
                        tau_low=self.config.tau_low,
                        tau_cov=self.config.tau_cov,
                    )
                else:
                    gate_passed = bool(chunks)  # 有 chunk 就視為通過
                trace["score_gate_passed"] = gate_passed

                # L08–L11：LLM 生成政策說明（僅用於 note，不影響 HANDOFF 判定）
                if gate_passed and chunks:
                    try:
                        answer_text, meta = self._llm.generate(
                            SYSTEM_PROMPT, chunks, q_prime
                        )
                        can_answer = meta.get("can_answer") is True if meta else False
                        trace["can_answer"] = can_answer

                        if can_answer:
                            # grounding_check allowed_sources="" for HANDOFF path
                            chunks_dict = self._make_chunks_dict(chunks)
                            top_k_ids = retrieved_chunk_ids
                            g_passed, g_reason = grounding_check(
                                answer=answer_text,
                                meta=meta,
                                top_k_ids=top_k_ids,
                                chunks=chunks_dict,
                                allowed_sources="",  # HANDOFF 路徑：數字只能來自 chunk
                            )
                            trace["grounding_passed"] = g_passed
                            if g_passed:
                                note = answer_text
                    except Exception as llm_err:
                        err_type = type(llm_err).__name__
                        logger.warning("HANDOFF LLM 生成失敗（note 為空，error=%s）", err_type)
                        trace["handoff_llm_error"] = err_type

            except Exception as retrieval_err:
                err_type = type(retrieval_err).__name__
                logger.warning("HANDOFF Retrieval 失敗（note 為空，error=%s）", err_type)
                trace["handoff_retrieval_error"] = err_type

        # L12：建立工單（D-C06-01 方案 B）
        ticket, store_missing, creation_failed = self._create_ticket(
            reason_code=reason_code,
            redacted_query=q_prime,
            summary=f"顧客問題轉接：{q_prime[:80]}",
            retrieved_chunk_ids=retrieved_chunk_ids,
            note=note,
        )
        trace["ticket_store_missing"] = store_missing
        trace["ticket_creation_failed"] = creation_failed

        # L13：回傳 HANDOFF
        return AgentResponse(
            status="HANDOFF",
            answer=note if note else None,
            citations=[],
            ticket=ticket,
            trace=trace,
        )

    # ------------------------------------------------------------------
    # 內部：RETRIEVE 路徑（Algorithm 1 L15–L21）
    # ------------------------------------------------------------------

    def _handle_retrieve(
        self,
        q_prime: str,
        trace: dict[str, Any],
    ) -> AgentResponse:
        """Algorithm 1 L15–L21：RETRIEVE 路徑（完整 C_shopassist 流程）。"""
        assert self._retriever is not None

        # L15：Retrieval
        retrieval = self._retrieve(q_prime)
        chunks = retrieval.get("chunks", [])
        retrieved_chunk_ids = [c["chunk_id"] for c in chunks]
        trace["retrieved_chunks"] = retrieved_chunk_ids
        trace["dense_top"] = retrieval.get("dense_top")
        trace["coverage"] = retrieval.get("coverage", 0.0)
        trace["bm25_hits"] = retrieval.get("bm25_hits", 0)
        trace["dense_fallback"] = retrieval.get("dense_fallback", False)

        # L16：空檢索 → ABSTAIN
        if not chunks:
            trace["score_gate_passed"] = False
            return AgentResponse(
                status="ABSTAIN",
                answer=None,
                citations=[],
                ticket=None,
                trace=trace,
            )

        # L16：Score Gate（可消融）
        if self.ablation.use_score_gate:
            gate_passed = score_gate(
                dense_top=retrieval.get("dense_top"),
                coverage=retrieval.get("coverage", 0.0),
                bm25_hits=retrieval.get("bm25_hits", 0),
                tau_high=self.config.tau_high,
                tau_low=self.config.tau_low,
                tau_cov=self.config.tau_cov,
            )
        else:
            gate_passed = True  # 消融：關閉分數閘門，直接放行

        trace["score_gate_passed"] = gate_passed

        if not gate_passed:
            return AgentResponse(
                status="ABSTAIN",
                answer=None,
                citations=[],
                ticket=None,
                trace=trace,
            )

        # L17：LLM 生成
        try:
            answer_text, meta = self._llm.generate(SYSTEM_PROMPT, chunks, q_prime)
        except Exception as e:
            # L18：LLM 失敗 → ABSTAIN
            err_type = type(e).__name__
            logger.error("LLM generate 失敗（RETRIEVE 路徑，error=%s）", err_type)
            trace["llm_error"] = err_type
            return AgentResponse(
                status="ABSTAIN",
                answer=None,
                citations=[],
                ticket=None,
                trace=trace,
            )

        # L19：Sufficiency Gate（可消融）
        if self.ablation.use_sufficiency_gate:
            suf_passed = sufficiency_gate(meta)
        else:
            suf_passed = True  # 消融：跳過充分性閘門

        can_answer = meta.get("can_answer") is True if meta else False
        trace["can_answer"] = can_answer
        trace["sufficiency_gate_passed"] = suf_passed

        if not suf_passed:
            # meta=None 或 can_answer != True → ABSTAIN
            return AgentResponse(
                status="ABSTAIN",
                answer=None,
                citations=[],
                ticket=None,
                trace=trace,
            )

        # L20：Grounding Check（可消融）
        citations = meta.get("citations", []) if meta else []
        chunks_dict = self._make_chunks_dict(chunks)
        top_k_ids = retrieved_chunk_ids

        if self.ablation.use_grounding_check:
            g_passed, g_reason = grounding_check(
                answer=answer_text,
                meta=meta,
                top_k_ids=top_k_ids,
                chunks=chunks_dict,
                allowed_sources=q_prime,  # ANSWERED 路徑允許 Q' 中的數字
            )
        else:
            g_passed, g_reason = True, "ablation_disabled"

        trace["grounding_passed"] = g_passed
        trace["grounding_reason"] = g_reason

        if not g_passed:
            return AgentResponse(
                status="ABSTAIN",
                answer=None,
                citations=[],
                ticket=None,
                trace=trace,
            )

        # L21：ANSWERED
        return AgentResponse(
            status="ANSWERED",
            answer=answer_text,
            citations=citations,
            ticket=None,
            trace=trace,
        )

    # ------------------------------------------------------------------
    # 公開介面：process()
    # ------------------------------------------------------------------

    def process(self, query: str) -> AgentResponse:
        """Algorithm 1 主入口。

        Args:
            query: 原始使用者輸入（未遮蔽個資）

        Returns:
            AgentResponse(status, answer, citations, ticket, trace)
        """
        if self.variant == "A_llm_only":
            return self._process_a_llm_only(query)
        elif self.variant == "B_rag_basic":
            return self._process_b_rag_basic(query)
        else:
            # C_shopassist（預設）
            return self._process_c_shopassist(query)

    # ------------------------------------------------------------------
    # 公開介面：on_handoff_button()（Algorithm 1 L21–L24）
    # ------------------------------------------------------------------

    def on_handoff_button(self, prev_response: AgentResponse) -> AgentResponse:
        """顧客在 ABSTAIN/ANSWERED 後按「轉人工」按鈕觸發。

        Algorithm 1 L21–L24：
        L22  reason = LOW_EVIDENCE_ESCALATION if prev.status == ABSTAIN else USER_REQUEST
        L23  T ← create_ticket(reason, Q'_prev, summary, P_prev)
        L24  return HANDOFF, T

        僅允許前次狀態為 ABSTAIN 或 ANSWERED；其餘狀態（如 HANDOFF、CLARIFY）
        拋出 ValueError，避免重複建立工單或跳過追問。
        """
        if prev_response.status not in {"ABSTAIN", "ANSWERED"}:
            raise ValueError(
                f"on_handoff_button 僅支援 ABSTAIN 或 ANSWERED 狀態，收到：{prev_response.status!r}"
            )

        # L22：決定原因代碼
        if prev_response.status == "ABSTAIN":
            reason_code = "LOW_EVIDENCE_ESCALATION"
        else:
            reason_code = "USER_REQUEST"

        # 從 trace 讀取 Q' 與 retrieved_chunks（D-C06-02）
        q_prime = prev_response.trace.get("redacted_query", "")
        retrieved_chunk_ids = prev_response.trace.get("retrieved_chunks", [])

        trace: dict[str, Any] = {
            "variant": self.variant,
            "route": "HANDOFF",
            "trigger": "on_handoff_button",
            "prev_status": prev_response.status,
            "reason_code": reason_code,
            "redacted_query": q_prime,       # D-C06-02：遮蔽後的 Q'
            "retrieved_chunks": retrieved_chunk_ids,
            "score_gate_passed": None,
            "can_answer": None,
            "grounding_passed": None,
        }

        # L23：建立工單（D-C06-01）
        ticket, store_missing, creation_failed = self._create_ticket(
            reason_code=reason_code,
            redacted_query=q_prime,
            summary=f"手動轉接：{reason_code}",
            retrieved_chunk_ids=retrieved_chunk_ids,
        )
        trace["ticket_store_missing"] = store_missing
        trace["ticket_creation_failed"] = creation_failed

        # L24：回傳 HANDOFF
        return AgentResponse(
            status="HANDOFF",
            answer=None,
            citations=[],
            ticket=ticket,
            trace=trace,
        )
