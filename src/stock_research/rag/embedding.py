"""Embeddings from a local Ollama model, so filings and queries stay on this machine."""

from __future__ import annotations

import json
import os
import urllib.request

import numpy as np

MODEL = "qwen3-embedding:0.6b"
# The model card asks for an instruction on queries and none on documents.
_INSTRUCTION = ("Instruct: Given a question about a company, retrieve passages from its annual "
                "report that answer the question\nQuery: ")


def _embed(texts: list[str]) -> np.ndarray:
    host = os.getenv("OLLAMA_HOST_URL", "http://localhost:11434")
    body = json.dumps({"model": MODEL, "input": texts}).encode()
    request = urllib.request.Request(f"{host}/api/embed", data=body,
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=300) as response:
        vectors = np.array(json.load(response)["embeddings"], dtype=np.float32)
    return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)


def embed_documents(texts: list[str], batch: int = 32) -> np.ndarray:
    return np.vstack([_embed(texts[i:i + batch]) for i in range(0, len(texts), batch)])


def embed_query(question: str) -> np.ndarray:
    return _embed([_INSTRUCTION + question])[0]
