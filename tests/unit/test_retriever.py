"""retriever 單元測試（含 Mock Embedding 離線測試）。"""

import numpy as np
import pytest

from src.retriever import HybridRetriever, VectorIndex, load_knowledge_base


def _mock_embed(texts: list[str]) -> np.ndarray:
    """確定性離線 Mock Embedding（512 維），依關鍵字產生可區分向量。"""
    vecs = np.zeros((len(texts), 512), dtype=np.float32)
    keywords = ["退貨", "猶豫期", "運費", "免運", "保固", "折價券", "轉帳", "超商"]
    for i, text in enumerate(texts):
        for j, kw in enumerate(keywords):
            if kw in text:
                vecs[i, j] = 1.0
        # 加上微小確定性基底避免全零向量
        vecs[i, 511] = 0.01
    return vecs


def test_load_knowledge_base_47_chunks():
    chunks = load_knowledge_base("data/knowledge_base")
    assert len(chunks) == 47
    ids = [c["chunk_id"] for c in chunks]
    assert len(set(ids)) == 47
    assert all(c["title"] and c["content"] for c in chunks)


def test_vector_index_cosine_similarity():
    idx = VectorIndex()
    with pytest.raises(RuntimeError):
        idx.search(np.ones(4, dtype=np.float32), k=1)

    with pytest.raises(ValueError):
        idx.build(np.zeros((0, 4), dtype=np.float32))

    vecs = np.array([[1.0, 0.0], [0.0, 1.0], [0.8, 0.6]], dtype=np.float32)
    idx.build(vecs)
    indices, scores = idx.search(np.array([1.0, 0.0], dtype=np.float32), k=2)
    assert list(indices) == [0, 2]
    assert np.isclose(scores[0], 1.0, atol=1e-5)
    assert np.isclose(scores[1], 0.8, atol=1e-5)


def test_bm25_mode_does_not_call_dense():
    called = False

    def fail_if_called(texts: list[str]) -> np.ndarray:
        nonlocal called
        called = True
        return _mock_embed(texts)

    retriever = HybridRetriever(embed_fn=fail_if_called, lazy_dense=True)
    res = retriever.retrieve("宅配運費多少錢免運", mode="bm25", k=5)

    assert not called
    assert res["mode"] == "bm25"
    assert res["dense_top"] is None
    assert len(res["chunks"]) == 5
    assert res["bm25_hits"] >= 1


def test_dense_mode_does_not_run_bm25(monkeypatch):
    retriever = HybridRetriever(embed_fn=_mock_embed, lazy_dense=True)

    def fail_bm25(*args, **kwargs):
        raise AssertionError("dense 模式不應執行 BM25")

    monkeypatch.setattr(retriever, "_bm25_search", fail_bm25)
    res = retriever.retrieve("七日猶豫期退貨", mode="dense", k=5)

    assert res["mode"] == "dense"
    assert res["bm25_hits"] == 0
    assert 0.0 <= res["dense_top"] <= 1.01
    assert len(res["chunks"]) == 5


def test_hybrid_mode_rrf_and_dense_top():
    retriever = HybridRetriever(embed_fn=_mock_embed, lazy_dense=True)
    res = retriever.retrieve("請問宅配運費多少？滿多少免運？", mode="hybrid", k=5)

    assert res["mode"] == "hybrid"
    assert len(res["chunks"]) == 5
    # dense_top 必須是原始 cosine similarity，而非 RRF 分數（RRF 最大僅 ~0.0328）
    assert res["dense_top"] is not None
    assert res["dense_top"] > 0.1
    assert 0.0 <= res["coverage"] <= 1.0
    assert res["chunks"][0]["score"] == res["chunks"][0]["rrf_score"]


def test_invalid_mode_raises():
    retriever = HybridRetriever(embed_fn=_mock_embed, lazy_dense=True)
    with pytest.raises(ValueError):
        retriever.retrieve("測試", mode="invalid", k=5)


def test_empty_and_punctuation_queries():
    retriever = HybridRetriever(embed_fn=_mock_embed, lazy_dense=True)
    for q in ["", "   ", "？？？"]:
        res = retriever.retrieve(q, mode="hybrid", k=5)
        assert len(res["chunks"]) == 5
        assert res["coverage"] == 0.0
        assert res["bm25_hits"] == 0


def test_empty_kb_raises(tmp_path):
    with pytest.raises(ValueError):
        HybridRetriever(kb_dir=tmp_path, embed_fn=_mock_embed, lazy_dense=True)
