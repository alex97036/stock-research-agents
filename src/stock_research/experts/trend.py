"""What the share price has done, worked out by program so that no model reads a chart."""

from __future__ import annotations

from datetime import date, timedelta

from .facts import Fact


def _change(closes: list[tuple[str, float]], days: int) -> float | None:
    """The change since the last close at least ``days`` calendar days ago."""
    start = str(date.fromisoformat(closes[-1][0]) - timedelta(days=days))
    before = [close for day, close in closes if day <= start]
    return 100 * (closes[-1][1] / before[-1] - 1) if before else None


def _averages(closes: list[tuple[str, float]]) -> dict[int, float | None]:
    values = [close for _, close in closes]
    return {n: sum(values[-n:]) / n if len(values) >= n else None for n in (50, 200)}


def figures(closes: list[tuple[str, float]]) -> dict[str, Fact]:
    """T figures an expert can cite. ``closes`` run from oldest to newest."""
    day, last = closes[-1]
    start = str(date.fromisoformat(day) - timedelta(days=365))
    high, average = max(close for d, close in closes if d >= start), _averages(closes)
    rows = [("Average close of the last 50 trading days", "USD", average[50]),
            ("Average close of the last 200 trading days", "USD", average[200]),
            ("Highest close in the last twelve months", "USD", high),
            ("How far the share price is below that highest close", "%", 100 * (1 - last / high)),
            ("Share price change over three months", "%", _change(closes, 91)),
            ("Share price change over twelve months", "%", _change(closes, 365))]
    return {f"T{n}": Fact(f"T{n}", f"{label}, to {day}", unit, {int(day[:4]): value},
                          "Yahoo Finance daily closes")
            for n, (label, unit, value) in enumerate(rows, 1) if value is not None}


def verdict(closes: list[tuple[str, float]]) -> str:
    """Whether the market agrees: above both the 50-day and the 200-day average, or below both.

    That rule is this project's own; no interview states it.
    """
    averages = _averages(closes).values()
    if None in averages:
        return "unclear"
    above = [closes[-1][1] > a for a in averages]
    return "met" if all(above) else "mixed" if any(above) else "not_met"
