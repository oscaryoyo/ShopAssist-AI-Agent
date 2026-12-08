# Evaluation and Testing Delta Spec (C10 Dialogue and Retrieval Robustness)

## ADDED Requirements

### Requirement: Robustness Regression and Research Benchmark Isolation
C10 changes MUST be verified by an expanded offline test suite while keeping the formal single-turn `evaluation/runner.py` isolated from UI multi-turn context and preserving prior M5 and Phase A benchmark checkpoints.

#### Scenario: Full offline regression and robustness test coverage
- **WHEN** C10 implementation is tested offline
- **THEN** the suite verifies paraphrase consistency, Recall@5, False Abstain, out-of-domain/in-domain abstain controls, general multi-turn dialogue, topic switching, order cancellation HANDOFF positive/negative cases, PII/Prompt Injection security regression, answer completeness, and all 403 existing tests

#### Scenario: Post-C10 Dev Set re-acceptance without overwriting baselines
- **WHEN** C10 implementation is completed and dictionary changes are applied
- **THEN** a fresh Dev Set acceptance check is executed and stored separately without overwriting prior M5/Phase A P-08 records or modifying `data/evaluation_questions.csv`
