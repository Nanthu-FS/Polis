I built a town where 24 AI citizens live their own lives — entirely on my own machine.

It's called Polis. A pixel-art town with a baker, a mayor, a librarian who distrusts her, a retired judge who holds court on a plaza bench. Every citizen has a persona, a job, a home, needs, relationships — and a persistent memory stream.

Every morning, each citizen asks a local LLM to plan their day based on who they are and what they remember. They walk to work over A* pathfinding, bump into neighbors, and talk. When I injected "a storm damaged the school roof," the news spread through every memory stream: the teacher started lobbying the mayor about it, and two market traders worried about sales quotas in their own private conversation. Nobody scripted any of that.

You can also walk up to any citizen and talk to them. They answer in character, grounded in what they actually lived through — not a system prompt, their memories.

The architecture decisions I'm most proud of:

Deterministic body, LLM mind. The simulation tick loop (movement, needs, clock) never waits on a model. Everything language-shaped runs through a bounded async queue with deterministic fallbacks — kill Ollama mid-day and the town keeps living on instinct, then reconnects.

One call per conversation. When two idle citizens meet, a single llama3.2:3b call writes their entire exchange as JSON: the dialogue lines, a third-person summary, and an affinity delta that moves their relationship. That's how 24 agents stay affordable on one GPU.

Real generative-agents memory. Every experience is stored with importance and a nomic-embed-text embedding; retrieval ranks recency x importance x relevance — the memory architecture from the Stanford Generative Agents paper, running locally.

Stack: llama3.2:3b for the citizens' minds, qwen2.5:14b as a wry narrator, nomic-embed-text for memory retrieval, Python/FastAPI streaming world state over WebSocket, and a vanilla JS canvas frontend where every sprite and tile is drawn procedurally in code — zero image assets.

No cloud. No API keys. No frameworks doing the thinking for me.

Code: https://github.com/Nanthu-FS/Polis

#GenerativeAgents #LocalLLM #Ollama #MultiAgentSystems #AIEngineering #Python #FastAPI #OpenSourceAI #LLM #AgentSimulation
