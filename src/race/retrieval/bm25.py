"""BM25 lexical retrieval implemented locally (no external deps)."""
from __future__ import annotations

import math
import re

_TOKEN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|[0-9]+")


def tokenize(text: str) -> list[str]:
    toks = _TOKEN.findall(text.lower())
    # add split on snake/camel for code
    extra: list[str] = []
    for t in toks:
        extra.extend(re.split(r"_", t))
        parts = re.sub(r"([a-z])([A-Z])", r"\1 \2", t).split()
        extra.extend(p.lower() for p in parts)
    return [t for t in extra if t]


class BM25:
    """Classic Okapi BM25 over a small local corpus. Deterministic."""

    def __init__(self, docs: dict[str, str], k1: float = 1.5, b: float = 0.75) -> None:
        self.k1 = k1
        self.b = b
        self.doc_tokens: dict[str, list[str]] = {k: tokenize(v) for k, v in docs.items()}
        self.doc_len = {k: len(v) for k, v in self.doc_tokens.items()}
        self.avgdl = sum(self.doc_len.values()) / max(1, len(self.doc_len))
        self.df: dict[str, int] = {}
        for toks in self.doc_tokens.values():
            for t in set(toks):
                self.df[t] = self.df.get(t, 0) + 1
        self.n = max(1, len(docs))

    def score(self, query: str) -> dict[str, float]:
        q = tokenize(query)
        out: dict[str, float] = {}
        for doc, toks in self.doc_tokens.items():
            tf: dict[str, int] = {}
            for t in toks:
                tf[t] = tf.get(t, 0) + 1
            dl = self.doc_len[doc] or 1
            s = 0.0
            for term in q:
                f = tf.get(term, 0)
                if not f:
                    continue
                df = self.df.get(term, 0)
                idf = math.log(1 + (self.n - df + 0.5) / (df + 0.5))
                denom = f + self.k1 * (1 - self.b + self.b * dl / (self.avgdl or 1))
                s += idf * (f * (self.k1 + 1)) / denom
            out[doc] = s
        return out
