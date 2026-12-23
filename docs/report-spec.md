# 報告格式與專家共同輸出欄位（草案 v0.1）

狀態：草案，2026-12-20。已依此草案完成第一版程式（2026-12-21），格式仍可調整；實作方式與差異見 `docs/expert-panel.md`。

## 1. 使用者與使用情境

使用者是一般投資人，而非交易員，沒有時間閱讀大量資料。因此報告須先在三分鐘內交代重點，需要時再展開細節。

| 情境 | 使用者提供 | 系統產出 | 階段 |
| --- | --- | --- | --- |
| 分析一家公司 | 股票代號 | 單一公司研究報告 | 第一版 |
| 檢視與現有資產的關係 | 資產配置與個人條件 | 集中度、產業重疊與條件檢查 | 後續版本 |
| 尋找值得研究的公司 | 資產配置與個人條件 | 候選名單與入選理由 | 後續版本 |
| 每季檢視 | 既有決策紀錄 | 原有理由是否仍然成立 | 單股流程完成後 |

系統提供的是研究結果與試算，不下單，也不代替使用者決定買賣或金額。候選名單的用語一律為「值得進一步研究」，不使用「建議買進」。

## 2. 報告結構

### 第一層：一頁摘要

1. 用一至兩句話說明這家公司如何賺錢，以及目前最重要的問題。
2. 列出各專家的看法、信心程度與投資期限。
3. 列出一項最重要的共識與一項最重要的分歧。
4. 列出反方認為最可能推翻論點的情況。
5. 列出資料缺口與未通過查核的項目。

摘要不提供合併評分，以免重新形成投票。

### 第二層：專家觀點與討論

1. 各專家的完整意見（第 3 節的欄位）。
2. 共識與分歧表，並註明分歧來自事實、假設或投資期限。
3. 反方質疑與專家回應；若專家改變看法，須列出依據的證據。
4. 樂觀、基準與悲觀三種估值情境及其假設。
5. 下一季應觀察的數據。

### 第三層：證據附錄

1. 每項數字的來源、期間與計算式。
2. 10-K 與 10-Q 的原文引用及出處。
3. 查核結果與執行資訊，包括模型、日期與資料版本。

## 3. 專家共同輸出欄位

所有專家使用同一格式，討論、查核與彙整才能由程式處理。

| 欄位 | 內容 | 規則 |
| --- | --- | --- |
| `expert_id` | 專家代號 | `buffett`、`gooaye_inspired`、`tradingagents` |
| `ticker`、`analysis_date` | 股票與分析日期 | 不得使用分析日期之後的資料 |
| `data_version` | 共用資料的版本 | 三位專家必須相同 |
| `stance` | 看法 | `favorable`、`neutral`、`unfavorable`、`insufficient_data` |
| `confidence` | 信心程度 | `low`、`medium`、`high`、`not_provided`；不使用百分比，因為尚無資料可校準 |
| `confidence_reason` | 信心程度的理由 | 一句話 |
| `horizon` | 投資期限 | `weeks_to_months`、`1_to_3_years`、`over_3_years` |
| `plain_summary` | 白話摘要 | 100 字以內，專有名詞須附解釋 |
| `reasons` | 主要理由 | 最多三項，每項至少引用一個證據編號，並標示為 `fact` 或 `inference` |
| `key_assumption` | 最關鍵的假設 | 一項 |
| `falsifiers` | 何種情況代表判斷錯誤 | 至少一項，須可用未來財報檢驗 |
| `missing_data` | 缺少的資料 | 沒有時填空陣列，不得省略 |
| `evidence` | 證據清單 | 格式見下表；`reasons` 只能引用清單內的編號 |
| `original_rating` | 原版評等 | 僅 TradingAgents 使用 |

### 證據

| 欄位 | 內容 |
| --- | --- |
| `id` | 證據編號，例如 `E1` |
| `kind` | `filing_number`、`filing_quote`、`market_data`、`calculation` |
| `label` | 項目名稱 |
| `value`、`unit`、`period` | 數值、單位與期間；原文引用可省略數值 |
| `source` | 實際使用的工具或申報文件編號 |
| `quote` | 原文；僅 `filing_quote` 使用 |
| `formula` | 計算式；僅 `calculation` 使用 |
| `check` | `passed`、`failed`、`unverified`，由程式填寫，專家不可自行填寫 |

### 反方專家

反方不提供自己的 `stance`，以免成為第四張票。每項質疑包含以下欄位：

| 欄位 | 內容 |
| --- | --- |
| `target` | 被質疑的專家與理由編號 |
| `type` | `fact_error`、`weak_assumption`、`missing_risk`、`alternative_explanation` |
| `argument`、`evidence_ids` | 質疑內容與證據 |
| `severity` | `low`、`medium`、`high` |

專家對每項質疑回應一次，填寫 `response`（`accept`、`partly_accept`、`reject`）、理由，以及修改前後的 `stance`。

### TradingAgents 的轉換方式

TradingAgents 保留原有流程，再由轉換程式對應至共同欄位。

| 原版評等 | 共同欄位 |
| --- | --- |
| Buy、Overweight | `favorable` |
| Hold | `neutral` |
| Underweight、Sell | `unfavorable` |
| REVIEW | `insufficient_data` |

- 原始評等須一併保留，因為轉換會失去 Buy 與 Overweight 的差別。
- 原版最終決策沒有信心程度欄位，因此填入 `not_provided`，不自行推測。
- 進場價、停損與部位建議只列於第二層，並標示為 TradingAgents 的意見。

## 4. 查核規則

1. 財報數字與來源的差距須在 1% 以內；比率由程式重新計算。
2. 原文引用須與申報文件逐字相符，僅忽略空白與換行差異。
3. 指標名稱與工具名稱須與實際呼叫紀錄一致。試跑曾發生查詢 VWMA 卻寫成布林中軌的情況。
4. 未通過時退回專家重寫一次；仍未通過則保留並標示，不得悄悄刪除。
5. 程式只能確認引用存在，無法確認解讀正確；此限制須寫入每份報告。

## 5. 個人資產與條件（後續版本）

本節僅保留設計構想，不納入第一版。

### 使用者填寫

| 欄位 | 內容 |
| --- | --- |
| `base_currency` | 計價幣別 |
| `holdings` | 各項資產的名稱、類型、市值、幣別與產業 |
| `cash_available` | 可用於投資的現金，不含緊急預備金 |
| `horizon` | 預計投資期限 |
| `max_single_weight` | 單一股票占總資產的上限 |
| `max_sector_weight` | 單一產業占總資產的上限 |
| `max_loss_per_position` | 單一股票可承受的損失占總資產的比例 |
| `min_margin_of_safety` | 最低安全邊際 |

### 程式計算

- 目前的單一股票、產業、幣別與現金比例。
- 分析對象是否符合各項個人條件，以及不符合的原因。
- 部位上限試算，取以下三者的最小值：單一股票上限、產業上限扣除同產業其他持股，以及可承受損失除以悲觀情境跌幅。
- 可再投入空間為部位上限減去現有部位，且不超過可用現金；結果低於零時以零計。

試算須列出所用的條件，並註明實際跌幅可能超過悲觀情境。若沒有悲觀情境估值，則不提供試算。

### 隱私

- 資產資料只存於本機，並排除於 Git 之外；公開範例使用虛構資料。
- 專家只分析公司，不會收到個人資產資料，因此 Claude 與 ChatGPT 不會取得持股與金額。
- 開發時只使用虛構資料；真實資產檔案不可交由 Claude Code 讀取，因為其內容會傳送至雲端。
- 個人條件由程式計算；需要文字說明時，只使用本地模型，並查核其中的數字。

### 初期限制

- 資產資料由使用者手動填寫，不連接券商或銀行。
- ETF 以單一資產計算，尚不展開成分股，因此可能低估產業重疊。
- 不處理稅務、保險、退休規劃與負債，因此不是完整的理財規劃。

## 6. 範例

以下取自 `runs/smoke-chatgpt-market` 的實際結果，僅示範轉換後的格式。`check` 為人工試填，`key_assumption` 與 `falsifiers` 由原報告內容整理。

```json
{
  "expert_id": "tradingagents",
  "ticker": "NVDA",
  "analysis_date": "2026-12-18",
  "data_version": "smoke-chatgpt-market",
  "stance": "favorable",
  "original_rating": "Overweight",
  "confidence": "not_provided",
  "confidence_reason": "原版最終決策未提供信心程度。",
  "horizon": "weeks_to_months",
  "plain_summary": "公司獲利能力強，但股價仍低於長期平均價格，且缺少估值資料，因此主張小幅、分批增加，而不是追高。",
  "reasons": [
    {"id": "R1", "kind": "fact", "text": "最近一季的毛利率約為 74.8%。", "evidence_ids": ["E1"]},
    {"id": "R2", "kind": "inference", "text": "股價低於 200 日均線，反彈尚不足以視為趨勢反轉。", "evidence_ids": ["E2", "E3"]}
  ],
  "key_assumption": "目前的營收成長與毛利率能夠延續。",
  "falsifiers": [
    {"metric": "營收成長率、毛利率或現金轉換", "condition": "明顯轉弱（具體門檻待定）", "check_when": "下一季財報"}
  ],
  "missing_data": ["分析日當時的估值", "市場預期", "新聞與情緒"],
  "evidence": [
    {"id": "E1", "kind": "calculation", "label": "毛利率", "value": 74.8, "unit": "%", "period": "截至 2026-10-25 的一季", "source": "get_income_statement", "formula": "86676 / 115844", "check": "passed"},
    {"id": "E2", "kind": "market_data", "label": "收盤價", "value": 141.22, "unit": "USD", "period": "2026-12-18", "source": "get_verified_market_snapshot", "check": "passed"},
    {"id": "E3", "kind": "market_data", "label": "200 日均線", "value": 198.408, "unit": "USD", "period": "2026-12-18", "source": "get_verified_market_snapshot", "check": "passed"}
  ]
}
```

## 7. 待確認事項

1. 報告使用繁體中文，原文引用是否保留英文並附中文說明。

## 8. Future work

- 加入第 5 節的個人資產與條件檢查；各項條件是否提供預設值屆時再決定。
- 展開 ETF 成分股，計算實際的產業與個股重疊。
- 累積足夠的決策紀錄後，檢驗專家的信心程度是否可靠。
- 若未來開放他人使用，須先確認提供個人化投資建議的相關法規。
