"""A company's standards, plain price and recent events, worked out without any model.

SEC_EDGAR_USER_AGENT="name contact" python -m stock_research.experts.snapshot \\
    --ticker NVDA --as-of 2026-12-18
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path

from ..rag.edgar import ciks, company_facts, newest_report, submissions
from . import model
from .current import FAIR, MULTIPLES, Current, Event, Price, controls_failed, events, latest, price
from .facts import Fact, FactSheet, build
from .quality import Standard, standards

_GROWTH = (0.0, 0.10, 0.20)


@dataclass(frozen=True)
class Snapshot:
    sheet: FactSheet
    now: Current
    events: list[Event]
    grave: list[str]
    price: Price | None
    standards: list[Standard]

    def owner_earnings(self) -> tuple[float, float] | None:
        """The last four quarters' core earnings, and the same if all spending is maintenance."""
        core, year = self.now.core(self.now.year), self.now.year
        written_off = year.get("depreciation")
        if written_off is None and "N6" in self.sheet.facts:
            written_off = self.sheet.facts["N6"].values.get(max(self.sheet.year_ends))
        if core is None or written_off is None or "capex" not in year:
            return None
        return core + written_off - year["capex"], core


def make(company: dict, filed: dict, document: str, ticker: str, as_of: str,
         close: float) -> Snapshot:
    """``filed`` is SEC's list of filings, ``document`` the newest 10-Q or 10-K."""
    sheet, now = build(company, ticker, as_of, close), latest(company, as_of)
    told = events(filed, as_of)
    grave = [e.what for e in told if e.grave]
    if controls_failed(document):
        grave.append("公司承認揭露控制無效")
    year = max(sheet.year_ends)
    shares = sheet.facts["M2"].values[year] / close if "M2" in sheet.facts else None
    margins = sheet.facts["C2"].values if "C2" in sheet.facts else {}
    worth = price(now, shares, close, margins, grave) if shares else None
    return Snapshot(sheet, now, told, grave, worth, standards(sheet, now, grave))


def load(ticker: str, as_of: str, data: Path, close: float) -> Snapshot:
    cik = ciks(data / "facts")[ticker]
    filed = submissions(cik)
    document = newest_report(filed, ticker, as_of, data / "filings").read_text(
        encoding="utf-8", errors="replace")
    return make(company_facts(cik, data / "facts", as_of), filed, document, ticker, as_of, close)


def add_latest(snap: Snapshot) -> None:
    """Let an expert cite the latest quarter. These are keyed by the calendar year it ended in."""
    now, year = snap.now, int(snap.now.end[:4])
    rows = [("revenue", "Revenue"), ("operating_income", "Operating income"),
            ("net_income", "Net income, with gains and losses on investments")]
    n = 1
    for period, name in ((now.year, "last four quarters"), (now.quarter, "latest quarter"),
                         (now.quarter_before, "same quarter a year earlier")):
        for key, label in rows:
            if key in period:
                snap.sheet.facts[f"L{n}"] = Fact(
                    f"L{n}", f"{label}, {name} (latest quarter ended {now.end})", "USD millions",
                    {year: period[key]})
            n += 1
    core = now.core(now.year)
    if core is not None:
        snap.sheet.facts["L10"] = Fact(
            "L10", f"Core earnings after tax without investment gains, last four quarters to "
            f"{now.end}", "USD millions", {year: core}, "calculation",
            "(operating income - interest) x (1 - tax rate)")


def for_model(snap: Snapshot) -> str:
    """The standards, price and events in words; the model explains them and changes none."""
    lines = ["Standards for a good growing company, decided by program:"]
    lines += [f"- {s.name}: {s.result}" for s in snap.standards]
    if snap.price:
        lines.append(f"Today's price against a plain fair price (20 times core earnings): "
                     f"{snap.price.verdict()}; uncertainty {snap.price.uncertainty}")
    lines.append("Official notices to the SEC in the last 180 days: "
                 + ("; ".join(f"{e.filed} {e.what}" for e in snap.events) or "none of note"))
    if snap.grave:
        lines.append("These put the published figures in doubt: " + "; ".join(snap.grave))
    return "\n".join(lines)


def markdown(snap: Snapshot) -> list[str]:
    now, worth = snap.now, snap.price
    lines = ["## 是不是有成長性的好公司", "", "| 標準 | 結果 | 依據 |", "| --- | --- | --- |"]
    lines += [f"| {s.name} | {s.result} | {s.detail} |" for s in snap.standards]
    lines += ["", "## 目前的合理價", ""]
    if worth:
        low, high = worth.fair
        lines += [(f"**{worth.verdict()}**：目前股價 {worth.close:,.2f} 美元，"
                  f"合理價約 {low:,.0f} 至 {high:,.0f} 美元（每股本業獲利的 {FAIR} 倍）。"), "",
                  (f"不確定性：{worth.uncertainty}（{worth.why}）。"
                  f"低於 {worth.bargain:,.0f} 美元才視為低估。"), "",
                  "| 每股本業獲利的算法 | 每股獲利 | "
                  + " | ".join(f"{m} 倍" for m in MULTIPLES) + " | 目前倍數 |",
                  "| --- |" + " --- |" * (len(MULTIPLES) + 2)]
        for name, earned in zip(("最近四季合計", "最新一季乘以四"), worth.earned, strict=True):
            cells = " | ".join(f"{earned * m:,.0f}" for m in MULTIPLES)
            lines.append(f"| {name} | {earned:,.2f} | {cells} | {worth.close / earned:.1f} 倍 |")
        lines += ["", "若五年後仍為下列倍數，股價的試算如下（以最近四季獲利為起點）：", "",
                  "| 每股獲利每年成長 | 15 倍 | 20 倍 |", "| --- | --- | --- |"]
        lines += [f"| {g:.0%} | " + " | ".join(f"{worth.earned[0] * (1 + g) ** 5 * m:,.0f}"
                                              for m in (15, 20)) + " |" for g in _GROWTH]
        lines += ["", "20 倍為本專案的假設，未反映各公司成長快慢；以上均為試算，不是預測。", ""]
    else:
        lines += ["缺少必要數字，或本業獲利為負，無法估算。", ""]
    lines += ["## 最新一季的變化", "", f"截至 {now.end} 的一季，與去年同季比較：", ""]
    for key, label in (("revenue", "營收"), ("operating_income", "營業利益"),
                       ("net_income", "淨利（含投資損益）")):
        new, old = now.quarter.get(key), now.quarter_before.get(key)
        if new is not None and old and old > 0:
            lines.append(f"- {label}：{old / 100:,.1f} → {new / 100:,.1f} 億美元"
                         f"（{100 * (new / old - 1):+.0f}%）。")
    parts = [(p["gross_profit"], p["revenue"]) for p in (now.quarter_before, now.quarter)
             if "gross_profit" in p]
    if len(parts) == 2:
        old, new = (100 * g / r for g, r in parts)
        lines.append(f"- 毛利率：{old:.1f}% → {new:.1f}%。")
    for key, label in (("receivables", "應收帳款"), ("inventory", "存貨")):
        new, old = now.balance.get(key), now.balance_before.get(key)
        if new and old:
            rise = new / old - 1
            sales = (now.quarter.get("revenue", 0), now.quarter_before.get("revenue", 0))
            faster = min(sales) > 0 and rise > sales[0] / sales[1] - 1
            lines.append(f"- {label}：{100 * rise:+.0f}%"
                         + ("，快於營收成長，須留意收款或銷售。" if faster else "。"))
    lines += ["", "## 近半年的重大公告", ""]
    lines += [f"- {e.filed}：[{e.what}]({e.url})" for e in snap.events] or ["- 無需特別留意的項目。"]
    return [*lines, ""]


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m stock_research.experts.snapshot")
    parser.add_argument("--ticker", required=True)
    parser.add_argument("--as-of", required=True, help="YYYY-MM-DD; later filings are ignored")
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--out", type=Path, default=Path("runs/snapshots"))
    args = parser.parse_args()
    snap = load(args.ticker, args.as_of, args.data, model.price(args.ticker, args.as_of)["price"])
    args.out.mkdir(parents=True, exist_ok=True)
    path = args.out / f"{args.ticker}-{args.as_of}.md"
    path.write_text("\n".join([
        f"# {args.ticker}：好公司標準與目前合理價", "",
        f"分析日期 {args.as_of}，由程式依 SEC 申報資料計算，未使用模型，亦非投資建議。", "",
        *markdown(snap)]), encoding="utf-8")
    print(path, snap.price.verdict() if snap.price else "no price")


if __name__ == "__main__":
    main()
