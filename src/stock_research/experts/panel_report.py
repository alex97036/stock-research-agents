"""The report of a discussion: one page first, then the reasoning, then the evidence."""

from __future__ import annotations

import json
import re

from . import contrarian, trading
from .buffett import EXPERT as BUFFETT
from .case import Case
from .engine import newer
from .facts import FactSheet
from .facts import fill as fill_figures
from .panel import EXPERTS, TITLES
from .panel import NAMES as _SHORT
from .quarters import markdown as quarter_lines
from .report import (
    CONFIDENCE,
    HORIZON,
    KIND,
    STANCE,
    VERDICT,
    answer_lines,
    cited,
    comparison_lines,
    data_gap_lines,
    figure_lines,
    figures_used,
    principle_lines,
    problem_lines,
    valuation_lines,
)
from .snapshot import markdown as snapshot_lines

_SEVERITY = {"low": "低", "medium": "中", "high": "高"}
_RESPONSE = {"accept": "接受", "partly_accept": "部分接受", "reject": "不接受"}
_COMES_FROM = {"fact": "事實", "assumption": "假設", "horizon": "投資期限"}
_REPORTS = {"final_trade_decision": "最終決策", "fundamentals_report": "基本面報告",
            "market_report": "技術面報告"}
_WORK = {"Questions": "提出問題", "Reworded": "改寫問題", "Found": "閱讀年報", "Answers": "回答問題",
         "Updates": "核對最新季報",
         "Opinion": "專家判斷", "Restated": "轉換 TradingAgents 結果", "Challenges": "反方質疑",
         "Replies": "專家回應", "Minutes": "整理共識與分歧", "Peers": "選擇同業"}


_LARGE = re.compile(r"[$]?(\d[\d,]*(?:\.\d+)?)\s*(trillion|billion|million)(?:\s*美元)?")
_IN_YI = {"trillion": 10_000, "billion": 10, "million": 0.01}


def in_yi(text: str) -> str:
    """Large sums in 億, as elsewhere in the report. TradingAgents writes them in billions."""
    def shown(match: re.Match) -> str:
        number = match[1]
        value = float(number.replace(",", "")) * _IN_YI[match[2]]
        # As many decimals as the original was exact to, so that nothing looks more precise.
        places = max(0, len(number.partition(".")[2]) - {"trillion": 4, "billion": 1}.get(match[2], -2))
        return f"{value:,.{places}f} 億美元"
    return _LARGE.sub(shown, text)


def fill(text: str, sheet: FactSheet) -> str:
    return in_yi(fill_figures(text, sheet))


def _cell(text: str) -> str:
    return text.replace("|", "／").replace("\n", " ")


def _point(id: str) -> str:
    expert, _, part = id.partition(":")
    return f"{_SHORT[expert]}的" + ("關鍵假設" if part == "assumption" else f"理由 {part}")


def _moved(state: dict, id: str) -> str:
    """The stance now, and the one before if a challenge changed it."""
    reply = state.get("replies", {}).get(id)
    before = state["opinions"][id]["opinion"]["stance"]
    if not reply or reply["after"] == before:
        return STANCE[before]
    return f"{STANCE[before]} → {STANCE[reply['after']]}（回應質疑後）"


def _problems(state: dict) -> list[str]:
    found = [f"{_SHORT[id]}：{p}" for id, made in state["opinions"].items() for p in made["problems"]]
    found += [f"反方：{p}" for p in state["discussion"]["challenges"]["problems"]]
    found += [f"{_SHORT[id]}的回應：{p}" for id, reply in state.get("replies", {}).items()
              for p in reply["problems"]]
    return found + [f"共識與分歧：{p}" for p in state["discussion"]["summary"]["problems"]]


def _latest(case: Case, answers: list[dict]) -> list[str]:
    """How far the text that was searched reaches, and what the quarterly report changed."""
    end = case.sheet.year_ends[max(case.sheet.year_ends)]
    updates = [a for a in answers if "update" in a]
    if not updates:
        return [(f"- 注意：文件內容的查詢僅涵蓋截至 {end} 的年報；{case.snap.now.end} 的季報只採用財務數字，"
                "因此承諾、訴訟與風險等內容可能已經改變。")] if case.snap.now.end > end else []
    changed = [a["id"] for a in updates if newer(a) and a["update"]["status"] == "changed"]
    failed = sum(a["update"]["check"] != "passed" for a in updates)
    return [f"- 文件內容已核對至 {updates[0]['update']['period']} 的季報：{len(updates)} 題年報答案中，"
            f"{len(changed)} 題已有新的內容"
            + (f"（{'、'.join(changed)}）" if changed else "")
            + (f"；{failed} 題的核對未通過程式查核，未採用" if failed else "") + "。"]


def _first_page(case: Case, state: dict, answers: list[dict]) -> list[str]:
    sheet, snap, talk = case.sheet, case.snap, state["discussion"]
    summary, over = talk["summary"], talk["challenges"]["overturn"]
    lines = ["## 一頁摘要", "", fill(summary["business"]["text"], sheet), ""]
    results = "；".join(f"{s.name}：{s.result}" for s in snap.standards)
    lines += [f"- 公司體質（程式判定）：{results}。"]
    if snap.price:
        low, high = snap.price.fair
        lines.append(f"- 價格（程式計算）：{snap.price.verdict()}。股價 {snap.price.close:,.2f} 美元，"
                     f"合理價約 {low:,.0f} 至 {high:,.0f} 美元，不確定性{snap.price.uncertainty}。")
    lines += ["", "| 專家 | 看法 | 信心 | 期限 | 一句話 |", "| --- | --- | --- | --- | --- |"]
    for id, made in state["opinions"].items():
        o = made["opinion"]
        lines.append(f"| {_SHORT[id]} | {_moved(state, id)} | {CONFIDENCE[o['confidence']]} | "
                     f"{HORIZON[o['horizon']]} | {_cell(fill(o['plain_summary'], sheet))} |")
    lines += ["", "各專家的原則與期限不同，因此不計算總分，也不以多數決定結論；最後的判斷由讀者作出。", ""]
    for kind, name in (("agreements", "最重要的共識"), ("differences", "最重要的分歧")):
        first = summary[kind][0]["text"] if summary[kind] else "未發現。"
        lines.append(f"- {name}：{fill(first, sheet)}")
    lines.append(f"- 最可能推翻主要論點的情況：{fill(over['text'], sheet)}"
                 f"（檢視時點：{over['check_when'].rstrip('。')}）")
    failed = _problems(state)
    for id, made in state["opinions"].items():
        if gaps := made["opinion"]["missing_data"]:
            lines.append(f"- {_SHORT[id]}缺少的資料：{fill(gaps[0], sheet).rstrip('。；')}"
                         + (f"（另有 {len(gaps) - 1} 項，見專家觀點）。" if len(gaps) > 1 else "。"))
    lines += _latest(case, answers)
    lines.append(f"- 未通過程式查核的項目：{len(failed)} 項"
                 + ("，列於文末。" if failed else "。"))
    doubtful = state.get("trading_checks", {}).get("final_trade_decision", {}).get("unsourced")
    if doubtful:
        lines.append(f"- TradingAgents 最終決策另有 {len(doubtful)} 個數字，程式無法在其查詢資料中找到，"
                     "列於文末。")
    return [*lines, ""]


def _opinion(case: Case, state: dict, id: str) -> list[str]:
    made, sheet = state["opinions"][id], case.sheet
    o = made["opinion"]
    lines = [f"### {TITLES[id]}", ""]
    if id in EXPERTS:
        lines += [EXPERTS[id].disclaimer, ""]
    rating = f"；原版評等：{made['original_rating']}" if "original_rating" in made else ""
    lines += [(f"看法：{STANCE[o['stance']]}；信心：{CONFIDENCE[o['confidence']]}"
               f"（{fill(o['confidence_reason'], sheet)}）；期限：{HORIZON[o['horizon']]}{rating}"),
              "", fill(o["plain_summary"], sheet), ""]
    for n, r in enumerate(o["reasons"], 1):
        lines.append(f"{n}. [{KIND[r['kind']]}] {fill(r['text'], sheet)}{cited(r['answer_ids'])}")
        lines += [f"   > {' '.join(q.split())}" for q in r.get("quotes", [])]
    lines += problem_lines(o, sheet)
    lines += ["", f"關鍵假設：{fill(o['key_assumption'], sheet)}", "", "缺少的資料：", ""]
    lines += [f"- {fill(m, sheet)}" for m in o["missing_data"]] or ["- 專家未列出。"]
    lines.append("")
    if id in EXPERTS:
        decided = state["decided"]
        lines += [*principle_lines(EXPERTS[id], o, sheet, decided), ""]
    if id == trading.ID:
        lines += ["原版最終決策如下，未經翻譯；其中的進場價、停損與部位為 TradingAgents 的意見，不是本報告的建議。",
                  "", *[f"> {line}".rstrip() for line in
                        state["runs"][id]["final_trade_decision"].splitlines()], ""]
    return lines


def _discussion(case: Case, state: dict) -> list[str]:
    sheet, talk = case.sheet, state["discussion"]
    lines = ["### 共識與分歧", "", "| 類型 | 內容 | 依據 | 分歧來自 |", "| --- | --- | --- | --- |"]
    for kind, name in (("agreements", "共識"), ("differences", "分歧")):
        lines += [f"| {name} | {_cell(fill(x['text'], sheet))}{cited(x['answer_ids'])} | "
                  f"{'、'.join(_point(p) for p in x['points'])} | "
                  f"{_COMES_FROM.get(x.get('comes_from', ''), '')} |"
                  for x in talk["summary"][kind]]
    lines += ["", "### 反方質疑與回應", "", "反方只提出質疑，不表示看法；每位專家回應一次。", ""]
    replies = {r["id"]: r for reply in state.get("replies", {}).values() for r in reply["replies"]}
    types = {p.id: p.name for p in contrarian.READER.principles}
    for c in talk["challenges"]["challenges"]:
        lines += [(f"#### {c['id']}　質疑{_point(c['target'])}（{types[c['type']]}，"
                   f"嚴重程度{_SEVERITY[c['severity']]}）"), "",
                  f"{fill(c['argument'], sheet)}{cited(c['answer_ids'])}", ""]
        if r := replies.get(c["id"]):
            lines += [(f"回應：{_RESPONSE[r['response']]}。{fill(r['reason'], sheet)}"
                       f"{cited(r['answer_ids'])}"), ""]
    for id, reply in state.get("replies", {}).items():
        lines.append(f"- {_SHORT[id]}：{_moved(state, id)}。{fill(reply['stance_reason'], sheet)}"
                     f"{cited(reply['stance_answer_ids'])}")
        if reply["withheld"]:
            lines.append(f"  - 模型曾改為{STANCE[reply['withheld']]}，但未通過查核，因此維持原看法。")
    if trading.ID in state.get("replies", {}):
        lines.append("- TradingAgents 的回應由模型依其最終決策代為撰寫，評等維持原版結果。")
    return [*lines, ""]


def _usage(used: dict[str, dict[str, int]]) -> list[str]:
    lines = ["| 工作 | 呼叫次數 | 輸入 token | 其中快取 | 輸出 token |", "| --- | --- | --- | --- | --- |"]
    rows = [*used.items(), ("合計", {key: sum(row[key] for row in used.values())
                                   for key in ("calls", "input", "cached", "output")})]
    return lines + [f"| {_WORK.get(kind, kind)} | " + " | ".join(
        f"{row[key]:,}" for key in ("calls", "input", "cached", "output")) + " |"
        for kind, row in rows]


def _checks(case: Case, state: dict) -> list[str]:
    lines = [f"- 未通過：{p}" for p in _problems(state)] or ["- 程式查核的項目均通過。"]
    if state.get("times") == 1:
        lines.append("- 每位專家只判斷一次，未檢查重複判斷時結論是否相同。")
    for id, made in state["opinions"].items():
        if id not in EXPERTS:
            continue
        names = {p.id: p.name for p in EXPERTS[id].principles} | {"stance": "看法"}
        lines += [f"- {_SHORT[id]}三次判斷不一致：{names[k]}"
                  f"（{'、'.join((VERDICT | STANCE)[x] for x in seen)}）。"
                  for k, seen in made["not_unanimous"].items()]
    for name, found in state.get("trading_checks", {}).items():
        if found["unsourced"]:
            lines.append(f"- TradingAgents {_REPORTS[name]}中，未在其工具資料找到的數字："
                         f"{'、'.join(found['unsourced'])}。可能為計算值、門檻或錯誤，須人工確認。")
        if found["indicators"]:
            lines.append(f"- TradingAgents {_REPORTS[name]}提及但未查詢的指標："
                         f"{'、'.join(found['indicators'])}。")
    return [*lines, *data_gap_lines(case.sheet, case.unconfirmed),
            "- 程式只能確認數字與引用存在，無法確認解讀正確。"]


def to_markdown(case: Case, state: dict, answers: list[dict], filings: list[str],
                model: str, used: dict[str, dict[str, int]] | None = None) -> str:
    sheet, views = case.sheet, state["opinions"]
    lines = [f"# {case.ticker}：多位專家的研究報告", "",
             f"分析日期 {case.as_of}，股價日期 {case.price_day}，模型 {model}，文件 {'、'.join(filings)}。",
             "", "本報告為研究結果與試算，並非投資建議；各觀點由模型撰寫，不代表任何真實人物的意見。", "",
             *_first_page(case, state, answers), *snapshot_lines(case.snap),
             *quarter_lines(case.sheet, case.history_gaps), "## 專家觀點", ""]
    for id in views:
        lines += _opinion(case, state, id)
    lines += ["## 討論", "", *_discussion(case, state), "## 下一季應觀察的項目", ""]
    for id, made in views.items():
        lines += [f"- {f['metric']}：{f['condition']}（{f['check_when']}；{_SHORT[id]}）"
                  for f in made["opinion"]["falsifiers"]]
    lines += ["", *(valuation_lines(case.valuation, sheet) if case.valuation else [])]
    lines += ["# 證據附錄", ""]
    record = {"peers": case.chosen, "peers_used": [p.ticker for p in case.peers],
              "decided": case.decided}
    lines += comparison_lines(BUFFETT, record, sheet, case.peers, case.tests)
    lines += ["## 年報與季報查詢結果", "",
              "編號開頭 Q 為價值投資觀點的問題，G 為題材與成長觀點，X 為反方，U 為只查最新季報的固定問題；答案由各專家共用。", "",
              *answer_lines(answers), "## 引用的數字", "",
              *figure_lines(figures_used(json.dumps(state, ensure_ascii=False), sheet), sheet),
              "", "## 查核", "", *_checks(case, state)]
    if used:
        lines += ["", "## 模型用量", "", *_usage(used)]
    return "\n".join(lines) + "\n"
