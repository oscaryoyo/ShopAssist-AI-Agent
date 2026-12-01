# C07 Design — Output & Ticket Store（模組 ⑧）

## 1. 模組定位與 Algorithm 1 對照

C07 實作架構模組 ⑧（Output & Interaction，Proposal §5.⑧），承接 C06 `ShopAssistAgent`（模組 ③）的 `AgentResponse` 與 `TicketStoreProtocol`，不修改 Algorithm 1 核心流程與既有評估語意：

| Algorithm 1 行號 | C06 輸出 | C07 職責 |
|-----------------|---------|---------|
| L03 (`SENSITIVE`) | `ANSWERED`, `_FIXED_PRIVACY_REPLY`, `citations=[]` | `output_formatter` 保留固定安全提醒，不要求 KB 引用 |
| L04 (`REFUSE`) | `ABSTAIN`, `_FIXED_REFUSAL_REPLY`, `citations=[]` | `output_formatter` 保留固定拒答文字 |
| L05–L13 (`HANDOFF`) | `HANDOFF`, `answer=note or None`, `ticket` | `TicketStore.create_ticket()` 寫入 JSONL；`output_formatter` 保留政策說明、附模擬聲明、區分建單成功/失敗 |
| L14 (`CLARIFY`) | `CLARIFY`, 固定追問文字 | `output_formatter` 保留既有追問文字 |
| L15–L21 (`RETRIEVE`) | `ANSWERED`（含 `citations`）或 `ABSTAIN`（`answer=None`） | `output_formatter` 保留回答與引用來源；一般 `ABSTAIN` 提供固定拒答文字 |
| L21–L24 (`OnHandoffButton`) | `HANDOFF`, `answer=None`, `ticket` | `TicketStore.create_ticket()` 寫入 JSONL；`output_formatter` 呈現模擬工單狀態與模擬聲明 |

---

## 2. `TicketStore` 設計（`src/ticket_store.py`）

### 2.1 類別介面與 DI 相容性

完全實作 C06 `src/agent.py` 定義之 `TicketStoreProtocol`（D-C06-01 方案 B）：

```python
class TicketStore:
    def __init__(
        self,
        file_path: str | Path = "data/tickets.jsonl",
        *,
        store_redacted_query: bool = False,
        store_note: bool = False,
    ) -> None: ...

    def create_ticket(
        self,
        reason_code: str,
        redacted_query: str,
        summary: str,
        retrieved_chunks: list[str],
        note: str = "",
    ) -> dict[str, Any]: ...
```

- **預設路徑**：`data/tickets.jsonl`；支援透過 `file_path` 注入 `tmp_path` 進行單元/整合測試。
- **單程序 MVP 限制**：依 MVP 原則，僅支援單程序循序建單，不引入資料庫、跨程序檔案鎖（`fcntl`/`msvcrt`）或分散式架構。
- **Git 隔離**：於 `.gitignore` 新增 `data/tickets.jsonl`，確保執行期間產生的工單不會提交至 Git。

### 2.2 工單欄位、ID 唯一性與時區

- **六種合法 `reason_code`**（Proposal §5.⑧）：
  - `USER_REQUEST`
  - `ORDER_LOOKUP`
  - `PAYMENT_DISPUTE`
  - `REFUND_EXECUTION`
  - `LOW_EVIDENCE_ESCALATION`
  - `POLICY_OVERRIDE_ATTEMPT`
  - 傳入非上述代碼時拋出 `ValueError`。
- **`status`**：固定為 `"SIMULATED_PENDING"`。
- **統一時間基準**：`ticket_id` 日期與 `created_at` 皆使用同一次 `datetime.now(timezone(timedelta(hours=8)))` 台灣時區時間，避免跨午夜邊界不一致；`created_at` 為 ISO 8601 字串（如 `2026-12-01T09:35:00+08:00`）。
- **`ticket_id`**：格式 `TKT-{YYYYMMDD}-{序號:03d}`。
  - **重啟不重複機制**：每次 `create_ticket()` 前掃描目標 JSONL 檔案中當日最大已使用序號 `max_seq`，以 `max_seq + 1`（無則為 `1`）遞增，確保同日程式重啟後序號絕不重複。
- **儲存格式**：UTF-8 編碼、`json.dumps(ticket, ensure_ascii=False) + "\n"` 單行附加寫入（`mode="a"`）；若父目錄不存在則自動建立（`mkdir(parents=True, exist_ok=True)`）；寫入前若既有檔案非空且最後一位元組非 `\n`，先補寫 `\n` 以避免附加資料黏在一起。

### 2.3 錯誤處理策略（D-C07-03，已核准）

| 情境 | 行為設計 |
|------|---------|
| **檔案不存在** | 掃描序號視為無既有工單（從 `001` 開始）；於 `create_ticket()` 寫入時自動建立父目錄與檔案 |
| **JSONL 格式損毀（可辨識當日 Ticket ID）** | 若損毀行仍可辨識合法當日 Ticket ID（`TKT-{YYYYMMDD}-{seq}`），以 `finditer()` 掃描該行所有候選 ID 並將當日最大序號納入 `max_seq` 判斷，以 `logger.warning` 記錄行號（**嚴禁輸出損毀行原始內容**），續以 `max_seq + 1` 建單 |
| **JSONL 格式損毀（無法可靠確認序號）** | 若損毀行無法辨識合法 Ticket ID 或發生解碼錯誤（`UnicodeDecodeError`），使已使用序號無法可靠確認時，**安全停止建單並拋出例外**，不假裝成功 |
| **寫入失敗** | 發生 `OSError` / 權限不足 / 目標為目錄等寫入失敗時，**不得吞掉例外或回傳假工單**；僅記錄 `logger.error("Ticket write failed: %s", type(e).__name__)`（不保存完整 Exception Message），並將例外向上拋出，由 `ShopAssistAgent._create_ticket()` 捕捉後設定 `ticket=None` 與 `trace["ticket_creation_failed"] = True` |

---

## 3. Output Formatting 設計（`src/output_formatter.py`，D-C07-02，已核准）

### 3.1 設計原則

- **獨立模組、低耦合**：新增 `src/output_formatter.py`，不修改 `src/agent.py` 核心邏輯與 `AgentResponse` dataclass，不影響 C06/C08 既有評估語意。
- **純函式轉換**：僅讀取 `AgentResponse` 欄位，不重新呼叫 Retrieval、LLM、Score Gate 或 Grounding Checker。
- **Trace 與完整工單隔離**：內部 `trace` 欄位與完整 `ticket` dict（含 `redacted_query`、`summary` 等）**絕不直接暴露至顧客可見回覆文字中**。

### 3.2 資料結構與格式化規則

```python
@dataclass(frozen=True)
class FormattedOutput:
    status: str
    message: str
    citations: tuple[str, ...]
    ticket_id: str | None
    ticket_status: str | None
    is_simulated_handoff: bool
```

提供 `format_response(response: AgentResponse) -> FormattedOutput` 與 `format_reply_text(response: AgentResponse) -> str`：

1. **`ANSWERED`**：
   - 若 `trace.get("route") == "SENSITIVE"`：保留 `response.answer`（C06 固定安全提醒 `_FIXED_PRIVACY_REPLY`），`citations=()`，不要求 KB 引用。
   - 一般 `ANSWERED`：保留 `response.answer`，並於 `message` 附上引用來源（如 `參考來源：KB-02-01, KB-02-02`）與 `citations` tuple。
2. **`ABSTAIN`**：
   - 若 `response.answer` 非 `None`（例如 `route == "REFUSE"`）：保留 `response.answer`（C06 `_FIXED_REFUSAL_REPLY`）。
   - 若 `response.answer is None`（一般 `ABSTAIN`）：輸出固定拒答文字，並明確引導為模擬人工客服（例如：「很抱歉，目前知識庫中找不到足夠的相關資訊來回答您的問題。如需進一步協助，您可以選擇轉接模擬人工客服（不會實際通知真人）。」）。
3. **`CLARIFY`**：
   - 保留 `response.answer`（C06 既有追問文字）。
4. **`HANDOFF`**：
   - 若 `response.answer` 非空（已通過 `score_gate` 與 `grounding_check` 的政策說明）：保留該政策說明於轉接訊息前。
   - 強制包含模擬轉接聲明：`"模擬轉接，未通知任何真人客服。"`
   - 依 `response.ticket` 與 `response.trace` 區分工單狀態（`ticket=None` 時**絕不**聲稱工單建立成功）：
     - `ticket is not None`：顯示 `ticket_id` 與 `status`（`SIMULATED_PENDING`），附上模擬聲明。
     - `ticket is None` 且 `trace.get("ticket_creation_failed") is True`：明確告知「工單建立失敗，暫時無法記錄工單編號」，仍附上模擬聲明。
     - `ticket is None` 且 `trace.get("ticket_store_missing") is True`：告知「目前未啟用工單儲存服務（未產生工單編號）」，仍附上模擬聲明。
     - `ticket is None` 且上述兩錯誤旗標皆不存在：使用中性訊息「未取得工單編號」，**不擅自判定工單服務未啟用**，仍附上模擬聲明。

---

## 4. 資料安全與個資最少化分析（重點審查）

### 4.1 C02 `src/pii_redactor.py` 實際遮蔽能力與限制

經檢視 `src/pii_redactor.py`，目前僅以正則表達式遮蔽以下 6 類：
- **已覆蓋**：`EMAIL`、`CARD`（13–19 碼/常見卡號格式）、`CVV`（關鍵字+3–4 碼）、`PASSWORD`（關鍵字+密碼值）、`ID`（台灣身分證 `[A-Za-z]\d{9}`）、`PHONE`（台灣手機 `09\d{2}[-\s]?\d{3}[-\s]?\d{3}`）。
- **無法可靠辨識（已知限制）**：
  1. **人名**（中文姓名如「王小明」、「陳小姐」，或英文姓名）— 無 NER 或姓名詞典。
  2. **地址**（台灣縣市路街門牌，如「台北市信義區市府路1號3樓」）— 無地址規則。
  3. **市話**（如 `02-12345678`、`04-22223333`）— 僅匹配 `09xx` 手機。
  4. **其他自由文字識別資訊**（未帶特定關鍵字之帳號、訂單上下文描述）。

### 4.2 下游欄位洩漏風險盤點

| 欄位 / 管道 | 目前來源（C06） | 潛在風險 |
|------------|----------------|---------|
| `redacted_query` | `pii_redactor.redact(query).redacted_text` | 若使用者在問句中主動輸入姓名、地址或市話，C02 無法遮蔽，將隨 `redacted_query` 寫入 JSONL |
| `summary` | `agent.py` 傳入 `f"{reason_code}: 顧客問題轉接：{q_prime[:80]}"` | 直接內嵌 `q_prime` 前 80 字，導致潛在未遮蔽之姓名/地址/市話重複寫入 `summary` |
| `note` | LLM 依 KB chunks 生成（`allowed_sources=""`） | 主要為消保法政策條文；風險低，但應避免寫入查詢原文 |
| `log` | `logger.warning` / `logger.error` | 若記錄損毀 JSONL 原行或完整 `str(e)`，可能意外印出個資或路徑細節 |

### 4.3 已定案設計決策：D-C07-01 方案 B+（嚴格個資最少化）

在不修改 C02 `src/pii_redactor.py`、且不降低原 Proposal 驗收標準（「工單不儲存姓名、電話、地址」）的前提下，正式採用 **方案 B+**：

1. **`redacted_query` 預設省略**：`TicketStore(..., store_redacted_query=False)` 預設寫入 `"[OMITTED_FOR_PII_MINIMIZATION]"`；僅當明確傳入 `store_redacted_query=True`（僅供合成資料測試或受控評估）時，再次呼叫既有 `pii_redactor.redact()` 後寫入（既有 C02 regex 無法保證完整遮蔽姓名、地址及市話；C08、C09 預設保持 `False`）。
2. **`summary` 結構化標籤**：忽略傳入的自由文字 `summary`，統一改為六種 `reason_code` 對應之固定結構化標籤（如 `"REFUND_EXECUTION: 退款執行"`）。
3. **`note` 預設清空持久化**：`TicketStore(..., store_note=False)` 預設持久化為 `""`，避免 LLM 重述姓名、地址或其他 C02 無法可靠辨識的個資（`store_note=True` 僅供合成資料測試或受控評估，C08、C09 預設保持 `False`）；`AgentResponse.answer` 仍保留 C06 已通過驗證的政策說明供 `output_formatter` 顯示。
4. **`retrieved_chunks` 識別碼過濾**：僅儲存符合既有 Chunk ID 格式（`KB-\d{2}-\d{2}`）的識別碼。
5. **安全日誌與測試規範**：日誌絕不記錄自由文字、損毀行內容或完整 Exception Message（僅記 `type(e).__name__`）；測試不得使用真實個資。
6. **邊界聲明**：本方案保障工單持久化層（`data/tickets.jsonl`）之個資最少化，明確區分於 C06/C09 執行期間記憶體內對話處理，不宣稱整個系統已能辨識所有個資。

---

## 5. 測試與驗收計畫

- **單元測試（`tests/unit/test_ticket_store.py`）**：使用 `tmp_path`，測試 JSONL 建立/append、8 欄位完整性、6 種 `reason_code` 及非法代碼 `ValueError`、`ticket_id` 唯一性與模擬重啟（重新實例化 `TicketStore`）續號、台灣 `+08:00` ISO 8601 時間與固定 `SIMULATED_PENDING`、個資最少化（無姓名/電話/地址、不記錄完整 Exception）、損毀 JSONL 跳過、寫入失敗（唯讀/目錄路徑）拋出例外不回報成功。目標覆蓋率 ≥ 90%。
- **單元測試（`tests/unit/test_output_formatter.py`）**：使用假 `AgentResponse`，驗證四種處置、SENSITIVE 無引用、REFUSE、一般 `ABSTAIN (answer=None)`、`CLARIFY`、`HANDOFF`（成功建單、`ticket_store_missing`、`ticket_creation_failed`）、模擬聲明必現、失敗不聲稱成功、內部 `trace` 欄位不外洩至顧客回覆、不呼叫任何外部元件。
- **整合測試（`tests/integration/test_ticket_output.py`）**：使用 `ShopAssistAgent` + 正式 `TicketStore(tmp_path / "tickets.jsonl")` + `MockLLMProvider` + `format_response`，驗證自動 `HANDOFF`、手動 `on_handoff_button()`、政策說明失敗仍建單、寫入失敗時 `ticket=None` 且 formatter 不顯示成功、不重複呼叫 LLM。
