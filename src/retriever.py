"""ShopAssist 混合檢索模組（BM25 + Dense + RRF）。"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Callable

import numpy as np
from rank_bm25 import BM25Okapi

from src.utils.text_utils import compute_coverage, load_jieba_dict, tokenize

_CHUNK_META_RE = re.compile(
    r"<!--\s*chunk_id:\s*(KB-\d+-\d+)\s*\|\s*source:\s*(.+?)\s*-->"
)


def load_knowledge_base(kb_dir: str | Path = "data/knowledge_base") -> list[dict]:
    """載入知識庫 Markdown 文件並依 ## 區段切分為 chunk。"""
    kb_path = Path(kb_dir)
    if not kb_path.exists():
        raise FileNotFoundError(f"知識庫目錄不存在：{kb_path}")

    chunks: list[dict] = []
    for md_file in sorted(kb_path.glob("*.md")):
        text = md_file.read_text(encoding="utf-8")
        sections = re.split(r"(?m)^##\s+", text)
        for section in sections[1:]:
            lines = section.splitlines()
            title = lines[0].strip() if lines else ""
            body_raw = "\n".join(lines[1:]).strip()

            source = ""
            chunk_id = ""
            meta_match = _CHUNK_META_RE.search(body_raw)
            if meta_match:
                chunk_id = meta_match.group(1).strip()
                source = meta_match.group(2).strip()
                body = _CHUNK_META_RE.sub("", body_raw).strip()
            else:
                body = body_raw

            if not chunk_id:
                raise ValueError(f"{md_file.name} 區段「{title}」缺少 chunk_id")

            chunks.append(
                {
                    "chunk_id": chunk_id,
                    "title": title,
                    "content": body,
                    "source": source,
                    "source_file": md_file.name,
                }
            )

    return chunks


class VectorIndex:
    """基於 NumPy 的精確餘弦相似度向量索引（P-05 方案 A）。"""

    def __init__(self) -> None:
        self._matrix: np.ndarray | None = None

    @staticmethod
    def _l2_normalize(vectors: np.ndarray) -> np.ndarray:
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        norms = np.where(norms == 0, 1.0, norms)
        return (vectors / norms).astype(np.float32)

    def build(self, embeddings: np.ndarray) -> None:
        """建立正規化向量矩陣索引。"""
        arr = np.asarray(embeddings, dtype=np.float32)
        if arr.ndim != 2 or arr.shape[0] == 0:
            raise ValueError("embeddings 必須為非空二維矩陣")
        self._matrix = self._l2_normalize(arr)

    def search(self, q_vec: np.ndarray, k: int = 5) -> tuple[np.ndarray, np.ndarray]:
        """搜尋最相似的 Top-k 向量，回傳 (indices, cosine_scores)。"""
        if self._matrix is None:
            raise RuntimeError("VectorIndex 尚未建立，請先呼叫 build()")
        q = np.asarray(q_vec, dtype=np.float32).reshape(1, -1)
        q_norm = self._l2_normalize(q)[0]
        scores = self._matrix @ q_norm
        top_k = min(k, len(scores))
        indices = np.argsort(scores)[::-1][:top_k]
        return indices, scores[indices]


class HybridRetriever:
    """支援 bm25、dense、hybrid（RRF k=60）三種模式的檢索器。"""

    def __init__(
        self,
        kb_dir: str | Path = "data/knowledge_base",
        model_name: str = "BAAI/bge-small-zh-v1.5",
        embed_fn: Callable[[list[str]], np.ndarray] | None = None,
        lazy_dense: bool = True,
    ) -> None:
        load_jieba_dict()
        self.chunks = load_knowledge_base(kb_dir)
        if not self.chunks:
            raise ValueError(f"知識庫為空：{kb_dir}")
        self.model_name = model_name
        self._embed_fn = embed_fn
        self._model = None

        self._bm25: BM25Okapi | None = None
        self._vector_index: VectorIndex | None = None

        if not lazy_dense:
            self._ensure_dense_index()

    def _ensure_bm25(self) -> None:
        if self._bm25 is None:
            corpus = [
                tokenize(f"{c['title']} {c['content']}", mode="search")
                for c in self.chunks
            ]
            self._bm25 = BM25Okapi(corpus)

    def _encode(self, texts: list[str]) -> np.ndarray:
        if self._embed_fn is not None:
            return np.asarray(self._embed_fn(texts), dtype=np.float32)
        if self._model is None:
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(self.model_name, device="cpu")
        vecs = self._model.encode(texts, normalize_embeddings=True)
        return np.asarray(vecs, dtype=np.float32)

    def _ensure_dense_index(self) -> None:
        if self._vector_index is None:
            texts = [f"{c['title']}\n{c['content']}" for c in self.chunks]
            embeddings = self._encode(texts)
            index = VectorIndex()
            index.build(embeddings)
            self._vector_index = index

    def _bm25_search(self, query: str) -> tuple[np.ndarray, np.ndarray]:
        self._ensure_bm25()
        assert self._bm25 is not None
        q_tokens = tokenize(query, mode="search")
        scores = np.asarray(self._bm25.get_scores(q_tokens), dtype=np.float32)
        order = np.argsort(scores)[::-1]
        return order, scores

    def _dense_search(self, query: str, k: int) -> tuple[np.ndarray, np.ndarray]:
        self._ensure_dense_index()
        assert self._vector_index is not None
        q_vec = self._encode([query])[0]
        return self._vector_index.search(q_vec, k=k)

    def retrieve(self, query: str, mode: str = "hybrid", k: int = 5) -> dict:
        """依指定模式檢索 Top-k chunk，並回傳 dense_top 與 coverage。"""
        if mode not in {"hybrid", "bm25", "dense"}:
            raise ValueError(f"不支援的檢索模式：{mode}")

        n_chunks = len(self.chunks)
        top_k = min(k, n_chunks)

        if mode == "bm25":
            order, bm25_scores = self._bm25_search(query)
            selected = order[:top_k]
            results = [
                {
                    **self.chunks[idx],
                    "score": float(bm25_scores[idx]),
                    "bm25_score": float(bm25_scores[idx]),
                    "bm25_rank": rank + 1,
                }
                for rank, idx in enumerate(selected)
            ]
            bm25_hits = int(np.sum(bm25_scores[selected] > 0))
            return {
                "mode": mode,
                "chunks": results,
                "dense_top": None,
                "coverage": compute_coverage(query, results),
                "bm25_hits": bm25_hits,
            }

        if mode == "dense":
            indices, dense_scores = self._dense_search(query, k=top_k)
            results = [
                {
                    **self.chunks[int(idx)],
                    "score": float(score),
                    "dense_score": float(score),
                    "dense_rank": rank + 1,
                }
                for rank, (idx, score) in enumerate(zip(indices, dense_scores))
            ]
            dense_top = float(dense_scores[0]) if len(dense_scores) > 0 else 0.0
            return {
                "mode": mode,
                "chunks": results,
                "dense_top": dense_top,
                "coverage": compute_coverage(query, results),
                "bm25_hits": 0,
            }

        # hybrid mode: RRF (k=60)
        bm25_order, bm25_scores = self._bm25_search(query)
        dense_order, dense_scores = self._dense_search(query, k=n_chunks)

        bm25_rank_map = {int(idx): rank + 1 for rank, idx in enumerate(bm25_order)}
        dense_rank_map = {int(idx): rank + 1 for rank, idx in enumerate(dense_order)}
        dense_score_map = {
            int(idx): float(score) for idx, score in zip(dense_order, dense_scores)
        }

        rrf_k = 60
        rrf_scores = np.zeros(n_chunks, dtype=np.float64)
        for idx in range(n_chunks):
            rrf_scores[idx] = (
                1.0 / (bm25_rank_map[idx] + rrf_k)
                + 1.0 / (dense_rank_map[idx] + rrf_k)
            )

        selected = np.argsort(rrf_scores)[::-1][:top_k]
        results = [
            {
                **self.chunks[int(idx)],
                "score": float(rrf_scores[int(idx)]),
                "rrf_score": float(rrf_scores[int(idx)]),
                "bm25_rank": bm25_rank_map[int(idx)],
                "dense_rank": dense_rank_map[int(idx)],
                "dense_score": dense_score_map[int(idx)],
                "bm25_score": float(bm25_scores[int(idx)]),
            }
            for idx in selected
        ]
        dense_top = max((r["dense_score"] for r in results), default=0.0)
        bm25_hits = int(sum(1 for r in results if r["bm25_score"] > 0))
        return {
            "mode": mode,
            "chunks": results,
            "dense_top": dense_top,
            "coverage": compute_coverage(query, results),
            "bm25_hits": bm25_hits,
        }
