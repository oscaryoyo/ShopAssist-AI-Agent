"""C04 Evidence Gate 開發集門檻掃描腳本（Threshold Calibration MVP）。

僅使用 data/dev_questions.csv 計算 Score Gate 層級的初步指標（preliminary gate-level metrics），
嚴禁讀取 data/evaluation_questions.csv。每題僅執行一次檢索並快取訊號，不呼叫 LLM。
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

# 確保可從專案根目錄匯入 src
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.evidence_gate import (
    DEFAULT_TAU_COV,
    DEFAULT_TAU_HIGH,
    DEFAULT_TAU_LOW,
    score_gate,
)

OFFICIAL_DEV_CSV: Path = (PROJECT_ROOT / "data" / "dev_questions.csv").resolve()
OFFICIAL_EVAL_CSV: Path = (PROJECT_ROOT / "data" / "evaluation_questions.csv").resolve()
DEFAULT_RETRIEVAL_MODE: str = "hybrid"
DEFAULT_TOP_K: int = 5
DEFAULT_MODEL_NAME: str = "BAAI/bge-small-zh-v1.5"
DEFAULT_KB_DIR: Path = PROJECT_ROOT / "data" / "knowledge_base"
DEFAULT_SHOP_TERMS_PATH: Path = PROJECT_ROOT / "data" / "shop_terms.txt"


def _frange(start: float, stop: float, step: float) -> list[float]:
    """產生含端點的四捨五入浮點數序列。"""
    values: list[float] = []
    cur = start
    while cur <= stop + 1e-9:
        values.append(round(cur, 2))
        cur += step
    return values


DEFAULT_DENSE_GRID: list[float] = _frange(0.30, 0.90, 0.05)
DEFAULT_COV_GRID: list[float] = _frange(0.10, 0.80, 0.05)


def _sha256_file(path: Path) -> str | None:
    """計算檔案的 SHA-256 雜湊；檔案不存在時回傳 None。"""
    if not path.is_file():
        return None
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def build_cache_fingerprint(
    questions: list[dict[str, str]],
    mode: str = DEFAULT_RETRIEVAL_MODE,
    k: int = DEFAULT_TOP_K,
    model_name: str = DEFAULT_MODEL_NAME,
    kb_dir: str | Path = DEFAULT_KB_DIR,
    shop_terms_path: str | Path = DEFAULT_SHOP_TERMS_PATH,
) -> tuple[str, dict[str, Any]]:
    """建立檢索訊號快取的識別指紋，涵蓋題目、檢索設定、模型與知識庫內容。"""
    kb_path = Path(kb_dir)
    kb_files: list[dict[str, str | None]] = []
    if kb_path.is_dir():
        for md_file in sorted(kb_path.glob("*.md")):
            kb_files.append({"name": md_file.name, "sha256": _sha256_file(md_file)})

    question_records = [
        {
            "question_id": row.get("question_id", ""),
            "question": row.get("question", ""),
            "category": row.get("category", ""),
            "expected_action": row.get("expected_action", ""),
        }
        for row in questions
    ]

    metadata: dict[str, Any] = {
        "questions": question_records,
        "retrieval": {
            "mode": mode,
            "k": k,
            "model_name": model_name,
        },
        "kb_files": kb_files,
        "shop_terms_sha256": _sha256_file(Path(shop_terms_path)),
    }
    canonical = json.dumps(metadata, ensure_ascii=False, sort_keys=True)
    fingerprint = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return fingerprint, metadata


def load_dev_questions(
    csv_path: str | Path = OFFICIAL_DEV_CSV,
    allow_custom_path: bool = False,
) -> list[dict[str, str]]:
    """載入開發集題目。正式校準僅允許 data/dev_questions.csv；單元測試可透過 allow_custom_path 使用暫存檔。"""
    resolved = Path(csv_path).resolve()
    if resolved == OFFICIAL_EVAL_CSV:
        raise ValueError("嚴禁使用正式評估集 evaluation_questions.csv 進行門檻校準")
    if not allow_custom_path and resolved != OFFICIAL_DEV_CSV:
        raise ValueError(
            f"正式校準入口僅限使用 {OFFICIAL_DEV_CSV}，拒絕載入：{csv_path}"
        )
    with resolved.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def collect_retrieval_signals(
    questions: list[dict[str, str]],
    retriever: Any | None = None,
    cache_path: str | Path | None = None,
    refresh: bool = False,
    mode: str = DEFAULT_RETRIEVAL_MODE,
    k: int = DEFAULT_TOP_K,
    model_name: str = DEFAULT_MODEL_NAME,
    kb_dir: str | Path = DEFAULT_KB_DIR,
    shop_terms_path: str | Path = DEFAULT_SHOP_TERMS_PATH,
) -> list[dict[str, Any]]:
    """對每題執行一次檢索並快取訊號；快取識別資訊不一致時自動失效重算。"""
    resolved_model_name = getattr(retriever, "model_name", model_name) if retriever else model_name
    fingerprint, metadata = build_cache_fingerprint(
        questions=questions,
        mode=mode,
        k=k,
        model_name=resolved_model_name,
        kb_dir=kb_dir,
        shop_terms_path=shop_terms_path,
    )

    cache_file = Path(cache_path) if cache_path else None
    if cache_file and cache_file.exists() and not refresh:
        try:
            with cache_file.open("r", encoding="utf-8") as f:
                cached = json.load(f)
            if (
                isinstance(cached, dict)
                and cached.get("fingerprint") == fingerprint
                and isinstance(cached.get("signals"), list)
                and len(cached["signals"]) == len(questions)
            ):
                return cached["signals"]
        except (json.JSONDecodeError, OSError):
            pass

    if retriever is None:
        from src.retriever import HybridRetriever

        retriever = HybridRetriever(kb_dir=kb_dir, model_name=resolved_model_name)

    signals: list[dict[str, Any]] = []
    for row in questions:
        res = retriever.retrieve(row["question"], mode=mode, k=k)
        signals.append(
            {
                "question_id": row["question_id"],
                "category": row["category"],
                "expected_action": row["expected_action"],
                "dense_top": res["dense_top"],
                "coverage": res["coverage"],
                "bm25_hits": res["bm25_hits"],
            }
        )

    if cache_file:
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        cache_payload = {
            "fingerprint": fingerprint,
            "metadata": {
                "question_count": len(questions),
                "retrieval": metadata["retrieval"],
                "kb_file_count": len(metadata["kb_files"]),
                "shop_terms_sha256": metadata["shop_terms_sha256"],
            },
            "signals": signals,
        }
        with cache_file.open("w", encoding="utf-8") as f:
            json.dump(cache_payload, f, ensure_ascii=False, indent=2)

    return signals


def evaluate_thresholds(
    signals: list[dict[str, Any]],
    tau_high: float,
    tau_low: float,
    tau_cov: float,
) -> dict[str, Any]:
    """計算指定門檻下的 Score Gate 初步指標（preliminary gate-level metrics）。"""
    if tau_low > tau_high:
        raise ValueError(f"tau_low ({tau_low}) 不得大於 tau_high ({tau_high})")

    positives = [s for s in signals if s["expected_action"] == "answer"]
    negatives = [s for s in signals if s["expected_action"] == "abstain"]
    excluded = [s for s in signals if s["expected_action"] not in {"answer", "abstain"}]

    over_refusal_ids = [
        s["question_id"]
        for s in positives
        if not score_gate(s["dense_top"], s["coverage"], s["bm25_hits"], tau_high, tau_low, tau_cov)
    ]
    false_pass_ids = [
        s["question_id"]
        for s in negatives
        if score_gate(s["dense_top"], s["coverage"], s["bm25_hits"], tau_high, tau_low, tau_cov)
    ]

    pos_n = len(positives)
    neg_n = len(negatives)
    over_refusal_rate = round(len(over_refusal_ids) / pos_n, 4) if pos_n else 0.0
    false_pass_rate = round(len(false_pass_ids) / neg_n, 4) if neg_n else 0.0

    return {
        "tau_high": tau_high,
        "tau_low": tau_low,
        "tau_cov": tau_cov,
        "positive_total": pos_n,
        "negative_total": neg_n,
        "excluded_clarify_handoff": len(excluded),
        "over_refusal_count": len(over_refusal_ids),
        "false_pass_count": len(false_pass_ids),
        "preliminary_gate_over_refusal_rate": over_refusal_rate,
        "preliminary_gate_false_pass_rate": false_pass_rate,
        "over_refusal_ids": over_refusal_ids,
        "false_pass_ids": false_pass_ids,
    }


def sweep_thresholds(
    signals: list[dict[str, Any]],
    dense_values: list[float] | None = None,
    cov_values: list[float] | None = None,
) -> list[dict[str, Any]]:
    """掃描所有有效的 (tau_high, tau_low, tau_cov) 組合（排除 tau_low > tau_high）。"""
    d_grid = dense_values if dense_values is not None else DEFAULT_DENSE_GRID
    c_grid = cov_values if cov_values is not None else DEFAULT_COV_GRID

    results: list[dict[str, Any]] = []
    for tau_high in d_grid:
        for tau_low in d_grid:
            if tau_low > tau_high:
                continue
            for tau_cov in c_grid:
                results.append(evaluate_thresholds(signals, tau_high, tau_low, tau_cov))
    return results


def compute_pareto_frontier(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """取出 (false_pass_rate, over_refusal_rate) 非支配解（Pareto 前緣，每組指標保留首個代表性門檻）。"""
    unique_pairs: dict[tuple[float, float], dict[str, Any]] = {}
    for item in results:
        key = (
            item["preliminary_gate_false_pass_rate"],
            item["preliminary_gate_over_refusal_rate"],
        )
        if key not in unique_pairs:
            unique_pairs[key] = item

    points = list(unique_pairs.values())
    frontier: list[dict[str, Any]] = []
    for p in points:
        fp_p = p["preliminary_gate_false_pass_rate"]
        or_p = p["preliminary_gate_over_refusal_rate"]
        dominated = any(
            (
                q["preliminary_gate_false_pass_rate"] <= fp_p
                and q["preliminary_gate_over_refusal_rate"] <= or_p
                and (
                    q["preliminary_gate_false_pass_rate"] < fp_p
                    or q["preliminary_gate_over_refusal_rate"] < or_p
                )
            )
            for q in points
        )
        if not dominated:
            frontier.append(p)

    frontier.sort(
        key=lambda x: (
            x["preliminary_gate_false_pass_rate"],
            x["preliminary_gate_over_refusal_rate"],
        )
    )
    return frontier


def render_tradeoff_svg(
    results: list[dict[str, Any]],
    pareto: list[dict[str, Any]],
    default_point: dict[str, Any],
    output_path: str | Path,
) -> Path:
    """以純 Python 標準函式庫輸出 SVG 取捨曲線圖（無須額外繪圖依賴）。"""
    width, height = 680, 440
    pad_l, pad_r, pad_t, pad_b = 75, 35, 50, 65
    plot_w = width - pad_l - pad_r
    plot_h = height - pad_t - pad_b

    def sx(x: float) -> float:
        return pad_l + x * plot_w

    def sy(y: float) -> float:
        return pad_t + (1.0 - y) * plot_h

    lines: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="{width / 2}" y="26" text-anchor="middle" font-family="sans-serif" font-size="15" font-weight="bold" fill="#1f2937">C04 Preliminary Score-Gate Trade-off (dev_questions.csv)</text>',
    ]

    for tick in [0.0, 0.2, 0.4, 0.6, 0.8, 1.0]:
        gx = sx(tick)
        gy = sy(tick)
        lines.append(f'<line x1="{gx:.1f}" y1="{pad_t}" x2="{gx:.1f}" y2="{pad_t + plot_h}" stroke="#e5e7eb" stroke-width="1"/>')
        lines.append(f'<line x1="{pad_l}" y1="{gy:.1f}" x2="{pad_l + plot_w}" y2="{gy:.1f}" stroke="#e5e7eb" stroke-width="1"/>')
        lines.append(f'<text x="{gx:.1f}" y="{pad_t + plot_h + 18}" text-anchor="middle" font-family="sans-serif" font-size="11" fill="#4b5563">{tick:.1f}</text>')
        lines.append(f'<text x="{pad_l - 8}" y="{gy + 4:.1f}" text-anchor="end" font-family="sans-serif" font-size="11" fill="#4b5563">{tick:.1f}</text>')

    lines.append(f'<rect x="{pad_l}" y="{pad_t}" width="{plot_w}" height="{plot_h}" fill="none" stroke="#374151" stroke-width="1.5"/>')
    lines.append(f'<text x="{pad_l + plot_w / 2}" y="{height - 16}" text-anchor="middle" font-family="sans-serif" font-size="12" fill="#111827">Preliminary Gate False-Pass Rate (abstain N={default_point["negative_total"]})</text>')
    lines.append(f'<text x="20" y="{pad_t + plot_h / 2}" text-anchor="middle" font-family="sans-serif" font-size="12" fill="#111827" transform="rotate(-90 20 {pad_t + plot_h / 2})">Preliminary Gate Over-Refusal Rate (answer N={default_point["positive_total"]})</text>')

    seen: set[tuple[float, float]] = set()
    for item in results:
        pt = (
            item["preliminary_gate_false_pass_rate"],
            item["preliminary_gate_over_refusal_rate"],
        )
        if pt in seen:
            continue
        seen.add(pt)
        lines.append(f'<circle cx="{sx(pt[0]):.1f}" cy="{sy(pt[1]):.1f}" r="4" fill="#9ca3af" opacity="0.65"/>')

    if pareto:
        poly_pts = " ".join(
            f'{sx(p["preliminary_gate_false_pass_rate"]):.1f},{sy(p["preliminary_gate_over_refusal_rate"]):.1f}'
            for p in pareto
        )
        lines.append(f'<polyline points="{poly_pts}" fill="none" stroke="#2563eb" stroke-width="2.2"/>')
        for p in pareto:
            lines.append(
                f'<circle cx="{sx(p["preliminary_gate_false_pass_rate"]):.1f}" '
                f'cy="{sy(p["preliminary_gate_over_refusal_rate"]):.1f}" r="5.5" fill="#2563eb"/>'
            )

    dx = sx(default_point["preliminary_gate_false_pass_rate"])
    dy = sy(default_point["preliminary_gate_over_refusal_rate"])
    lines.append(f'<circle cx="{dx:.1f}" cy="{dy:.1f}" r="7" fill="#dc2626" stroke="#ffffff" stroke-width="1.5"/>')
    lines.append(
        f'<text x="{dx + 10:.1f}" y="{max(pad_t + 14, dy - 8):.1f}" font-family="sans-serif" font-size="11" font-weight="bold" fill="#dc2626">'
        f'Default (0.60/0.55/0.40)</text>'
    )

    lines.append("</svg>")
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines), encoding="utf-8")
    return out


def run_calibration(
    dev_csv: str | Path = OFFICIAL_DEV_CSV,
    cache_path: str | Path = "docs/calibration/dev_retrieval_signals.json",
    summary_path: str | Path = "docs/calibration/c04_gate_sweep.json",
    svg_path: str | Path = "docs/calibration/c04_tradeoff_curve.svg",
    refresh: bool = False,
    allow_custom_dev_csv: bool = False,
) -> dict[str, Any]:
    """執行開發集門檻掃描並輸出報告與圖表。"""
    questions = load_dev_questions(dev_csv, allow_custom_path=allow_custom_dev_csv)
    signals = collect_retrieval_signals(questions, cache_path=cache_path, refresh=refresh)
    results = sweep_thresholds(signals)
    pareto = compute_pareto_frontier(results)
    default_point = evaluate_thresholds(
        signals, DEFAULT_TAU_HIGH, DEFAULT_TAU_LOW, DEFAULT_TAU_COV
    )

    render_tradeoff_svg(results, pareto, default_point, svg_path)

    payload = {
        "note": "Preliminary score-gate-level metrics on dev_questions.csv only. Full pipeline calibration requires C05/C06 before C08.",
        "pareto_note": "Each (false_pass_rate, over_refusal_rate) pair keeps the first representative threshold combination; final threshold is not yet frozen.",
        "dev_question_count": len(questions),
        "total_combinations_evaluated": len(results),
        "initial_thresholds": default_point,
        "pareto_frontier": pareto,
    }
    out_json = Path(summary_path)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description="C04 Evidence Gate dev set threshold sweep")
    parser.add_argument("--refresh", action="store_true", help="重新執行檢索並覆寫訊號快取")
    args = parser.parse_args()
    summary = run_calibration(refresh=args.refresh)
    init = summary["initial_thresholds"]
    print(f"Evaluated {summary['total_combinations_evaluated']} valid combinations on {summary['dev_question_count']} dev questions.")
    print(
        f"Initial (0.60/0.55/0.40): false_pass={init['false_pass_count']}/{init['negative_total']} "
        f"({init['preliminary_gate_false_pass_rate']:.2%}), "
        f"over_refusal={init['over_refusal_count']}/{init['positive_total']} "
        f"({init['preliminary_gate_over_refusal_rate']:.2%})"
    )
    print(f"Pareto frontier size: {len(summary['pareto_frontier'])}")


if __name__ == "__main__":
    main()
