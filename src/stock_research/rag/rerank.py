"""Reorder passages by how likely a local model thinks each one answers the question."""

from __future__ import annotations

import json
import math
import os
import urllib.request

from .index import Passage

MODEL = "qwen3:8b"
_PROMPT = """Question about a company: {question}

Passage from its annual report, under the heading "{heading}":
{text}

Does this passage contain information that answers the question? Answer Yes or No."""


def score_from_logprobs(top: list[dict]) -> float:
    """Log-odds of yes over no, adding up spellings such as "Yes" and " yes"."""
    mass = {"yes": 0.0, "no": 0.0}
    for entry in top:
        word = entry["token"].strip().lower()
        if word in mass:
            mass[word] += math.exp(entry["logprob"])
    return math.log(mass["yes"] + 1e-30) - math.log(mass["no"] + 1e-30)


def chat(prompt: str, **request: object) -> dict:
    """One answer from the local model, without its thinking step."""
    body = json.dumps({"model": MODEL, "think": False, "stream": False,
                       "messages": [{"role": "user", "content": prompt}], **request}).encode()
    host = os.getenv("OLLAMA_HOST_URL", "http://localhost:11434")
    call = urllib.request.Request(f"{host}/api/chat", data=body,
                                  headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(call, timeout=300) as response:
        return json.load(response)


def score(question: str, passage: Passage) -> float:
    prompt = _PROMPT.format(question=question, heading=passage.heading, text=passage.text)
    answer = chat(prompt, logprobs=True, top_logprobs=20,
                  options={"temperature": 0, "num_predict": 1, "num_ctx": 4096})
    return score_from_logprobs(answer["logprobs"][0]["top_logprobs"])


def rerank(question: str, passages: list[Passage]) -> list[tuple[float, Passage]]:
    """Best first; equal scores keep the search order."""
    scored = [(score(question, passage), passage) for passage in passages]
    return sorted(scored, key=lambda pair: -pair[0])
