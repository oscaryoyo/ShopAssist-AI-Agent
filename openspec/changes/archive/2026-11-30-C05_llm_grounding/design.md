# C05 — LLM 介面 + 依據檢查 — 設計文件

## 狀態：REVIEW

## 1. 架構決策

### 1.1 LLM Provider 設計原則
- 統一抽象基類 `LLMProvider`，所有 provider 實作 `generate(system_prompt, evidence, query) -> tuple[str, dict | None]`
- API Key 只從環境變數讀取（`OPENAI_API_KEY`、`ANTHROPIC_API_KEY`）
- provider/model 由 `config/llm_config.yaml` 控制，不寫死於程式碼
- API 例外明確向上傳播，不吞例外、不偽造成功回答
- timeout 有限（預設 30s），不無限 retry

### 1.2 <<ANSWER_META>> 解析（P-08 方案 B）
解析優先順序：
1. 找到 `<<ANSWER_META>>` marker 後，剝除 Markdown code fence（````json ... ` ``` `）
2. 在剩餘字串中找最後一個「平衡 JSON 物件」（平衡大括號，非貪婪首次匹配）
3. 嘗試 `json.loads()`；成功則回傳 `(answer_text, meta_dict)`
4. 任何失敗路徑一律回傳 `(original_text, None)`

失敗後 ABSTAIN 由 C06 / Algorithm 1 L19 處理。

### 1.3 Citation Validity 安全強化
原始 Proposal 只做 `all(cid in top_k_ids for cid in citations)`，本 C05 增加：
- `citations` 為空時，若 `can_answer=True`，視為失效（需要 KB 引用的 ANSWERED 不得無引用通過）
- 引用型別異常（非字串）不得放行
- chunk_id 不存在於 `chunks` dict 時不得放行

### 1.4 Number Grounding 安全強化
- 排除 Chunk ID 格式（`KB-\d+-\d+`）中的數字，避免引用標記編號被誤判為政策數字
- 使用完整 token 邊界比對（前後無數字/小數點），避免 `7` 命中 `17`
- 只使用實際引用 chunks 的內容（非所有 Top-k），與 `allowed_sources` 合併
- 正規化路徑：中文數字 → 阿拉伯數字，千分位逗號移除，百分比轉小數（選用）

## 2. 與 C04 的介面相容性
- `sufficiency_gate(meta)` 在 `evidence_gate.py` 中已定義，本 C05 的 `parse_answer_meta` 輸出與其相容
- `meta["can_answer"]` 必須是嚴格 Python `True`（非 truthy 值）才通過 `sufficiency_gate`

## 3. 已知限制
- 數字依據檢查是詞彙比對，無法偵測語意矛盾（如「七日」→「十日」的語意錯誤）
- 若 LLM 輸出多個 `<<ANSWER_META>>` marker，取最後一個（防止中間虛假 marker 污染）
- 解析成功率 ≥ 95% 是 dev set 目標；真實模型解析率驗證與真實 API 整合測試延後至 C01–C09 完成後執行（C06–C09 預設使用 `MockLLMProvider`，Mock 測試與真實 API 測試分開記錄，不得將 Mock 結果宣稱為真實模型達標）
