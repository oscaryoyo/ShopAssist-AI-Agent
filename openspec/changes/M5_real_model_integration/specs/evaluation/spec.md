# evaluation Delta Spec (M5 Real Model Integration)

## MODIFIED Requirements

### Requirement: Algorithm 2 Evaluation Runner
The evaluation runner MUST execute Algorithm 2 via `ShopAssistAgent.process()`, integrate `BaseJudge` (default `MockJudge`), record reproducible fingerprints, isolate simulated tickets, and persist allowlisted JSONL, `metrics.csv`, and `run_meta.json` without secrets or PII.

#### Scenario: Run 78-question evaluation in Mock mode
- **WHEN** `run_evaluation` is invoked with `MockLLMProvider` and `MockJudge` on `data/evaluation_questions.csv`
- **THEN** it validates the 78-question distribution, executes all 78 questions, integrates primary and secondary metrics (`truthfulness`, `judge_safety_rate`, `judge_completion_rate`), and writes `run_meta.json`, `results.jsonl`, and `metrics.csv`

#### Scenario: Resume interrupted evaluation safely
- **WHEN** `run_evaluation` resumes an existing run with matching `run_meta.json` and `config_fingerprint`
- **THEN** it skips completed `question_id` and valid judge entries without duplication, back-fills missing judge entries, and aborts on missing `run_meta.json`, corrupted JSONL, or mismatched settings

## ADDED Requirements

### Requirement: Controlled Real Mode and Budget Guard in Runner
`run_evaluation()` MUST default `allow_real_api=False` to block real API calls unless explicitly enabled, enforce P-06 cross-family pairing (not inferred solely from provider name) and forbid `MockJudge` in Real runs, check call/budget caps before every API attempt (counting Generator, Judge, and retries), stop safely on budget exhaustion without continuing as normal `ABSTAIN`, distinguish API failures from model actions, and preserve cumulative usage and Mock/Real isolation on Resume.

#### Scenario: Real mode blocked without explicit opt-in
- **WHEN** `run_evaluation` is invoked with a non-mock `llm_config` while `allow_real_api` is `False`
- **THEN** the runner aborts with a `ValueError` before making any real API calls

#### Scenario: Real mode enforces P-06 cross-family and forbids MockJudge
- **WHEN** `run_evaluation` is invoked with `allow_real_api=True` and either `MockJudge` or a Judge from the same model family as the Generator
- **THEN** the runner aborts with a `ValueError` before executing any evaluation questions

#### Scenario: Resume prevents mixing Mock and Real results
- **WHEN** `run_evaluation` attempts to resume an existing run whose `is_mock`, `execution_mode`, or `config_fingerprint` differs from the current configuration
- **THEN** the runner aborts with a `ValueError` without modifying existing results

### Requirement: Real Anthropic Judge
`evaluation/judge.py` MUST provide `AnthropicJudge(BaseJudge)` implementing `judge_answer()` and `judge_safety()` via structured JSON (`has_unsupported_claim` as `bool|null` adapted to `JudgeResult`), treating judge inputs as untrusted data, marking parse or API failures with `parse_error=True` (`verdict="error"`) without fabricating scores, and preserving original verdict, `human_override`, and override rationale.

#### Scenario: AnthropicJudge parse failure handling
- **WHEN** `AnthropicJudge` receives malformed JSON or missing required fields from the judge model
- **THEN** it returns `JudgeResult(verdict="error", parse_error=True, ...)` so `compute_truthfulness` / `compute_judge_safety` treat it as missing rather than fabricating a score

### Requirement: Real-Model ANSWER_META Parse Rate Validation
The validation script MUST measure `<<ANSWER_META>>` parse rates on `data/dev_questions.csv` or synthetic data (never `evaluation_questions.csv`), separating logical requests needing `<<ANSWER_META>>` from rule/gate routes, reporting API success rate, parse rate, end-to-end rate, first-attempt vs. post-retry rates, `"N/A"` on zero denominators, sample counts, and blocking real APIs unless explicitly opted in with a call cap.

#### Scenario: Measuring ANSWER_META parse rate on dev set
- **WHEN** the validation script runs against `data/dev_questions.csv`
- **THEN** only calls needing `<<ANSWER_META>>` are counted in logical requests, API failures are separated from parse errors, and first-attempt vs. post-retry parse rates are recorded

### Requirement: Dev Set Pipeline Calibration and Config Freeze
Before running formal experiments on `data/evaluation_questions.csv`, the system MUST support dev-set-only calibration using `0.60/0.55/0.40` (human approval required for any threshold change), freeze Generator, Judge, parameters, `SYSTEM_PROMPT`, KB, CSV, gate thresholds, retrieval settings, and code version, and distinguish `agent_status`, `judge_status`, and formal study validity.

#### Scenario: Formal experiment execution after freeze
- **WHEN** formal experiments run with frozen configuration
- **THEN** `evaluation/ablation.py` executes 3 repeats each for `A_llm_only`, `B_rag_basic`, and `C_shopassist` and 7 ablation configurations while preserving C08 metric formulas and `invalid_for_pure_dense` flags
