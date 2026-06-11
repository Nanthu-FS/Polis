"""Bounded async Ollama client. The simulation never blocks on this —
every caller has a deterministic fallback if generation fails or times out."""
import asyncio
import json
import re

import httpx

import config

_sem = asyncio.Semaphore(config.LLM_CONCURRENCY)
_client: httpx.AsyncClient | None = None

stats = {"calls": 0, "failures": 0, "queue": 0}


def _http() -> httpx.AsyncClient:
    global _client
    if _client is None:
        # trust_env=False: ignore HTTP(S)_PROXY so localhost Ollama is hit directly
        _client = httpx.AsyncClient(base_url=config.OLLAMA_URL, timeout=config.LLM_TIMEOUT,
                                    trust_env=False)
    return _client


async def generate(prompt: str, system: str = "", model: str = config.AGENT_MODEL,
                   json_mode: bool = False, temperature: float = 0.8,
                   stop: list[str] | None = None) -> str | None:
    """One completion. Returns None on any failure — callers must fall back."""
    stats["queue"] += 1
    async with _sem:
        stats["queue"] -= 1
        stats["calls"] += 1
        options = {"temperature": temperature, "num_predict": 400}
        if stop:
            options["stop"] = stop
        body = {
            "model": model,
            "prompt": prompt,
            "system": system,
            "stream": False,
            "options": options,
        }
        if json_mode:
            body["format"] = "json"
        try:
            r = await _http().post("/api/generate", json=body)
            r.raise_for_status()
            return r.json().get("response", "").strip()
        except Exception:
            stats["failures"] += 1
            return None


async def generate_json(prompt: str, system: str = "", model: str = config.AGENT_MODEL,
                        temperature: float = 0.8) -> dict | list | None:
    raw = await generate(prompt, system, model, json_mode=True, temperature=temperature)
    if raw is None:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        m = re.search(r"[\[{].*[\]}]", raw, re.DOTALL)
        if m:
            try:
                return json.loads(m.group(0))
            except json.JSONDecodeError:
                pass
    stats["failures"] += 1
    return None


async def embed(text: str) -> list[float] | None:
    try:
        r = await _http().post("/api/embeddings",
                               json={"model": config.EMBED_MODEL, "prompt": text[:2000]},
                               timeout=config.EMBED_TIMEOUT)
        r.raise_for_status()
        return r.json().get("embedding")
    except Exception:
        return None


async def ollama_alive() -> bool:
    try:
        r = await _http().get("/api/tags", timeout=3.0)
        return r.status_code == 200
    except Exception:
        return False
