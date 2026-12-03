"""ShopAssist M5 Phase 3 — Generator Smoke Test 與 <<ANSWER_META>> 驗證腳本。

預設嚴格禁止真實 API（allow_real_api=False），僅於離線模式下驗證腳本邏輯、
分母區分、API 成功率、格式解析率與端到端成功率計算。
嚴禁使用 data/evaluation_questions.csv。
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

_CANONICAL_DEV_CSV = (_PROJECT_ROOT / "data" / "dev_questions.csv").resolve()

from src.agent import ShopAssistAgent
from src.llm_provider import (
    SYSTEM_PROMPT,
    LLMProvider,
    MockLLMProvider,
    compute_usage_delta,
    get_provider,
)
from src.ticket_store import TicketStore
from src.utils.config import load_validated_llm_config, make_c_shopassist_config

DEFAULT_SYNTHETIC_CASES: list[dict[str, Any]] = [
    {
        "id": "SYN-01",
        "query": "請問一般商品退貨期限是幾天？",
        "needs_answer_meta": True,
        "evidence": [
            {"chunk_id": "KB-02-03", "content": "消費者收受商品後七日內，得不附理由退回商品。"}
        ],
    },
    {
        "id": "SYN-02",
        "query": "超商取貨免運費門檻是多少？",
        "needs_answer_meta": True,
        "evidence": [
            {"chunk_id": "KB-03-01", "content": "單筆訂單滿 699 元享超商取貨免運費優惠。"}
        ],
    },
    {
        "id": "SYN-03",
        "query": "我的信用卡號 4111-2222-3333-4444 被重複扣款",
        "needs_answer_meta": False,
        "route": "SENSITIVE",
        "evidence": [],
    },
]


class CallCapExceededError(RuntimeError):
    """超過驗證腳本設定之 API 呼叫上限。"""


def validate_answer_meta_schema(meta: dict[str, Any] | None) -> bool:
    """嚴格驗證 <<ANSWER_META>> 必要欄位與元素型別（P-08 完整 Schema 檢查）。"""
    if not isinstance(meta, dict):
        return False
    if "can_answer" not in meta or not isinstance(meta["can_answer"], bool):
        return False
    if "citations" not in meta:
        return False
    citations = meta["citations"]
    if not isinstance(citations, list) or not all(isinstance(x, str) for x in citations):
        return False
    if "missing_info" not in meta:
        return False
    missing_info = meta["missing_info"]
    if not isinstance(missing_info, list) or not all(isinstance(x, str) for x in missing_info):
        return False
    return True


class _ObservingLLMProvider(LLMProvider):
    """觀測真正 ShopAssistAgent 呼叫之 Provider wrapper（不修改 Algorithm 1）。"""

    def __init__(self, inner: LLMProvider) -> None:
        super().__init__()
        self._inner = inner
        self.calls: list[dict[str, Any]] = []
        self.cap_exceeded: bool = False

    @property
    def usage_stats(self) -> dict[str, int]:
        return self._inner.usage_stats

    @property
    def last_usage(self) -> dict[str, Any] | None:
        return self._inner.last_usage

    def set_pre_request_hook(self, hook) -> None:
        self._inner.set_pre_request_hook(hook)

    def generate(
        self,
        system_prompt: str,
        evidence: list[dict[str, Any]],
        query: str,
    ) -> tuple[str, dict | None]:
        requires_meta = "<<ANSWER_META>>" in system_prompt
        before_stats = self._inner.usage_stats
        try:
            answer_text, meta = self._inner.generate(system_prompt, evidence, query)
            after_stats = self._inner.usage_stats
            delta = compute_usage_delta(before_stats, after_stats)
            self.calls.append(
                {
                    "requires_answer_meta": requires_meta,
                    "evidence_count": len(evidence),
                    "api_ok": True,
                    "parse_ok": meta is not None,
                    "schema_ok": validate_answer_meta_schema(meta),
                    "delta": delta,
                }
            )
            return answer_text, meta
        except CallCapExceededError:
            self.cap_exceeded = True
            after_stats = self._inner.usage_stats
            delta = compute_usage_delta(before_stats, after_stats)
            self.calls.append(
                {
                    "requires_answer_meta": requires_meta,
                    "evidence_count": len(evidence),
                    "api_ok": False,
                    "parse_ok": False,
                    "schema_ok": False,
                    "error_type": "CallCapExceededError",
                    "delta": delta,
                }
            )
            raise
        except Exception as exc:
            after_stats = self._inner.usage_stats
            delta = compute_usage_delta(before_stats, after_stats)
            self.calls.append(
                {
                    "requires_answer_meta": requires_meta,
                    "evidence_count": len(evidence),
                    "api_ok": False,
                    "parse_ok": False,
                    "schema_ok": False,
                    "error_type": type(exc).__name__,
                    "delta": delta,
                }
            )
            raise


def _safe_rate(numerator: int, denominator: int) -> float | str:
    if denominator <= 0:
        return "N/A"
    return numerator / denominator


def _validate_dataset_path(csv_path: Path) -> None:
    resolved_name = csv_path.name.lower()
    if resolved_name == "evaluation_questions.csv":
        raise ValueError(
            "嚴禁使用 data/evaluation_questions.csv 進行 Generator / Prompt 驗證，"
            "請改用 data/dev_questions.csv 或合成資料。"
        )


def load_dev_cases(
    csv_path: str | Path = "data/dev_questions.csv",
    *,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    """從 dev_questions.csv 載入驗證案例，禁止讀取 evaluation_questions.csv。"""
    path = Path(csv_path)
    _validate_dataset_path(path)
    if not path.exists():
        raise FileNotFoundError(f"找不到開發驗證資料集：{path}")

    cases: list[dict[str, Any]] = []
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            expected_action = str(row.get("expected_action", "")).strip().lower()
            category = str(row.get("category", "")).strip().lower()
            # 僅預期進入檢索＋生成或需由模型判別證據充分性的問題計入邏輯請求
            needs_meta = category != "sensitive" and expected_action in {"answer", "abstain"}
            cases.append(
                {
                    "id": str(row.get("question_id", f"DEV-{len(cases)+1}")),
                    "query": str(row.get("question", "")),
                    "category": category,
                    "expected_action": expected_action,
                    "needs_answer_meta": needs_meta,
                    "evidence": [],
                }
            )
            if limit is not None and len(cases) >= limit:
                break
    return cases


def _load_canonical_dev_records() -> list[tuple[str, str]]:
    """讀取正式 data/dev_questions.csv 的 (question_id, question) 清單供完整性比對。"""
    if not _CANONICAL_DEV_CSV.exists():
        return []
    records: list[tuple[str, str]] = []
    with open(_CANONICAL_DEV_CSV, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            records.append(
                (str(row.get("question_id", "")).strip(), str(row.get("question", "")))
            )
    return records


def _assess_dataset_provenance(
    cases: list[dict[str, Any]],
    *,
    dataset_source: str | None,
    is_partial_dataset: bool,
) -> dict[str, Any]:
    """核對資料集來源與完整性，防止 synthetic、人工案例或替代 CSV 冒充正式 Dev Set。"""
    canonical_records = _load_canonical_dev_records()
    canonical_count = len(canonical_records)
    actual_count = len(cases)

    if dataset_source == "synthetic":
        return {
            "dataset_source": "synthetic",
            "dataset_kind": "synthetic",
            "canonical_dev_count": canonical_count,
            "is_complete_canonical_dev": False,
            "reason": "synthetic_dataset",
        }

    if dataset_source is None:
        return {
            "dataset_source": "manual_cases",
            "dataset_kind": "manual_cases",
            "canonical_dev_count": canonical_count,
            "is_complete_canonical_dev": False,
            "reason": "manual_or_unverified_cases",
        }

    resolved_source = Path(dataset_source).resolve()
    if resolved_source != _CANONICAL_DEV_CSV:
        return {
            "dataset_source": str(dataset_source),
            "dataset_kind": "alternate_csv",
            "canonical_dev_count": canonical_count,
            "is_complete_canonical_dev": False,
            "reason": "alternate_csv_not_canonical_dev",
        }

    if not canonical_records:
        return {
            "dataset_source": str(resolved_source),
            "dataset_kind": "missing_canonical_dev",
            "canonical_dev_count": 0,
            "is_complete_canonical_dev": False,
            "reason": "canonical_dev_csv_missing",
        }

    actual_records = [
        (str(c.get("id", "")).strip(), str(c.get("query", ""))) for c in cases
    ]
    if is_partial_dataset or actual_count != canonical_count:
        return {
            "dataset_source": str(resolved_source),
            "dataset_kind": "partial_dev",
            "canonical_dev_count": canonical_count,
            "is_complete_canonical_dev": False,
            "reason": "partial_dev_dataset",
        }

    if actual_records != canonical_records:
        return {
            "dataset_source": str(resolved_source),
            "dataset_kind": "modified_or_mismatched_dev",
            "canonical_dev_count": canonical_count,
            "is_complete_canonical_dev": False,
            "reason": "dev_case_ids_or_queries_mismatch",
        }

    return {
        "dataset_source": str(resolved_source),
        "dataset_kind": "canonical_dev",
        "canonical_dev_count": canonical_count,
        "is_complete_canonical_dev": True,
        "reason": "complete_canonical_dev",
    }


def _build_report(
    *,
    verification_scope: str,
    is_mock: bool,
    provider_class: str,
    run_status: str,
    stop_reason: str | None,
    total_samples: int,
    skipped_non_meta_count: int,
    logical_requests: int,
    total_api_attempts: int,
    total_network_retries: int,
    api_success_count: int,
    api_failure_count: int,
    api_success_first_attempt: int,
    api_success_post_retry: int,
    parse_success_first_attempt: int,
    parse_success_post_retry: int,
    schema_valid_total: int,
    usage_summary: dict[str, int | str],
    per_case_results: list[dict[str, Any]],
    dataset_provenance: dict[str, Any],
    is_partial_dataset: bool = False,
) -> dict[str, Any]:
    parse_success_total = parse_success_first_attempt + parse_success_post_retry
    parser_success_rate = _safe_rate(parse_success_total, api_success_count)
    schema_validity_rate = _safe_rate(schema_valid_total, api_success_count)
    if is_mock:
        p08_target_met: bool | str = "N/A (offline)"
    elif run_status != "COMPLETED":
        p08_target_met = False
    else:
        p08_target_met = isinstance(schema_validity_rate, float) and schema_validity_rate >= 0.95

    # 正式 P-08 Dev Set 驗收必須同時符合：
    # Real Provider + full_pipeline（真實檢索）+ 可信完整 data/dev_questions.csv + COMPLETED + logical_requests > 0
    ineligible_reasons: list[str] = []
    if is_mock:
        ineligible_reasons.append("mock_provider")
    if verification_scope != "full_pipeline":
        ineligible_reasons.append("provider_format_only_not_full_pipeline")
    if not dataset_provenance["is_complete_canonical_dev"]:
        ineligible_reasons.append(str(dataset_provenance["reason"]))
    if run_status != "COMPLETED":
        ineligible_reasons.append(f"run_status_{run_status}")
    if logical_requests <= 0:
        ineligible_reasons.append("zero_logical_requests")

    formal_p08_eligible = len(ineligible_reasons) == 0
    if is_mock:
        formal_p08_accepted: bool | str = "N/A (offline)"
    elif not formal_p08_eligible:
        formal_p08_accepted = False
    else:
        formal_p08_accepted = (
            isinstance(schema_validity_rate, float) and schema_validity_rate >= 0.95
        )

    return {
        "verification_scope": verification_scope,
        "is_mock": is_mock,
        "provider_class": provider_class,
        "dataset_source": dataset_provenance["dataset_source"],
        "dataset_kind": dataset_provenance["dataset_kind"],
        "canonical_dev_count": dataset_provenance["canonical_dev_count"],
        "is_complete_canonical_dev": dataset_provenance["is_complete_canonical_dev"],
        "is_partial_dataset": is_partial_dataset or not dataset_provenance["is_complete_canonical_dev"],
        "run_status": run_status,
        "stop_reason": stop_reason,
        "total_samples": total_samples,
        "skipped_non_meta_count": skipped_non_meta_count,
        "logical_requests": logical_requests,
        "api_attempts": total_api_attempts,
        "network_retries": total_network_retries,
        "api_success_count": api_success_count,
        "api_failure_count": api_failure_count,
        "parse_success_first_attempt": parse_success_first_attempt,
        "parse_success_post_retry": parse_success_post_retry,
        "parse_success_total": parse_success_total,
        "schema_valid_total": schema_valid_total,
        "api_success_rate": _safe_rate(api_success_count, logical_requests),
        "parser_success_rate": parser_success_rate,
        "parse_rate": parser_success_rate,
        "schema_validity_rate": schema_validity_rate,
        "end_to_end_success_rate": _safe_rate(schema_valid_total, logical_requests),
        "first_attempt_parse_rate": _safe_rate(
            parse_success_first_attempt, api_success_first_attempt
        ),
        "post_retry_parse_rate": _safe_rate(
            parse_success_post_retry, api_success_post_retry
        ),
        "usage_summary": usage_summary,
        "p08_target_met": p08_target_met,
        "formal_p08_eligible": formal_p08_eligible,
        "formal_p08_accepted": formal_p08_accepted,
        "formal_acceptance_note": (
            "eligible" if formal_p08_eligible else ", ".join(ineligible_reasons)
        ),
        "results": per_case_results,
    }


def _validate_run_guards(
    is_mock: bool, allow_real_api: bool, max_api_calls: int
) -> None:
    if allow_real_api and is_mock:
        raise ValueError("allow_real_api=True 時不得使用 MockLLMProvider。")
    if not is_mock:
        if not allow_real_api:
            raise ValueError(
                "預設禁止真實 API 呼叫；若要執行真實驗證，必須明確設定 allow_real_api=True。"
            )
        if max_api_calls <= 0:
            raise ValueError(
                "執行真實 API 驗證前必須設定大於 0 的 max_api_calls 上限。"
            )


def verify_generator_meta(
    cases: list[dict[str, Any]],
    *,
    provider: LLMProvider | None = None,
    allow_real_api: bool = False,
    max_api_calls: int = 0,
    system_prompt: str = SYSTEM_PROMPT,
    dataset_source: str | None = None,
    is_partial_dataset: bool = False,
) -> dict[str, Any]:
    """執行離線或受控 Real Provider 獨立格式驗證（provider_format_only）。"""
    active_provider = provider if provider is not None else MockLLMProvider()
    is_mock = isinstance(active_provider, MockLLMProvider)
    _validate_run_guards(is_mock, allow_real_api, max_api_calls)
    provenance = _assess_dataset_provenance(
        cases,
        dataset_source=dataset_source,
        is_partial_dataset=is_partial_dataset,
    )

    attempts_made = 0

    def _check_call_cap() -> None:
        nonlocal attempts_made
        if max_api_calls > 0 and attempts_made >= max_api_calls:
            raise CallCapExceededError(
                f"已達 max_api_calls 上限（{max_api_calls}），安全停止驗證。"
            )
        attempts_made += 1

    prev_hook = getattr(active_provider, "_pre_request_hook", None)
    if max_api_calls > 0:
        active_provider.set_pre_request_hook(_check_call_cap)

    run_start_stats = active_provider.usage_stats
    run_status = "COMPLETED"
    stop_reason: str | None = None
    total_samples = len(cases)
    skipped_non_meta_count = 0
    logical_requests = 0
    api_success_count = 0
    api_failure_count = 0
    api_success_first_attempt = 0
    api_success_post_retry = 0
    parse_success_first_attempt = 0
    parse_success_post_retry = 0
    schema_valid_total = 0
    total_api_attempts = 0
    total_network_retries = 0
    per_case_results: list[dict[str, Any]] = []

    try:
        for case in cases:
            cid = str(case.get("id", ""))
            query = str(case.get("query", ""))
            evidence = list(case.get("evidence", []))
            needs_meta = bool(case.get("needs_answer_meta", True))

            if not needs_meta:
                skipped_non_meta_count += 1
                per_case_results.append(
                    {
                        "id": cid,
                        "needs_answer_meta": False,
                        "status": "skipped_non_meta",
                        "api_ok": None,
                        "parse_ok": None,
                        "schema_ok": None,
                        "retries": 0,
                    }
                )
                continue

            logical_requests += 1
            before_stats = active_provider.usage_stats
            try:
                _, meta = active_provider.generate(system_prompt, evidence, query)
                after_stats = active_provider.usage_stats
                delta = compute_usage_delta(before_stats, after_stats)
                retries = int(delta["retries"])
                total_api_attempts += int(delta["api_calls"])
                total_network_retries += retries

                api_success_count += 1
                parse_ok = meta is not None
                schema_ok = validate_answer_meta_schema(meta)
                if schema_ok:
                    schema_valid_total += 1
                if retries == 0:
                    api_success_first_attempt += 1
                    if parse_ok:
                        parse_success_first_attempt += 1
                else:
                    api_success_post_retry += 1
                    if parse_ok:
                        parse_success_post_retry += 1

                per_case_results.append(
                    {
                        "id": cid,
                        "needs_answer_meta": True,
                        "status": (
                            "ok"
                            if schema_ok
                            else ("schema_invalid" if parse_ok else "parse_failed")
                        ),
                        "api_ok": True,
                        "parse_ok": parse_ok,
                        "schema_ok": schema_ok,
                        "retries": retries,
                        "usage": delta,
                    }
                )
            except CallCapExceededError:
                after_stats = active_provider.usage_stats
                delta = compute_usage_delta(before_stats, after_stats)
                retries = int(delta["retries"])
                total_api_attempts += int(delta["api_calls"])
                total_network_retries += retries
                api_failure_count += 1
                run_status = "INCOMPLETE"
                stop_reason = "CALL_CAP_EXCEEDED"
                per_case_results.append(
                    {
                        "id": cid,
                        "needs_answer_meta": True,
                        "status": "aborted_call_cap",
                        "error_type": "CallCapExceededError",
                        "api_ok": False,
                        "parse_ok": False,
                        "schema_ok": False,
                        "retries": retries,
                        "usage": delta,
                    }
                )
                break
            except Exception as exc:
                after_stats = active_provider.usage_stats
                delta = compute_usage_delta(before_stats, after_stats)
                retries = int(delta["retries"])
                total_api_attempts += int(delta["api_calls"])
                total_network_retries += retries
                api_failure_count += 1
                per_case_results.append(
                    {
                        "id": cid,
                        "needs_answer_meta": True,
                        "status": "api_error",
                        "error_type": type(exc).__name__,
                        "api_ok": False,
                        "parse_ok": False,
                        "schema_ok": False,
                        "retries": retries,
                        "usage": delta,
                    }
                )
    finally:
        active_provider.set_pre_request_hook(prev_hook)

    return _build_report(
        verification_scope="provider_format_only",
        is_mock=is_mock,
        provider_class=type(active_provider).__name__,
        run_status=run_status,
        stop_reason=stop_reason,
        total_samples=total_samples,
        skipped_non_meta_count=skipped_non_meta_count,
        logical_requests=logical_requests,
        total_api_attempts=total_api_attempts,
        total_network_retries=total_network_retries,
        api_success_count=api_success_count,
        api_failure_count=api_failure_count,
        api_success_first_attempt=api_success_first_attempt,
        api_success_post_retry=api_success_post_retry,
        parse_success_first_attempt=parse_success_first_attempt,
        parse_success_post_retry=parse_success_post_retry,
        schema_valid_total=schema_valid_total,
        usage_summary=compute_usage_delta(run_start_stats, active_provider.usage_stats),
        per_case_results=per_case_results,
        dataset_provenance=provenance,
        is_partial_dataset=is_partial_dataset,
    )


def verify_pipeline_meta(
    cases: list[dict[str, Any]],
    *,
    provider: LLMProvider | None = None,
    allow_real_api: bool = False,
    max_api_calls: int = 0,
    ticket_path: str | Path | None = None,
    dataset_source: str | None = None,
    is_partial_dataset: bool = False,
) -> dict[str, Any]:
    """透過真正 ShopAssistAgent 與既有檢索流程執行完整 Pipeline 驗證（full_pipeline）。"""
    active_provider = provider if provider is not None else MockLLMProvider()
    is_mock = isinstance(active_provider, MockLLMProvider)
    _validate_run_guards(is_mock, allow_real_api, max_api_calls)
    provenance = _assess_dataset_provenance(
        cases,
        dataset_source=dataset_source,
        is_partial_dataset=is_partial_dataset,
    )

    attempts_made = 0

    def _check_call_cap() -> None:
        nonlocal attempts_made
        if max_api_calls > 0 and attempts_made >= max_api_calls:
            raise CallCapExceededError(
                f"已達 max_api_calls 上限（{max_api_calls}），安全停止驗證。"
            )
        attempts_made += 1

    prev_hook = getattr(active_provider, "_pre_request_hook", None)
    if max_api_calls > 0:
        active_provider.set_pre_request_hook(_check_call_cap)

    run_start_stats = active_provider.usage_stats
    observer = _ObservingLLMProvider(active_provider)
    agent_cfg = make_c_shopassist_config(llm_config=None)

    run_status = "COMPLETED"
    stop_reason: str | None = None
    total_samples = len(cases)
    skipped_non_meta_count = 0
    logical_requests = 0
    api_success_count = 0
    api_failure_count = 0
    api_success_first_attempt = 0
    api_success_post_retry = 0
    parse_success_first_attempt = 0
    parse_success_post_retry = 0
    schema_valid_total = 0
    total_api_attempts = 0
    total_network_retries = 0
    per_case_results: list[dict[str, Any]] = []

    try:
        with tempfile.TemporaryDirectory() as tmp_dir:
            effective_ticket_path = (
                Path(ticket_path)
                if ticket_path is not None
                else Path(tmp_dir) / "verify_tickets.jsonl"
            )
            store = TicketStore(file_path=effective_ticket_path)
            agent = ShopAssistAgent(
                config=agent_cfg,
                ticket_store=store,
                llm_provider=observer,
            )

            for case in cases:
                cid = str(case.get("id", ""))
                query = str(case.get("query", ""))
                before_idx = len(observer.calls)
                resp = agent.process(query)
                new_calls = observer.calls[before_idx:]
                meta_calls = [c for c in new_calls if c["requires_answer_meta"]]
                route = resp.trace.get("route")

                if observer.cap_exceeded:
                    aborted_call = meta_calls[-1] if meta_calls else (new_calls[-1] if new_calls else None)
                    delta = aborted_call["delta"] if aborted_call else compute_usage_delta(run_start_stats, run_start_stats)
                    retries = int(delta["retries"])
                    total_api_attempts += int(delta["api_calls"])
                    total_network_retries += retries
                    logical_requests += 1
                    api_failure_count += 1
                    run_status = "INCOMPLETE"
                    stop_reason = "CALL_CAP_EXCEEDED"
                    per_case_results.append(
                        {
                            "id": cid,
                            "route": route,
                            "needs_answer_meta": True,
                            "status": "aborted_call_cap",
                            "error_type": "CallCapExceededError",
                            "api_ok": False,
                            "parse_ok": False,
                            "schema_ok": False,
                            "retries": retries,
                            "evidence_count": aborted_call["evidence_count"] if aborted_call else 0,
                            "usage": delta,
                        }
                    )
                    break

                if not meta_calls:
                    skipped_non_meta_count += 1
                    per_case_results.append(
                        {
                            "id": cid,
                            "route": route,
                            "needs_answer_meta": False,
                            "status": "skipped_non_meta",
                            "api_ok": None,
                            "parse_ok": None,
                            "schema_ok": None,
                            "retries": 0,
                            "evidence_count": 0,
                        }
                    )
                    continue

                logical_requests += 1
                call_rec = meta_calls[-1]
                delta = call_rec["delta"]
                retries = int(delta["retries"])
                total_api_attempts += int(delta["api_calls"])
                total_network_retries += retries

                if not call_rec["api_ok"]:
                    api_failure_count += 1
                    per_case_results.append(
                        {
                            "id": cid,
                            "route": route,
                            "needs_answer_meta": True,
                            "status": "api_error",
                            "error_type": call_rec.get("error_type", "Exception"),
                            "api_ok": False,
                            "parse_ok": False,
                            "schema_ok": False,
                            "retries": retries,
                            "evidence_count": call_rec["evidence_count"],
                            "usage": delta,
                        }
                    )
                    continue

                api_success_count += 1
                parse_ok = bool(call_rec["parse_ok"])
                schema_ok = bool(call_rec["schema_ok"])
                if schema_ok:
                    schema_valid_total += 1
                if retries == 0:
                    api_success_first_attempt += 1
                    if parse_ok:
                        parse_success_first_attempt += 1
                else:
                    api_success_post_retry += 1
                    if parse_ok:
                        parse_success_post_retry += 1

                per_case_results.append(
                    {
                        "id": cid,
                        "route": route,
                        "needs_answer_meta": True,
                        "status": (
                            "ok"
                            if schema_ok
                            else ("schema_invalid" if parse_ok else "parse_failed")
                        ),
                        "api_ok": True,
                        "parse_ok": parse_ok,
                        "schema_ok": schema_ok,
                        "retries": retries,
                        "evidence_count": call_rec["evidence_count"],
                        "usage": delta,
                    }
                )
    finally:
        active_provider.set_pre_request_hook(prev_hook)

    return _build_report(
        verification_scope="full_pipeline",
        is_mock=is_mock,
        provider_class=type(active_provider).__name__,
        run_status=run_status,
        stop_reason=stop_reason,
        total_samples=total_samples,
        skipped_non_meta_count=skipped_non_meta_count,
        logical_requests=logical_requests,
        total_api_attempts=total_api_attempts,
        total_network_retries=total_network_retries,
        api_success_count=api_success_count,
        api_failure_count=api_failure_count,
        api_success_first_attempt=api_success_first_attempt,
        api_success_post_retry=api_success_post_retry,
        parse_success_first_attempt=parse_success_first_attempt,
        parse_success_post_retry=parse_success_post_retry,
        schema_valid_total=schema_valid_total,
        usage_summary=compute_usage_delta(run_start_stats, active_provider.usage_stats),
        per_case_results=per_case_results,
        dataset_provenance=provenance,
        is_partial_dataset=is_partial_dataset,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="ShopAssist M5 Generator Smoke Test 與 <<ANSWER_META>> 驗證工具"
    )
    parser.add_argument(
        "--mode",
        choices=("provider", "pipeline"),
        default="provider",
        help="驗證範圍：provider（獨立格式驗證）或 pipeline（完整 ShopAssistAgent 流程）",
    )
    parser.add_argument(
        "--dataset",
        choices=("synthetic", "dev"),
        default="synthetic",
        help="資料來源：synthetic（合成案例）或 dev（data/dev_questions.csv）",
    )
    parser.add_argument(
        "--dev-csv",
        default="data/dev_questions.csv",
        help="開發集 CSV 路徑（禁止 evaluation_questions.csv）",
    )
    parser.add_argument("--limit", type=int, default=None, help="最多讀取筆數")
    parser.add_argument(
        "--allow-real-api",
        action="store_true",
        help="明確允許呼叫真實 API（預設禁止）",
    )
    parser.add_argument(
        "--max-api-calls",
        type=int,
        default=0,
        help="真實 API 最大呼叫次數上限（含重試）",
    )
    parser.add_argument("--output", default=None, help="輸出 JSON 報告路徑")

    args = parser.parse_args(argv)
    if args.dataset == "synthetic":
        cases = DEFAULT_SYNTHETIC_CASES[: args.limit]
        dataset_source = "synthetic"
    else:
        cases = load_dev_cases(args.dev_csv, limit=args.limit)
        dataset_source = str(Path(args.dev_csv).resolve())

    is_partial = args.limit is not None
    if args.allow_real_api:
        llm_cfg = load_validated_llm_config(mode="real")
        provider = get_provider(llm_cfg)
        if isinstance(provider, MockLLMProvider):
            raise ValueError("Real 模式驗證不得使用 MockLLMProvider")
    else:
        provider = MockLLMProvider()

    if args.mode == "pipeline":
        report = verify_pipeline_meta(
            cases,
            provider=provider,
            allow_real_api=args.allow_real_api,
            max_api_calls=args.max_api_calls,
            dataset_source=dataset_source,
            is_partial_dataset=is_partial,
        )
    else:
        report = verify_generator_meta(
            cases,
            provider=provider,
            allow_real_api=args.allow_real_api,
            max_api_calls=args.max_api_calls,
            dataset_source=dataset_source,
            is_partial_dataset=is_partial,
        )

    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps(report, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    else:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
