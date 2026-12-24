# 美股研究多代理系統

[English](README.md)

輸入一家美國公司的股票代號，系統會讀取它向美國證券交易委員會（SEC）申報的財報，產生一份可以逐句查證的研究報告。

多位立場不同的專家依各自的投資原則分析同一份資料，再由一位反方專家附上證據提出質疑，每位專家都必須回應。系統不投票、不計總分，也不建議買賣；只整理證據與分歧，由讀者自己判斷。

範例報告：[Microsoft](examples/MSFT-2026-12-18-panel.md)、[NVIDIA](examples/NVDA-2026-12-18-panel.md)。

> 本系統為研究工具，並非投資建議。各觀點由語言模型撰寫，不代表任何真實人物的意見。

## 為什麼需要它

- 年報與季報動輒數百頁，最重要的變化常出現在最新一季，而不是年報。
- 直接詢問聊天機器人，得到的數字可能是編造或過時的，也沒有出處可查。
- 本系統讓模型只做它擅長的事：數字由程式從 SEC 資料計算，原文由搜尋找出，模型只負責判斷。報告中的每個數字與引文都由程式對照來源核對。

## 運作方式

1. 數字：逐季、逐年的財報數字與每日股價由 SEC 的 XBRL 資料存入 SQLite。每個數字都記錄公布日期，分析過去的日期時只會用到當時已公布的資料。
2. 原文：財報切成段落與表格並建立索引。專家把分析拆成可回答「有」或「沒有」的精確小問題，例如「是否有單一客戶占營收 10% 以上」；搜尋找出最相關的段落，模型必須依段落作答並附逐字引文。年報的答案會再以最新季報逐題核對。
3. 判斷：專家只能以代號引用數字（例如 `{N1@2026}`），由程式填入實際數值，因此模型無法寫錯數字。引用不存在的證據、引文與原文不符或數字沒有說明的回覆，都會被退回重寫。
4. 討論：反方對每位專家提出一至兩項附證據的質疑，專家各回應一次，報告記錄哪些看法改變以及原因。
5. 公司體質與價格：六項好公司標準與合理價由程式計算，專家只判斷程式無法決定的部分。

## 使用的技術

| 類別 | 內容 |
| --- | --- |
| 多代理系統 | 專家、反方與整理者以結構化 JSON 輸出；可中斷續跑；整合開源的 [TradingAgents](https://github.com/TauricResearch/TradingAgents)（LangGraph）作為一位專家 |
| RAG | 10-K、10-Q 與 20-F 的段落與表格索引；Ollama `qwen3-embedding:0.6b` 語意搜尋，加上本地 Qwen3 8B 重新排序；可選擇由大模型分段讀完整份財報 |
| 防止編造 | 數字由程式填入、引文逐字核對、未通過即重試、檢查專家是否使用最新季報 |
| 資料工程 | 依公布日記錄的 SQLite 財報資料庫，第四季由全年減前三季求得，並修正 SEC 資料中發現的錯誤；13F 持股解析，含修正申報的處理 |
| 降低用量 | 沿用既有答案並刪除重複閱讀，新公司的 ChatGPT 呼叫由 52 次降為 22 次 |
| 評估方法 | 修改前先保存基準；每次執行前寫定門檻；以波克夏過去的交易進行盲測，隱去公司名稱並檢查模型是否仍認得出公司 |
| 軟體工程 | 160 項以上的單元測試（模型與 SEC 以替代物測試）、Ruff、GitHub Actions CI |

判斷使用 ChatGPT（透過 TradingAgents 的 ChatGPT 登入），搜尋使用本地 Ollama 模型，不需要付費 API。

## 目前的結果

以下是開發過程中的檢查，不是正式基準。搜尋測試的題目與答案由 AI 助理標註，尚未經人工抽查。

| 檢查 | 結果 |
| --- | --- |
| 正確段落進入搜尋前 5 名 | NVIDIA 10-K：46 題由 39 題升至 42 題；台積電 20-F：40 題由 27 題升至 36 題（加入重新排序後） |
| 整份閱讀，三家公司 | 有答案的 141 題全部找到，本地搜尋為 133 題 |
| 波克夏 32 筆交易的引文 | 427 段全部能在財報中逐字找到 |
| 財報資料庫抽查 | 抽查 72 個數字，全部與原文相符 |
| Microsoft 完整報告逐句核對 | 未發現錯誤的事實，另有兩處不夠精確 |

已知的缺口記錄在 `docs/` 的各份文件中，例如：搜尋漏掉段落時，專家只會回答「未說明」；合理價對所有公司都使用相同的倍數。

## 波克夏交易的研究

為了檢驗價值投資專家是否真的接近其參考的投資人，本專案由 13F 申報還原波克夏 2013 至 2025 年的大額交易，讀取每次決定當時已公布的財報，找出買進與賣出前常見的情況，再把發現加入專家規則，並以 24 個未參與歸納的案例盲測。結果新規則並未比舊規則更能分開波克夏的買進與賣出（區分度 0.00 對 −0.25，未達事先定的 0.5），96 次判斷中沒有一次正面；即使隱去名稱，模型仍認出全部 24 家公司，因此結果可能受模型記憶影響。詳見 [docs/berkshire-actions.md](docs/berkshire-actions.md)、[docs/blind-test.md](docs/blind-test.md)，以及前人研究整理 [docs/literature.md](docs/literature.md)。

## 哪一種好公司定義對科技股有效？

本專案由 SEC 財報計算八種已發表的好公司定義（品質因子、毛利獲利能力、Piotroski 評分、神奇公式、波克夏被投資公司的特徵、研發調整後的資本報酬、營收成長，以及本專案的六項標準），對象為 2010 至 2021 年每年前 30 大的美國科技公司，包括後來被收購或下市者，再與各公司五年後的體質比較。門檻在執行前定案。多數品質定義的前後段差距為 15 至 23 個百分點，研發調整後的資本報酬為 37 至 53，只看成長則分不出來；但單看目前的資本報酬率就勝過所有定義，表示高資本報酬會延續，而不是哪個定義額外有效。詳見 [docs/tech-choice.md](docs/tech-choice.md)。

## 目錄

```
src/stock_research/
  rag/        財報下載、段落與表格索引、搜尋、重新排序
  history/    依公布日記錄的財報資料庫
  experts/    數字表、專家、反方、討論與報告
  berkshire/  13F 解析、交易還原、盲測
  tech/       科技股樣本、八種好公司定義、五年後結果
tests/        單元測試（不連網、不呼叫模型）
evals/        評估程式與標註的題目
docs/         設計、驗收條件與結果
examples/     範例報告
```

## 執行方式

需要 Python 3.11 與 [Ollama](https://ollama.com)；執行專家時另需一份已登入 ChatGPT 的 TradingAgents。

```bash
python3.11 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -q
```

本地模型：

```bash
ollama pull qwen3-embedding:0.6b
ollama pull qwen3:8b
printf 'FROM qwen3:8b\nPARAMETER num_ctx 40960\n' > Modelfile && ollama create qwen3-8b-40k -f Modelfile
```

SEC 要求自動化程式表明身分，下載前請設定您自己的名稱與聯絡方式：

```bash
export SEC_EDGAR_USER_AGENT="your-name your-contact-address"
```

建立財報資料庫，再以不使用語言模型的方式產生公司體質與合理價：

```bash
.venv/bin/python -m stock_research.history build --tickers MSFT
.venv/bin/python -m stock_research.experts.snapshot --ticker MSFT --as-of 2026-12-18
```

完整的多專家報告需要把 TradingAgents 安裝在 `TradingAgents/.venv`（或以 `TRADINGAGENTS_PYTHON` 指向其 Python），並登入 ChatGPT：

```bash
.venv/bin/python -m stock_research.experts panel --ticker MSFT --as-of 2026-12-18
```

下載的財報、資料庫與執行輸出不放入 repo，可由上述指令重建。

## 致謝與授權

- 本 repo 的程式碼採用 [MIT 授權](LICENSE)。
- [TradingAgents](https://github.com/TauricResearch/TradingAgents)（Tauric Research，Apache-2.0）以獨立依賴的方式使用，採用其 `0.7.x` 分支。
- 題材與成長觀點的規則由本專案依公開訪談自行撰寫，未引用逐字稿，也不代表任何人發言。
- 財報文字與數字來自 SEC EDGAR。
