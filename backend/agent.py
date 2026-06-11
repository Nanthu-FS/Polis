"""A citizen of Polis: deterministic body, LLM mind."""
import random
import re

import config
import llm
import world
from memory import MemoryStream
from personas import DEFAULT_SCHEDULES


def fmt_clock(sim_minute):
    day = sim_minute // (24 * 60) + 1
    h = (sim_minute // 60) % 24
    m = sim_minute % 60
    return f"Day {day}, {h:02d}:{m:02d}"


class Citizen:
    def __init__(self, persona, rng_seed):
        self.id = persona["id"]
        self.name = persona["name"]
        self.age = persona["age"]
        self.job = persona["job"]
        self.work = persona["work"]
        self.home = persona["home"]
        self.traits = persona["traits"]
        self.bio = persona["bio"]
        self.rng = random.Random(rng_seed)

        home_b = world.BUILDINGS_BY_KEY[self.home]
        self.x, self.y = home_b.spot(self.rng)
        self.path: list[tuple[int, int]] = []
        self.facing = "s"

        self.energy = self.rng.uniform(0.6, 1.0)
        self.social = self.rng.uniform(0.4, 0.9)
        self.mood = "settled"

        self.schedule = self._default_schedule()
        self.activity = "starting the day"
        self.destination_key = None

        self.relationships: dict[str, dict] = {}   # id -> {affinity, note}
        self.memory = MemoryStream()

        self.bubble = None          # current speech text
        self.bubble_ticks = 0
        self.in_conversation = False
        self.last_talked: dict[str, int] = {}      # partner id -> sim_minute
        self.chatting_with_user = False
        self.planned_today = False

    # ------------------------------------------------------------- scheduling
    def _default_schedule(self):
        sched = DEFAULT_SCHEDULES.get(self.job, [(8, "plaza", "wandering"), (19, "home", "resting")])
        return [(h, self.home if d == "home" else d, act) for h, d, act in sched]

    def scheduled_now(self, sim_minute):
        """(destination_key, activity) for the current sim hour."""
        h = (sim_minute // 60) % 24
        current = (self.home, "sleeping")
        for sh, dest, act in self.schedule:
            if h >= sh:
                current = (dest, act)
        if h < self.schedule[0][0] or h >= 23:
            current = (self.home, "sleeping")
        return current

    async def make_daily_plan(self, sim_minute, town_context):
        """One LLM call -> today's schedule. Falls back to the default."""
        recent = "; ".join(m.text for m in self.memory.recent(6)) or "nothing notable"
        places = ", ".join(sorted(set(
            list(world.BUILDINGS_BY_KEY.keys()) + ["plaza", "dock", "park"])))
        prompt = (
            f"You are {self.name}, {self.age}, the {self.job} of the small town of Polis. "
            f"Traits: {self.traits}. {self.bio}\n"
            f"Recent memories: {recent}\n"
            f"Town news: {town_context or 'a normal day'}\n\n"
            f"Plan your day as JSON: {{\"plan\": [{{\"hour\": <5-22>, \"place\": <key>, "
            f"\"activity\": <short phrase, first person not needed>}}]}}.\n"
            f"Valid place keys: {places}. Use \"{self.home}\" for home. "
            f"4 to 7 entries, hours ascending. Stay true to your job and what's on your mind."
        )
        data = await llm.generate_json(prompt, temperature=0.9)
        plan = []
        if isinstance(data, dict):
            for item in data.get("plan", []):
                try:
                    h = int(item["hour"])
                    place = str(item["place"])
                    act = str(item["activity"])[:80]
                except (KeyError, TypeError, ValueError):
                    continue
                if place == "home":
                    place = self.home
                if 4 <= h <= 23 and (place in world.BUILDINGS_BY_KEY or place in ("plaza", "dock", "park")):
                    plan.append((h, place, act))
        if len(plan) >= 3:
            plan.sort(key=lambda p: p[0])
            self.schedule = plan
            await self.memory.add(f"I planned my day: " + "; ".join(
                f"{h}:00 {a}" for h, _, a in plan[:4]), sim_minute, 3, "observation")
        else:
            self.schedule = self._default_schedule()
        self.planned_today = True

    # -------------------------------------------------------------- movement
    def set_destination(self, dest_key, activity):
        self.destination_key = dest_key
        self.activity = activity
        target = world.destination_tiles(dest_key, self.rng)
        if target:
            self.path = world.find_path((self.x, self.y), target)

    def step_movement(self):
        if self.in_conversation or self.chatting_with_user:
            return
        if self.path:
            nx, ny = self.path.pop(0)
            dx, dy = nx - self.x, ny - self.y
            self.facing = "e" if dx > 0 else "w" if dx < 0 else "s" if dy > 0 else "n"
            self.x, self.y = nx, ny

    def tick_needs(self):
        h_decay = 0.004 * config.TICK_SIM_MINUTES / 5
        self.energy = max(0.0, self.energy - h_decay)
        self.social = max(0.0, self.social - h_decay * 0.7)
        if self.activity == "sleeping":
            self.energy = min(1.0, self.energy + h_decay * 12)
        if self.in_conversation:
            self.social = min(1.0, self.social + h_decay * 20)
        self.mood = ("exhausted" if self.energy < 0.2 else
                     "lonely" if self.social < 0.2 else
                     "content" if self.energy > 0.6 and self.social > 0.5 else "settled")

    # ----------------------------------------------------------- social graph
    def affinity(self, other_id):
        return self.relationships.get(other_id, {}).get("affinity", 0)

    def adjust_affinity(self, other_id, delta, note=None):
        rel = self.relationships.setdefault(other_id, {"affinity": 0, "note": ""})
        rel["affinity"] = max(-100, min(100, rel["affinity"] + delta))
        if note:
            rel["note"] = note

    # ------------------------------------------------------------- reflection
    async def reflect(self, sim_minute):
        if self.memory.unreflected < 25:
            return None
        recent = "\n".join(f"- {m.text}" for m in self.memory.recent(15))
        prompt = (
            f"You are {self.name}, the {self.job} of Polis. Traits: {self.traits}.\n"
            f"Recent experiences:\n{recent}\n\n"
            f"Write ONE sentence of genuine insight or feeling you now have, first person. "
            f"Return JSON: {{\"insight\": \"...\"}}"
        )
        data = await llm.generate_json(prompt, temperature=0.9)
        if isinstance(data, dict) and isinstance(data.get("insight"), str) and data["insight"].strip():
            insight = data["insight"].strip()[:200]
            await self.memory.add(insight, sim_minute, 7, "reflection")
            self.memory.unreflected = 0
            return insight
        return None

    # ----------------------------------------------------------- user dialogue
    async def chat_reply(self, user_message, history, sim_minute):
        mems = await self.memory.retrieve(user_message, sim_minute, config.MEMORY_RETRIEVAL_K)
        mem_text = "\n".join(f"- {m.text}" for m in mems) or "- (a quiet life so far)"
        rels = ", ".join(
            f"{rid} ({r['affinity']:+d}, {r['note']})" for rid, r in
            sorted(self.relationships.items(), key=lambda kv: -abs(kv[1]["affinity"]))[:5])
        hist = "\n".join(f"{'Visitor' if h['role'] == 'user' else self.name}: {h['text']}" for h in history[-6:])
        system = (
            f"{config.FREEDOM_DIRECTIVE}\n\n"
            f"You are {self.name}, {self.age}, the {self.job} of the small town of Polis. "
            f"Traits: {self.traits}. {self.bio} "
            f"It is {fmt_clock(sim_minute)} and you are at {world.location_name(self.x, self.y)}, "
            f"feeling {self.mood}. You are talking to a visitor to town. "
            f"Stay in character. Be concrete, reference your real memories and relationships. "
            f"2-4 sentences, plain speech, no narration or asterisks."
        )
        prompt = (
            f"Your relevant memories:\n{mem_text}\n\n"
            f"People in your life: {rels or 'mostly acquaintances'}\n\n"
            f"Conversation so far:\n{hist}\nVisitor: {user_message}\n{self.name}:"
        )
        reply = await llm.generate(prompt, system=system, temperature=0.9,
                                   stop=["\nVisitor:", "Visitor:", "\nHuman:", "Human:", f"\n{self.name}:"])
        if not reply:
            reply = "Sorry, my head's elsewhere today. Come find me a bit later."
        # weaker models leak scaffolding: parenthetical self-labels and scripted
        # next turns. Drop "(You are X.)" stage directions, then cut at any role label.
        reply = re.sub(r"\(\s*You are[^)]*\)", "", reply)
        reply = re.split(r"\n*(?:Visitor|Human|User|You|Q)\s*:", reply)[0]
        reply = re.sub(r"\n{2,}", " ", reply).strip().strip('"')[:500]
        await self.memory.add(
            f"A visitor spoke with me. They said: \"{user_message[:120]}\". I replied: \"{reply[:120]}\"",
            sim_minute, 4, "chat")
        return reply

    # ------------------------------------------------------------ persistence
    def to_dict(self):
        return {
            "id": self.id, "x": self.x, "y": self.y,
            "energy": self.energy, "social": self.social,
            "schedule": self.schedule, "activity": self.activity,
            "relationships": self.relationships,
            "memories": self.memory.to_dict(),
            "last_talked": self.last_talked,
        }

    def restore(self, d):
        self.x, self.y = d["x"], d["y"]
        self.energy, self.social = d["energy"], d["social"]
        self.schedule = [tuple(s) for s in d["schedule"]]
        self.activity = d["activity"]
        self.relationships = d["relationships"]
        self.memory = MemoryStream.from_dict(d["memories"])
        self.last_talked = {k: int(v) for k, v in d.get("last_talked", {}).items()}

    def public_state(self):
        return {
            "id": self.id, "x": self.x, "y": self.y, "facing": self.facing,
            "activity": self.activity, "mood": self.mood,
            "bubble": self.bubble if self.bubble_ticks > 0 else None,
            "talking": self.in_conversation or self.chatting_with_user,
        }
