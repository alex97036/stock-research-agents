"""Build the tech sample and compare the definitions of a good company.

SEC_EDGAR_USER_AGENT="name contact" python -m stock_research.tech universe
SEC_EDGAR_USER_AGENT="name contact" python -m stock_research.tech validate
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from statistics import mean, median

from ..rag.edgar import company_facts
from .annual import merged
from .definitions import DEFINITIONS, outcomes, scores, thirds
from .universe import companies_by_sic, largest

FIRST, LAST = 2010, 2021
PERIODS = {"2010-2015": range(2010, 2016), "2016-2021": range(2016, 2022)}
# One company under successive SEC numbers, oldest first.
CHAINS = [[1288776, 1652044],  # Google became Alphabet in 2015
          [1441634, 1649338, 1730168]]  # Avago, Broadcom Pte. and Broadcom Inc.
LATER = 5


def _chain(cik: int) -> list[int]:
    return next((c for c in CHAINS if cik in c), [cik])


def _universe(args: argparse.Namespace) -> None:
    folder = args.data / "tech"
    tech = companies_by_sic(folder / "sic")
    years = {str(y): largest(y, tech, folder) for y in range(FIRST, LAST + 1)}
    (folder / "universe.json").write_text(json.dumps(years, indent=1))
    print(f"{len({r['cik'] for rows in years.values() for r in rows})} companies")


def _history(cik: int, folder: Path, as_of: str) -> tuple[list[str], list[dict]]:
    years = merged([company_facts(c, folder, "") for c in _chain(cik)], as_of)
    return list(years), list(years.values())


def compute(data: Path) -> dict[str, dict]:
    """Year -> company -> scores under each definition, group, and outcomes."""
    universe = json.loads((data / "tech" / "universe.json").read_text())
    facts = data / "facts"
    found = {}
    for year in range(FIRST, LAST + 1):
        rows = universe[str(year)]
        now, then = f"{year}-06-30", f"{year + LATER}-06-30"
        start = {str(r["cik"]): _history(r["cik"], facts, now) for r in rows}
        start = {c: v for c, v in start.items() if v[1]}
        later = {c: _history(int(c), facts, then) for c in start}
        value = {str(r["cik"]): r["float"] for r in rows}
        score = scores({c: (h, value[c]) for c, (_, h) in start.items()})
        groups = {d: thirds(score[d]) for d in DEFINITIONS}
        result = outcomes(start, later, then)
        found[str(year)] = {
            c: {"name": next(r["name"] for r in rows if str(r["cik"]) == c),
                "year_end": start[c][0][-1],
                **{d: score[d].get(c) for d in DEFINITIONS},
                **{f"{d}_group": groups[d].get(c) for d in DEFINITIONS},
                **result[c]}
            for c in start}
    return found


def _rate(rows: list[dict], gone: bool | None) -> float | None:
    values = [r["R1"] if not r["gone"] else gone for r in rows]
    values = [v for v in values if v is not None]
    return mean(values) if values else None


def compare(found: dict[str, dict]) -> dict[str, dict[str, dict[str, float | None]]]:
    """Definition -> period -> mean over years of (top third less bottom third).

    R1 with gone companies left out (``R1``), counted as kept (``R1_kept``) and as failed
    (``R1_failed``); and the median five-year revenue growth (``R2``).
    """
    out: dict[str, dict] = {}
    for d in DEFINITIONS:
        out[d] = {}
        for period, years in PERIODS.items():
            gaps: dict[str, list[float]] = {"R1": [], "R1_kept": [], "R1_failed": [], "R2": []}
            for year in years:
                rows = found[str(year)].values()
                top = [r for r in rows if r[f"{d}_group"] == "top"]
                bottom = [r for r in rows if r[f"{d}_group"] == "bottom"]
                for key, gone in (("R1", None), ("R1_kept", True), ("R1_failed", False)):
                    a, b = _rate(top, gone), _rate(bottom, gone)
                    if a is not None and b is not None:
                        gaps[key].append(a - b)
                g_top = [r["R2"] for r in top if r["R2"] is not None]
                g_bottom = [r["R2"] for r in bottom if r["R2"] is not None]
                if g_top and g_bottom:
                    gaps["R2"].append(median(g_top) - median(g_bottom))
            out[d][period] = {k: (mean(v) if v else None) for k, v in gaps.items()}
            out[d][period]["years"] = len(gaps["R1"])
    return out


def hypotheses(gap: dict[str, dict]) -> dict[str, dict[str, bool]]:
    """H1 to H4 as fixed in docs/tech-choice.md, on the R1 gap; each must hold in both periods."""
    def r1(d: str, p: str) -> float:
        return gap[d][p]["R1"]

    out: dict[str, dict[str, bool]] = {}
    for p in PERIODS:
        out[p] = {f"H1 {d}": r1(d, p) >= 0.15 for d in ("D2", "D3", "D6")}
        out[p]["H2"] = r1("D7", p) > r1("D2", p)
        out[p]["H3"] = r1("D1", p) >= r1("D2", p) - 0.05
        out[p]["H4"] = all(r1("D8", p) < r1(d, p) for d in ("D2", "D3", "D6"))
    return {h: {p: out[p][h] for p in PERIODS} | {"both": all(out[p][h] for p in PERIODS)}
            for h in out[next(iter(PERIODS))]}


def _validate(args: argparse.Namespace) -> None:
    found = compute(args.data)
    gap = compare(found)
    held = hypotheses(gap)
    path = args.data / "tech" / "validation.json"
    path.write_text(json.dumps({"companies": found, "gaps": gap, "hypotheses": held}, indent=1))
    for d in DEFINITIONS:
        line = "  ".join(f"{p}: R1 {v['R1']:+.2f} (kept {v['R1_kept']:+.2f}, failed "
                         f"{v['R1_failed']:+.2f}), R2 {v['R2']:+.2f}, {v['years']} years"
                         for p, v in gap[d].items())
        print(f"{d}  {line}")
    for h, result in held.items():
        print(h, result)
    print(f"Saved {path}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m stock_research.tech")
    parser.add_argument("--data", type=Path, default=Path("data"))
    commands = parser.add_subparsers(required=True)
    commands.add_parser("universe", help="each year's 30 largest tech companies"
                        ).set_defaults(run=_universe)
    commands.add_parser("validate", help="score the definitions and compare outcomes"
                        ).set_defaults(run=_validate)
    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
