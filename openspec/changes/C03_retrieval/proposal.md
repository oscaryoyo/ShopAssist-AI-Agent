# C03 — 混合檢索（BM25 + Dense + RRF）

## 狀態：ARCHIVED

## 摘要

實作架構模組 ④（Data Acquisition/Retrieval）的完整混合檢索功能：
- jieba 斷詞 + BM25 關鍵字檢索
- BAAI/bge-small-zh-v1.5 Dense 向量檢索
- RRF（Reciprocal Rank Fusion）排名融合
- 支援三種模式：`hybrid`、`bm25`、`dense`（消融實驗用）

---

## 範圍

### In Scope
- `src/retriever.py`：三種檢索模式
- `src/utils/text_utils.py`：jieba 斷詞、中文數字轉阿拉伯數字
- 知識庫 chunk 載入與建立索引
- `tests/unit/test_retriever.py`

### Out of Scope
- 閘門判斷（C04）
- 評估指標計算（C08）

---

## 技術設計

### 技術選型理由

| 元件 | 採用 | 理由 |
|------|------|------|
| 中文斷詞 | jieba + dict.txt.big（無則 fallback 預設字典）+ `data/shop_terms.txt` | 支援繁體與商店自訂詞典（P-04 已確認） |
| BM25 | rank-bm25 (BM25Okapi) | BEIR 顯示跨領域 zero-shot 穩健 baseline [37] |
| Dense | BAAI/bge-small-zh-v1.5 | C-Pack 中文 embedding，MIT 授權，CPU 可執行，512 維 [76] |
| 排名融合 | RRF (k=60) | 只依名次，不需訓練，不受分數尺度影響 [77] |
| 向量儲存 | numpy (`VectorIndex`) | 47 chunk，L2 正規化內積等價餘弦相似度（P-05 已確認） |

### RRF 公式

```python
def rrf_score(bm25_rank: int, dense_rank: int, k: int = 60) -> float:
    return 1.0 / (bm25_rank + k) + 1.0 / (dense_rank + k)
```

> **注意**：RRF 分數只反映名次，不反映相似程度。⑤ 分數閘門讀 `dense_top`（cosine similarity），不讀 RRF 分數。

### jieba 設定

```python
# 若環境存在 dict.txt.big 則載入，否則 fallback 預設字典
jieba.load_userdict('data/shop_terms.txt')  # 商店自訂詞典（P-04）
```

商店自訂詞典（P-04 已確認）包含知識庫衍生之商品、法規與商店專有詞彙。

### 設計決策：為什麼不建知識圖譜？

知識庫是 47 個短區段，每個區段是完整語意單位，沒有 ticket 欄位與 ticket 間的結構化連結（LinkedIn 案例 [36]）。建圖成本無法回收（Proposal §4 Q7）。

---

## 驗收條件

- [x] 7 份 Markdown 能正確切分成 ≥ 47 個 chunk
- [x] 每個 chunk 有正確的 chunk_id（KB-{doc:02d}-{chunk:02d}）
- [x] `retrieve(query, mode='hybrid', k=5)` 回傳 5 個 chunk 與分數
- [x] `retrieve(query, mode='bm25', k=5)` 只使用 BM25
- [x] `retrieve(query, mode='dense', k=5)` 只使用 Dense
- [x] jieba 支援 `dict.txt.big`（目前 `.venv` 環境無內建 `dict.txt.big`，自動 fallback 預設字典）+ `data/shop_terms.txt`（P-04）
- [x] BGE 模型可在 CPU 執行，建立 embedding 不需 GPU
- [x] 以 `data/dev_questions.csv` 中具有效 `relevant_documents` 之可回答題目（13 題）驗證：Hit Rate@5 = **12/13 (0.9231)**、Macro Recall@5 = **0.9038**（皆 ≥ 0.7；未命中題目：`D001`，預期 `KB-02-02`）
- [x] 單元測試覆蓋率 ≥ 90%（實測 92%）

## 依賴

- C01（知識庫文件）

## 被依賴

- C04（分數閘門需要 `dense_top` 和 `coverage`）
- C08（消融實驗比較三種模式）
