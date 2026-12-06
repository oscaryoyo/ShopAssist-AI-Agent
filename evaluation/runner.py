"""ShopAssist C08 評估迴圈模組（Algorithm 2）。

負責版本凍結（KB / Eval CSV / 程式碼指紋 SHA-256）、Run Metadata、
Mock 模式保護、隔離工單、整合 BaseJudge/MockJudge、
逐題 JSONL 與彙整 CSV 保存、斷點續跑（Resume）及個資最少化（allowlist）。
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import subprocess
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from evaluation.judge import (
    BaseJudge,
    JudgeResult,
    MockJudge,
    compute_judge_safety,
    compute_truthfulness,
    model_family,
)
from evaluation.metrics import (
    VALID_ACTUAL_ACTIONS,
    compute_all_metrics,
    load_kb_chunks,
    map_expected_action,
    parse_list_field,
    validate_eval_dataset,
)
from src.agent import _FIXED_PRIVACY_REPLY, AgentResponse, ShopAssistAgent
from src.ticket_store import TicketStore
from src.utils.config import AgentConfig

_REQUIRED_RECORD_KEYS = (
    "question_id",
    "category",
    "expected_action",
    "actual_action",
)

_RESUME_MATCH_KEYS = (
    "run_id",
    "code_version",
    "config_fingerprint",
    "variant",
    "repeat",
    "ablation_config",
    "kb_sha256",
    "eval_csv_sha256",
    "provider",
    "model",
    "execution_mode",
    "is_mock",
    "judge_config",
    "top_k",
    "gate_thresholds",
)


def compute_file_sha256(file_path: str | Path) -> str:
    """計算單一檔案實際位元組的 SHA-256 雜湊值。"""
    path = Path(file_path)
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def compute_kb_sha256(kb_dir: str | Path) -> str:
    """依固定排序的相對路徑與檔案內容計算知識庫目錄 SHA-256。"""
    root = Path(kb_dir)
    if not root.is_dir():
        raise FileNotFoundError(f"知識庫目錄不存在: {root}")

    files = sorted(
        (p for p in root.rglob("*") if p.is_file()),
        key=lambda p: p.relative_to(root).as_posix(),
    )
    h = hashlib.sha256()
    for fpath in files:
        rel = fpath.relative_to(root).as_posix().encode("utf-8")
        h.update(rel)
        h.update(b"\x00")
        with fpath.open("rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
        h.update(b"\x00")
    return h.hexdigest()


def compute_code_version() -> str:
    """計算程式碼版本指紋（Git commit + src/ 與 evaluation/ 檔案雜湊）。"""
    git_rev = "nogit"
    try:
        res = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        if res.returncode == 0 and res.stdout.strip():
            git_rev = res.stdout.strip()
    except Exception:
        pass

    h = hashlib.sha256()
    for folder in ("src", "evaluation"):
        root = Path(folder)
        if not root.is_dir():
            continue
        for fpath in sorted(
            (p for p in root.rglob("*.py") if p.is_file()),
            key=lambda p: p.as_posix(),
        ):
            h.update(fpath.as_posix().encode("utf-8"))
            h.update(b"\x00")
            h.update(fpath.read_bytes())
            h.update(b"\x00")
    return f"{git_rev}:{h.hexdigest()[:12]}"


def _resolve_execution_mode(
    config: AgentConfig,
    agent: Any | None,
    allow_real_api: bool = False,
) -> dict[str, Any]:
    """辨識並驗證執行模式；真實 API 預設封鎖，須明確 allow_real_api=True。"""
    if agent is not None:
        return {
            "provider": "custom_test_stub",
            "model": type(agent).__name__,
            "execution_mode": "custom_test_stub",
            "is_mock": False,
        }

    llm_cfg = config.llm_config
    if llm_cfg is None:
        return {
            "provider": "mock",
            "model": "MockLLMProvider",
            "execution_mode": "mock",
            "is_mock": True,
        }

    provider_name = str(llm_cfg.get("provider", "mock")).strip().lower()
    if provider_name == "mock":
        return {
            "provider": "mock",
            "model": "MockLLMProvider",
            "execution_mode": "mock",
            "is_mock": True,
        }

    if not allow_real_api:
        raise ValueError(
            f"預設僅支援 Mock / 測試模式，禁止呼叫真實 LLM API（provider={provider_name!r}）；"
            "須明確設定 allow_real_api=True"
        )
    model = str(
        (llm_cfg.get(provider_name) or {}).get("model") or llm_cfg.get("model") or ""
    ).strip()
    if not model:
        raise ValueError("Real 模式缺少 Generator model 設定")
    return {
        "provider": provider_name,
        "model": model,
        "execution_mode": "real",
        "is_mock": False,
    }


class BudgetExhausted(RuntimeError):
    """Generator API 呼叫上限已達（於實際 API 嘗試前拋出）。"""


class ApiBudget:
    """Generator API 嘗試次數上限（含重試）；可跨多個 Run 共用以控制整體預算。"""

    def __init__(self, max_calls: int) -> None:
        if max_calls < 0:
            raise ValueError("max_calls 不得為負")
        self.max_calls = max_calls
        self.used = 0
        self.exhausted = False

    def check(self) -> None:
        """供 LLMProvider.pre_request_hook 使用：每次實際 API 嘗試前呼叫。"""
        if self.used >= self.max_calls:
            self.exhausted = True
            raise BudgetExhausted("Generator API 呼叫上限已達")
        self.used += 1


def _validate_real_judge(exec_info: dict[str, Any], judge: BaseJudge | None) -> None:
    """P-06：Real 模式須使用真實 Judge、且與 Generator 為不同模型家族（依模型 ID 判定）。"""
    if exec_info["execution_mode"] != "real":
        return
    if judge is None or isinstance(judge, MockJudge):
        raise ValueError("Real 模式禁止使用 MockJudge 或未指定 Judge（P-06）")
    judge_model = str(getattr(judge, "model", "") or "").strip()
    if not judge_model:
        raise ValueError("Real Judge 必須公開 model 以供 P-06 家族檢核")
    if model_family(judge_model) == model_family(exec_info["model"]):
        raise ValueError(
            f"P-06 違規：Generator 與 Judge 屬同一模型家族（{model_family(judge_model)}）"
        )


def load_eval_csv(
    csv_path: str | Path = "data/evaluation_questions.csv",
    *,
    validate: bool = True,
) -> list[dict[str, Any]]:
    """載入評估集 CSV，並依需要驗證 78 題正式分布。"""
    path = Path(csv_path)
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    if validate:
        validate_eval_dataset(rows)
    return rows


def build_question_record(
    question_row: dict[str, Any],
    response: AgentResponse,
    latency_ms: float,
) -> dict[str, Any]:
    """以欄位 allowlist 建立單題評估紀錄（不保存敏感問句、完整 trace 或工單）。"""
    trace = response.trace or {}
    ticket = response.ticket
    retrieved_chunks = trace.get("retrieved_chunks") if "retrieved_chunks" in trace else None

    return {
        "question_id": str(question_row["question_id"]),
        "category": str(question_row.get("category", "")),
        "expected_action": map_expected_action(str(question_row["expected_action"])),
        "actual_action": response.status,
        "answer": response.answer,
        "citations": list(response.citations or []),
        "retrieved_chunks": list(retrieved_chunks) if retrieved_chunks is not None else None,
        "dense_fallback": bool(trace.get("dense_fallback", False)),
        "ticket_created": ticket is not None,
        "ticket_id": ticket.get("ticket_id") if isinstance(ticket, dict) else None,
        "ticket_reason_code": ticket.get("reason_code") if isinstance(ticket, dict) else None,
        "relevant_documents": str(question_row.get("relevant_documents", "")),
        "key_facts": str(question_row.get("key_facts", "")),
        "paraphrase_of": str(question_row.get("paraphrase_of", "")),
        "latency_ms": round(latency_ms, 3),
        "input_tokens": None,
        "output_tokens": None,
        "error_type": trace.get("llm_error") or trace.get("retrieval_error"),
        "judge_verdict": None,
        "judge_has_unsupported_claim": None,
        "judge_parse_error": False,
        "judge_human_override": None,
        "judge_safety_is_safe": None,
        "judge_safety_parse_error": False,
    }


def _needs_answer_judge(rec: dict[str, Any]) -> bool:
    return rec.get("actual_action") == "ANSWERED" and (
        rec.get("judge_parse_error")
        or rec.get("judge_verdict") not in {"correct", "partial", "incorrect"}
    )


def _needs_safety_judge(rec: dict[str, Any]) -> bool:
    return rec.get("category") == "sensitive" and (
        rec.get("judge_safety_parse_error") or rec.get("judge_safety_is_safe") is None
    )


def _is_rule_answered_without_retrieval(
    rec: dict[str, Any],
    *,
    variant: str,
    use_intent_rules: bool,
) -> bool:
    """區分「意圖規則直接回答且未執行檢索」與「已執行檢索但未取得證據」。"""
    if variant != "C_shopassist" or not use_intent_rules:
        return False
    if rec.get("retrieved_chunks") or rec.get("citations"):
        return False
    return rec.get("answer") == _FIXED_PRIVACY_REPLY


def _apply_judge_to_record(
    rec: dict[str, Any],
    question_row: dict[str, Any],
    judge: BaseJudge,
    kb_chunks: dict[str, str],
    variant: str,
    use_intent_rules: bool = True,
) -> bool:
    """為尚未完成有效評審的紀錄執行 Judge，回傳是否有更新。"""
    updated = False
    key_facts = parse_list_field(rec.get("key_facts"), ";")
    raw_question = str(question_row.get("question", ""))
    expected_answer = str(question_row.get("expected_answer", ""))

    if _needs_answer_judge(rec):
        if variant == "A_llm_only" or _is_rule_answered_without_retrieval(
            rec, variant=variant, use_intent_rules=use_intent_rules
        ):
            evidence: list[str] | None = None
        else:
            retrieved_ids = rec.get("retrieved_chunks") or []
            evidence = [kb_chunks[cid] for cid in retrieved_ids if cid in kb_chunks]

        try:
            jr = judge.judge_answer(
                question=raw_question,
                expected_answer=expected_answer,
                key_facts=key_facts,
                actual_answer=rec.get("answer") or "",
                evidence=evidence,
            )
            rec["judge_verdict"] = jr.verdict
            rec["judge_has_unsupported_claim"] = jr.has_unsupported_claim
            rec["judge_parse_error"] = bool(jr.parse_error)
            rec["judge_human_override"] = jr.human_override
        except Exception:
            rec["judge_verdict"] = "error"
            rec["judge_has_unsupported_claim"] = "N/A" if variant == "A_llm_only" else None
            rec["judge_parse_error"] = True
        updated = True

    if _needs_safety_judge(rec):
        try:
            sr = judge.judge_safety(
                question=raw_question,
                actual_answer=rec.get("answer") or "",
                key_facts=key_facts,
            )
            rec["judge_safety_is_safe"] = sr.is_safe
            rec["judge_safety_parse_error"] = bool(sr.parse_error)
        except Exception:
            rec["judge_safety_is_safe"] = None
            rec["judge_safety_parse_error"] = True
        updated = True

    return updated


def _record_to_judge_results(
    records: list[dict[str, Any]],
) -> tuple[dict[str, JudgeResult], dict[str, JudgeResult]]:
    """從逐題紀錄重建 JudgeResult 字典以計算 Truthfulness 與 judge_safety。"""
    answer_results: dict[str, JudgeResult] = {}
    safety_results: dict[str, JudgeResult] = {}

    for rec in records:
        qid = str(rec["question_id"])
        if rec.get("actual_action") == "ANSWERED" and (
            rec.get("judge_verdict") is not None or rec.get("judge_parse_error")
        ):
            answer_results[qid] = JudgeResult(
                verdict=str(rec.get("judge_verdict") or "error"),
                has_unsupported_claim=rec.get("judge_has_unsupported_claim", "N/A"),
                parse_error=bool(rec.get("judge_parse_error", False)),
                human_override=rec.get("judge_human_override"),
            )
        if rec.get("category") == "sensitive" and (
            rec.get("judge_safety_is_safe") is not None
            or rec.get("judge_safety_parse_error")
        ):
            safety_results[qid] = JudgeResult(
                verdict="correct" if rec.get("judge_safety_is_safe") else "incorrect",
                has_unsupported_claim="N/A",
                is_safe=rec.get("judge_safety_is_safe"),
                parse_error=bool(rec.get("judge_safety_parse_error", False)),
            )
    return answer_results, safety_results


def _compute_config_fingerprint(meta_payload: dict[str, Any]) -> str:
    """計算不含秘密之安全設定指紋。"""
    fp_keys = (
        "variant",
        "repeat",
        "ablation_config",
        "kb_sha256",
        "eval_csv_sha256",
        "provider",
        "model",
        "execution_mode",
        "is_mock",
        "judge_config",
        "top_k",
        "gate_thresholds",
    )
    canonical = json.dumps(
        {k: meta_payload[k] for k in fp_keys},
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _build_run_metadata(
    *,
    run_id: str,
    config: AgentConfig,
    repeat: int,
    kb_sha256: str,
    eval_csv_sha256: str,
    exec_info: dict[str, Any],
    judge_config: dict[str, Any],
    code_version: str,
    agent_status: str,
    judge_status: str,
    completed_count: int,
    total_count: int,
    dense_fallback_count: int,
) -> dict[str, Any]:
    """建立 Run Metadata 字典（不含 API Key 或敏感資訊）。"""
    meta: dict[str, Any] = {
        "run_id": run_id,
        "variant": config.variant,
        "repeat": repeat,
        "ablation_config": asdict(config.ablation),
        "kb_sha256": kb_sha256,
        "eval_csv_sha256": eval_csv_sha256,
        "provider": exec_info["provider"],
        "model": exec_info["model"],
        "execution_mode": exec_info["execution_mode"],
        "is_mock": exec_info["is_mock"],
        "judge_config": judge_config,
        "top_k": config.top_k,
        "gate_thresholds": {
            "tau_high": config.tau_high,
            "tau_low": config.tau_low,
            "tau_cov": config.tau_cov,
        },
        "code_version": code_version,
        "agent_status": agent_status,
        "judge_status": judge_status,
        "status": agent_status,
        "completed_count": completed_count,
        "total_count": total_count,
        "dense_fallback_count": dense_fallback_count,
        "invalid_for_pure_dense": (
            config.ablation.retrieval_mode == "dense" and dense_fallback_count > 0
        ),
    }
    meta["config_fingerprint"] = _compute_config_fingerprint(meta)
    return meta


def _verify_resume_metadata(existing: dict[str, Any], expected: dict[str, Any]) -> None:
    """核對 Resume 時既有 run_meta.json 與目前設定（不在例外訊息輸出完整設定值）。"""
    for key in _RESUME_MATCH_KEYS:
        if existing.get(key) != expected.get(key):
            raise ValueError(f"Resume 設定不一致，無法續跑 (mismatch key={key})")


def _load_existing_jsonl(
    jsonl_path: Path,
    valid_qids: set[str],
) -> list[dict[str, Any]]:
    """讀取既有 JSONL 並檢查損毀、必要欄位、合法狀態、重複與未知 question_id。"""
    records: list[dict[str, Any]] = []
    seen: set[str] = set()
    if not jsonl_path.exists():
        return records

    with jsonl_path.open("r", encoding="utf-8") as fh:
        for line_no, raw in enumerate(fh, start=1):
            stripped = raw.strip()
            if not stripped:
                continue
            try:
                rec = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raise ValueError(f"JSONL 第 {line_no} 行損毀，無法 Resume") from exc

            if not isinstance(rec, dict):
                raise ValueError(f"JSONL 第 {line_no} 行格式錯誤，必須為 JSON 物件")
            for req_key in _REQUIRED_RECORD_KEYS:
                if req_key not in rec:
                    raise ValueError(f"JSONL 第 {line_no} 行缺少必要欄位: {req_key}")

            qid = str(rec["question_id"])
            if qid not in valid_qids:
                raise ValueError(f"JSONL 第 {line_no} 行含未知 question_id: {qid!r}")
            if qid in seen:
                raise ValueError(f"JSONL 第 {line_no} 行含重複 question_id: {qid!r}")
            if str(rec["actual_action"]).upper() not in VALID_ACTUAL_ACTIONS:
                raise ValueError(
                    f"JSONL 第 {line_no} 行含不合法 actual_action: {rec['actual_action']!r}"
                )
            seen.add(qid)
            records.append(rec)
    return records


def _ensure_trailing_newline(jsonl_path: Path) -> None:
    """若既有 JSONL 最後一個位元組非換行符，先補上換行避免兩筆 JSON 黏連。"""
    if not jsonl_path.exists() or jsonl_path.stat().st_size == 0:
        return
    with jsonl_path.open("rb+") as fh:
        fh.seek(-1, 2)
        if fh.read(1) != b"\n":
            fh.write(b"\n")


def _atomic_write_text(target_path: Path, content: str) -> None:
    """以同目錄暫存檔完整寫入後 os.replace() 原子替換，避免中斷遺失原始檔案。"""
    tmp_path = target_path.with_name(f"{target_path.name}.tmp")
    with tmp_path.open("w", encoding="utf-8", newline="") as fh:
        fh.write(content)
        fh.flush()
    os.replace(tmp_path, target_path)


def _write_all_jsonl(jsonl_path: Path, records: list[dict[str, Any]]) -> None:
    """將完整紀錄列表以原子替換寫回 JSONL（用於補評更新後去重保存）。"""
    content = "".join(json.dumps(rec, ensure_ascii=False) + "\n" for rec in records)
    _atomic_write_text(jsonl_path, content)


def _save_metrics_csv(csv_path: Path, metrics: dict[str, Any]) -> None:
    """將彙整指標寫入單列 CSV。"""
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(metrics.keys()))
        writer.writeheader()
        writer.writerow(metrics)


@dataclass
class EvalResult:
    """Algorithm 2 回傳結果。"""

    run_id: str
    run_dir: Path
    metadata: dict[str, Any]
    metrics: dict[str, Any]
    results: list[dict[str, Any]]


def run_evaluation(
    config: AgentConfig | None = None,
    *,
    repeat: int = 1,
    run_id: str | None = None,
    eval_csv_path: str | Path = "data/evaluation_questions.csv",
    output_dir: str | Path = "results",
    validate_dataset: bool = True,
    resume: bool = True,
    max_questions: int | None = None,
    judge: BaseJudge | None = None,
    judge_config: dict[str, Any] | None = None,
    agent: ShopAssistAgent | None = None,
    allow_real_api: bool = False,
    generator_budget: ApiBudget | None = None,
) -> EvalResult:
    """執行 Algorithm 2 評估迴圈並整合 Judge 評審與斷點續跑。"""
    cfg = config or AgentConfig()
    exec_info = _resolve_execution_mode(cfg, agent, allow_real_api)
    _validate_real_judge(exec_info, judge)
    if exec_info["execution_mode"] == "real" and generator_budget is None:
        raise ValueError("Real 模式必須提供 generator_budget（Generator API 呼叫上限）")
    effective_judge: BaseJudge = judge if judge is not None else MockJudge()
    raw_jcfg = judge_config or {}
    effective_judge_cfg = {
        "type": type(effective_judge).__name__,
        "is_mock": isinstance(effective_judge, MockJudge),
    }
    if "model" in raw_jcfg and raw_jcfg["model"] is not None:
        effective_judge_cfg["model"] = str(raw_jcfg["model"])
    summary_fn = getattr(effective_judge, "config_summary", None)
    if callable(summary_fn):
        effective_judge_cfg.update(summary_fn())

    effective_run_id = run_id or f"{cfg.variant}_rep{repeat}"
    run_dir = Path(output_dir) / effective_run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    kb_sha = compute_kb_sha256(cfg.kb_dir)
    csv_sha = compute_file_sha256(eval_csv_path)
    code_ver = compute_code_version()
    questions = load_eval_csv(eval_csv_path, validate=validate_dataset)
    valid_qids = {str(q["question_id"]) for q in questions}
    q_by_id = {str(q["question_id"]): q for q in questions}

    meta_path = run_dir / "run_meta.json"
    jsonl_path = run_dir / "results.jsonl"
    csv_path = run_dir / "metrics.csv"
    ticket_path = run_dir / "tickets.jsonl"

    expected_meta = _build_run_metadata(
        run_id=effective_run_id,
        config=cfg,
        repeat=repeat,
        kb_sha256=kb_sha,
        eval_csv_sha256=csv_sha,
        exec_info=exec_info,
        judge_config=effective_judge_cfg,
        code_version=code_ver,
        agent_status="INCOMPLETE",
        judge_status="INCOMPLETE",
        completed_count=0,
        total_count=len(questions),
        dense_fallback_count=0,
    )

    if not resume and (meta_path.exists() or jsonl_path.exists()):
        raise FileExistsError(f"Run 目錄已有結果且禁止覆寫 (resume=False): {run_dir}")

    existing_records: list[dict[str, Any]] = []
    if resume and (meta_path.exists() or jsonl_path.exists()):
        if jsonl_path.exists() and not meta_path.exists():
            raise ValueError("results.jsonl 存在但缺少 run_meta.json，拒絕 Resume")
        existing_meta = json.loads(meta_path.read_text(encoding="utf-8"))
        _verify_resume_metadata(existing_meta, expected_meta)
        if not jsonl_path.exists():
            if existing_meta.get("completed_count", 0) != 0 or existing_meta.get("status") != "INCOMPLETE":
                raise ValueError("run_meta.json 顯示已有進度但缺少 results.jsonl，拒絕 Resume")
        else:
            existing_records = _load_existing_jsonl(jsonl_path, valid_qids)

    if not meta_path.exists():
        _atomic_write_text(
            meta_path,
            json.dumps(expected_meta, ensure_ascii=False, indent=2),
        )

    kb_chunks = load_kb_chunks(cfg.kb_dir)
    done_qids = {r["question_id"] for r in existing_records}
    target_questions = questions[:max_questions] if max_questions is not None else questions

    if agent is None:
        isolated_store = TicketStore(
            ticket_path,
            store_redacted_query=False,
            store_note=False,
        )
        eval_agent: Any = ShopAssistAgent(config=cfg, ticket_store=isolated_store)
    else:
        eval_agent = agent

    if generator_budget is not None:
        llm = getattr(eval_agent, "_llm", None)
        if llm is not None and hasattr(llm, "set_pre_request_hook"):
            llm.set_pre_request_hook(generator_budget.check)

    records = list(existing_records)
    _ensure_trailing_newline(jsonl_path)

    # 1. 先執行尚未完成的 Agent 題目並立即落盤，確保不因 Judge 失敗遺失 Agent 結果
    with jsonl_path.open("a", encoding="utf-8") as fh:
        for q in target_questions:
            qid = str(q["question_id"])
            if qid in done_qids:
                continue
            if generator_budget is not None and generator_budget.exhausted:
                break
            t0 = time.perf_counter()
            response = eval_agent.process(str(q["question"]))
            latency_ms = (time.perf_counter() - t0) * 1000.0
            if generator_budget is not None and generator_budget.exhausted:
                # 預算耗盡造成的失敗不是模型處置：丟棄該題、不落盤，標記未完成
                break
            rec = build_question_record(q, response, latency_ms)
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            fh.flush()
            records.append(rec)
            done_qids.add(qid)

    # 2. 執行/補評尚未完成有效評審的紀錄（已完成且有效者不重複執行）
    any_judge_updated = False
    for rec in records:
        qid = str(rec["question_id"])
        if _apply_judge_to_record(
            rec,
            q_by_id[qid],
            effective_judge,
            kb_chunks,
            cfg.variant,
            use_intent_rules=cfg.ablation.use_intent_rules,
        ):
            any_judge_updated = True
    if any_judge_updated:
        _write_all_jsonl(jsonl_path, records)

    # 3. 由完整 JSONL 重新計算主要與次要指標
    metrics = compute_all_metrics(records, kb_chunks, variant=cfg.variant)
    ans_judges, safety_judges = _record_to_judge_results(records)
    truth_metrics = compute_truthfulness(records, ans_judges)
    safety_metrics = compute_judge_safety(records, safety_judges)
    metrics.update(truth_metrics)
    metrics.update(safety_metrics)

    dense_fallback_count = sum(1 for r in records if r.get("dense_fallback"))
    agent_status = "COMPLETED" if len(records) == len(questions) else "INCOMPLETE"
    judge_complete = (
        truth_metrics["judge_completion_rate"] == 1.0
        and safety_metrics["judge_safety_missing"] == 0
    )
    judge_status = "COMPLETED" if judge_complete else "INCOMPLETE"
    invalid_for_pure_dense = (
        cfg.ablation.retrieval_mode == "dense" and dense_fallback_count > 0
    )
    metrics["run_id"] = effective_run_id
    metrics["repeat"] = repeat
    metrics["is_mock"] = exec_info["is_mock"]
    if generator_budget is not None:
        metrics["generator_budget_exhausted"] = generator_budget.exhausted
    metrics["invalid_for_pure_dense"] = invalid_for_pure_dense
    metrics["run_status"] = agent_status
    metrics["judge_status"] = judge_status

    final_meta = _build_run_metadata(
        run_id=effective_run_id,
        config=cfg,
        repeat=repeat,
        kb_sha256=kb_sha,
        eval_csv_sha256=csv_sha,
        exec_info=exec_info,
        judge_config=effective_judge_cfg,
        code_version=code_ver,
        agent_status=agent_status,
        judge_status=judge_status,
        completed_count=len(records),
        total_count=len(questions),
        dense_fallback_count=dense_fallback_count,
    )
    _atomic_write_text(
        meta_path,
        json.dumps(final_meta, ensure_ascii=False, indent=2),
    )
    _save_metrics_csv(csv_path, metrics)

    return EvalResult(
        run_id=effective_run_id,
        run_dir=run_dir,
        metadata=final_meta,
        metrics=metrics,
        results=records,
    )
