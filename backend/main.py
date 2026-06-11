"""Polis server: FastAPI + WebSocket state stream, serves the frontend."""
import asyncio
import json
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import config
import world
from agent import fmt_clock
from simulation import Simulation

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

FRONTEND = Path(__file__).resolve().parent.parent / "frontend"

sim = Simulation()
sockets: set[WebSocket] = set()


async def _guard(coro, name):
    try:
        await coro
    except asyncio.CancelledError:
        raise
    except Exception:
        import traceback
        print(f"[polis] background task '{name}' crashed:", flush=True)
        traceback.print_exc()


@asynccontextmanager
async def lifespan(app):
    loop_task = asyncio.create_task(_guard(sim.run(), "sim"))
    push_task = asyncio.create_task(_guard(_pusher(), "pusher"))
    yield
    loop_task.cancel()
    push_task.cancel()


app = FastAPI(title="Polis", lifespan=lifespan)


async def _pusher():
    """Push world snapshots + new feed entries to all clients."""
    feed_cursor = 0
    while True:
        await asyncio.sleep(config.TICK_REAL_SECONDS / max(sim.speed, 1.0) if sim.speed else 0.5)
        if not sockets:
            feed_cursor = len(sim.feed)
            continue
        snap = sim.snapshot()
        new_feed = sim.feed[feed_cursor:]
        feed_cursor = len(sim.feed)
        if new_feed:
            snap["feed"] = new_feed
        msg = json.dumps(snap)
        dead = set()
        for ws in sockets:
            try:
                await ws.send_text(msg)
            except Exception:
                dead.add(ws)
        sockets.difference_update(dead)


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    await ws.accept()
    sockets.add(ws)
    # initial payload: map + roster + recent feed
    await ws.send_text(json.dumps({
        "type": "init",
        "map": {"w": world.W, "h": world.H, "grid": world.GRID},
        "buildings": [{"key": b.key, "name": b.name, "x": b.x, "y": b.y,
                       "w": b.w, "h": b.h, "kind": b.kind} for b in world.BUILDINGS],
        "citizens": [{"id": c.id, "name": c.name, "job": c.job} for c in sim.citizens.values()],
        "feed": sim.feed[-40:],
        "clock": fmt_clock(sim.sim_minute),
    }))
    try:
        while True:
            await ws.receive_text()   # keepalive; controls go over REST
    except WebSocketDisconnect:
        pass
    finally:
        sockets.discard(ws)


class SpeedBody(BaseModel):
    speed: float


class EventBody(BaseModel):
    text: str
    scope: str = "town"


class ChatBody(BaseModel):
    message: str
    history: list = []


@app.post("/api/speed")
async def set_speed(body: SpeedBody):
    sim.speed = max(0.0, min(8.0, body.speed))
    return {"speed": sim.speed}


@app.post("/api/event")
async def inject_event(body: EventBody):
    text = body.text.strip()[:300]
    if text:
        await sim.inject_event(text, body.scope)
    return {"ok": True}


@app.get("/api/citizen/{cid}")
async def citizen(cid: str):
    detail = sim.citizen_detail(cid)
    return detail or {"error": "unknown citizen"}


@app.post("/api/chat/{cid}")
async def chat(cid: str, body: ChatBody):
    c = sim.citizens.get(cid)
    if not c:
        return {"error": "unknown citizen"}
    c.chatting_with_user = True
    try:
        reply = await c.chat_reply(body.message.strip()[:500], body.history, sim.sim_minute)
    finally:
        c.chatting_with_user = False
    return {"reply": reply}


@app.get("/")
async def index():
    return FileResponse(FRONTEND / "index.html")


app.mount("/", StaticFiles(directory=str(FRONTEND)), name="static")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8520, log_level="warning")
