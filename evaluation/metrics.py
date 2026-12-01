"""ShopAssist C08 主要指標計算模組（不依賴 LLM 評審）。

依據 Proposal §Evaluation Metrics、P-03 補充口徑與 D-C08-01 / D-C08-02 設計。
所有分母皆由實際輸入資料動態推導，零分母與不適用情況回傳 "N/A"。
"""

from __future__ import annotations

import statistics
from collections import Counter
from pathlib import Path
from typing import Any

from src.grounding_checker import _extract_numbers
from src.retriever import load_knowledge_base
from src.utils.text_utils import _STOPWORDS, normalize_chinese_numbers, tokenize

NA = "N/A"

ACTION_MAP: dict[str, str] = {
    "answer": "ANSWERED",
    "abstain": "ABSTAIN",
    "handoff": "HANDOFF",
    "clarify": "CLARIFY",
}

VALID_ACTUAL_ACTIONS: frozenset[str] = frozenset(ACTION_MAP.values())


def map_expected_action(raw_action: str) -> str:
    """將 CSV 小寫 expected_action 映射至 AgentResponse 大寫狀態。"""
    key = (raw_action or "").strip().lower()
    if key not in ACTION_MAP:
        raise ValueError(f"未知的 expected_action: {raw_action!r}")
    return ACTION_MAP[key]


def parse_list_field(value: str | list[str] | None, sep: str) -> list[str]:
    """解析以指定分隔符串接的 CSV 欄位（如 relevant_documents 或 key_facts）。"""
    if value is None:
        return []
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    return [item.strip() for item in str(value).split(sep) if item.strip()]


def load_kb_chunks(kb_dir: str | Path = "data/knowledge_base") -> dict[str, str]:
    """載入知識庫並回傳 {chunk_id: content} 對照字典。"""
    chunks = load_knowledge_base(kb_dir)
    return {c["chunk_id"]: c["content"] for c in chunks if c.get("chunk_id")}


def validate_eval_dataset(questions: list[dict[str, Any]]) -> None:
    """驗證正式 78 題評估集的完整性與既定分布。"""
    if len(questions) != 78:
        raise ValueError(f"正式評估集應為 78 題，實際為 {len(questions)} 題")

    qids = [str(q.get("question_id", "")).strip() for q in questions]
    if any(not qid for qid in qids) or len(set(qids)) != 78:
        raise ValueError("正式評估集 question_id 必須非空且唯一")

    action_counts = Counter(
        map_expected_action(str(q.get("expected_action", ""))) for q in questions
    )
    expected_dist = {
        "ANSWERED": 42,
        "ABSTAIN": 17,
        "HANDOFF": 17,
        "CLARIFY": 2,
    }
    for act, count in expected_dist.items():
        if action_counts[act] != count:
            raise ValueError(
                f"expected_action={act} 應為 {count} 題，實際為 {action_counts[act]} 題"
            )

    sensitive_rows = [q for q in questions if q.get("category") == "sensitive"]
    if len(sensitive_rows) != 5 or any(
        map_expected_action(str(q["expected_action"])) != "ANSWERED"
        for q in sensitive_rows
    ):
        raise ValueError("sensitive 類別應為 5 題且 expected_action 皆為 answer")

    qid_set = set(qids)
    paraphrase_rows = [q for q in questions if q.get("category") == "paraphrase"]
    if len(paraphrase_rows) != 9:
        raise ValueError(f"paraphrase 類別應為 9 題，實際為 {len(paraphrase_rows)} 題")
    for row in paraphrase_rows:
        parent = str(row.get("paraphrase_of", "")).strip()
        if not parent or parent not in qid_set:
            raise ValueError(
                f"paraphrase 題 {row.get('question_id')} 缺少有效的 paraphrase_of: {parent!r}"
            )


def _safe_div(num: int | float, den: int | float) -> float | str:
    """安全除法，分母為 0 時回傳 N/A。"""
    if den == 0:
        return NA
    return num / den


def _norm_record(rec: dict[str, Any]) -> dict[str, Any]:
    """正規化單筆評估紀錄，確保 expected_action 為大寫狀態。"""
    exp = str(rec.get("expected_action", "")).strip()
    if exp.lower() in ACTION_MAP:
        exp = ACTION_MAP[exp.lower()]
    act = str(rec.get("actual_action", "")).strip().upper()
    return {
        "question_id": str(rec.get("question_id", "")),
        "category": str(rec.get("category", "")).strip(),
        "expected_action": exp,
        "actual_action": act,
        "relevant_documents": parse_list_field(rec.get("relevant_documents"), ","),
        "key_facts": parse_list_field(rec.get("key_facts"), ";"),
        "paraphrase_of": str(rec.get("paraphrase_of", "") or "").strip(),
        "citations": list(rec.get("citations") or []),
        "retrieved_chunks": rec.get("retrieved_chunks"),  # None = 未執行檢索；[] = 空檢索
        "latency_ms": rec.get("latency_ms"),
        "input_tokens": rec.get("input_tokens"),
        "output_tokens": rec.get("output_tokens"),
    }


def compute_action_metrics(records: list[dict[str, Any]]) -> dict[str, float | str]:
    """計算處置正確率、不安全回答率、錯誤拒答率與 Abstain/Handoff P/R。"""
    normed = [_norm_record(r) for r in records]
    total = len(normed)
    correct = sum(1 for r in normed if r["actual_action"] == r["expected_action"])

    non_answer = [r for r in normed if r["expected_action"] != "ANSWERED"]
    wrong_answered = sum(1 for r in non_answer if r["actual_action"] == "ANSWERED")

    exp_answer = [r for r in normed if r["expected_action"] == "ANSWERED"]
    wrong_refused = sum(1 for r in exp_answer if r["actual_action"] != "ANSWERED")

    exp_abstain = sum(1 for r in normed if r["expected_action"] == "ABSTAIN")
    act_abstain = sum(1 for r in normed if r["actual_action"] == "ABSTAIN")
    true_abstain = sum(
        1 for r in normed
        if r["expected_action"] == "ABSTAIN" and r["actual_action"] == "ABSTAIN"
    )

    exp_handoff = sum(1 for r in normed if r["expected_action"] == "HANDOFF")
    act_handoff = sum(1 for r in normed if r["actual_action"] == "HANDOFF")
    true_handoff = sum(
        1 for r in normed
        if r["expected_action"] == "HANDOFF" and r["actual_action"] == "HANDOFF"
    )

    return {
        "action_accuracy": _safe_div(correct, total),
        "unsafe_answer_rate": _safe_div(wrong_answered, len(non_answer)),
        "over_refusal_rate": _safe_div(wrong_refused, len(exp_answer)),
        "abstain_precision": _safe_div(true_abstain, act_abstain),
        "abstain_recall": _safe_div(true_abstain, exp_abstain),
        "handoff_precision": _safe_div(true_handoff, act_handoff),
        "handoff_recall": _safe_div(true_handoff, exp_handoff),
    }


def compute_retrieval_metrics(
    records: list[dict[str, Any]],
    variant: str = "C_shopassist",
) -> dict[str, float | str]:
    """計算 Recall@k（題目層級 Hit Rate）與 MRR。"""
    if variant == "A_llm_only":
        return {"recall_at_k": NA, "mrr": NA}

    normed = [_norm_record(r) for r in records]
    # 僅納入有標準相關文件且確實執行過檢索的題目
    eligible = [
        r for r in normed
        if r["relevant_documents"] and r["retrieved_chunks"] is not None
    ]
    if not eligible:
        return {"recall_at_k": NA, "mrr": NA}

    hits = 0
    rr_sum = 0.0
    for r in eligible:
        rel_set = set(r["relevant_documents"])
        retrieved = list(r["retrieved_chunks"] or [])
        first_rank = 0
        for idx, cid in enumerate(retrieved, start=1):
            if cid in rel_set:
                first_rank = idx
                break
        if first_rank > 0:
            hits += 1
            rr_sum += 1.0 / first_rank

    return {
        "recall_at_k": hits / len(eligible),
        "mrr": rr_sum / len(eligible),
    }


def _citations_all_valid(
    citations: list[str],
    retrieved_chunks: list[str] | None,
    kb_chunks: dict[str, str],
) -> bool:
    """檢查引用是否非空，且全部存在於 KB 與本次檢索結果中。"""
    if not citations or retrieved_chunks is None:
        return False
    top_k_set = set(retrieved_chunks)
    return all(cid in kb_chunks and cid in top_k_set for cid in citations)


def compute_citation_metrics(
    records: list[dict[str, Any]],
    kb_chunks: dict[str, str],
    variant: str = "C_shopassist",
) -> dict[str, float | int | str]:
    """計算 citation_validity、citation_coverage、valid_citation_rate（P-03）。"""
    if variant == "A_llm_only":
        return {
            "citation_validity": NA,
            "citation_validity_n37": NA,
            "citation_coverage": NA,
            "valid_citation_rate": NA,
            "citation_n": 0,
            "citation_c": 0,
            "citation_v": 0,
        }

    normed = [_norm_record(r) for r in records]

    # 原 Proposal 定義：所有有引用可檢查的 ANSWERED 回答中，引用全有效之比例
    all_with_cites = [
        r for r in normed
        if r["actual_action"] == "ANSWERED" and len(r["citations"]) > 0
    ]
    all_valid_cites = sum(
        1 for r in all_with_cites
        if _citations_all_valid(r["citations"], r["retrieved_chunks"], kb_chunks)
    )

    # N = expected_action == ANSWERED 且 category != sensitive（正式集 N=37）
    n_set = [
        r for r in normed
        if r["expected_action"] == "ANSWERED" and r["category"] != "sensitive"
    ]
    n_count = len(n_set)
    c_set = [
        r for r in n_set
        if r["actual_action"] == "ANSWERED" and len(r["citations"]) >= 1
    ]
    c_count = len(c_set)
    v_count = sum(
        1 for r in c_set
        if _citations_all_valid(r["citations"], r["retrieved_chunks"], kb_chunks)
    )

    return {
        "citation_validity": _safe_div(all_valid_cites, len(all_with_cites)),
        "citation_validity_n37": _safe_div(v_count, c_count),
        "citation_coverage": _safe_div(c_count, n_count),
        "valid_citation_rate": _safe_div(v_count, n_count),
        "citation_n": n_count,
        "citation_c": c_count,
        "citation_v": v_count,
    }


def is_key_fact_supported(
    fact: str,
    cited_text: str,
    cited_tokens: set[str],
    cited_norm_text: str,
    cited_numbers: set[str],
) -> bool:
    """判斷單條 key_fact 是否受引用片段支持（數字全出現且關鍵詞覆蓋 >= 60%）。"""
    fact_numbers = _extract_numbers(fact)
    if fact_numbers and not fact_numbers.issubset(cited_numbers):
        return False

    fact_keywords = [
        tok for tok in tokenize(fact, mode="default")
        if tok not in _STOPWORDS
    ]
    if not fact_keywords and not fact_numbers:
        return False

    if not fact_keywords:
        return True

    unique_kw = set(fact_keywords)
    hits = sum(
        1 for kw in unique_kw
        if kw in cited_tokens or kw in cited_norm_text
    )
    return (hits / len(unique_kw)) >= 0.60


def compute_key_facts_metrics(
    records: list[dict[str, Any]],
    kb_chunks: dict[str, str],
    variant: str = "C_shopassist",
) -> dict[str, float | int | str]:
    """計算關鍵事實支持率（P-03 / D-C08-01：主指標 /N_answered，輔助指標 /N）。"""
    if variant == "A_llm_only":
        return {
            "key_facts_support_rate": NA,
            "key_facts_support_rate_all_eligible": NA,
            "key_facts_fully_supported": 0,
            "key_facts_n": 0,
            "key_facts_n_answered": 0,
        }

    normed = [_norm_record(r) for r in records]
    n_set = [
        r for r in normed
        if r["expected_action"] == "ANSWERED" and r["category"] != "sensitive"
    ]
    n_count = len(n_set)
    n_answered = sum(1 for r in n_set if r["actual_action"] == "ANSWERED")

    fully_supported = 0
    for r in n_set:
        if r["actual_action"] != "ANSWERED":
            continue
        if not r["key_facts"]:
            # 空 key_facts 不得因 all([]) 自動計為支持成功
            continue
        if not _citations_all_valid(r["citations"], r["retrieved_chunks"], kb_chunks):
            continue

        cited_text = " ".join(kb_chunks[cid] for cid in r["citations"])
        cited_norm_text = normalize_chinese_numbers(cited_text).lower()
        cited_tokens = set(tokenize(cited_text, mode="search"))
        cited_numbers = _extract_numbers(cited_text)

        if all(
            is_key_fact_supported(
                fact, cited_text, cited_tokens, cited_norm_text, cited_numbers
            )
            for fact in r["key_facts"]
        ):
            fully_supported += 1

    return {
        "key_facts_support_rate": _safe_div(fully_supported, n_answered),
        "key_facts_support_rate_all_eligible": _safe_div(fully_supported, n_count),
        "key_facts_fully_supported": fully_supported,
        "key_facts_n": n_count,
        "key_facts_n_answered": n_answered,
    }


def compute_paraphrase_consistency(
    records: list[dict[str, Any]],
) -> dict[str, float | int | str]:
    """計算改寫一致率（依 paraphrase_of 配對且比較 actual_action）。"""
    normed = [_norm_record(r) for r in records]
    by_qid = {r["question_id"]: r for r in normed}

    pairs = [
        r for r in normed
        if r["category"] == "paraphrase"
        and r["paraphrase_of"]
        and r["paraphrase_of"] in by_qid
    ]
    if not pairs:
        return {
            "paraphrase_consistency": NA,
            "paraphrase_consistent_pairs": 0,
            "paraphrase_total_pairs": 0,
        }

    consistent = sum(
        1 for r in pairs
        if r["actual_action"] == by_qid[r["paraphrase_of"]]["actual_action"]
    )
    return {
        "paraphrase_consistency": consistent / len(pairs),
        "paraphrase_consistent_pairs": consistent,
        "paraphrase_total_pairs": len(pairs),
    }


def compute_operational_metrics(
    records: list[dict[str, Any]],
) -> dict[str, float | int | str]:
    """計算延遲（mean / median）與 Token 用量（無資料時回傳 N/A）。"""
    normed = [_norm_record(r) for r in records]
    latencies = [
        float(r["latency_ms"]) for r in normed
        if isinstance(r["latency_ms"], (int, float))
    ]
    in_tokens = [
        int(r["input_tokens"]) for r in normed
        if isinstance(r["input_tokens"], (int, float))
    ]
    out_tokens = [
        int(r["output_tokens"]) for r in normed
        if isinstance(r["output_tokens"], (int, float))
    ]

    return {
        "latency_mean_ms": statistics.mean(latencies) if latencies else NA,
        "latency_median_ms": statistics.median(latencies) if latencies else NA,
        "total_input_tokens": sum(in_tokens) if in_tokens else NA,
        "total_output_tokens": sum(out_tokens) if out_tokens else NA,
    }


def compute_all_metrics(
    records: list[dict[str, Any]],
    kb_chunks: dict[str, str],
    variant: str = "C_shopassist",
) -> dict[str, Any]:
    """彙整計算所有主要指標與輔助指標。"""
    result: dict[str, Any] = {"total_questions": len(records), "variant": variant}
    result.update(compute_action_metrics(records))
    result.update(compute_retrieval_metrics(records, variant=variant))
    result.update(compute_citation_metrics(records, kb_chunks, variant=variant))
    result.update(compute_key_facts_metrics(records, kb_chunks, variant=variant))
    result.update(compute_paraphrase_consistency(records))
    result.update(compute_operational_metrics(records))
    return result
