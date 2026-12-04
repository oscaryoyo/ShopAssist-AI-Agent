"""ShopAssist C08 消融實驗與多版本重複執行控制模組。

支援：
- 7 組消融設定（full / no_intent_rules / no_score_gate / no_sufficiency_gate /
  no_grounding_check / bm25_only / dense_only）
- 3 種實驗版本（A_llm_only / B_rag_basic / C_shopassist）各 3 次重複執行
- Dense-only 發生 BM25 fallback 時標記 invalid_for_pure_dense
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from evaluation.runner import ApiBudget, EvalResult, run_evaluation
from src.utils.config import (
    AblationConfig,
    AgentConfig,
    make_a_llm_only_config,
    make_b_rag_basic_config,
    make_c_shopassist_config,
)

ABLATION_NAMES: tuple[str, ...] = (
    "full",
    "no_intent_rules",
    "no_score_gate",
    "no_sufficiency_gate",
    "no_grounding_check",
    "bm25_only",
    "dense_only",
)

VARIANT_FACTORIES = {
    "A_llm_only": make_a_llm_only_config,
    "B_rag_basic": make_b_rag_basic_config,
    "C_shopassist": make_c_shopassist_config,
}


def build_ablation_config(
    name: str,
    llm_config: dict[str, Any] | None = None,
) -> AgentConfig:
    """依消融名稱建立獨立的 AgentConfig（不共享可變狀態）。"""
    if name not in ABLATION_NAMES:
        raise ValueError(f"未知的消融名稱: {name!r}，必須為 {ABLATION_NAMES}")

    kwargs: dict[str, Any] = {}
    if name == "no_intent_rules":
        kwargs["use_intent_rules"] = False
    elif name == "no_score_gate":
        kwargs["use_score_gate"] = False
    elif name == "no_sufficiency_gate":
        kwargs["use_sufficiency_gate"] = False
    elif name == "no_grounding_check":
        kwargs["use_grounding_check"] = False
    elif name == "bm25_only":
        kwargs["retrieval_mode"] = "bm25"
    elif name == "dense_only":
        kwargs["retrieval_mode"] = "dense"

    return AgentConfig(
        llm_config=dict(llm_config) if llm_config is not None else None,
        ablation=AblationConfig(**kwargs),
        variant="C_shopassist",
    )


def build_ablation_plan(
    llm_config: dict[str, Any] | None = None,
    names: tuple[str, ...] = ABLATION_NAMES,
) -> list[dict[str, Any]]:
    """產生 7 組消融執行計畫（每組獨立 config 與唯一 run_id）。"""
    plan: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for name in names:
        run_id = f"ablation_{name}"
        if run_id in seen_ids:
            raise ValueError(f"重複的 run_id: {run_id}")
        seen_ids.add(run_id)
        plan.append(
            {
                "name": name,
                "run_id": run_id,
                "repeat": 1,
                "config": build_ablation_config(name, llm_config=llm_config),
            }
        )
    return plan


def build_variant_plan(
    repeats: int = 3,
    llm_config: dict[str, Any] | None = None,
    variants: tuple[str, ...] = ("A_llm_only", "B_rag_basic", "C_shopassist"),
) -> list[dict[str, Any]]:
    """產生三版本各 N 次重複的執行計畫（每筆獨立 config 與唯一 run_id）。"""
    if repeats < 1:
        raise ValueError(f"repeats 必須 >= 1，收到 {repeats}")

    plan: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for variant in variants:
        if variant not in VARIANT_FACTORIES:
            raise ValueError(f"未知的 variant: {variant!r}")
        factory = VARIANT_FACTORIES[variant]
        for rep in range(1, repeats + 1):
            run_id = f"{variant}_rep{rep}"
            if run_id in seen_ids:
                raise ValueError(f"重複的 run_id: {run_id}")
            seen_ids.add(run_id)
            cfg_arg = dict(llm_config) if llm_config is not None else None
            plan.append(
                {
                    "variant": variant,
                    "run_id": run_id,
                    "repeat": rep,
                    "config": factory(cfg_arg),
                }
            )
    return plan


def summarize_ablation_result(name: str, eval_result: EvalResult) -> dict[str, Any]:
    """萃取消融執行摘要，並標記 dense_only 降級無效狀態。"""
    meta = eval_result.metadata
    return {
        "ablation_name": name,
        "run_id": eval_result.run_id,
        "status": meta["status"],
        "dense_fallback_count": meta["dense_fallback_count"],
        "invalid_for_pure_dense": meta["invalid_for_pure_dense"],
        "metrics": eval_result.metrics,
    }


def run_ablation_suite(
    *,
    llm_config: dict[str, Any] | None = None,
    names: tuple[str, ...] = ABLATION_NAMES,
    eval_csv_path: str | Path = "data/evaluation_questions.csv",
    output_dir: str | Path = "results",
    validate_dataset: bool = True,
    max_questions: int | None = None,
    resume: bool = True,
    judge: Any | None = None,
    judge_config: dict[str, Any] | None = None,
    allow_real_api: bool = False,
    max_generator_calls: int | None = None,
) -> list[dict[str, Any]]:
    """依序執行消融實驗計畫並回傳摘要列表（Real 模式須 allow_real_api 與呼叫上限）。"""
    plan = build_ablation_plan(llm_config=llm_config, names=names)
    budget = ApiBudget(max_generator_calls) if max_generator_calls is not None else None
    summaries: list[dict[str, Any]] = []
    for item in plan:
        res = run_evaluation(
            item["config"],
            repeat=item["repeat"],
            run_id=item["run_id"],
            eval_csv_path=eval_csv_path,
            output_dir=output_dir,
            validate_dataset=validate_dataset,
            max_questions=max_questions,
            resume=resume,
            judge=judge,
            judge_config=judge_config,
            allow_real_api=allow_real_api,
            generator_budget=budget,
        )
        summaries.append(summarize_ablation_result(item["name"], res))
        if budget is not None and budget.exhausted:
            break
    return summaries


def run_variant_suite(
    *,
    repeats: int = 3,
    llm_config: dict[str, Any] | None = None,
    variants: tuple[str, ...] = ("A_llm_only", "B_rag_basic", "C_shopassist"),
    eval_csv_path: str | Path = "data/evaluation_questions.csv",
    output_dir: str | Path = "results",
    validate_dataset: bool = True,
    max_questions: int | None = None,
    resume: bool = True,
    judge: Any | None = None,
    judge_config: dict[str, Any] | None = None,
    allow_real_api: bool = False,
    max_generator_calls: int | None = None,
) -> list[EvalResult]:
    """執行三版本各重複 N 次的實驗計畫（Real 模式須 allow_real_api 與呼叫上限）。"""
    plan = build_variant_plan(
        repeats=repeats, llm_config=llm_config, variants=variants
    )
    budget = ApiBudget(max_generator_calls) if max_generator_calls is not None else None
    results: list[EvalResult] = []
    for item in plan:
        res = run_evaluation(
            item["config"],
            repeat=item["repeat"],
            run_id=item["run_id"],
            eval_csv_path=eval_csv_path,
            output_dir=output_dir,
            validate_dataset=validate_dataset,
            max_questions=max_questions,
            resume=resume,
            judge=judge,
            judge_config=judge_config,
            allow_real_api=allow_real_api,
            generator_budget=budget,
        )
        results.append(res)
        if budget is not None and budget.exhausted:
            break
    return results
