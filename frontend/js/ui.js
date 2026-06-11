/* Panels: census roster, inspector (dossier/memory/bonds/talk), dispatches feed,
   event injection, speed controls. */

const UI = (() => {
  let selectedId = null;
  let chatHistory = [];
  let citizenNames = {};

  const $ = s => document.querySelector(s);

  // -------------------------------------------------------------- roster
  function buildRoster(citizens, onSelect) {
    const ul = $("#roster");
    ul.innerHTML = "";
    $("#census-count").textContent = citizens.length;
    for (const c of citizens) {
      citizenNames[c.id] = c.name;
      const li = document.createElement("li");
      li.dataset.id = c.id;
      const pal = SPRITES.paletteFor(c.id, c.job);
      li.innerHTML = `<span class="r-name"><span class="r-dot" style="background:${pal.coat}"></span>${c.name}</span>
                      <span class="r-act" data-act="${c.id}">${c.job}</span>`;
      li.addEventListener("click", () => onSelect(c.id));
      ul.appendChild(li);
    }
  }

  function updateRoster(agents) {
    for (const a of agents) {
      const el = document.querySelector(`[data-act="${a.id}"]`);
      if (el) {
        el.textContent = a.activity;
        el.classList.toggle("r-talk", a.talking);
      }
    }
  }

  // ------------------------------------------------------------ inspector
  async function selectCitizen(id) {
    selectedId = id;
    chatHistory = [];
    $("#chat-log").innerHTML = "";
    Renderer.select(id);
    document.querySelectorAll("#roster li").forEach(li =>
      li.classList.toggle("selected", li.dataset.id === id));
    $("#insp-empty").hidden = true;
    $("#insp-body").hidden = false;
    await refreshInspector();
  }

  async function refreshInspector() {
    if (!selectedId) return;
    let d;
    try {
      d = await (await fetch(`/api/citizen/${selectedId}`)).json();
    } catch { return; }
    if (!d || d.error) return;

    $("#insp-status").textContent = d.id.toUpperCase();
    $("#insp-name").textContent = d.name;
    $("#insp-job").textContent = `${d.job}, ${d.age} — ${d.mood}`;
    $("#insp-where").textContent = `${d.location} · ${d.activity}`;
    SPRITES.drawPortrait($("#portrait"), d.id, d.job);

    const eb = $("#bar-energy"), sb = $("#bar-social");
    eb.style.width = `${d.energy * 100}%`; eb.classList.toggle("low", d.energy < 0.25);
    sb.style.width = `${d.social * 100}%`; sb.classList.toggle("low", d.social < 0.25);

    $("#insp-bio").textContent = `${d.traits}. ${d.bio} Lives at ${d.home}.`;

    $("#insp-schedule").innerHTML = d.schedule.map(s =>
      `<li><span class="sched-hour">${String(s.hour).padStart(2, "0")}:00</span>${esc(s.activity)} <span class="sched-place">@ ${esc(s.place)}</span></li>`).join("");

    $("#insp-memories").innerHTML = d.memories.length
      ? d.memories.map(m =>
        `<li><span class="mem-kind ${m.kind}">${m.kind.slice(0, 4).toUpperCase()}</span><span class="mem-text">${esc(m.text)}</span></li>`).join("")
      : `<li class="mem-text">No memories recorded yet.</li>`;

    $("#insp-bonds").innerHTML = d.relationships.length
      ? d.relationships.map(r =>
        `<li><span class="bond-aff ${r.affinity >= 0 ? "pos" : "neg"}">${r.affinity > 0 ? "+" : ""}${r.affinity}</span>${esc(r.name)}<span class="bond-note">${esc(r.note)}</span></li>`).join("")
      : `<li class="mem-text">No strong bonds yet.</li>`;
  }

  function esc(s) {
    return String(s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  // tabs
  function initTabs() {
    document.querySelectorAll(".tab").forEach(btn => {
      btn.addEventListener("click", () => {
        document.querySelectorAll(".tab").forEach(b => b.classList.toggle("active", b === btn));
        document.querySelectorAll(".tabpane").forEach(p => p.hidden = p.id !== `tab-${btn.dataset.tab}`);
      });
    });
  }

  // -------------------------------------------------------------- chat
  function initChat() {
    $("#chat-form").addEventListener("submit", async e => {
      e.preventDefault();
      const input = $("#chat-input"), btn = e.target.querySelector("button");
      const text = input.value.trim();
      if (!text || !selectedId) return;
      input.value = "";
      addMsg("user", text);
      chatHistory.push({ role: "user", text });
      const pending = addMsg("them pending", "…thinking");
      btn.disabled = true;
      try {
        const r = await fetch(`/api/chat/${selectedId}`, {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ message: text, history: chatHistory }),
        });
        const data = await r.json();
        pending.remove();
        const reply = data.reply || "(no answer)";
        addMsg("them", reply, citizenNames[selectedId]);
        chatHistory.push({ role: "them", text: reply });
      } catch {
        pending.textContent = "(connection lost)";
      } finally {
        btn.disabled = false;
        input.focus();
      }
    });
  }

  function addMsg(cls, text, speaker) {
    const log = $("#chat-log");
    const div = document.createElement("div");
    div.className = `msg ${cls}`;
    if (speaker) div.innerHTML = `<span class="speaker">${esc(speaker).toUpperCase()}</span>${esc(text)}`;
    else div.textContent = text;
    log.appendChild(div);
    log.scrollTop = log.scrollHeight;
    return div;
  }

  // -------------------------------------------------------------- feed
  function pushFeed(items) {
    const ul = $("#feed");
    for (const f of items) {
      const li = document.createElement("li");
      li.className = f.kind;
      li.innerHTML = `<span class="f-clock">${esc(f.clock)}</span>${esc(f.text)}`;
      ul.appendChild(li);
    }
    while (ul.children.length > 120) ul.removeChild(ul.firstChild);
    ul.scrollTop = ul.scrollHeight;
  }

  // ------------------------------------------------------------ controls
  function initControls() {
    document.querySelectorAll(".speedgroup button").forEach(btn => {
      btn.addEventListener("click", async () => {
        document.querySelectorAll(".speedgroup button").forEach(b => b.classList.toggle("active", b === btn));
        await fetch("/api/speed", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ speed: parseFloat(btn.dataset.speed) }),
        });
      });
    });

    $("#event-form").addEventListener("submit", async e => {
      e.preventDefault();
      const input = $("#event-input");
      const text = input.value.trim();
      if (!text) return;
      input.value = "";
      await fetch("/api/event", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text, scope: "town" }),
      });
    });
  }

  function setClock(clock, simMinute) {
    $("#clock").textContent = clock.toUpperCase().replace(",", " —");
    const h = (simMinute / 60) % 24;
    const icon = $("#daypart-icon");
    icon.className = "daypart" + (h >= 21 || h < 5 ? " night" : (h >= 18 || h < 7 ? " dusk" : ""));
  }

  function setOllama(ok) { $("#ollama-led .led").classList.toggle("on", ok); }

  return { buildRoster, updateRoster, selectCitizen, refreshInspector, pushFeed, initTabs, initChat, initControls, setClock, setOllama };
})();
