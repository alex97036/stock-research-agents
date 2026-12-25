"""Run the error-injection test of the verifier.

python -m stock_research.verifier --backend local --repeats 3
python -m stock_research.verifier --score
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from statistics import mean

from .check import passes, verify

CASES = Path("evals/verifier/cases.json")
OUT = Path("runs/verifier")
CATCH, FALSE_ALARM = 0.80, 0.15  # fixed in docs/verifier.md on 2026-12-26


def score(cases: list[dict], verdicts: dict[str, dict]) -> dict[str, float]:
    wrong = [c for c in cases if c["kind"] != "correct"]
    right = [c for c in cases if c["kind"] == "correct"]
    out = {"catch": mean(not passes(verdicts[c["id"]]["verdict"]) for c in wrong),
           "false_alarm": mean(not passes(verdicts[c["id"]]["verdict"]) for c in right)}
    for kind in sorted({c["kind"] for c in wrong}):
        out[f"catch_{kind}"] = mean(not passes(verdicts[c["id"]]["verdict"])
                                    for c in wrong if c["kind"] == kind)
    return out


def _run(args: argparse.Namespace) -> None:
    cases = json.loads(CASES.read_text())["cases"]
    items = [{k: c[k] for k in ("id", "question", "claim", "quotes")} for c in cases]
    OUT.mkdir(parents=True, exist_ok=True)
    for repeat in range(1, args.repeats + 1):
        path = OUT / f"{args.backend}-{repeat}.json"
        if path.exists():  # a finished repeat is kept, so a stopped run resumes
            continue
        verdicts = verify(items, args.backend)
        path.write_text(json.dumps(verdicts, ensure_ascii=False, indent=1))
        print(path, score(cases, verdicts))


def _score(_: argparse.Namespace) -> None:
    cases = json.loads(CASES.read_text())["cases"]
    for backend in ("local", "chatgpt", "claude"):
        runs = sorted(OUT.glob(f"{backend}-*.json"))
        if not runs:
            continue
        results = [score(cases, json.loads(p.read_text())) for p in runs]
        avg = {k: mean(r[k] for r in results) for k in results[0]}
        worst_catch = min(r["catch"] for r in results)
        worst_alarm = max(r["false_alarm"] for r in results)
        held = avg["catch"] >= CATCH and avg["false_alarm"] <= FALSE_ALARM
        print(f"{backend}: {len(runs)} runs, catch {avg['catch']:.0%} (worst {worst_catch:.0%}), "
              f"false alarms {avg['false_alarm']:.0%} (worst {worst_alarm:.0%}), "
              + ", ".join(f"{k[6:]} {v:.0%}" for k, v in avg.items() if k.startswith("catch_"))
              + f" -> {'meets' if held else 'misses'} the thresholds")


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m stock_research.verifier")
    parser.add_argument("--backend", choices=("local", "chatgpt", "claude"), default="local")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--score", action="store_true", help="score the saved runs")
    args = parser.parse_args()
    (_score if args.score else _run)(args)


if __name__ == "__main__":
    main()
