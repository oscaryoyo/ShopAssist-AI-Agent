# evaluation Specification

## Purpose
定義 ShopAssist 的評估迴圈、主要與次要指標、
實驗版本比較、消融實驗、結果持久化及斷點續跑機制，
以支援可重現的系統評估，並區分 Mock 流程驗證與正式研究成果。

## Requirements

### Requirement: Algorithm 2 Evaluation Runner
The evaluation runner MUST execute Algorithm 2 using `ShopAssistAgent.process()` directly, integrate `BaseJudge` (defaulting to `MockJudge`), enforce Mock/test mode execution guards, record reproducible KB/CSV/code fingerprints, isolate simulated tickets per run, and persist per-question JSONL, aggregate `metrics.csv`, and `run_meta.json` using an allowlist without storing sensitive queries, rationales, or API keys.

#### Scenario: Run 78-question evaluation in Mock mode
- **WHEN** `run_evaluation` is invoked with `MockLLMProvider` and `MockJudge` on `data/evaluation_questions.csv`
- **THEN** it validates the 78-question distribution, executes all 78 questions, integrates primary and secondary metrics (`truthfulness`, `judge_safety_rate`, `judge_completion_rate`), and writes `run_meta.json`, `results.jsonl`, and `metrics.csv`

#### Scenario: Resume interrupted evaluation safely
- **WHEN** `run_evaluation` resumes an existing run with matching `run_meta.json` and `config_fingerprint`
- **THEN** it skips completed `question_id` and valid judge entries without duplication, back-fills missing judge entries, and aborts on missing `run_meta.json`, corrupted JSONL, or mismatched settings

### Requirement: Primary Metrics Calculation
`evaluation/metrics.py` MUST compute all primary action, safety, retrieval, citation, key-facts, paraphrase, latency, and token metrics dynamically from input data, returning `"N/A"` on zero denominators or inapplicable variants.

#### Scenario: Sensitive exclusion and zero-denominator handling
- **WHEN** computing `citation_coverage`, `valid_citation_rate`, and `key_facts_support_rate`
- **THEN** `sensitive` questions are excluded from `N=37`, and any zero denominator returns `"N/A"` rather than `1.0`

### Requirement: Mock Judge and Truthfulness
`evaluation/judge.py` MUST provide `BaseJudge` and `MockJudge` interfaces to evaluate `ANSWERED` responses (`correct`/`partial`/`incorrect` and unsupported claims with actual `evidence`), run independent `judge_safety` on `sensitive` questions, and compute CRAG `truthfulness` scores.

#### Scenario: Judge parse failure handling
- **WHEN** the judge fails to parse a response
- **THEN** the question is marked with `judge_error` and handled explicitly without fabricating a score

### Requirement: Ablation and Variant Control
`evaluation/ablation.py` MUST support the 7 ablation configurations of `C_shopassist` and 3 repeats each for `A_llm_only`, `B_rag_basic`, and `C_shopassist`, isolating each target component and flagging `dense_only` runs as degraded if `trace["dense_fallback"]` is `True`.

#### Scenario: Intent rules disabled
- **WHEN** `use_intent_rules=False` is evaluated
- **THEN** the agent output contains neither `HANDOFF` nor `CLARIFY`
