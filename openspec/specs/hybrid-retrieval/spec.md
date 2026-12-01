# hybrid-retrieval Specification

## Purpose

Hybrid knowledge base retrieval for ShopAssist, loading and chunking Markdown policy documents, tokenizing Traditional Chinese queries with domain terms and number normalization, and supporting `hybrid` (BM25 + dense with RRF `k=60`), `bm25`, and `dense` retrieval modes.

## Requirements

### Requirement: 知識庫載入與切分
系統 SHALL 能從 `data/knowledge_base/*.md` 載入 7 份 Markdown 文件，並依 `##` 區段切分為 47 個語意完整的 chunk，每個 chunk 具有唯一的 `chunk_id`（格式 `KB-{doc:02d}-{chunk:02d}`）、`title`、`content` 與 `source_file`。

#### Scenario: 載入完整知識庫
- **WHEN** 呼叫 `load_knowledge_base("data/knowledge_base")`
- **THEN** 回傳 47 個 chunk，且所有 `chunk_id` 皆唯一

### Requirement: 中文斷詞與數字正規化
系統 SHALL 使用 `jieba` 搭配 `dict.txt.big` 與 `data/shop_terms.txt`（P-04）進行繁體中文斷詞，並支援將中文數字轉為阿拉伯數字且不破壞原始政策語意。

#### Scenario: 商店術語與中文數字處理
- **WHEN** 對「七日猶豫期內無線耳機可以退貨嗎」進行斷詞與正規化
- **THEN** 「猶豫期」與「無線耳機」不被拆碎，且「七日」可正規化為「7日」

### Requirement: 三種檢索模式與 RRF 融合
系統 SHALL 提供 `retrieve(query, mode="hybrid", k=5)`，支援 `hybrid`、`bm25`、`dense` 三種模式。`bm25` 模式不得依賴 Dense 模型；`dense` 模式不得執行 BM25 檢索；`hybrid` 模式使用 RRF (`k=60`) 融合排名，並保留原始 cosine similarity 作為 `dense_top`（不得以 RRF 分數替代）以及計算 `coverage`。

#### Scenario: Hybrid 模式回傳完整資訊
- **WHEN** 以 `mode="hybrid", k=5` 查詢
- **THEN** 回傳 5 個依 RRF 排序的 chunk，以及 `dense_top`（cosine similarity）、`coverage` 與 `bm25_hits`

#### Scenario: BM25-only 與 Dense-only 獨立運作
- **WHEN** 以 `mode="bm25"` 或 `mode="dense"` 查詢
- **THEN** `bm25` 不載入或呼叫 Dense 模型，`dense` 不執行 BM25 檢索
