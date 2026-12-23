"""Cases for a blind test of the value-investing expert, drawn by fixed rules before any is run.

The rules were changed after reading the filings at Berkshire's 32 largest decisions, so those
decisions, the companies they concern and the companies used to build the expert are left out.
"""

from __future__ import annotations

import random
import sqlite3
from collections.abc import Callable

SEED = 20261223
PER_GROUP = 4  # cases for each kind and period
DEVELOPED_ON = frozenset({"MSFT", "NVDA", "WMT", "KO"})
LEAST_HELD = 1e9  # a quarter with no decision counts only for a position this large


def _quarter(day: str) -> int:
    return int(day[:4]) * 4 + (int(day[5:7]) - 1) // 3


def period(day: str) -> str:
    return "2013-2019" if day <= "2019-12-31" else "2020-2025"


def pool(events: list[dict], read: set[str]) -> list[dict]:
    """Decisions and quiet quarters that had no part in forming the rules."""
    left_out = DEVELOPED_ON | read
    acted: dict[str, list[int]] = {}
    for e in events:
        if e["kind"] != "hold":
            acted.setdefault(e["ticker"], []).append(_quarter(e["end"]))
    found = []
    for e in events:
        if e["special"] or e["end"] > "2025-12-31" or e["ticker"] in left_out:
            continue
        if e["kind"] == "hold" and (e["value"] < LEAST_HELD or any(
                abs(_quarter(e["end"]) - q) <= 2 for q in acted.get(e["ticker"], ()))):
            continue  # a quiet quarter must be well away from any decision on the company
        found.append(e)
    return found


def priced(con: sqlite3.Connection) -> Callable[[str, str], bool]:
    """Whether the history database has a close in the ten days to the date."""
    def has(ticker: str, day: str) -> bool:
        return con.execute("SELECT 1 FROM prices WHERE ticker = ? AND day <= ? AND "
                           "day > date(?, '-10 day')", (ticker, day, day)).fetchone() is not None
    return has


def choose(events: list[dict], read: set[str], usable: Callable[[str, str], bool],
           seed: int = SEED) -> list[dict]:
    """``PER_GROUP`` of each kind in each period, at most one case per company and kind.

    A case without a share price at the time is passed over for the next in the drawn order."""
    rng = random.Random(seed)
    chosen = []
    for kind in ("buy", "sell", "hold"):
        for span in ("2013-2019", "2020-2025"):
            group = sorted((e for e in pool(events, read)
                            if e["kind"] == kind and period(e["end"]) == span),
                           key=lambda e: (e["ticker"], e["end"]))
            rng.shuffle(group)
            seen: set[str] = set()
            for e in group:
                if not usable(e["ticker"], e["start"]) or e["ticker"] in seen or any(c["ticker"] == e["ticker"] and c["kind"] == kind
                                              for c in chosen):
                    continue
                seen.add(e["ticker"])
                chosen.append({"case": f"C{len(chosen) + 1:02d}", "ticker": e["ticker"],
                               "kind": kind, "as_of": e["start"], "decided_by": e["end"],
                               "period": span})
                if len(seen) == PER_GROUP:
                    break
    return chosen
