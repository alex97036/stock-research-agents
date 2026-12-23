"""Hide which company a model is reading about, and put the names back in what it returns.

Every name, former name and ticker of the company and of its peers is replaced by a placeholder
such as [Co-1] before a prompt is sent. Each different spelling gets its own placeholder, so the
reply can be turned back exactly; quotations then still match the filing word for word.
"""

from __future__ import annotations

import re
import threading
from collections.abc import Callable

Ask = Callable[[str, str, dict], dict]

# Short names used in filings and the press, written down before the blind test was run.
SHORT = {
    "CHTR": ["Charter Communications", "Charter"], "DE": ["John Deere", "Deere"],
    "BNY": ["BNY Mellon", "Bank of New York Mellon", "Bank of New York", "BNY"],
    "KR": ["Kroger"], "MCK": ["McKesson"], "UNH": ["UnitedHealth Group", "UnitedHealth"],
    "MRK": ["Merck & Co.", "Merck"], "POOL": ["POOLCORP", "Pool Corporation"],
    "T": ["AT&T"], "COP": ["ConocoPhillips"], "GHC": ["Graham Holdings", "Washington Post"],
    "ABBV": ["AbbVie"], "UAL": ["United Airlines Holdings", "United Continental", "United Airlines"],
    "TMUS": ["T-Mobile US", "T-Mobile"], "KHC": ["Kraft Heinz", "Kraft", "Heinz"],
    "AXP": ["American Express", "Amex"], "DVA": ["DaVita"], "AMZN": ["Amazon.com", "Amazon"],
    "AON": ["Aon plc", "Aon"], "BAC": ["Bank of America", "BofA"],
    "DAL": ["Delta Air Lines", "Delta"],
}
_SUFFIX = re.compile(r",?\s+(inc|corp|corporation|co|company|plc|ltd|holdings|group|/[a-z]+/)\.?$",
                     re.IGNORECASE)


def variants(name: str) -> list[str]:
    """A registered name, and the name without its legal suffixes, such as MERCK & CO., INC."""
    found, name = [name.strip()], name.strip()
    while (shorter := _SUFFIX.sub("", name)) != name and shorter:
        found.append(shorter)
        name = shorter
    return [v for v in (f.rstrip(" &,") for f in found) if len(v) >= 3]


class Blind:
    def __init__(self) -> None:
        self._groups: list[tuple[str, re.Pattern]] = []
        self._hidden: dict[str, str] = {}  # spelling -> placeholder
        self._shown: dict[str, str] = {}  # placeholder -> spelling
        # Questions are answered in parallel threads, so new placeholders are made under a lock;
        # otherwise two spellings could get the same number.
        self._lock = threading.Lock()

    def add(self, label: str, names: list[str], ticker: str) -> None:
        """``label`` starts the placeholders: Co for the company, Peer1 and so on for peers."""
        # Exact, capital and title spellings only, so that "charter" or "delta" in ordinary
        # prose stays while "Charter" and "DELTA AIR LINES" go.
        words = sorted({w for n in names for v in variants(n) for w in (v, v.upper(), v.title())},
                       key=len, reverse=True)
        named = "|".join(r"\s+".join(map(re.escape, w.split())) for w in words)
        pattern = (rf"(?<![\w&]){named}(?![\w&])|" if named else "") + (
            rf"(?<![A-Za-z0-9]){re.escape(ticker)}(?![A-Za-z0-9])")
        self._groups.append((label, re.compile(pattern)))

    def _placeholder(self, label: str, spelling: str) -> str:
        with self._lock:
            if spelling not in self._hidden:
                n = sum(p.startswith(f"[{label}-") for p in list(self._shown)) + 1
                self._hidden[spelling] = f"[{label}-{n}]"
                self._shown[self._hidden[spelling]] = spelling
            return self._hidden[spelling]

    def hide(self, text: str) -> str:
        for label, pattern in self._groups:
            text = pattern.sub(lambda m, label=label: self._placeholder(label, m.group(0)), text)
        return text

    def found(self, text: str) -> list[str]:
        """Names still in ``text``; placeholders themselves do not count."""
        return sorted({m.group(0) for _, pattern in self._groups for m in pattern.finditer(text)
                       if not text[max(0, m.start() - 1):m.start()] in ("[", "-")})

    def show(self, value):
        """``value`` with every placeholder turned back, in any nesting of lists and dicts."""
        if isinstance(value, str):
            with self._lock:
                shown = dict(self._shown)
            return re.sub(r"\[[A-Za-z0-9]+-\d+\]", lambda m: shown.get(m.group(0), m.group(0)), value)
        if isinstance(value, list):
            return [self.show(v) for v in value]
        if isinstance(value, dict):
            return {k: self.show(v) for k, v in value.items()}
        return value

    def wrap(self, ask: Ask, sent: list[str] | None = None) -> Ask:
        """``ask`` as the model sees it: hidden going out, shown coming back. ``sent`` keeps
        every prompt as sent, so a test can look for names that slipped through."""
        def blind_ask(system: str, prompt: str, schema: dict) -> dict:
            system, prompt = self.hide(system), self.hide(prompt)
            if sent is not None:
                sent.append(system + "\n" + prompt)
            return self.show(ask(system, prompt, schema))
        return blind_ask
