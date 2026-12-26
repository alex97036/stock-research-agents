"""A verifier agent: does each quotation support the sentence that cites it?

The program already shows that figures and quotations exist (``experts/checks.py``). Whether a
quotation was read correctly needs a reader; this one is a different model from the writer
where possible, so that the two are less likely to make the same mistake. See docs/verifier.md.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable

from ..experts import model
from ..rag import rerank

VERDICTS = ("supported", "partly", "unsupported", "cannot_tell")
BATCH = 10  # sentences per call; a report of 20 to 30 sentences then needs at most three calls

SYSTEM = """You check an analyst's sentences against the quotations from a company's filing that
each sentence cites. Judge only from the quotations given; do not use what you know about the
company. For each sentence answer:
- supported: every statement in the sentence follows from the quotations, including directions
  (increase or decrease), periods and years, and amounts.
- partly: some statements follow, but the sentence also concludes, predicts or generalises more
  than the quotations say.
- unsupported: the quotations say something different, contradict the sentence, refer to another
  period, or do not concern its subject.
- cannot_tell: the quotations are too incomplete to judge.
A sentence that says the filing does not state something is supported when the quotations indeed
do not state it. Give a one-sentence reason in the language of the sentence."""

SCHEMA = {
    "title": "verification",
    "type": "object",
    "properties": {"checks": {"type": "array", "items": {
        "type": "object",
        "properties": {"id": {"type": "string"}, "verdict": {"type": "string", "enum": list(VERDICTS)},
                       "reason": {"type": "string"}},
        "required": ["id", "verdict", "reason"], "additionalProperties": False}}},
    "required": ["checks"],
    "additionalProperties": False,
}


def prompt(items: list[dict]) -> str:
    """``items`` hold id, question, claim and quotes."""
    parts = []
    for item in items:
        quotes = "\n".join(f'  "{q}"' for q in item["quotes"])
        parts.append(f"[{item['id']}] Question asked of the filing: {item['question']}\n"
                     f"Sentence: {item['claim']}\nQuotations:\n{quotes}")
    return "\n\n".join(parts) + "\n\nReturn one check for every id above."


def _local(system: str, text: str) -> dict:
    reply = rerank.chat(f"{system}\n\n{text}", format=SCHEMA,
                        options={"temperature": 0.6, "num_ctx": 16384})
    return json.loads(reply["message"]["content"])


def _chatgpt(system: str, text: str) -> dict:
    return model.ask(system, text, SCHEMA)


def _claude(system: str, text: str) -> dict:
    """Claude through the official Claude Code command, with no tools and no saved session."""
    done = subprocess.run(
        ["claude", "-p", "--output-format", "json", "--tools", "", "--no-session-persistence",
         "--system-prompt", system, "--json-schema", json.dumps(SCHEMA)],
        input=text, text=True, capture_output=True, timeout=600, check=False)
    if done.returncode:
        raise RuntimeError(done.stderr.strip()[-300:] or "claude gave no reply")
    result = json.loads(done.stdout)
    if result.get("structured_output"):
        return result["structured_output"]
    body = result.get("result", "")
    return json.loads(body[body.find("{"):body.rfind("}") + 1])


BACKENDS: dict[str, Callable[[str, str], dict]] = {
    "local": _local, "chatgpt": _chatgpt, "claude": _claude}


def verify(items: list[dict], backend: str) -> dict[str, dict]:
    """id -> {"verdict", "reason"}; an id the model left out is marked cannot_tell."""
    ask = BACKENDS[backend]
    found: dict[str, dict] = {}
    for start in range(0, len(items), BATCH):
        batch = items[start:start + BATCH]
        reply = ask(SYSTEM, prompt(batch))
        wanted = {item["id"] for item in batch}
        for check in reply.get("checks", []):
            if check.get("id") in wanted and check.get("verdict") in VERDICTS:
                found[check["id"]] = {"verdict": check["verdict"], "reason": check.get("reason", "")}
        for missing in wanted - found.keys():
            found[missing] = {"verdict": "cannot_tell", "reason": "left out by the verifier"}
    return found


def passes(verdict: str) -> bool:
    return verdict == "supported"
