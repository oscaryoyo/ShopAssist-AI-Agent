# C03 — 混合檢索任務清單

## 1. 規格同步
- [x] 補齊 `design.md`、`specs/hybrid-retrieval/spec.md`、`tasks.md`
- [x] 通過 `openspec validate C03_retrieval --strict`

## 2. 環境與依賴
- [x] 確認 `requirements.txt` 包含 `jieba`、`rank-bm25`、`numpy`、`sentence-transformers`（相容 Python 3.13.15）
- [x] 於 `.venv` 安裝必要依賴

## 3. MVP 實作
- [x] 建立 `src/utils/__init__.py` 與 `src/utils/text_utils.py`（jieba + dict.txt.big + shop_terms.txt、中文數字正規化、coverage 計算）
- [x] 建立 `src/retriever.py`（知識庫載入、`VectorIndex`、`HybridRetriever`、三種模式、`retrieve()`）

## 4. 測試與驗證
- [x] 建立 `tests/unit/test_text_utils.py` 與 `tests/unit/test_retriever.py`（含 Mock Embedding 離線測試）
- [x] 執行真實 `BAAI/bge-small-zh-v1.5` CPU 推論整合測試
- [x] 驗證 `data/dev_questions.csv` 中具 `relevant_documents` 之可回答題目 Recall@5 ≥ 0.7（12/13 = 0.9231）
- [x] 執行全部 pytest（97 passed，含 C01、C02 regression）與 Coverage（C03 92% ≥ 90%）
- [x] 更新 `DESIGN.md`、`README.md`、`PROJECT_CONTEXT.md`、`C03 proposal.md` 與 `tasks.md`
