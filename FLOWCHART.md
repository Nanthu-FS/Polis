# Polis — Architecture & Data Flow

```mermaid
flowchart TB
    subgraph CLIENT["Browser — field observatory (vanilla JS, canvas)"]
        MAP["Pixel-art canvas renderer\nprocedural tiles + sprites, day/night tint"]
        CENSUS["Census roster\nlive activities"]
        INSP["Inspector\ndossier / memory / bonds / talk"]
        FEED["Dispatches feed + event console"]
    end

    subgraph SERVER["FastAPI server (Python 3.10)"]
        WS["WebSocket /ws\nstate snapshots every tick"]
        REST["REST\n/api/citizen /api/chat /api/event /api/speed"]
    end

    subgraph ENGINE["Simulation engine — deterministic, never blocks"]
        TICK["Tick loop\n5 sim-min / tick"]
        NEEDS["Needs decay\nenergy · social · mood"]
        SCHED["Schedule follower\n+ A* pathfinding"]
        MEET["Proximity detector\nconversation trigger\naffinity-weighted"]
    end

    subgraph MINDS["LLM layer — async queue, bounded concurrency, deterministic fallbacks"]
        PLAN["Daily planner\n1 call / agent / day\nllama3.2:3b"]
        CONVO["Conversation writer\n1 call / encounter -> full exchange JSON\n+ affinity_delta"]
        REFLECT["Nightly reflection\ninsight -> high-importance memory"]
        CHAT["Visitor chat\npersona + retrieved memories"]
        NARR["Narrator\nqwen2.5:14b"]
    end

    subgraph MEMORY["Memory stream (per citizen)"]
        OBS["Observations · dialogue\nreflections · events"]
        RETR["Retrieval\nrecency x importance x relevance\nnomic-embed-text cosine"]
    end

    OLLAMA["Ollama\nlocal models"]
    SAVE["polis_save.json\nautosave / resume"]

    TICK --> NEEDS --> SCHED --> MEET
    MEET -->|"pair idle + cooldown"| CONVO
    TICK -->|"06:00"| PLAN
    TICK -->|"22:00"| REFLECT
    FEED -->|"inject event"| REST -->|"broadcast as memory"| OBS
    REST --> NARR
    INSP -->|"talk"| REST --> CHAT
    PLAN & CONVO & REFLECT & CHAT & NARR --> OLLAMA
    CONVO -->|"summary + delta"| OBS
    RETR --> PLAN & CONVO & CHAT
    OBS --> RETR
    TICK --> WS --> MAP & CENSUS & FEED
    REST --> INSP
    TICK -->|"periodic"| SAVE
```

## The core design rule

**Deterministic body, LLM mind.** Movement, pathfinding, needs, and the clock
never wait on a model. Anything that needs language — plans, dialogue,
reflection, narration — runs through a bounded async queue (2 concurrent
generations) with a deterministic fallback, so the town keeps living even if
Ollama goes down mid-day.

## One call per conversation

When two idle citizens share a neighborhood, one `llama3.2:3b` call writes the
entire exchange as JSON — lines, a third-person summary, and an
`affinity_delta`. The lines play out as speech bubbles over several ticks; the
summary lands in both memory streams; the delta moves their relationship.
That is how 24 agents stay affordable on a single local GPU.

## Memory (Park et al. 2023)

Every experience is stored with a timestamp, importance score, and a
`nomic-embed-text` embedding. Retrieval ranks by
`recency + importance + 1.5 x cosine relevance` — so when you ask the
playwright about last night's row at the tavern, she answers from what she
actually lived through.
