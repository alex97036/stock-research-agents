"""The filings that were public when each of Berkshire's large decisions was made."""

from __future__ import annotations

import json
import time
from datetime import date, timedelta
from pathlib import Path

from ..rag.edgar import _get

# 8-K items, as SEC numbers them
ITEMS = {"1.01": "重大合約", "1.02": "終止重大合約", "1.03": "破產", "2.01": "完成收購或出售",
         "2.02": "公布業績", "2.03": "新增負債", "2.05": "重整或裁員", "2.06": "資產減損",
         "3.01": "下市通知", "4.01": "更換會計師", "4.02": "先前財報不可依賴",
         "5.02": "董事或高階主管異動", "5.03": "修改章程", "5.07": "股東會表決",
         "7.01": "依規定揭露", "8.01": "其他事件", "9.01": "財務報表與附件"}


def all_filings(cik: int, folder: Path) -> list[dict]:
    """Every filing SEC lists for a company, older pages included; saved after the first time."""
    path = folder / f"submissions-{cik}.json"
    if path.exists():
        return json.loads(path.read_text())
    first = json.loads(_get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json"))
    pages = [first["filings"]["recent"]]
    for extra in first["filings"].get("files", []):
        time.sleep(0.15)
        pages.append(json.loads(_get("https://data.sec.gov/submissions/" + extra["name"])))
    rows = [{"form": f, "filed": d, "accession": a, "period": p, "document": doc, "items": i}
            for page in pages
            for f, d, a, p, doc, i in zip(page["form"], page["filingDate"],
                                          page["accessionNumber"], page["reportDate"],
                                          page["primaryDocument"], page["items"], strict=True)]
    folder.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rows))
    return rows


def before(rows: list[dict], end: str, days: int = 180) -> dict:
    """The newest report filed by ``end``, and the 8-K items of the ``days`` before it."""
    reports = [r for r in rows if r["form"] in ("10-K", "10-Q") and r["filed"] <= end]
    start = str(date.fromisoformat(end) - timedelta(days=days))
    items: dict[str, int] = {}
    for r in rows:
        if r["form"] == "8-K" and start < r["filed"] <= end:
            for item in filter(None, r["items"].split(",")):
                items[item] = items.get(item, 0) + 1
    return {"report": max(reports, key=lambda r: r["filed"]) if reports else None, "items": items}
