# POLIS

**A living town of 24 LLM citizens — running entirely on your own machine.**

Polis is a generative-agents simulation: a pixel-art town where every citizen
has a persona, a job, a home, needs, relationships, and a persistent memory
stream. They plan their days, walk to work, bump into each other, talk, gossip
about events you inject, reflect at night — and you can walk up to any of them
and have a conversation grounded in what they actually lived through.

No cloud. No API keys. One machine, Ollama, and a browser.

![architecture](flowchart.svg)

## What the citizens do

- **Plan** — every morning each citizen asks the LLM for a daily schedule,
  shaped by their persona, recent memories, and town news.
- **Live** — they walk the tile map (A* pathfinding), work, eat, and their
  energy/social needs decay and recover deterministically.
- **Talk** — when two idle citizens share a street corner, one LLM call writes
  their whole exchange. It plays out as speech bubbles; the summary lands in
  both memory streams; an `affinity_delta` moves their relationship.
- **Remember** — every experience is stored with a timestamp, importance, and
  a `nomic-embed-text` embedding. Retrieval ranks by
  `recency + importance + relevance` (Park et al., *Generative Agents*, 2023).
- **Reflect** — at night, citizens with enough new experience distill them
  into insights that become high-importance memories.
- **React** — inject an event ("a traveling circus arrives at the plaza") and it
  spreads through every memory stream; citizens bring it up in their own
  conversations, and a narrator model comments on the town's mood.

## The core design rule

**Deterministic body, LLM mind.** The tick loop (movement, needs, clock,
pathfinding) never waits on a model. Everything language-shaped runs through
a bounded async queue (2 concurrent generations) with deterministic
fallbacks — if Ollama dies mid-day, the town keeps living on instinct and
reconnects when it returns.

## Stack

| Layer | Tech |
|---|---|
| Agent minds | `llama2-uncensored:7b` via Ollama (any Ollama model works — set `AGENT_MODEL` in `backend/config.py`) |
| Narrator | `qwen2.5:14b-instruct` |
| Memory retrieval | `nomic-embed-text` embeddings, cosine scoring |
| Engine + server | Python 3.10, FastAPI, WebSocket state streaming |
| Frontend | Vanilla JS + canvas — procedural pixel art, zero image assets |

## Run it

```
ollama pull llama2-uncensored:7b
ollama pull qwen2.5:14b-instruct
ollama pull nomic-embed-text

pip install -r requirements.txt
python backend/main.py
```

Open http://127.0.0.1:8520 — drag to pan, scroll to zoom, click a citizen.

The world autosaves to `polis_save.json` and resumes where it left off.

## Controls

- **Speed** — pause / 1x / 2x / 4x (one tick = 5 sim-minutes)
- **Inspector** — dossier, live memory stream, relationship bonds, and a
  TALK tab to chat with any citizen in character
- **Inject event** — broadcast anything to the town and watch it ripple
  through conversations, plans, and reflections
