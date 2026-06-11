/* Boot: WebSocket link + wiring. */

(() => {
  let inspectorTimer = null;

  function connect() {
    const ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);

    ws.onmessage = e => {
      const msg = JSON.parse(e.data);
      if (msg.type === "init") {
        for (const c of msg.citizens) AGENT_JOBS[c.id] = c.job;
        Renderer.setData(msg);
        UI.buildRoster(msg.citizens, UI.selectCitizen);
        UI.pushFeed(msg.feed || []);
        UI.setClock(msg.clock, 0);
      } else if (msg.type === "tick") {
        Renderer.setAgents(msg.agents, msg.sim_minute);
        UI.updateRoster(msg.agents);
        UI.setClock(msg.clock, msg.sim_minute);
        UI.setOllama(msg.ollama);
        if (msg.feed) UI.pushFeed(msg.feed);
      }
    };

    ws.onclose = () => { clearInterval(keepalive); setTimeout(connect, 1500); };
    const keepalive = setInterval(() => { if (ws.readyState === 1) ws.send("ping"); }, 20000);
  }

  Renderer.init(document.getElementById("map"), UI.selectCitizen);
  UI.initTabs();
  UI.initChat();
  UI.initControls();
  connect();

  // refresh the open inspector every few seconds
  inspectorTimer = setInterval(() => UI.refreshInspector(), 4000);
})();
