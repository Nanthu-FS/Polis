"""The Polis simulation engine.

The tick loop is fully deterministic and never awaits an LLM call directly.
Anything that needs a mind (plans, conversations, reflections, narration)
is dispatched as a background task with a deterministic fallback.
"""
import asyncio
import json
import os
import random

import config
import llm
import world
from agent import Citizen, fmt_clock
from personas import ROSTER, SEED_RELATIONSHIPS


class Simulation:
    def __init__(self):
        self.rng = random.Random(2026)
        self.citizens: dict[str, Citizen] = {}
        for i, p in enumerate(ROSTER[:config.POPULATION_LIMIT]):
            self.citizens[p["id"]] = Citizen(p, rng_seed=1000 + i)
        for a, b, aff, note in SEED_RELATIONSHIPS:
            if a in self.citizens and b in self.citizens:
                self.citizens[a].adjust_affinity(b, aff, note)
                self.citizens[b].adjust_affinity(a, aff, note)

        self.sim_minute = config.START_HOUR * 60
        self.speed = 1.0            # 0 = paused
        self.tick_count = 0
        self.feed: list[dict] = []  # event feed for the UI
        self.town_news: list[str] = []   # injected events, fed into planning
        self.pending_tasks: set[asyncio.Task] = set()
        self.ollama_ok = False
        self._lock = asyncio.Lock()

        self._load()
        self._announce("The observatory is online. Polis wakes.", kind="system")

    # ------------------------------------------------------------------ feed
    def _announce(self, text, kind="event", actor=None):
        self.feed.append({"t": self.sim_minute, "clock": fmt_clock(self.sim_minute),
                          "text": text, "kind": kind, "actor": actor})
        self.feed = self.feed[-200:]

    # ----------------------------------------------------------------- loop
    async def run(self):
        self.ollama_ok = await llm.ollama_alive()
        if not self.ollama_ok:
            self._announce("Ollama is not reachable - citizens run on instinct (deterministic schedules) until it returns.", kind="system")
        while True:
            if self.speed > 0:
                await self.tick()
                await asyncio.sleep(config.TICK_REAL_SECONDS / self.speed)
            else:
                await asyncio.sleep(0.15)

    def _spawn(self, coro):
        task = asyncio.create_task(coro)
        self.pending_tasks.add(task)
        task.add_done_callback(self.pending_tasks.discard)

    async def tick(self):
        async with self._lock:
            self.sim_minute += config.TICK_SIM_MINUTES
            self.tick_count += 1
            hour = (self.sim_minute // 60) % 24

            for c in self.citizens.values():
                c.tick_needs()
                if c.bubble_ticks > 0:
                    c.bubble_ticks -= 1
                    if c.bubble_ticks == 0:
                        c.bubble = None

                # follow schedule
                if not c.in_conversation and not c.chatting_with_user:
                    dest, act = c.scheduled_now(self.sim_minute)
                    if dest != c.destination_key:
                        c.set_destination(dest, act)
                c.step_movement()

            # daily planning window (staggered through the early morning)
            if hour == config.PLAN_HOUR - 1:
                unplanned = [c for c in self.citizens.values() if not c.planned_today]
                if unplanned and self.ollama_ok:
                    batch = unplanned[:2]   # 2 per tick keeps the queue sane
                    news = "; ".join(self.town_news[-3:])
                    for c in batch:
                        c.planned_today = True   # claim before dispatch
                        self._spawn(c.make_daily_plan(self.sim_minute, news))
            if hour == config.PLAN_HOUR + 2:
                for c in self.citizens.values():
                    c.planned_today = False     # reset claim for tomorrow

            # nightly reflection
            if hour == config.REFLECT_HOUR and self.tick_count % 4 == 0 and self.ollama_ok:
                candidates = [c for c in self.citizens.values() if c.memory.unreflected >= 25]
                if candidates:
                    self._spawn(self._reflect_one(self.rng.choice(candidates)))

            # conversations
            self._maybe_start_conversations()

            # periodic ollama health check + autosave
            if self.tick_count % 60 == 0:
                self._spawn(self._health())
            if self.tick_count % config.SAVE_EVERY_TICKS == 0:
                self._save()

    async def _health(self):
        was = self.ollama_ok
        self.ollama_ok = await llm.ollama_alive()
        if self.ollama_ok and not was:
            self._announce("Ollama is back. Minds reconnected.", kind="system")

    async def _reflect_one(self, c):
        insight = await c.reflect(self.sim_minute)
        if insight:
            self._announce(f"{c.name} reflects: \"{insight}\"", kind="reflection", actor=c.id)

    # ---------------------------------------------------------- conversations
    def _maybe_start_conversations(self):
        if not self.ollama_ok:
            return
        busy = {c.id for c in self.citizens.values()
                if c.in_conversation or c.chatting_with_user or c.activity == "sleeping"}
        by_tile: dict[tuple, list[Citizen]] = {}
        for c in self.citizens.values():
            if c.id in busy or c.path:   # only idle, arrived agents chat
                continue
            key = (c.x // 3, c.y // 3)   # within a 3x3 neighborhood
            by_tile.setdefault(key, []).append(c)
        for group in by_tile.values():
            if len(group) < 2:
                continue
            a, b = self.rng.sample(group, 2)
            since = self.sim_minute - max(a.last_talked.get(b.id, -10**6),
                                          b.last_talked.get(a.id, -10**6))
            if since < config.CONVERSATION_COOLDOWN:
                continue
            chance = config.CONVERSATION_CHANCE + a.affinity(b.id) / 400 + b.affinity(a.id) / 400
            if self.rng.random() < max(0.05, chance):
                a.in_conversation = b.in_conversation = True
                a.last_talked[b.id] = b.last_talked[a.id] = self.sim_minute
                self._spawn(self._run_conversation(a, b))

    async def _run_conversation(self, a: Citizen, b: Citizen):
        """One LLM call produces the whole exchange; we play it out as bubbles."""
        try:
            place = world.location_name(a.x, a.y)
            mems_a = await a.memory.retrieve(f"talking with {b.name}", self.sim_minute, 4)
            mems_b = await b.memory.retrieve(f"talking with {a.name}", self.sim_minute, 4)
            rel_a = a.relationships.get(b.id, {}).get("note", "an acquaintance")
            news = "; ".join(self.town_news[-2:]) or "nothing unusual"
            prompt = (
                f"Two citizens of the small town of Polis bump into each other at {place}, {fmt_clock(self.sim_minute)}.\n\n"
                f"{a.name} ({a.age}, {a.job}; {a.traits}; feeling {a.mood}; doing: {a.activity}). "
                f"To them, {b.name} is: {rel_a}. "
                f"On their mind: {'; '.join(m.text for m in mems_a) or 'the usual'}.\n\n"
                f"{b.name} ({b.age}, {b.job}; {b.traits}; feeling {b.mood}; doing: {b.activity}). "
                f"On their mind: {'; '.join(m.text for m in mems_b) or 'the usual'}.\n\n"
                f"Town news: {news}\n\n"
                f"Write their short, natural exchange (4-6 lines total) plus outcomes, as JSON:\n"
                f"{{\"lines\": [{{\"speaker\": \"{a.id}\" or \"{b.id}\", \"text\": \"...\"}}],"
                f" \"summary\": \"one sentence, third person\","
                f" \"affinity_delta\": <-10 to 10, how this changed their bond>}}"
            )
            data = await llm.generate_json(prompt, system=config.FREEDOM_DIRECTIVE, temperature=0.95)
            lines, summary, delta = [], None, 0
            if isinstance(data, dict):
                for ln in data.get("lines", [])[:6]:
                    sp, tx = ln.get("speaker"), str(ln.get("text", ""))[:160]
                    if sp in (a.id, b.id) and tx:
                        lines.append((sp, tx))
                summary = str(data.get("summary", ""))[:200] or None
                try:
                    delta = max(-10, min(10, int(data.get("affinity_delta", 0))))
                except (TypeError, ValueError):
                    delta = 0
            if not lines:
                lines = [(a.id, f"Morning, {b.name.split()[0]}."), (b.id, f"{a.name.split()[0]}. Fine day for it.")]
                summary = f"{a.name} and {b.name} exchanged pleasantries at {place}."

            for sp, tx in lines:
                speaker = self.citizens[sp]
                speaker.bubble, speaker.bubble_ticks = tx, config.MAX_BUBBLE_TICKS
                await asyncio.sleep(config.TICK_REAL_SECONDS * max(self.speed, 0.5) * 1.6)

            if summary:
                await a.memory.add(summary, self.sim_minute, 4, "dialogue")
                await b.memory.add(summary, self.sim_minute, 4, "dialogue")
                self._announce(summary, kind="dialogue", actor=a.id)
            if delta:
                a.adjust_affinity(b.id, delta)
                b.adjust_affinity(a.id, delta)
        finally:
            a.in_conversation = b.in_conversation = False
            a.social = min(1.0, a.social + 0.25)
            b.social = min(1.0, b.social + 0.25)

    # ------------------------------------------------------------- injection
    async def inject_event(self, text, scope="town"):
        """User injects an event. It becomes news + a high-importance memory."""
        self.town_news.append(text)
        self.town_news = self.town_news[-10:]
        self._announce(f"EVENT: {text}", kind="injected")
        targets = list(self.citizens.values())
        if scope != "town" and scope in self.citizens:
            targets = [self.citizens[scope]]
        for c in targets:
            await c.memory.add(f"News spread through town: {text}", self.sim_minute, 8, "event")
        # nudge everyone to replan from tomorrow; the narrator reacts now
        if self.ollama_ok:
            self._spawn(self._narrate_event(text))

    async def _narrate_event(self, text):
        prompt = (
            f"You are the omniscient narrator of the small simulated town of Polis "
            f"({fmt_clock(self.sim_minute)}). This just happened: \"{text}\".\n"
            f"Write 1-2 wry sentences about how the town takes the news. "
            f"Return JSON: {{\"narration\": \"...\"}}"
        )
        data = await llm.generate_json(prompt, system=config.FREEDOM_DIRECTIVE,
                                       model=config.NARRATOR_MODEL, temperature=0.9)
        if not isinstance(data, dict) or not data.get("narration"):
            data = await llm.generate_json(prompt, system=config.FREEDOM_DIRECTIVE,
                                           temperature=0.9)  # fallback to small model
        if isinstance(data, dict) and data.get("narration"):
            self._announce(str(data["narration"])[:300], kind="narrator")

    # ------------------------------------------------------------ persistence
    def _save(self):
        try:
            state = {
                "sim_minute": self.sim_minute,
                "citizens": {cid: c.to_dict() for cid, c in self.citizens.items()},
                "town_news": self.town_news,
                "feed": self.feed[-100:],
            }
            with open(config.SAVE_PATH, "w", encoding="utf-8") as f:
                json.dump(state, f, ensure_ascii=False)
        except OSError:
            pass

    def _load(self):
        if not os.path.exists(config.SAVE_PATH):
            return
        try:
            with open(config.SAVE_PATH, encoding="utf-8") as f:
                state = json.load(f)
            self.sim_minute = state["sim_minute"]
            self.town_news = state.get("town_news", [])
            self.feed = state.get("feed", [])
            for cid, d in state["citizens"].items():
                if cid in self.citizens:
                    self.citizens[cid].restore(d)
            self._announce("Saved world restored.", kind="system")
        except (OSError, KeyError, ValueError, json.JSONDecodeError):
            self._announce("Save file unreadable - starting fresh.", kind="system")

    # ------------------------------------------------------------- snapshots
    def snapshot(self):
        return {
            "type": "tick",
            "sim_minute": self.sim_minute,
            "clock": fmt_clock(self.sim_minute),
            "speed": self.speed,
            "ollama": self.ollama_ok,
            "llm": dict(llm.stats),
            "agents": [c.public_state() for c in self.citizens.values()],
        }

    def citizen_detail(self, cid):
        c = self.citizens.get(cid)
        if not c:
            return None
        rels = []
        for rid, r in sorted(c.relationships.items(), key=lambda kv: -kv[1]["affinity"]):
            other = self.citizens.get(rid)
            rels.append({"id": rid, "name": other.name if other else rid,
                         "affinity": r["affinity"], "note": r["note"]})
        return {
            "id": c.id, "name": c.name, "age": c.age, "job": c.job,
            "traits": c.traits, "bio": c.bio,
            "home": world.BUILDINGS_BY_KEY[c.home].name,
            "location": world.location_name(c.x, c.y),
            "activity": c.activity, "mood": c.mood,
            "energy": round(c.energy, 2), "social": round(c.social, 2),
            "schedule": [{"hour": h, "place": (world.BUILDINGS_BY_KEY[p].name if p in world.BUILDINGS_BY_KEY else p), "activity": a} for h, p, a in c.schedule],
            "relationships": rels,
            "memories": [m.to_dict() for m in c.memory.recent(25)][::-1],
        }
