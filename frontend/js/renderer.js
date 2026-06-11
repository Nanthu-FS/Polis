/* Canvas renderer: tile map, buildings, citizens, speech bubbles,
   day/night tint, camera pan + zoom. All pixel art drawn in code. */

const Renderer = (() => {
  const TILE = 16;
  let canvas, ctx, mapData = null, buildings = [], agents = [], simMinute = 7 * 60;
  let cam = { x: 0, y: 0, zoom: 2 };
  let selectedId = null, hoverId = null;
  let baseLayer = null;   // offscreen canvas with the static map
  let frame = 0;

  const T = {
    GRASS: 0, ROAD: 1, PLAZA: 2, WATER: 3, BRIDGE: 4, FLOOR: 5,
    WALL: 6, DOOR: 7, TREE: 8, FARM: 9, DOCK: 10, SAND: 11,
  };

  const TILE_BASE = {
    [T.GRASS]: "#3a5240", [T.ROAD]: "#6e6354", [T.PLAZA]: "#7d7264",
    [T.WATER]: "#27414f", [T.BRIDGE]: "#6e5a40", [T.FLOOR]: "#56463a",
    [T.WALL]: "#3d3630", [T.DOOR]: "#7a5a36", [T.TREE]: "#3a5240",
    [T.FARM]: "#5a4a32", [T.DOCK]: "#5e4e38", [T.SAND]: "#8a7a5c",
  };

  function noise(x, y, s) { return (SPRITES.hash(`${x},${y},${s}`) % 1000) / 1000; }

  function paintTile(c, x, y, t) {
    const px = x * TILE, py = y * TILE;
    c.fillStyle = TILE_BASE[t];
    c.fillRect(px, py, TILE, TILE);
    const n = noise(x, y, t);

    if (t === T.GRASS || t === T.TREE) {
      c.fillStyle = n > 0.5 ? "#41594687" : "#33493a87";
      for (let i = 0; i < 4; i++) {
        const gx = (SPRITES.hash(`g${x},${y},${i}`) % 12) + 2;
        const gy = (SPRITES.hash(`h${x},${y},${i}`) % 12) + 2;
        c.fillRect(px + gx, py + gy, 2, 2);
      }
    }
    if (t === T.ROAD || t === T.PLAZA) {
      c.fillStyle = "rgba(0,0,0,.10)";
      if (n > 0.6) c.fillRect(px + (n * 10 | 0), py + (n * 7 | 0), 3, 2);
      if (t === T.PLAZA) {  // flagstone seams
        c.fillStyle = "rgba(0,0,0,.13)";
        if (x % 2 === 0) c.fillRect(px, py, 1, TILE);
        if (y % 2 === 0) c.fillRect(px, py, TILE, 1);
      }
    }
    if (t === T.WATER) {
      c.fillStyle = "#2e4c5c";
      c.fillRect(px, py + ((n * 12) | 0), TILE, 2);
    }
    if (t === T.FARM) {  // crop rows
      c.fillStyle = "#6e8a4a";
      for (let r = 2; r < TILE; r += 5) c.fillRect(px + 1, py + r, TILE - 2, 2);
    }
    if (t === T.DOCK || t === T.BRIDGE) {  // planks
      c.fillStyle = "rgba(0,0,0,.18)";
      for (let r = 0; r < TILE; r += 4) c.fillRect(px, py + r, TILE, 1);
    }
    if (t === T.TREE) {
      c.fillStyle = "#2e2620";
      c.fillRect(px + 6, py + 9, 4, 6);
      c.fillStyle = "#2c4632";
      c.fillRect(px + 2, py + 1, 12, 9);
      c.fillStyle = "#37553d";
      c.fillRect(px + 4, py + 3, 8, 6);
    }
    if (t === T.WALL) {
      c.fillStyle = "rgba(255,255,255,.05)";
      if ((x + y) % 2) c.fillRect(px, py, TILE, TILE);
      c.fillStyle = "rgba(0,0,0,.25)";
      c.fillRect(px, py + TILE - 2, TILE, 2);
    }
    if (t === T.DOOR) {
      c.fillStyle = "#4a3620";
      c.fillRect(px + 4, py + 2, 8, 12);
    }
    if (t === T.FLOOR) {
      c.fillStyle = "rgba(0,0,0,.08)";
      if ((x + y) % 2) c.fillRect(px, py, TILE, TILE);
    }
  }

  function buildBase() {
    const { w, h, grid } = mapData;
    baseLayer = document.createElement("canvas");
    baseLayer.width = w * TILE;
    baseLayer.height = h * TILE;
    const c = baseLayer.getContext("2d");
    for (let y = 0; y < h; y++)
      for (let x = 0; x < w; x++)
        paintTile(c, x, y, grid[y][x]);

    // building roofs + name plates
    for (const b of buildings) {
      const px = b.x * TILE, py = b.y * TILE, pw = b.w * TILE, ph = b.h * TILE;
      const roof = { home: "#6e4a3a", work: "#4a5a6e", social: "#7a5a2e", civic: "#5e4a6e" }[b.kind] || "#555";
      c.fillStyle = roof;
      c.fillRect(px + 2, py + 2, pw - 4, Math.max(6, ph * 0.35));
      c.fillStyle = "rgba(255,255,255,.10)";
      c.fillRect(px + 2, py + 2, pw - 4, 3);
    }

    // bake static name plates into the base layer (was per-frame text)
    c.font = "5px 'JetBrains Mono'";
    c.textAlign = "center";
    for (const b of buildings) {
      if (b.kind === "home") continue;
      const tx = (b.x + b.w / 2) * TILE, ty = b.y * TILE - 2;
      c.fillStyle = "rgba(0,0,0,.55)";
      c.fillRect(tx - b.name.length * 1.6, ty - 5, b.name.length * 3.2, 7);
      c.fillStyle = "#cfd6dd";
      c.fillText(b.name.toUpperCase(), tx, ty);
    }
  }

  function setData(init) {
    mapData = init.map;
    buildings = init.buildings;
    buildBase();
    // center camera on plaza
    fitCamera();
  }

  function fitCamera() {
    const rect = canvas.getBoundingClientRect();
    cam.zoom = Math.max(1, Math.min(rect.width / (mapData.w * TILE), rect.height / (mapData.h * TILE))) * 1.15;
    cam.x = (mapData.w * TILE) / 2 - rect.width / (2 * cam.zoom);
    cam.y = (mapData.h * TILE) / 2 - rect.height / (2 * cam.zoom);
  }

  function setAgents(list, minute) { agents = list; simMinute = minute; }

  function nightAlpha() {
    const h = (simMinute / 60) % 24;
    if (h >= 7 && h < 18) return 0;
    if (h >= 18 && h < 21) return ((h - 18) / 3) * 0.55;
    if (h >= 5 && h < 7) return ((7 - h) / 2) * 0.55;
    return 0.55;
  }

  function draw() {
    frame++;
    if (!ctx) return;
    // cap backing resolution: pixel art gains nothing above 1.5x,
    // and a full-res canvas competes with Ollama for the GPU
    const dpr = Math.min(devicePixelRatio, 1.5);
    const rect = canvas.getBoundingClientRect();
    const tw = Math.round(rect.width * dpr);
    const th = Math.round(rect.height * dpr);
    if (canvas.width !== tw || canvas.height !== th) {
      canvas.width = tw;
      canvas.height = th;
    }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.imageSmoothingEnabled = false;
    ctx.fillStyle = "#07090b";
    ctx.fillRect(0, 0, rect.width, rect.height);
    if (!baseLayer) return;

    ctx.save();
    ctx.scale(cam.zoom, cam.zoom);
    ctx.translate(-cam.x, -cam.y);
    ctx.drawImage(baseLayer, 0, 0);

    // agents, sorted by y for overlap
    const walkFrame = (frame >> 4) & 1;
    const sorted = [...agents].sort((a, b) => a.y - b.y);
    for (const a of sorted) {
      const pal = SPRITES.paletteFor(a.id, AGENT_JOBS[a.id] || "");
      const px = a.x * TILE + 4, py = a.y * TILE + 2;
      const moving = a._px !== undefined && (a._px !== a.x || a._py !== a.y);
      // selection ring
      if (a.id === selectedId || a.id === hoverId) {
        ctx.fillStyle = a.id === selectedId ? "#e8a33d" : "rgba(232,163,61,.4)";
        ctx.fillRect(a.x * TILE + 1, a.y * TILE + TILE - 2, TILE - 2, 2);
      }
      SPRITES.drawFigure(ctx, px, py, 1, pal, moving ? walkFrame : 0, a.facing, a.talking);
      a._px = a.x; a._py = a.y;
    }

    // night tint
    const na = nightAlpha();
    if (na > 0) {
      ctx.fillStyle = `rgba(10, 16, 38, ${na})`;
      ctx.fillRect(cam.x, cam.y, canvas.width / cam.zoom, canvas.height / cam.zoom);
      // window glow
      ctx.fillStyle = `rgba(232,163,61,${na * 0.5})`;
      for (const b of buildings) {
        ctx.fillRect((b.x + 1) * TILE + 4, (b.y + 1) * TILE + 6, 6, 6);
        if (b.w > 5) ctx.fillRect((b.x + b.w - 2) * TILE + 4, (b.y + 1) * TILE + 6, 6, 6);
      }
    }

    // speech bubbles (drawn last, screen-space text at fixed size)
    for (const a of sorted) {
      if (!a.bubble) continue;
      drawBubble(a);
    }

    ctx.restore();
  }

  function drawBubble(a) {
    const text = a.bubble.length > 64 ? a.bubble.slice(0, 62) + "…" : a.bubble;
    ctx.font = "5.5px 'JetBrains Mono'";
    const w = Math.min(110, ctx.measureText(text).width + 8);
    const lines = wrap(text, 100 / 5.5 * 1.8);
    const lh = 7, bh = lines.length * lh + 5;
    const bx = a.x * TILE + 8 - w / 2, by = a.y * TILE - bh - 4;
    ctx.fillStyle = "rgba(11,14,17,.92)";
    ctx.fillRect(bx, by, w, bh);
    ctx.strokeStyle = "#6da3c7";
    ctx.lineWidth = 0.5;
    ctx.strokeRect(bx, by, w, bh);
    ctx.fillStyle = "#cfd6dd";
    ctx.textAlign = "left";
    lines.forEach((ln, i) => ctx.fillText(ln, bx + 4, by + 7 + i * lh));
    // tail
    ctx.fillStyle = "#6da3c7";
    ctx.fillRect(a.x * TILE + 7, by + bh, 2, 3);
  }

  function wrap(text, maxChars) {
    const words = text.split(" "), lines = [];
    let cur = "";
    for (const wd of words) {
      if ((cur + " " + wd).length > maxChars && cur) { lines.push(cur); cur = wd; }
      else cur = cur ? cur + " " + wd : wd;
    }
    if (cur) lines.push(cur);
    return lines.slice(0, 3);
  }

  // ------------------------------------------------------------ interaction
  function screenToWorld(sx, sy) {
    const rect = canvas.getBoundingClientRect();
    return { x: (sx - rect.left) / cam.zoom + cam.x, y: (sy - rect.top) / cam.zoom + cam.y };
  }

  function agentAt(sx, sy) {
    const w = screenToWorld(sx, sy);
    let best = null, bestD = 14;
    for (const a of agents) {
      const d = Math.hypot(a.x * TILE + 8 - w.x, a.y * TILE + 8 - w.y);
      if (d < bestD) { bestD = d; best = a; }
    }
    return best;
  }

  function init(canvasEl, onSelect) {
    canvas = canvasEl;
    ctx = canvas.getContext("2d");

    let dragging = false, moved = false, last = null;
    canvas.addEventListener("mousedown", e => { dragging = true; moved = false; last = [e.clientX, e.clientY]; canvas.classList.add("dragging"); });
    window.addEventListener("mouseup", () => { dragging = false; canvas.classList.remove("dragging"); });
    window.addEventListener("mousemove", e => {
      if (dragging) {
        const dx = e.clientX - last[0], dy = e.clientY - last[1];
        if (Math.abs(dx) + Math.abs(dy) > 3) moved = true;
        cam.x -= dx / cam.zoom; cam.y -= dy / cam.zoom;
        last = [e.clientX, e.clientY];
      } else if (canvas.matches(":hover")) {
        const a = agentAt(e.clientX, e.clientY);
        hoverId = a ? a.id : null;
        canvas.style.cursor = a ? "pointer" : "grab";
      }
    });
    canvas.addEventListener("click", e => {
      if (moved) return;
      const a = agentAt(e.clientX, e.clientY);
      if (a) { selectedId = a.id; onSelect(a.id); }
    });
    canvas.addEventListener("wheel", e => {
      e.preventDefault();
      const before = screenToWorld(e.clientX, e.clientY);
      cam.zoom = Math.max(0.8, Math.min(6, cam.zoom * (e.deltaY < 0 ? 1.15 : 0.87)));
      const after = screenToWorld(e.clientX, e.clientY);
      cam.x += before.x - after.x; cam.y += before.y - after.y;
    }, { passive: false });

    window.addEventListener("resize", () => { if (mapData) draw(); });

    // rAF capped at ~30fps (plenty for tile-per-tick movement), with an
    // interval heartbeat as fallback: some embedded/backgrounded browsers
    // throttle or suspend rAF entirely.
    const FRAME_MS = 33;
    let lastDraw = 0;
    (function loop() {
      requestAnimationFrame(loop);
      const now = performance.now();
      if (now - lastDraw < FRAME_MS || document.hidden) return;
      lastDraw = now;
      draw();
    })();
    // no document.hidden check here: embedded webviews report hidden=true
    // permanently while still being visible — the heartbeat is their only paint
    setInterval(() => {
      if (performance.now() - lastDraw > 250) { lastDraw = performance.now(); draw(); }
    }, 200);
  }

  function select(id) { selectedId = id; }

  return { init, setData, setAgents, select };
})();

const AGENT_JOBS = {};   // filled by main.js from the init payload
