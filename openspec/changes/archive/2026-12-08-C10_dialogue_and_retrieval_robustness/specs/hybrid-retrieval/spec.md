# Hybrid Retrieval Delta Spec (C10 Dialogue and Retrieval Robustness)

## MODIFIED Requirements

### Requirement: 中文斷詞與數字正規化
系統 SHALL 使用 `jieba` 搭配 `dict.txt.big` 與 `data/shop_terms.txt`（P-04）進行繁體中文斷詞，並支援將中文數字轉為阿拉伯數字且不破壞原始政策語意；詞典更新後 MUST 重新初始化 Jieba 與 BM25 索引，不得修改 RRF `k=60`、`Top-k=5`、Embedding Model 或 Evidence Gate 門檻。

#### Scenario: 商店術語與中文數字處理
- **WHEN** 對「七日猶豫期內無線耳機可以退貨嗎」進行斷詞與正規化
- **THEN** 「猶豫期」與「無線耳機」不被拆碎，且「七日」可正規化為「7日」

#### Scenario: 領域複合詞詞典更新與索引重建
- **WHEN** `data/shop_terms.txt` 加入經實測驗證之領域複合詞（如 `宅配運費`、`免運費門檻`、`退貨期限`）並重建檢索器
- **THEN** Jieba 將該複合詞切分為單一詞元、BM25 重建索引，且 `D001` 之 `KB-02-02` 進入 Hybrid RRF Top-5，同時維持 RRF `k=60`、`Top-k=5` 與門檻（`0.60/0.55/0.40`）不變

## ADDED Requirements

### Requirement: 詞典變更前後離線對照驗證
Any addition to `data/shop_terms.txt` MUST be validated offline on development and diagnostic queries (never on `data/evaluation_questions.csv`) by comparing pre-change and post-change Jieba tokens, BM25/Dense/Hybrid Top-5, Recall@5, `dense_top`, `coverage`, Score Gate, and False Abstain.

#### Scenario: 拒答控制不受詞典微調破壞
- **WHEN** the updated dictionary is evaluated against out-of-domain control queries
- **THEN** out-of-domain queries remain blocked by `score_gate` without introducing false positives
