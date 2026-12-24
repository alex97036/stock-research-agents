# Stock Research Agents

[繁體中文](README.zh-TW.md)

A multi-agent system that reads a US company's SEC filings and writes a research report a long-term investor can check line by line.

Several expert agents analyse the same evidence from different investment principles. A contrarian agent then challenges each of them with evidence, and every expert must answer before the report is written. The system does not vote, score or recommend a trade: it lays out the evidence and the disagreements, and the reader decides.

Example reports: [Microsoft](examples/MSFT-2026-12-18-panel.md) and [NVIDIA](examples/NVDA-2026-12-18-panel.md) (in Traditional Chinese).

> This is a research tool, not investment advice. The expert views are written by a language model and do not represent any real person.

## Why

- Annual and quarterly reports run to hundreds of pages, and the most important change is often in the latest quarter rather than the annual report.
- Asking a chatbot directly gives fluent answers whose figures may be invented or out of date, with no source to check.
- This system keeps the model away from the jobs it does badly: figures are computed by code from SEC data, passages are found by search, and the model only judges. Every figure and quotation in the report is checked by code against its source.

## How it works

```mermaid
flowchart LR
    SEC[SEC EDGAR<br/>XBRL facts, 10-K, 10-Q, 8-K, 13F] --> DB[(Point-in-time<br/>financial database)]
    SEC --> IDX[(Filing index<br/>text and tables)]
    DB --> FACTS[Fact sheet<br/>computed by code]
    IDX --> SEARCH[Search<br/>embeddings + local reranker]
    FACTS --> EXPERTS
    SEARCH --> EXPERTS[Expert agents<br/>value, growth, TradingAgents]
    EXPERTS --> CON[Contrarian agent]
    CON --> REPLY[Expert replies]
    REPLY --> CHECK{Checks by code<br/>figures, quotations}
    CHECK -->|fails| EXPERTS
    CHECK --> REPORT[Report]
```

1. Figures. Quarterly and annual figures and daily prices are loaded from SEC XBRL data into SQLite. Each figure records the date it became public, so an analysis dated in the past sees only what was known then.
2. Text. Filings are split into passages and tables and indexed. Each expert breaks its analysis into narrow yes/no questions (for example, "Does any single customer account for 10% or more of revenue?"); search returns the most relevant passages, and the model must answer from them with verbatim quotations. Answers from the annual report are re-checked against the latest quarterly report.
3. Judgement. Experts cite figures by placeholder (such as `{N1@2026}`), which code fills in, so a model cannot misstate a number. Replies that cite missing evidence, misquote a passage or leave figures unexplained are sent back.
4. Discussion. The contrarian raises one or two evidenced challenges per expert, each expert replies once, and the report records what changed and why.
5. Quality and price. Six "good company" criteria and a fair-price estimate are computed by code; the experts judge only what code cannot decide.

## Techniques

| Area | What is used |
| --- | --- |
| Multi-agent | Expert, contrarian and summariser agents with structured JSON outputs; resumable runs; integration of the open-source [TradingAgents](https://github.com/TauricResearch/TradingAgents) (LangGraph) as one expert |
| RAG | Passage and table indexing of 10-K, 10-Q and 20-F filings; embedding search (Ollama `qwen3-embedding:0.6b`) with local Qwen3 8B reranking; optional whole-filing reading by the large model |
| Hallucination control | Figures filled in by code, verbatim quotation checks, retry on failed checks, a check that experts use the latest quarter |
| Data engineering | Point-in-time SQLite database from SEC XBRL, with fourth quarters derived from annual less nine-month figures and corrections for errors found in SEC data; 13F holdings parsing with amendment handling |
| Cost control | Answer caching and pruning of repeated reading, which cut ChatGPT calls for a new company from 52 to 22 |
| Evaluation | Baselines saved before changes; thresholds written before each run; a blind test against Berkshire Hathaway's past trades with company names hidden and a check of whether the model still recognises the company |
| Engineering | 160+ unit tests with fakes for models and SEC, Ruff, GitHub Actions CI |

The models are ChatGPT (through TradingAgents' ChatGPT sign-in) for judgement and local Ollama models for search, so no paid API is required.

## Results so far

These are development checks, not a formal benchmark. Questions and answers in the search tests were labelled with an AI assistant and have not yet been checked by hand.

| Check | Result |
| --- | --- |
| Correct passage in the top 5 search results | NVIDIA 10-K: 39 → 42 of 46 questions; TSMC 20-F: 27 → 36 of 40 after reranking |
| Whole-filing reading, three companies | 141 of 141 answerable questions found, against 133 for local search |
| Quotations from 32 Berkshire decisions | 427 of 427 found verbatim in the filings |
| Financial database spot check | 72 of 72 sampled figures match the filings |
| Microsoft full report, sentence-by-sentence review | No false statement of fact found; two imprecise statements noted |

Known gaps are listed in each document under `docs/`, for example: an expert answers "not stated" when search misses a passage, and the fair-price multiple is the same for every company.

## Research on Berkshire Hathaway's trades

To test whether the value-investing expert behaves like the investor it is modelled on, the project rebuilt Berkshire Hathaway's large trades from 13F filings (2013–2025), restored the filings available at each decision, and looked for what preceded buys and sells. The findings were added to the expert's rules and checked in a blind test of 24 cases not used to derive them. The new rules did not separate Berkshire's buys from its sells better than the old ones (separation 0.00 against −0.25, below the pre-set margin of 0.5), the expert gave no favourable view in 96 judgements, and the model recognised all 24 companies despite hidden names, so the result may reflect its memory. See [docs/berkshire-actions.md](docs/berkshire-actions.md), [docs/blind-test.md](docs/blind-test.md) and the literature review in [docs/literature.md](docs/literature.md).

## Which definition of a good tech company holds up?

Eight published definitions of a good company (quality minus junk, gross profitability, Piotroski's F-score, the magic formula, traits of Berkshire's holdings, an R&D-adjusted return, revenue growth, and this project's own six standards) were computed from SEC filings for the 30 largest US tech companies of each year from 2010 to 2021, acquired and delisted ones included, and compared with what became of each company five years later. Thresholds were fixed before the run. Most quality definitions separate later winners from losers by 15 to 23 points, the R&D-adjusted return by 37 to 53, and growth alone not at all; yet today's return on capital by itself does better than all of them, which says that high returns persist more than that any definition adds to them. See [docs/tech-choice.md](docs/tech-choice.md).

## Repository layout

```
src/stock_research/
  rag/        filing download, passage and table index, search, reranking
  history/    point-in-time financial database
  experts/    fact sheets, expert agents, contrarian, panel and report
  berkshire/  13F parsing, trade reconstruction, blind test
  tech/       tech sample, eight good-company definitions, five-year outcomes
tests/        unit tests (no network, no models)
evals/        evaluation scripts and labelled question sets
docs/         design notes, acceptance criteria and results (Traditional Chinese)
examples/     example reports
```

## Running it

Requirements: Python 3.11, [Ollama](https://ollama.com), and for the experts a local copy of TradingAgents signed in to ChatGPT.

```bash
python3.11 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -q
```

Local models:

```bash
ollama pull qwen3-embedding:0.6b
ollama pull qwen3:8b
printf 'FROM qwen3:8b\nPARAMETER num_ctx 40960\n' > Modelfile && ollama create qwen3-8b-40k -f Modelfile
```

SEC asks automated clients to identify themselves, so set a name and contact address of your own before downloading:

```bash
export SEC_EDGAR_USER_AGENT="your-name your-contact-address"
```

Build the financial database, then write a report without any language model (quality criteria and fair price only):

```bash
.venv/bin/python -m stock_research.history build --tickers MSFT
.venv/bin/python -m stock_research.experts.snapshot --ticker MSFT --as-of 2026-12-18
```

The full multi-expert report needs TradingAgents installed in `TradingAgents/.venv` (or `TRADINGAGENTS_PYTHON` pointing at its Python) and signed in to ChatGPT:

```bash
.venv/bin/python -m stock_research.experts panel --ticker MSFT --as-of 2026-12-18
```

Downloaded filings, databases and run outputs are kept out of the repository and are rebuilt by these commands.

## Acknowledgements and licences

- The code in this repository is released under the [MIT License](LICENSE).
- [TradingAgents](https://github.com/TauricResearch/TradingAgents) by Tauric Research (Apache-2.0) is used as a separate dependency, from its `0.7.x` branch.
- The growth-and-theme expert's rules were written for this project from public interviews; they quote no transcript and do not speak for anyone.
- Filing text and figures come from SEC EDGAR.
