"""Lay out an expert's record for a person to read."""

from __future__ import annotations

from .compare import MEASURES, Comparison, latest, past, peer_median
from .engine import Expert
from .facts import FactSheet, fill, references
from .latest import STATUS
from .valuation import SOURCE, Valuation

STANCE = {"favorable": "正面", "neutral": "中性", "unfavorable": "負面",
           "insufficient_data": "資料不足"}
CONFIDENCE = {"low": "低", "medium": "中", "high": "高", "not_provided": "未提供"}
HORIZON = {"weeks_to_months": "數週至數月", "1_to_3_years": "一至三年", "over_3_years": "三年以上"}
VERDICT = {"met": "符合", "not_met": "不符合", "mixed": "有好有壞",
            "unclear": "無法判定"}
_ANSWER = {"yes": "有", "no": "沒有", "partly": "僅部分說明",
           "not_stated": "文件未說明"}
_AGREEMENT = {"same": "兩種問法一致", "differs": "兩種問法不一致", "conflict": "兩種問法矛盾，未採用",
              "once": "僅以一種問法查詢"}
KIND = {"fact": "事實", "inference": "推論"}


def cited(ids: list[str]) -> str:
    return f"（{'、'.join(ids)}）" if ids else ""


def _number(value: float | None, unit: str) -> str:
    if value is None:
        return "無資料"
    return f"{value:.1f}%" if unit == "%" else f"{value:.1f} 倍"


def comparisons_for_model(tests: list[Comparison], sheet: FactSheet, peers: list[FactSheet]) -> str:
    """The comparisons behind the verdicts, and each peer's figures, in words."""
    lines = ["Comparisons made by program (cite the figures by their H, R and C references):"]
    lines += [f"- {t.principle}: {t.name}: {'favorable' if t.good else 'unfavorable'}"
              for t in tests]
    for id, name, _ in MEASURES:
        own = latest(sheet, id)
        values = [(p.ticker, latest(p, id)) for p in peers]
        if own is not None and any(v is not None for _, v in values):
            above = [t for t, v in values if v is not None and own > v]
            below = [t for t, v in values if v is not None and own < v]
            lines.append(f"- {id} ({name}): higher than {', '.join(above) or 'none'}; "
                         f"lower than {', '.join(below) or 'none'}")
    return "\n".join(lines)


def valuation_lines(v: Valuation, sheet: FactSheet) -> list[str]:
    close = sheet.facts["M1"].values[max(sheet.year_ends)]
    share = close / v.market
    lines = ["## 進一步：要達到 10% 或 15% 年報酬的價格", "",
             (f"目前股價為 {close:,.2f} 美元。下表為不同成長情境下的每股估計價值；"
             "差距為負，代表股價高於估計價值。"), "",
             ("| 情境 | 未來十年每年成長 | 要有 10% 年報酬的價值 | 與股價的差距 "
             "| 要有 15% 年報酬的價值 | 與股價的差距 |"), "| --- | --- | --- | --- | --- | --- |"]
    for s in v.scenarios:
        cells = []
        for low, high in s.values.values():
            cells += [f"{low * share:,.0f} 至 {high * share:,.0f} 美元",
                      f"{100 * (low / v.market - 1):+.0f}% 至 {100 * (high / v.market - 1):+.0f}%"]
        lines.append(f"| {s.name} | {s.growth:.1%} | {' | '.join(cells)} |")
    lines += ["", ("起點為最近四季的本業獲利；範圍來自業主盈餘的兩種算法。基準成長率取公司過去十年營收的平均年成長，"
              "並限制在 0% 至 10%；十年後每年成長 3%。這是試算，不是預測。"), "",
              "### 目前股價要有這樣的報酬，需要什麼條件", "",
              "| 年報酬 | 業主盈餘未來十年每年須成長 | 歷史上達成的比例 |", "| --- | --- | --- |"]
    for rate, (easy, hard) in v.needed.items():
        often, seldom = v.odds[rate]
        lines.append(f"| {rate:.0%} | {easy:.1%} 至 {hard:.1%} | {seldom:.1f}% 至 {often:.1f}% |")
    return lines + ["", (f"歷史比例的對象為{v.reference}，來源為 {SOURCE}。這是同類公司的歷史比例，"
                    "不是這家公司成功的機率。"), ""]


def comparison_lines(expert: Expert, record: dict, sheet: FactSheet, peers: list[FactSheet],
                     tests: list[Comparison]) -> list[str]:
    """``expert`` is the one whose principles the comparisons decide."""
    lines = ["## 與自己的過去比較", "",
             "| 項目 | 年數 | 最早三年平均 | 最近三年平均 | 最低 | 最高 | 變化 |",
             "| --- | --- | --- | --- | --- | --- | --- |"]
    for p in past(sheet):
        unit = sheet.facts[p.id].unit
        change = "變好" if p.better else "變差"
        cells = " | ".join(_number(x, unit) for x in (p.early, p.late, p.lowest, p.highest))
        lines.append(f"| {p.name} | {p.years} | {cells} | {change} |")
    lines += ["", "## 與同業比較", ""]
    if peers:
        head = [sheet.ticker, *(p.ticker for p in peers), "同業中位數"]
        lines += [f"| 項目 | {' | '.join(head)} |", "| --- |" + " --- |" * len(head)]
        for id, name, _ in MEASURES:
            unit = sheet.facts[id].unit if id in sheet.facts else "%"
            values = [latest(sheet, id), *(latest(p, id) for p in peers), peer_median(peers, id)]
            lines.append(f"| {name} | {' | '.join(_number(x, unit) for x in values)} |")
        ends = "、".join(f"{p.ticker} {p.year_ends[max(p.year_ends)]}" for p in [sheet, *peers])
        lines += ["", f"各公司最近年度的截止日：{ends}。", ""]
    for p in record["peers"]:
        origin = "年報列名" if p["named_in_report"] else "非年報列名"
        state = "" if p["ticker"] in record["peers_used"] else "（資料無法使用，未納入）"
        lines.append(f"- {p['ticker']}（{origin}）{state}：{p['why']}")
    lines += ["", "## 由程式判定的比較", "", "| 原則 | 比較 | 結果 | 依據 |", "| --- | --- | --- | --- |"]
    names = {p.id: p.name for p in expert.principles}
    lines += [f"| {names[t.principle]} | {t.name} | {'有利' if t.good else '不利'} | {t.detail} |"
              for t in tests]
    lines += [f"| {names[id]} | 資料不足 | 無法判定 | 可比較的年數或項目太少 |"
              for id in ("returns_and_debt", "owner_earnings")
              if record["decided"].get(id) == "unclear"]
    return [*lines, ""]


PROBLEM_KIND = {"temporary": "公司描述為暫時", "lasting_outside": "可能持續的外部衝擊",
                "legal_regulatory": "法律或監管", "business_decline": "業務本身的衰退"}


def problem_lines(o: dict, sheet: FactSheet) -> list[str]:
    """The problems the filings report, sorted by kind; experts that do not sort them have none."""
    if not o.get("problems"):
        return []
    return ["", "## 財報提到的問題", "",
            *(f"- [{PROBLEM_KIND[p['kind']]}] {fill(p['text'], sheet)}{cited(p['answer_ids'])}"
              for p in o["problems"])]


def principle_lines(expert: Expert, opinion: dict, sheet: FactSheet,
                    decided: dict[str, str]) -> list[str]:
    lines = ["| 原則 | 判定 | 說明 | 公開依據 |", "| --- | --- | --- | --- |"]
    verdicts = {p["principle"]: p for p in opinion["principles"]}
    for p in expert.principles:
        if p.id in verdicts:
            v = verdicts[p.id]
            letters = "、".join(f"[{s.label}]({s.url})" for s in p.sources)
            text = fill(v["text"], sheet).replace("|", "／").replace("\n", " ")
            by = "（程式）" if p.id in decided else ""
            lines.append(f"| {p.name} | {VERDICT[v['verdict']]}{by} | {text}"
                         f"{cited(v['answer_ids'])} | {letters} |")
    return lines


def answer_lines(answers: list[dict]) -> list[str]:
    lines = []
    for a in answers:
        lines += [f"### {a['id']} {a['question']}", "",
                  (f"{_ANSWER[a['answer']]}。{a['finding']}（查核：{a['check']}；"
                  f"{_AGREEMENT[a['agreement']]}；閱讀 {len(a['passages_read'])} 段）"), ""]
        if a["agreement"] in ("differs", "conflict"):
            lines += [f"換句話問：{_ANSWER[a['second_answer']]}。{a['second_finding']}", ""]
        lines += _quotes(a, a.get("period"))
        if update := a.get("update"):
            lines += [(f"最新季報（截至 {update['period']}）：{STATUS[update['status']]}。"
                       f"{update['finding']}（查核：{update['check']}；"
                       f"閱讀 {len(update['passages_read'])} 段）"), "",
                      *_quotes(update, update["period"])]
    return lines


def _quotes(found: dict, quarter: str | None) -> list[str]:
    report = f"截至 {quarter} 的季報" if quarter else "年報"
    return [line for q in found["quotes"] for line in (
        f"> {q['quote']}", ">", f"> {report}第 {q.get('page', '？')} 頁，{q['passage']}", "")]


def figure_lines(figures: list[dict], sheet: FactSheet) -> list[str]:
    lines = ["| 代號 | 項目 | 年度 | 數值 | 來源 |", "| --- | --- | --- | --- | --- |"]
    for f in figures:
        source = f["source"] + (f"：{f['formula']}" if f["formula"] else "")
        lines.append(f"| {f['id']} | {f['label']} | {f['year']} | "
                     f"{sheet.facts[f['id']].show(f['year'])} | {source} |")
    return lines


def figures_used(text: str, sheet: FactSheet) -> list[dict]:
    """Every figure a text refers to, once, with where it comes from."""
    return [{"id": id, "year": year, "label": sheet.facts[id].label,
             "value": sheet.facts[id].values[year], "unit": sheet.facts[id].unit,
             "source": sheet.facts[id].source, "formula": sheet.facts[id].formula}
            for id, year in dict.fromkeys(references(text))
            if id in sheet.facts and year in sheet.facts[id].values]


def data_gap_lines(sheet: FactSheet, unconfirmed: list[str]) -> list[str]:
    lines = []
    if unconfirmed:
        lines.append(f"- 未能在年報中找到相同數字：{'、'.join(unconfirmed)}。")
    leases = latest(sheet, "N14")
    if leases and latest(sheet, "N9") is not None:
        lines.append(f"- 融資租賃負債為 {leases / 100:,.1f} 億美元，長期負債為 "
                     f"{latest(sheet, 'N9') / 100:,.1f} 億美元；負債相對淨利可能未計入前者。")
    if sheet.missing():
        lines.append(f"- SEC 結構化資料中缺少最新年度的數字：{'、'.join(sheet.missing())}。")
    return lines


def to_markdown(expert: Expert, record: dict, sheet: FactSheet, peers: list[FactSheet],
                tests: list[Comparison], valuation: Valuation | None, summary: list[str] | None = None) -> str:
    o = record["opinion"]
    lines = [
        f"# {record['ticker']}：{expert.title}", "",
        (f"分析日期 {record['analysis_date']}，模型 {record['model']}，"
        f"文件 {'、'.join(record['filings'])}。"), "",
        expert.disclaimer, "",
        (f"看法：{STANCE[o['stance']]}；信心：{CONFIDENCE[o['confidence']]}；"
        f"期限：{HORIZON[o['horizon']]}"), "", fill(o["plain_summary"], sheet), "",
        f"信心程度的理由：{fill(o['confidence_reason'], sheet)}", "", "## 主要理由", ""]
    for n, r in enumerate(o["reasons"], 1):
        lines.append(f"{n}. [{KIND[r['kind']]}] {fill(r['text'], sheet)}{cited(r['answer_ids'])}")
    lines += problem_lines(o, sheet)
    lines += ["", *(summary or [])] + (valuation_lines(valuation, sheet) if valuation else
                     ["## 股價與估計價值的差距", "", "缺少必要數字或業主盈餘為負，無法估算。", ""])
    lines += comparison_lines(expert, record, sheet, peers, tests)
    lines += ["## 各項原則", "", *principle_lines(expert, o, sheet, record["decided"])]
    lines += ["", "## 關鍵假設", "", fill(o["key_assumption"], sheet), "", "## 判斷錯誤的徵兆", ""]
    lines += [f"- {f['metric']}：{f['condition']}（{f['check_when']}）" for f in o["falsifiers"]]
    lines += ["", "## 缺少的資料", ""] + [f"- {fill(m, sheet)}" for m in o["missing_data"]]
    gaps = [a for a in record["answers"] if a.get("core") and a["answer"] in ("partly", "not_stated")]
    if gaps:
        lines += ["", "## 核心問題中未獲完整答案者", ""]
        lines += [f"- {a['id']} {a['question']}：{_ANSWER[a['answer']]}" for a in gaps]
    lines += ["", "## 年報與季報查詢結果", "", *answer_lines(record["answers"])]
    lines += ["## 引用的數字", "", *figure_lines(record["figures"], sheet)]
    lines += ["", "## 查核", ""]
    lines += [f"- 未通過：{p}" for p in record["problems"]] or ["- 程式查核的項目均通過。"]
    names = {p.id: p.name for p in expert.principles} | {"stance": "看法"}
    words = VERDICT | STANCE
    lines += [f"- 三次判斷不一致：{names[k]}（{'、'.join(words[x] for x in seen)}）。"
              for k, seen in record["not_unanimous"].items()]
    lines += data_gap_lines(sheet, record["unconfirmed"])
    lines += ["- 程式只能確認數字與引用存在，無法確認解讀正確。"]
    return "\n".join(lines) + "\n"
