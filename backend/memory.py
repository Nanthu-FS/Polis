"""Generative-agents-style memory stream.

Every memory is an observation with a timestamp, an importance score, and an
embedding. Retrieval scores candidates on recency * importance * relevance
(cosine similarity to the query), the architecture from Park et al. 2023.
Embeddings come from nomic-embed-text; if embedding fails we fall back to
keyword overlap so the sim keeps running without Ollama.
"""
import math

import llm


def _cosine(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


def _keyword_overlap(query, text):
    qw = set(query.lower().split())
    tw = set(text.lower().split())
    if not qw:
        return 0.0
    return len(qw & tw) / len(qw)


class Memory:
    __slots__ = ("text", "sim_minute", "importance", "kind", "embedding")

    def __init__(self, text, sim_minute, importance, kind="observation", embedding=None):
        self.text = text
        self.sim_minute = sim_minute
        self.importance = importance      # 1..10
        self.kind = kind                  # observation | dialogue | reflection | event | chat
        self.embedding = embedding

    def to_dict(self):
        return {"text": self.text, "t": self.sim_minute,
                "importance": self.importance, "kind": self.kind}


class MemoryStream:
    def __init__(self):
        self.memories: list[Memory] = []
        self.unreflected = 0   # importance accumulated since last reflection

    async def add(self, text, sim_minute, importance, kind="observation"):
        emb = await llm.embed(text)
        self.memories.append(Memory(text, sim_minute, importance, kind, emb))
        self.unreflected += importance
        # keep streams bounded; drop the least important old half beyond 400
        if len(self.memories) > 400:
            head = self.memories[:200]
            head.sort(key=lambda m: m.importance, reverse=True)
            self.memories = head[:100] + self.memories[200:]

    async def retrieve(self, query, now_minute, k=8):
        if not self.memories:
            return []
        q_emb = await llm.embed(query)
        scored = []
        for m in self.memories:
            recency = math.exp(-(now_minute - m.sim_minute) / (60 * 24 * 2))  # ~2-day half-life
            importance = m.importance / 10.0
            if q_emb and m.embedding:
                relevance = max(0.0, _cosine(q_emb, m.embedding))
            else:
                relevance = _keyword_overlap(query, m.text)
            scored.append((recency + importance + 1.5 * relevance, m))
        scored.sort(key=lambda s: s[0], reverse=True)
        return [m for _, m in scored[:k]]

    def recent(self, n=10):
        return self.memories[-n:]

    def to_dict(self):
        return [m.to_dict() for m in self.memories[-150:]]

    @classmethod
    def from_dict(cls, data):
        ms = cls()
        for d in data:
            ms.memories.append(Memory(d["text"], d["t"], d["importance"], d.get("kind", "observation")))
        return ms
