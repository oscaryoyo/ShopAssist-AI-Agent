# C03 — 混合檢索（BM25 + Dense + RRF）

## 狀態：PLANNED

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
| 中文斷詞 | jieba + dict.txt.big | 支援繁體，可加入商店自訂詞典；待確認：P-04 |
| BM25 | rank-bm25 (BM25Okapi) | BEIR 顯示跨領域 zero-shot 穩健 baseline [37] |
| Dense | BAAI/bge-small-zh-v1.5 | C-Pack 中文 embedding，MIT 授權，CPU 可執行，512 維 [76] |
| 排名融合 | RRF (k=60) | 只依名次，不需訓練，不受分數尺度影響 [77] |
| 向量儲存 | FAISS 或 numpy | 47 chunk，待確認：P-05 |

### RRF 公式

```python
def rrf_score(bm25_rank: int, dense_rank: int, k: int = 60) -> float:
    return 1.0 / (bm25_rank + k) + 1.0 / (dense_rank + k)
```

> **注意**：RRF 分數只反映名次，不反映相似程度。⑤ 分數閘門讀 `dense_top`（cosine similarity），不讀 RRF 分數。

### jieba 設定

```python
jieba.set_dictionary('dict.txt.big')   # 繁體字典
jieba.load_userdict('data/shop_custom.txt')  # 商店自訂詞典
```

商店自訂詞典（待確認 P-04）應包含：
- 商品名稱（如：無線耳機、智慧手錶）
- 法律術語（如：猶豫期、解除契約）
- 商店專有詞（如：示範商店、自有品牌）

### 設計決策：為什麼不建知識圖譜？

知識庫是 47 個短區段，每個區段是完整語意單位，沒有 ticket 欄位與 ticket 間的結構化連結（LinkedIn 案例 [36]）。建圖成本無法回收（Proposal §4 Q7）。

---

## 驗收條件

- [ ] 7 份 Markdown 能正確切分成 ≥ 47 個 chunk
- [ ] 每個 chunk 有正確的 chunk_id（KB-{doc:02d}-{chunk:02d}）
- [ ] `retrieve(query, mode='hybrid', k=5)` 回傳 5 個 chunk 與分數
- [ ] `retrieve(query, mode='bm25', k=5)` 只使用 BM25
- [ ] `retrieve(query, mode='dense', k=5)` 只使用 Dense
- [ ] jieba 使用 dict.txt.big
- [ ] BGE 模型可在 CPU 執行，建立 embedding 不需 GPU
- [ ] 以 `answerable` 類 20 題驗證 Recall@5 ≥ 0.7（開發測試用，非正式指標）
- [ ] 單元測試覆蓋率 ≥ 90%

## 依賴

- C01（知識庫文件）

## 被依賴

- C04（分數閘門需要 `dense_top` 和 `coverage`）
- C08（消融實驗比較三種模式）
