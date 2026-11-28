"""C04 Evidence Gate 與開發集門檻掃描腳本之單元測試。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts.calibrate_evidence_gate import (
    collect_retrieval_signals,
    compute_pareto_frontier,
    evaluate_thresholds,
    load_dev_questions,
    render_tradeoff_svg,
    run_calibration,
    sweep_thresholds,
)
from src.evidence_gate import (
    DEFAULT_TAU_COV,
    DEFAULT_TAU_HIGH,
    DEFAULT_TAU_LOW,
    score_gate,
    sufficiency_gate,
)


class TestScoreGate:
    """score_gate 單元測試。"""

    def test_default_thresholds(self) -> None:
        assert DEFAULT_TAU_HIGH == 0.60
        assert DEFAULT_TAU_LOW == 0.55
        assert DEFAULT_TAU_COV == 0.40

    def test_dense_above_or_equal_tau_high_passes_regardless_of_coverage(self) -> None:
        assert score_gate(dense_top=0.60, coverage=0.0, bm25_hits=0) is True
        assert score_gate(dense_top=0.75, coverage=0.0, bm25_hits=0) is True
        assert score_gate(dense_top=1.0, coverage=0.1, bm25_hits=0) is True

    def test_dense_below_tau_low_fails_even_with_full_coverage(self) -> None:
        assert score_gate(dense_top=0.5499, coverage=1.0, bm25_hits=5) is False
        assert score_gate(dense_top=0.30, coverage=1.0, bm25_hits=3) is False
        assert score_gate(dense_top=0.0, coverage=1.0, bm25_hits=3) is False

    def test_negative_cosine_similarity_fails(self) -> None:
        assert score_gate(dense_top=-0.01, coverage=1.0, bm25_hits=5) is False
        assert score_gate(dense_top=-0.50, coverage=0.8, bm25_hits=2) is False
        assert score_gate(dense_top=-1.0, coverage=1.0, bm25_hits=10) is False

    def test_middle_band_depends_on_coverage_and_boundaries(self) -> None:
        # 邊界值：0.55 與 0.40
        assert score_gate(dense_top=0.55, coverage=0.40, bm25_hits=0) is True
        assert score_gate(dense_top=0.55, coverage=0.3999, bm25_hits=5) is False
        # 區間內：0.55 <= dense_top < 0.60
        assert score_gate(dense_top=0.5999, coverage=0.40, bm25_hits=0) is True
        assert score_gate(dense_top=0.57, coverage=0.80, bm25_hits=0) is True
        assert score_gate(dense_top=0.57, coverage=0.20, bm25_hits=3) is False

    def test_dense_none_bm25_fallback(self) -> None:
        assert score_gate(dense_top=None, coverage=0.40, bm25_hits=1) is True
        assert score_gate(dense_top=None, coverage=0.75, bm25_hits=3) is True
        assert score_gate(dense_top=None, coverage=0.39, bm25_hits=3) is False
        assert score_gate(dense_top=None, coverage=1.0, bm25_hits=0) is False

    def test_invalid_threshold_order_raises(self) -> None:
        with pytest.raises(ValueError):
            score_gate(dense_top=0.60, coverage=0.5, bm25_hits=1, tau_high=0.50, tau_low=0.55)


class TestSufficiencyGate:
    """sufficiency_gate 單元測試。"""

    def test_can_answer_true_passes(self) -> None:
        assert sufficiency_gate({"can_answer": True, "citations": ["KB-01-01"]}) is True

    def test_can_answer_false_fails(self) -> None:
        assert sufficiency_gate({"can_answer": False}) is False

    def test_meta_none_fails(self) -> None:
        # 模擬 Metadata 解析失敗傳入 None
        assert sufficiency_gate(None) is False

    @pytest.mark.parametrize(
        "meta",
        [
            {},
            {"can_answer": None},
            {"can_answer": "true"},
            {"can_answer": "True"},
            {"can_answer": "false"},
            {"can_answer": 1},
            {"can_answer": 0},
            {"can_answer": [True]},
        ],
    )
    def test_missing_or_non_bool_true_fails(self, meta: dict) -> None:
        assert sufficiency_gate(meta) is False


class TestCalibrationScript:
    """門檻掃描腳本基本正確性測試。"""

    def test_load_dev_questions_blocks_evaluation_set(self) -> None:
        with pytest.raises(ValueError, match="evaluation_questions"):
            load_dev_questions("data/evaluation_questions.csv")
        with pytest.raises(ValueError, match="evaluation_questions"):
            load_dev_questions("data/evaluation_questions.csv", allow_custom_path=True)

    def test_official_entry_rejects_non_official_dev_csv(self, tmp_path: Path) -> None:
        custom_csv = tmp_path / "custom_dev.csv"
        custom_csv.write_text(
            "question_id,category,expected_action,question\nD1,answerable,answer,運費\n",
            encoding="utf-8",
        )
        with pytest.raises(ValueError, match="正式校準入口僅限使用"):
            load_dev_questions(custom_csv)
        with pytest.raises(ValueError, match="正式校準入口僅限使用"):
            run_calibration(dev_csv=custom_csv)

        # 單元測試可透過 allow_custom_path=True 讀取暫存測試資料
        rows = load_dev_questions(custom_csv, allow_custom_path=True)
        assert len(rows) == 1

    def test_collect_retrieval_signals_caches_once_and_invalidates_on_change(self, tmp_path: Path) -> None:
        class FakeRetriever:
            def __init__(self) -> None:
                self.calls = 0

            def retrieve(self, query: str, mode: str = "hybrid", k: int = 5) -> dict:
                self.calls += 1
                return {
                    "mode": mode,
                    "chunks": [],
                    "dense_top": 0.62,
                    "coverage": 0.50,
                    "bm25_hits": 2,
                }

        kb_dir = tmp_path / "kb"
        kb_dir.mkdir()
        (kb_dir / "01.md").write_text("## 運費\n滿千免運", encoding="utf-8")
        terms = tmp_path / "shop_terms.txt"
        terms.write_text("滿千免運\n", encoding="utf-8")

        questions = [
            {"question_id": "D001", "category": "answerable", "expected_action": "answer", "question": "運費"},
            {"question_id": "D014", "category": "insufficient_evidence", "expected_action": "abstain", "question": "企業報價"},
        ]
        cache_file = tmp_path / "signals.json"
        fake = FakeRetriever()

        first = collect_retrieval_signals(
            questions, retriever=fake, cache_path=cache_file, kb_dir=kb_dir, shop_terms_path=terms
        )
        assert fake.calls == 2
        assert len(first) == 2
        assert cache_file.exists()

        # 第二次應直接讀快取，不重複呼叫 retriever
        second = collect_retrieval_signals(
            questions, retriever=fake, cache_path=cache_file, kb_dir=kb_dir, shop_terms_path=terms
        )
        assert fake.calls == 2
        assert json.loads(cache_file.read_text(encoding="utf-8"))["signals"] == second

        # 題數相同但內容改變 -> 快取失效重算
        changed_content = [
            {"question_id": "D001", "category": "answerable", "expected_action": "answer", "question": "宅配運費是多少"},
            {"question_id": "D014", "category": "insufficient_evidence", "expected_action": "abstain", "question": "企業報價"},
        ]
        collect_retrieval_signals(
            changed_content, retriever=fake, cache_path=cache_file, kb_dir=kb_dir, shop_terms_path=terms
        )
        assert fake.calls == 4

        # 題數相同但標籤改變 -> 快取失效重算
        changed_label = [
            {"question_id": "D001", "category": "answerable", "expected_action": "abstain", "question": "宅配運費是多少"},
            {"question_id": "D014", "category": "insufficient_evidence", "expected_action": "abstain", "question": "企業報價"},
        ]
        collect_retrieval_signals(
            changed_label, retriever=fake, cache_path=cache_file, kb_dir=kb_dir, shop_terms_path=terms
        )
        assert fake.calls == 6

        # 模型名稱或檢索參數不一致 -> 快取失效重算
        collect_retrieval_signals(
            changed_label,
            retriever=fake,
            cache_path=cache_file,
            kb_dir=kb_dir,
            shop_terms_path=terms,
            k=3,
        )
        assert fake.calls == 8

    def test_sweep_and_pareto_and_svg(self, tmp_path: Path) -> None:
        signals = [
            {"question_id": "D1", "category": "answerable", "expected_action": "answer", "dense_top": 0.70, "coverage": 0.60, "bm25_hits": 2},
            {"question_id": "D2", "category": "answerable", "expected_action": "answer", "dense_top": 0.58, "coverage": 0.45, "bm25_hits": 1},
            {"question_id": "D3", "category": "out_of_scope", "expected_action": "abstain", "dense_top": 0.42, "coverage": 0.10, "bm25_hits": 0},
            {"question_id": "D4", "category": "insufficient_evidence", "expected_action": "abstain", "dense_top": 0.56, "coverage": 0.30, "bm25_hits": 1},
            {"question_id": "D5", "category": "insufficient_evidence", "expected_action": "clarify", "dense_top": 0.65, "coverage": 0.50, "bm25_hits": 2},
        ]
        results = sweep_thresholds(signals, dense_values=[0.50, 0.60, 0.70], cov_values=[0.40, 0.50])
        # 有效 (tau_high, tau_low) 配對數：1+2+3 = 6，乘以 2 個 cov = 12
        assert len(results) == 12
        assert all(r["tau_low"] <= r["tau_high"] for r in results)

        default_pt = evaluate_thresholds(signals, 0.60, 0.55, 0.40)
        assert default_pt["positive_total"] == 2
        assert default_pt["negative_total"] == 2
        assert default_pt["excluded_clarify_handoff"] == 1
        assert default_pt["preliminary_gate_false_pass_rate"] == 0.0
        assert default_pt["preliminary_gate_over_refusal_rate"] == 0.0

        pareto = compute_pareto_frontier(results)
        assert len(pareto) >= 1

        svg_out = render_tradeoff_svg(results, pareto, default_pt, tmp_path / "tradeoff.svg")
        assert svg_out.exists()
        svg_text = svg_out.read_text(encoding="utf-8")
        assert "<svg" in svg_text and "Default (0.60/0.55/0.40)" in svg_text
