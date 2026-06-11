/* Procedural pixel-art citizens. No image assets — every sprite is drawn
   from the citizen's id hash: skin, hair, and a job-coloured outfit. */

const SPRITES = (() => {

  const SKIN = ["#e8b98a", "#d9a06b", "#c1875a", "#9c6b43", "#7a5233", "#f0caa0"];
  const HAIR = ["#2b2118", "#4a342a", "#6e4f2f", "#8a8a8a", "#c9c2b2", "#3d3d46", "#7a3b2e"];

  const JOB_COLORS = {
    "baker": "#c9b18a", "baker's hand": "#c9b18a",
    "librarian": "#7a6e9e", "mayor": "#a8485e",
    "cafe owner": "#b07a4a", "blacksmith": "#5e6670", "apprentice smith": "#5e6670",
    "doctor": "#cfd6dd", "nurse": "#cfd6dd",
    "fisherman": "#4a7a8c", "ferryman": "#4a7a8c",
    "farmer": "#6e8a4a", "farmhand": "#6e8a4a",
    "market trader": "#c98a3d", "grocer": "#c98a3d", "tailor": "#9e4a7a",
    "teacher": "#5e8a7a", "tavern keeper": "#8c5e3d",
    "clerk": "#6d7a8c", "courier": "#c9c25e",
    "carpenter": "#8a6e4a", "retired judge": "#5e5e70",
    "postman": "#4a6ec9", "handyman": "#7a7a5e",
  };

  function hash(str) {
    let h = 2166136261;
    for (let i = 0; i < str.length; i++) { h ^= str.charCodeAt(i); h = Math.imul(h, 16777619); }
    return h >>> 0;
  }

  function paletteFor(id, job) {
    const h = hash(id);
    return {
      skin: SKIN[h % SKIN.length],
      hair: HAIR[(h >> 3) % HAIR.length],
      coat: JOB_COLORS[job] || "#8a8a8a",
      legs: ["#3a3f4a", "#4a4036", "#2e3a3a"][(h >> 6) % 3],
    };
  }

  /* Body is an 8x12 pixel figure drawn at 1px cells, scaled by the renderer.
     frame 0/1 = walk bob. */
  function drawFigure(ctx, px, py, scale, pal, frame, facing, talking) {
    const P = (x, y, w, h, c) => { ctx.fillStyle = c; ctx.fillRect(px + x * scale, py + y * scale, w * scale, h * scale); };
    const bob = frame === 1 ? 1 : 0;

    // hair + head
    P(2, 0 + bob, 4, 2, pal.hair);
    P(2, 2 + bob, 4, 3, pal.skin);
    if (facing !== "n") { // eyes
      P(facing === "w" ? 2 : 3, 3 + bob, 1, 1, "#1a1a1a");
      if (facing !== "w" && facing !== "e") P(5 - 1, 3 + bob, 1, 1, "#1a1a1a");
    } else {
      P(2, 2 + bob, 4, 3, pal.hair); // back of head
    }
    // coat
    P(1, 5 + bob, 6, 4, pal.coat);
    P(0, 5 + bob, 1, 3, pal.skin);   // arms
    P(7, 5 + bob, 1, 3, pal.skin);
    // legs (alternate on walk frames)
    if (frame === 1) { P(2, 9 + bob, 2, 3 - bob, pal.legs); P(5, 9 + bob, 1, 3 - bob, pal.legs); }
    else { P(2, 9, 1, 3, pal.legs); P(5, 9, 2, 3, pal.legs); }
    // talking marker
    if (talking) P(6, -1 + bob, 2, 1, "#6da3c7");
  }

  function drawPortrait(canvas, id, job) {
    const ctx = canvas.getContext("2d");
    const pal = paletteFor(id, job);
    ctx.clearRect(0, 0, 64, 64);
    ctx.fillStyle = "#161c22";
    ctx.fillRect(0, 0, 64, 64);
    // big head-and-shoulders, 8px cells
    const P = (x, y, w, h, c) => { ctx.fillStyle = c; ctx.fillRect(x * 8, y * 8, w * 8, h * 8); };
    P(2, 0, 4, 2, pal.hair);
    P(1.6, 0.4, 4.8, 1.2, pal.hair);
    P(2, 2, 4, 3, pal.skin);
    P(2.6, 3, 0.8, 0.8, "#1a1a1a");
    P(4.6, 3, 0.8, 0.8, "#1a1a1a");
    P(3.2, 4.2, 1.6, 0.4, "#7a4a3a");
    P(1, 5, 6, 3, pal.coat);
    P(3, 5, 2, 1, pal.skin);
    // scan line accent
    ctx.fillStyle = "rgba(232,163,61,.08)";
    for (let y = 0; y < 64; y += 4) ctx.fillRect(0, y, 64, 1);
  }

  return { paletteFor, drawFigure, drawPortrait, hash };
})();
