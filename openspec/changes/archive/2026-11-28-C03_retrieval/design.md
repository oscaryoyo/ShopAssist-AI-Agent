# C03 — 混合檢索（BM25 + Dense + RRF）設計文件

## 1. 模組架構

- `src/utils/text_utils.py`：
  - `load_jieba_dict()`：載入 `dict.txt.big`（若環境無內建則 fallback 預設字典）與 `data/shop_terms.txt`（P-04）。
  - `normalize_chinese_numbers(text: str) -> str`：將常見中文數字（「七日」「三十天」「一千」等）轉為阿拉伯數字，保留原始語意不破壞單位與前後文。
  - `tokenize(text: str, mode: str = "search") -> list[str]`：正規化後以 jieba 斷詞，過濾空白與標點。
  - `compute_coverage(query: str, chunks: list[dict]) -> float`：計算問題去除虛詞後的詞彙出現在 Top-k chunk 文字中的比例（供 C04 證據閘門使用）。
- `src/retriever.py`：
  - `load_knowledge_base(kb_dir: str | Path) -> list[dict]`：讀取 `data/knowledge_base/*.md`，依 `##` 區段切分，解析 `chunk_id`（`KB-{doc:02d}-{chunk:02d}`）、`title`、`content`、`source_file`。共 7 份文件、47 個 chunks。
  - `VectorIndex`（P-05 方案 A）：記憶體內 NumPy 矩陣（L2 正規化後內積），提供 `.build(embeddings)` 與 `.search(q_vec, k)` 方法，回傳 `(indices, scores)`。
  - `HybridRetriever`：
    - 支援 `mode`：`hybrid`、`bm25`、`dense`。
    - `bm25` 模式不依賴 Dense 模型；`dense` 模式不執行 BM25 檢索。
    - `hybrid` 模式以 RRF (`k=60`) 融合 BM25 與 Dense 排名，同時保留原始 `dense_top`（Top-k 中最高 cosine similarity，不使用 RRF 分數替代）與 `coverage`。
    - `retrieve(query: str, mode: str = "hybrid", k: int = 5) -> dict`：回傳 `chunks`、`dense_top`、`coverage`、`bm25_hits`、`mode`。
