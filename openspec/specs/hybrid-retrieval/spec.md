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
系統 SHALL 使用 `jieba` 搭配 `dict.txt.big` 與 `data/shop_terms.txt`（P-04）進行繁體中文斷詞，並支援將中文數字轉為阿拉伯數字且不破壞原始政策語意；詞典更新後 MUST 重新初始化 Jieba 與 BM25 索引，不得修改 RRF `k=60`、`Top-k=5`、Embedding Model 或 Evidence Gate 門檻。

#### Scenario: 商店術語與中文數字處理
- **WHEN** 對「七日猶豫期內無線耳機可以退貨嗎」進行斷詞與正規化
- **THEN** 「猶豫期」與「無線耳機」不被拆碎，且「七日」可正規化為「7日」

#### Scenario: 領域複合詞詞典更新與索引重建
- **WHEN** `data/shop_terms.txt` 加入經實測驗證之領域複合詞（如 `宅配運費`、`免運費門檻`、`退貨期限`）並重建檢索器
- **THEN** Jieba 將該複合詞切分為單一詞元、BM25 重建索引，且 `D001` 之 `KB-02-02` 進入 Hybrid RRF Top-5，同時維持 RRF `k=60`、`Top-k=5` 與門檻（`0.60/0.55/0.40`）不變

### Requirement: 三種檢索模式與 RRF 融合
系統 SHALL 提供 `retrieve(query, mode="hybrid", k=5)`，支援 `hybrid`、`bm25`、`dense` 三種模式。`bm25` 模式不得依賴 Dense 模型；`dense` 模式不得執行 BM25 檢索；`hybrid` 模式使用 RRF (`k=60`) 融合排名，並保留原始 cosine similarity 作為 `dense_top`（不得以 RRF 分數替代）以及計算 `coverage`。

#### Scenario: Hybrid 模式回傳完整資訊
- **WHEN** 以 `mode="hybrid", k=5` 查詢
- **THEN** 回傳 5 個依 RRF 排序的 chunk，以及 `dense_top`（cosine similarity）、`coverage` 與 `bm25_hits`

#### Scenario: BM25-only 與 Dense-only 獨立運作
- **WHEN** 以 `mode="bm25"` 或 `mode="dense"` 查詢
- **THEN** `bm25` 不載入或呼叫 Dense 模型，`dense` 不執行 BM25 檢索

### Requirement: 詞典變更前後離線對照驗證
Any addition to `data/shop_terms.txt` MUST be validated offline on development and diagnostic queries (never on `data/evaluation_questions.csv`) by comparing pre-change and post-change Jieba tokens, BM25/Dense/Hybrid Top-5, Recall@5, `dense_top`, `coverage`, Score Gate, and False Abstain.

#### Scenario: 拒答控制不受詞典微調破壞
- **WHEN** the updated dictionary is evaluated against out-of-domain control queries
- **THEN** out-of-domain queries remain blocked by `score_gate` without introducing false positives
