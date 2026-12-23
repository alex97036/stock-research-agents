"""Ask ChatGPT through TradingAgents' own sign-in, so the plan is used and no API is paid for."""

from __future__ import annotations

import json
import os
import subprocess
import threading
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[3]
_PYTHON = Path(os.getenv("TRADINGAGENTS_PYTHON", _ROOT / "TradingAgents/.venv/bin/python"))
_BRIDGE = Path(__file__).with_name("chatgpt_bridge.py")
MODEL = os.getenv("EXPERT_MODEL", "gpt-6-sol")
QUICK_MODEL = os.getenv("TRADINGAGENTS_QUICK_MODEL", "gpt-6-luna")


def _call(request: dict, seconds: int = 600) -> dict:
    # -P keeps this folder off the import path, so its module names cannot shadow others.
    done = subprocess.run([_PYTHON, "-P", _BRIDGE], input=json.dumps(request), text=True, check=False,
                          capture_output=True, timeout=seconds)
    if done.returncode:
        raise RuntimeError(done.stderr.strip().splitlines()[-1] if done.stderr else "no reply")
    return json.loads(done.stdout)


def ask(system: str, prompt: str, schema: dict) -> dict:
    """One structured reply. The model is given no tools, so it sees only what is in the text."""
    reply = _call({"do": "ask", "model": MODEL, "system": system, "prompt": prompt,
                   "schema": schema})
    _record(schema["title"], reply.get("usage"))
    return reply["reply"]


_lock = threading.Lock()
usage_log: Path | None = None  # where each call's tokens are written, if anywhere


def _record(kind: str, used: dict | None) -> None:
    if usage_log:
        with _lock, usage_log.open("a", encoding="utf-8") as file:
            file.write(json.dumps({"kind": kind, "usage": used}) + "\n")


def usage_so_far() -> dict[str, dict[str, int]]:
    """Calls and tokens by kind of request, from this run's log."""
    total: dict[str, dict[str, int]] = {}
    lines = usage_log.read_text(encoding="utf-8").splitlines() if (
        usage_log and usage_log.exists()) else []
    for line in lines:
        call = json.loads(line)
        used = call["usage"] or {}
        row = total.setdefault(call["kind"], {"calls": 0, "input": 0, "cached": 0, "output": 0})
        row["calls"] += used.get("calls", 1)
        row["input"] += used.get("input_tokens", 0)
        row["cached"] += (used.get("input_token_details") or {}).get("cache_read", 0)
        row["output"] += used.get("output_tokens", 0)
    return total


def closes(ticker: str, as_of: str, days: int = 420) -> list[tuple[str, float]]:
    """Daily closes up to ``as_of``, oldest first."""
    found = _call({"do": "closes", "ticker": ticker, "as_of": as_of, "days": days})["closes"]
    if not found:
        raise LookupError(f"no share price of {ticker} was found for {as_of}")
    return [(day, close) for day, close in found]


def price_history(ticker: str, start: str) -> tuple[list, list]:
    """Daily closes since ``start``, in the prices of each day, and share splits."""
    found = _call({"do": "history", "ticker": ticker, "start": start})
    if not found["closes"]:
        raise LookupError(f"no share price of {ticker} was found")
    return found["closes"], found["splits"]


def price(ticker: str, as_of: str) -> dict:
    day, close = closes(ticker, as_of, 7)[-1]
    return {"price": close, "day": day}


def tradingagents(ticker: str, as_of: str, folder: Path, provider: str = "chatgpt",
                  deep: str = MODEL, quick: str = QUICK_MODEL) -> dict:
    """TradingAgents' own run, which resumes in ``folder`` if it was stopped there."""
    done = _call({"do": "tradingagents", "ticker": ticker, "as_of": as_of,
                  "folder": str(folder.resolve()), "provider": provider, "deep": deep,
                  "quick": quick}, 3600)
    _record("TradingAgents", done.pop("usage", None))
    return done
