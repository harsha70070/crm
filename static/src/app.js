/* NestWeb CRM - dashboard UI (vanilla JS, hash routing). Talks to the Python API, or to the
 * in-browser demo backend when no server is reachable. */
(function () {
  "use strict";

  // ------------------------------------------------------------------ utilities
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const LANG = {
    en: { name: "English", native: "English", short: "EN" }, hi: { name: "Hindi", native: "हिन्दी", short: "HI" },
    te: { name: "Telugu", native: "తెలుగు", short: "TE" }, kn: { name: "Kannada", native: "ಕನ್ನಡ", short: "KN" }, ta: { name: "Tamil", native: "தமிழ்", short: "TA" },
  };
  const STATUSES = ["new", "contacted", "callback", "interested", "qualified", "won", "not_interested", "lost", "dnd"];
  const STATUS_LABEL = { new: "New", contacted: "Contacted", callback: "Callback", interested: "Interested", qualified: "Qualified", won: "Won",
    not_interested: "Not interested", lost: "Lost", dnd: "Do not call" };
  const OUTCOME_LABEL = { interested: "Interested", qualified: "Qualified", callback: "Callback", not_interested: "Not interested", voicemail: "Voicemail",
    no_answer: "No answer", wrong_number: "Wrong number", dnd_request: "Asked not to call", transferred: "Transferred", failed: "Failed" };
  const parseDate = (iso) => (iso ? new Date(/Z$|[+-]\d\d:\d\d$/.test(iso) ? iso : iso + "Z") : null);
  const fmtDate = (iso) => { const d = parseDate(iso); return d ? d.toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }) : ""; };
  const fmtDay = (iso) => { const d = new Date(iso + "T00:00:00"); return d.toLocaleDateString("en-IN", { day: "numeric", month: "short" }); };
  const dur = (s) => (s ? (s >= 60 ? Math.floor(s / 60) + "m " + String(s % 60).padStart(2, "0") + "s" : s + "s") : "0s");
  const inr = (n) => "₹" + Number(n || 0).toLocaleString("en-IN", { maximumFractionDigits: 0 });
  const langChip = (l) => (l && LANG[l] ? `<span class="lang ${l}" lang="${l}">${esc(LANG[l].native)}</span>` : "");
  const langPath = (ls) => (ls || []).map(langChip).join('<span class="lang-sep" aria-hidden="true">→</span>');
  const pill = (s, label) => (s ? `<span class="pill ${esc(s)}">${esc(label || STATUS_LABEL[s] || OUTCOME_LABEL[s] || s.replace(/_/g, " "))}</span>` : "");
  const scoreBar = (n) => `<span class="score"><i><b style="width:${Math.max(0, Math.min(100, n || 0))}%"></b></i>${n || 0}</span>`;
  const isVoice = (c) => ["phone", "web"].includes(c.channel);

  const I = {
    home: "M3 11l9-7 9 7v9a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z",
    live: "M5 4h4l2 5-2.5 1.5a11 11 0 0 0 5 5L15 13l5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 6a2 2 0 0 1 2-2",
    users: "M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8M22 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75",
    pipeline: "M4 4h4v16H4zM10 4h4v10h-4zM16 4h4v6h-4z",
    megaphone: "M3 11v2a1 1 0 0 0 1 1h2l5 4V6L6 10H4a1 1 0 0 0-1 1zM15 8a5 5 0 0 1 0 8M18 5a9 9 0 0 1 0 14",
    calls: "M4 6h16M4 12h16M4 18h10",
    bot: "M12 3v3M5 8h14a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2zM9 13h.01M15 13h.01",
    chat: "M21 12a8 8 0 0 1-11.6 7.1L4 21l1.9-5.4A8 8 0 1 1 21 12z",
    tasks: "M9 11l3 3 8-8M20 12v7a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h9",
    shield: "M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z",
    plug: "M9 2v6M15 2v6M6 8h12v3a6 6 0 0 1-12 0zM12 17v5",
    more: "M5 12h.01M12 12h.01M19 12h.01",
    volume: "M11 5 6 9H2v6h4l5 4V5zM15.5 8.5a5 5 0 0 1 0 7M19 5a9 9 0 0 1 0 14",
    target: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM12 12h.01",
    plus: "M12 5v14M5 12h14", upload: "M12 16V4M7 9l5-5 5 5M4 20h16", play: "M7 4l13 8-13 8z", pause: "M8 5v14M16 5v14",
    mic: "M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3zM5 11a7 7 0 0 0 14 0M12 18v3", x: "M6 6l12 12M18 6L6 18",
    eye: "M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12zM12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z",
    eyeOff: "M3 3l18 18M10.6 5.1A10.8 10.8 0 0 1 12 5c6.5 0 10 7 10 7a17.6 17.6 0 0 1-3.2 4.1M6.6 6.6C3.9 8.4 2 12 2 12s3.5 7 10 7a9.7 9.7 0 0 0 5.4-1.6M9.9 9.9a3 3 0 0 0 4.2 4.2",
    end: "M3 15c5-5 13-5 18 0l-3 3-3-2v-2a10 10 0 0 0-6 0v2l-3 2z",
    search: "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM20 20l-3.5-3.5", replay: "M3 12a9 9 0 1 0 3-6.7L3 8M3 3v5h5",
    sun: "M12 17a5 5 0 1 0 0-10 5 5 0 0 0 0 10zM12 1v2M12 21v2M4.2 4.2l1.4 1.4M18.4 18.4l1.4 1.4M1 12h2M21 12h2M4.2 19.8l1.4-1.4M18.4 5.6l1.4-1.4",
    moon: "M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z", palette: "M12 3a9 9 0 1 0 0 18c1 0 1.5-.8 1.5-1.5 0-1-.8-1.4-.8-2.3 0-1 .8-1.7 1.8-1.7H17a4 4 0 0 0 4-4C21 6.6 17 3 12 3zM7.5 11h.01M10 7.5h.01M14.5 7.5h.01",
  };
  const icon = (n) => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${I[n]}"/></svg>`;

  function toast(msg, isErr = false, link = null) {
    const el = document.createElement("div");
    el.className = "toast" + (isErr ? " err" : ""); el.textContent = msg;
    if (link) { const a = document.createElement("a"); a.href = link.href; a.textContent = link.label; el.appendChild(a); }
    $("#toasts").appendChild(el);
    setTimeout(() => { el.classList.add("out"); setTimeout(() => el.remove(), 320); }, isErr ? 6000 : 3800);
  }

  // ------------------------------------------------------------------ theme (dark default = brand black; brand colours overridable)
  const THEME_KEY = "nestweb-theme";
  const PRESETS = [
    { name: "Violet", brand: "#8b7cf6", brand2: "#22d3ee" }, { name: "Electric blue", brand: "#3b82f6", brand2: "#22d3ee" },
    { name: "Emerald", brand: "#10b981", brand2: "#a3e635" }, { name: "Sunset", brand: "#f97316", brand2: "#facc15" },
    { name: "Rose", brand: "#f43f5e", brand2: "#fb923c" }, { name: "Mono", brand: "#e5e7eb", brand2: "#9ca3af" },
  ];
  const theme = (() => { try { return { mode: "dark", ...JSON.parse(localStorage.getItem(THEME_KEY) || "{}") }; } catch (e) { return { mode: "dark" }; } })();
  const hexOk = (h) => /^#[0-9a-f]{6}$/i.test(h || "");
  function inkFor(hex) {
    const n = parseInt(hex.slice(1), 16), r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255;
    const lin = (c) => { c /= 255; return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4; };
    const L = 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);
    return L > 0.36 ? "#0b0717" : "#ffffff";
  }
  function applyTheme() {
    const root = document.documentElement;
    root.dataset.mode = theme.mode === "light" ? "light" : "dark";
    ["--brand", "--brand-2", "--brand-ink"].forEach((v) => root.style.removeProperty(v));
    if (hexOk(theme.brand)) { root.style.setProperty("--brand", theme.brand); root.style.setProperty("--brand-ink", inkFor(theme.brand)); }
    if (hexOk(theme.brand2)) root.style.setProperty("--brand-2", theme.brand2);
    const meta = document.querySelector('meta[name="theme-color"]'); if (meta) meta.content = theme.mode === "light" ? "#f4f5f8" : "#000000";
    $$(".theme-toggle button").forEach((b) => b.classList.toggle("on", b.dataset.mode === root.dataset.mode));
  }
  const saveTheme = () => { try { localStorage.setItem(THEME_KEY, JSON.stringify(theme)); } catch (e) { /* ignore */ } };
  const setTheme = (patch) => { Object.assign(theme, patch); for (const k of Object.keys(patch)) if (patch[k] === undefined) delete theme[k]; applyTheme(); saveTheme(); };
  const toggleMode = () => setTheme({ mode: theme.mode === "light" ? "dark" : "light" });
  // keep every open tab in sync when the theme changes in one of them
  window.addEventListener("storage", (e) => { if (e.key !== THEME_KEY) return; try { const t = JSON.parse(e.newValue || "{}");
    Object.keys(theme).forEach((k) => delete theme[k]); Object.assign(theme, { mode: "dark", ...t }); applyTheme(); } catch (err) { /* ignore */ } });
  applyTheme();

  // ------------------------------------------------------------------ motion helpers
  const reduced = () => window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  function countUp(root) {
    $$("[data-count]", root).forEach((el) => {
      const target = parseFloat(el.dataset.count); const dec = (el.dataset.count.split(".")[1] || "").length; const suffix = el.dataset.suffix || "";
      const fmt = (v) => (dec ? v.toFixed(dec) : Math.round(v).toLocaleString("en-IN")) + suffix;
      if (reduced() || !isFinite(target)) { el.textContent = fmt(target || 0); return; }
      const t0 = performance.now(), dur = 900;
      const step = (t) => { const k = Math.min(1, (t - t0) / dur); const e = 1 - Math.pow(1 - k, 3); el.textContent = fmt(target * e); if (k < 1) requestAnimationFrame(step); };
      el.textContent = fmt(0); requestAnimationFrame(step);
    });
  }
  const levels = (lang, n = 7, cls = "") => `<span class="levels ${lang || ""} ${cls}" aria-hidden="true">${"<i></i>".repeat(n)}</span>`;
  function spark(values) {
    const v = values.length ? values : [0]; const max = Math.max(1, ...v); const W = 120, H = 30;
    const pts = v.map((y, i) => [v.length === 1 ? W : (i / (v.length - 1)) * W, H - 3 - (y / max) * (H - 6)]);
    const d = pts.map((p, i) => (i ? "L" : "M") + p[0].toFixed(1) + " " + p[1].toFixed(1)).join(" ");
    return `<svg class="spark" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" aria-hidden="true"><path class="a" d="${d} L${W} ${H} L0 ${H} Z"/><path class="l" d="${d}"/></svg>`;
  }
  const skeleton = () => '<div class="skel" aria-label="Loading"><i class="h"></i><i></i><i class="b"></i><i></i><i class="b"></i></div>';

  // ------------------------------------------------------------------ API layer
  const API = {
    mode: "server", health: null, token: "",
    async init() {
      try { this.token = localStorage.getItem("nestweb-token") || ""; } catch (e) { /* storage blocked */ }
      try {
        const r = await fetch("/api/health", { headers: { Accept: "application/json" } });
        const ct = r.headers.get("content-type") || "";
        if (r.ok && ct.includes("json")) { this.health = await r.json(); this.mode = "server"; return; }
      } catch (e) { /* no server */ }
      this.mode = "demo";
      this.health = await window.NestWebDemo.handle("GET", "/api/health");
    },
    async req(method, path, body) {
      if (this.mode === "demo") {
        try { return await window.NestWebDemo.handle(method, path, body); } catch (e) { throw new Error(e.message); }
      }
      const r = await fetch(path, { method, headers: { "Content-Type": "application/json", ...(this.token ? { Authorization: "Bearer " + this.token } : {}) },
        body: body !== undefined ? JSON.stringify(body) : undefined });
      if (r.status === 401) { askToken(); throw new Error("Sign-in needed"); }
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Request failed (" + r.status + ")");
      return data;
    },
    get(p) { return this.req("GET", p); }, post(p, b = {}) { return this.req("POST", p, b); }, put(p, b) { return this.req("PUT", p, b); },
    patch(p, b = {}) { return this.req("PATCH", p, b); }, del(p) { return this.req("DELETE", p); },
    async importCsv(text) {
      if (this.mode === "demo") return this.req("POST", "/api/leads/import", { csv: text });
      const r = await fetch("/api/leads/import", { method: "POST", body: text, headers: { "Content-Type": "text/csv", ...(this.token ? { Authorization: "Bearer " + this.token } : {}) } });
      if (!r.ok) throw new Error("Import failed"); return r.json();
    },
    wsUrl(path) { return (location.protocol === "https:" ? "wss://" : "ws://") + location.host + path + (path.includes("?") ? "&" : "?") + "token=" + encodeURIComponent(this.token); },
    subscribe(fn) {
      if (this.mode === "demo") return window.NestWebDemo.subscribe(fn);
      let ws, stopped = false;
      const connect = () => {
        ws = new WebSocket(this.wsUrl("/ws/live"));
        ws.onmessage = (m) => { try { fn(JSON.parse(m.data)); } catch (e) { /* ignore */ } };
        ws.onclose = () => { if (!stopped) setTimeout(connect, 2000); };
      };
      connect(); return () => { stopped = true; ws && ws.close(); };
    },
    simulator(agentId, leadId, onEvent) {
      if (this.mode === "demo") return window.NestWebDemo.openSimulator(agentId, leadId, onEvent);
      const ws = new WebSocket(this.wsUrl(`/ws/simulator?agent_id=${agentId}` + (leadId ? `&lead_id=${leadId}` : "")));
      ws.onmessage = (m) => onEvent(JSON.parse(m.data));
      ws.onclose = () => onEvent({ type: "hangup" });
      const queue = []; ws.onopen = () => queue.splice(0).forEach((t) => ws.send(t));
      const send = (obj) => { const t = JSON.stringify(obj); ws.readyState === 1 ? ws.send(t) : queue.push(t); };
      return { send: (text) => send({ type: "user", text }), hangup: () => { send({ type: "hangup" }); setTimeout(() => ws.close(), 300); } };
    },
  };
  let tokenAsked = false;
  async function askToken() {
    if (tokenAsked) return; tokenAsked = true;
    let mode = "token";
    try { mode = (await (await fetch("/api/health")).json()).auth_mode || "token"; } catch (e) { /* keep token */ }
    const ov = document.createElement("div"); ov.className = "overlay center";
    ov.innerHTML = mode === "password"
      ? `<form class="login" method="post" action="/api/login" autocomplete="on">
        <div class="login-brand"><span class="login-logo" aria-hidden="true">${icon("live")}</span><b>NestWeb CRM</b></div>
        <h2>Welcome back</h2><p class="muted">Sign in to see your calls, leads and AI agents.</p>
        <label class="f" for="login-username"><span>Username</span>
          <input type="text" id="login-username" name="username" required autocomplete="username" autocapitalize="none" autocorrect="off" spellcheck="false" inputmode="text"></label>
        <label class="f" for="login-password"><span>Password</span>
          <span class="pw-wrap"><input type="password" id="login-password" name="password" required autocomplete="current-password">
          <button type="button" class="pw-toggle" aria-label="Show password" aria-pressed="false">${icon("eye")}</button></span></label>
        <p class="login-err" id="login-err" role="alert"></p>
        <button class="btn primary login-go" type="submit">Sign in</button>
        <p class="muted small login-note">You'll stay signed in on this device for 30 days.</p></form>`
      : `<form class="modal"><h2>Sign in</h2><p class="muted small">This server is protected. Enter the admin token (ADMIN_TOKEN in Cloudflare).</p>
        <label class="f"><span>Admin token</span><input type="text" name="t" required autocomplete="off"></label><button class="btn primary">Continue</button></form>`;
    if (mode === "password") ov.classList.add("login-screen");
    document.body.appendChild(ov);
    const pw = $("#login-password", ov), tg = $(".pw-toggle", ov);
    if (tg) tg.onclick = () => { const show = pw.type === "password"; pw.type = show ? "text" : "password";
      tg.setAttribute("aria-pressed", String(show)); tg.setAttribute("aria-label", show ? "Hide password" : "Show password");
      tg.innerHTML = icon(show ? "eyeOff" : "eye"); pw.focus(); };
    const done = (tok) => { API.token = tok; try { localStorage.setItem("nestweb-token", tok); } catch (err) { /* ignore */ } ov.remove(); tokenAsked = false; route(); };
    $("form", ov).onsubmit = async (e) => {
      e.preventDefault();
      if (mode !== "password") return done(e.target.t.value.trim());
      const btn = $(".login-go", ov); btn.disabled = true; btn.textContent = "Signing in…"; $("#login-err", ov).textContent = "";
      if (pw) pw.type = "password"; // so the browser offers to save it as a password
      try {
        const r = await fetch("/api/login", { method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ username: e.target.username.value, password: e.target.password.value }) });
        const j = await r.json().catch(() => ({}));
        if (r.ok && j.token) return done(j.token);
        $("#login-err", ov).textContent = j.error || "Couldn't sign in.";
      } catch (err) { $("#login-err", ov).textContent = "No connection. Try again."; }
      btn.disabled = false; btn.textContent = "Sign in";
    };
  }
  function signOut() { try { localStorage.removeItem("nestweb-token"); } catch (e) { /* ignore */ } API.token = ""; location.hash = "#dashboard"; location.reload(); }

  // ------------------------------------------------------------------ navigation
  const NAV = [
    ["dashboard", "Overview", "home"], ["results", "Call results", "target"], ["live", "Live calls", "live"], ["leads", "Leads", "users"], ["pipeline", "Pipeline", "pipeline"],
    ["campaigns", "Campaigns", "megaphone"], ["calls", "Call history", "calls"], ["agents", "AI agents", "bot"], ["test", "Test the agent", "chat"],
    ["tasks", "Tasks", "tasks"], ["compliance", "Compliance", "shield"], ["setup", "Go live", "plug"],
  ];
  const BOTTOM = ["dashboard", "results", "live", "leads"];
  let liveCount = 0;
  function renderNav(active) {
    $("#nav").innerHTML = NAV.map(([k, label, ic], i) =>
      (i === 7 ? '<div class="nav-group">Set up</div>' : "") +
      `<a href="#${k}" class="${active === k ? "active" : ""}">${icon(ic)}<span>${label}</span>${k === "live" && liveCount ? `<span class="badge-live num">${levels("", 3)}${liveCount}</span>` : ""}</a>`).join("") +
      (API.token ? `<a href="#" id="nav-sign-out">${icon("x")}<span>Sign out</span></a>` : "");
    if ($("#nav-sign-out")) $("#nav-sign-out").onclick = (e) => { e.preventDefault(); signOut(); };
    $("#bottom-nav").innerHTML = BOTTOM.map((k) => { const [, label, ic] = NAV.find((n) => n[0] === k);
      return `<a href="#${k}" class="${active === k ? "active" : ""}">${icon(ic)}<span>${label === "Call results" ? "Results" : label === "Live calls" ? "Live" + (liveCount ? " (" + liveCount + ")" : "") : label}</span></a>`; }).join("") +
      `<a href="#" id="more-btn" class="${BOTTOM.includes(active) ? "" : "active"}">${icon("more")}<span>More</span></a>`;
    $("#more-btn").onclick = (e) => { e.preventDefault(); openMore(); };
    const demo = API.mode === "demo" || (API.health && API.health.demo_mode);
    $("#mode-foot").innerHTML = `<div class="mode-line"><span class="mode-dot ${demo ? "" : "live"}"></span>${demo ? "Demo mode: simulated customers" : "Live: calling real numbers"}</div>
      <div class="theme-toggle" role="group" aria-label="Theme"><button data-mode="dark">${"Dark"}</button><button data-mode="light">Light</button></div>`;
    $$(".theme-toggle button").forEach((b) => (b.onclick = () => setTheme({ mode: b.dataset.mode })));
    applyTheme();
  }
  function openMore() {
    const ov = document.createElement("div"); ov.className = "overlay";
    ov.innerHTML = `<div class="more-sheet">${NAV.filter(([k]) => !BOTTOM.includes(k)).map(([k, l, ic]) => `<a href="#${k}">${icon(ic)}${l}</a>`).join("")}${API.token ? `<a href="#" id="sign-out">${icon("x")}Sign out</a>` : ""}</div>`;
    ov.onclick = () => ov.remove(); document.body.appendChild(ov);
    const so = $("#sign-out", ov); if (so) so.onclick = (e) => { e.preventDefault(); signOut(); };
  }

  let page = null;
  async function route() {
    // Routes are plain hashes (#leads, #call-12, #test-lead-5, #calls-outcome-qualified) so links work inside hosted previews.
    const hash = decodeURIComponent(location.hash.replace(/^#\/?/, "")) || "dashboard";
    const bits = hash.split(/[-/]/);
    const name = bits[0];
    let id; const params = new URLSearchParams();
    if (bits.length === 2) id = bits[1];
    else if (bits.length >= 3) params.set(bits[1], bits.slice(2).join("-"));
    const key = { lead: "leads", campaign: "campaigns", call: "calls", agent: "agents" }[name] || name;
    // close any open panel / dialog / search when the page changes (incl. the phone's Back button)
    document.querySelectorAll(".overlay").forEach((o) => o.remove()); paletteOpen = false;
    renderNav(key);
    const fn = PAGES[name] || PAGES.dashboard;
    if (page && page.leave) page.leave();
    page = { onEvent: null, leave: null };
    const main = $("#main");
    main.classList.remove("enter");
    main.innerHTML = skeleton();
    try { await fn(main, id, params, page); } catch (e) { main.innerHTML = `<div class="panel empty"><b>Couldn't load this page</b>${esc(e.message)}</div>`; }
    void main.offsetWidth; main.classList.add("enter");
    countUp(main);
    window.scrollTo(0, 0);
  }
  window.addEventListener("hashchange", route);

  const bannerHidden = () => { try { return sessionStorage.getItem("nestweb-banner") === "hide"; } catch (e) { return false; } };
  document.addEventListener("click", (e) => { const x = e.target.closest && e.target.closest(".banner .x"); if (!x) return;
    try { sessionStorage.setItem("nestweb-banner", "hide"); } catch (err) { /* ignore */ } x.closest(".banner").remove(); });
  const demoBanner = () => (API.mode === "demo" || API.health.demo_mode) && !bannerHidden()
    ? `<div class="banner" role="note"><div>${API.mode === "demo"
      ? "<b>Demo mode.</b> This preview runs entirely in your browser and calls simulated customers. To call real people, run the server with a Sarvam AI key and a phone provider: <a href=\"#setup\">see Go live</a>."
      : API.health.voice_ready
        ? "<b>No phone line yet.</b> Voice tests and share links work. Campaigns call simulated customers until you connect a phone provider: <a href=\"#setup\">see Go live</a>."
        : "<b>Demo mode.</b> Calls go to simulated customers. To talk to the agent and call real people, add a Sarvam AI key and a phone provider: <a href=\"#setup\">see Go live</a>."}</div><button class="x" aria-label="Hide this message">${icon("x")}</button></div>` : "";

  // ------------------------------------------------------------------ shared renderers
  // Which language a line is really in, from its script (Telugu letters → Telugu even if the call was still marked English).
  const SCRIPT_RANGES = [["te", 0x0C00, 0x0C7F], ["kn", 0x0C80, 0x0CFF], ["ta", 0x0B80, 0x0BFF], ["hi", 0x0900, 0x097F]];
  const scriptLang = (text) => {
    const n = { te: 0, kn: 0, ta: 0, hi: 0 }; let latin = 0;
    for (const ch of String(text || "")) {
      const c = ch.codePointAt(0);
      if ((c >= 65 && c <= 90) || (c >= 97 && c <= 122)) { latin++; continue; }
      for (const [l, a, b] of SCRIPT_RANGES) if (c >= a && c <= b) { n[l]++; break; }
    }
    const [best, cnt] = Object.entries(n).sort((a, b) => b[1] - a[1])[0];
    return cnt >= 3 && cnt * 2 >= latin * 0.6 ? best : null;
  };
  async function toCloneWav(file) {
    const buf = await file.arrayBuffer();
    const Ctx = window.AudioContext || window.webkitAudioContext;
    const ctx = new Ctx();
    let audio;
    try { audio = await ctx.decodeAudioData(buf.slice(0)); }
    catch (e) { throw new Error("This browser couldn't read that file. Try an .mp3 or .wav, or record again."); }
    finally { ctx.close && ctx.close(); }
    const n = audio.length, mono = new Float32Array(n);
    for (let c = 0; c < audio.numberOfChannels; c++) { const d = audio.getChannelData(c); for (let i = 0; i < n; i++) mono[i] += d[i] / audio.numberOfChannels; }
    // Loudness every 50 ms; the hiss level is the quiet 10th percentile. Speech starts at the first window 12 dB
    // above the hiss, and the clip ends at the last pause between 8 and 15 seconds, so no word is cut in half.
    const sr = audio.sampleRate, win = Math.round(sr * 0.05), db = [];
    for (let i = 0; i + win <= n; i += win) { let s2 = 0; for (let j = i; j < i + win; j++) s2 += mono[j] * mono[j]; db.push(10 * Math.log10(s2 / win + 1e-12)); }
    const floor = [...db].sort((a, b) => a - b)[Math.floor(db.length * 0.1)] || -60;
    const firstLoud = db.findIndex((d) => d > floor + 12);
    const start = Math.max(0, (firstLoud < 0 ? 0 : firstLoud - 4)) * win;
    const quiet = (k) => db[k] !== undefined && db[k] < floor + 6;
    let endW = Math.min(db.length, Math.floor((start + sr * 15) / win));
    for (let k = endW - 1; k > Math.floor((start + sr * 8) / win); k--) { if (quiet(k) && quiet(k - 1) && quiet(k - 2)) { endW = k; break; } }
    const len = Math.min(n - start, endW * win - start);
    if (len < sr * 5) throw new Error("The recording is too short. Record 10 to 15 seconds of speech.");
    const off = new OfflineAudioContext(1, Math.ceil(len * 24000 / sr), 24000);
    const src = off.createBuffer(1, len, sr); src.copyToChannel(mono.subarray(start, start + len), 0);
    const node = off.createBufferSource(); node.buffer = src; node.connect(off.destination); node.start();
    const out = (await off.startRendering()).getChannelData(0);
    let peak = 0; for (const x of out) peak = Math.max(peak, Math.abs(x));
    const gain = peak > 0 ? Math.min(4, 0.89 / peak) : 1, fade = 2400;
    const pcm = new DataView(new ArrayBuffer(44 + out.length * 2));
    const w = (o, str) => { for (let i = 0; i < str.length; i++) pcm.setUint8(o + i, str.charCodeAt(i)); };
    w(0, "RIFF"); pcm.setUint32(4, 36 + out.length * 2, true); w(8, "WAVEfmt "); pcm.setUint32(16, 16, true); pcm.setUint16(20, 1, true);
    pcm.setUint16(22, 1, true); pcm.setUint32(24, 24000, true); pcm.setUint32(28, 48000, true); pcm.setUint16(32, 2, true); pcm.setUint16(34, 16, true);
    w(36, "data"); pcm.setUint32(40, out.length * 2, true);
    for (let i = 0; i < out.length; i++) {
      const f2 = Math.min(1, i / fade, (out.length - 1 - i) / fade);
      pcm.setInt16(44 + i * 2, Math.max(-1, Math.min(1, out[i] * gain * f2)) * 32767, true);
    }
    let bin = ""; const bytes = new Uint8Array(pcm.buffer);
    for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
    return btoa(bin);
  }
  const TRANSLATED = new Map();  // text -> English, so a re-render keeps what was already translated
  function renderTranscript(turns, opts = {}) {
    if (!turns || !turns.length) return '<div class="muted">No conversation recorded.</div>';
    const from = opts.animateFrom ?? Infinity;
    return `<div class="transcript chat">${turns.map((t, i) => {
      const anim = i >= from ? " anim" : "";
      const tagged = t.lang && LANG[t.lang] ? t.lang : "en";
      if (t.role === "system") return `<div class="switch ${tagged}${anim}" lang="${tagged}">${esc(t.text.replace(/^Language switched to /, "Switched to "))}</div>`;
      const l = scriptLang(t.text) || tagged;
      const who = t.role === "agent" ? (opts.agentName || "AI agent") : (opts.leadName || "Customer");
      const lat = opts.showLatency && t.latency_ms ? `<span class="lat">replied in ${t.latency_ms} ms${t.brain_ms ? ` (AI brain ${t.brain_ms} ms, voice ${Math.max(0, t.latency_ms - t.brain_ms)} ms)` : ""}</span>` : "";
      const nonEnglish = /[\u0900-\u0DFF]/.test(t.text);  // has Hindi/Telugu/Kannada/Tamil letters
      const done = TRANSLATED.get(t.text);
      const tr = nonEnglish ? (done
        ? `<div class="tr-out" lang="en">${esc(done)}</div><button class="tr-btn" type="button" data-tr="hide">Hide translation</button>`
        : `<button class="tr-btn" type="button" data-tr="${l}">Translate to English</button>`) : "";
      const side = t.role === "agent" ? "left" : "right";
      return `<div class="turn ${t.role} ${side} ${l} ${t.interrupted ? "interrupted" : ""}${anim}"><div class="bubble"><div class="who"><b>${esc(who)}</b><span class="native" lang="${l}">${esc(LANG[l].native)}</span></div>
        <div class="txt" lang="${l}">${esc(t.text)}</div>${tr}</div>${lat ? `<div class="meta">${lat}</div>` : ""}</div>`;
    }).join("")}</div>`;
  }
  document.addEventListener("click", async (e) => {
    const b = e.target.closest && e.target.closest(".tr-btn"); if (!b) return;
    const bubble = b.closest(".bubble"); const txt = bubble.querySelector(".txt").textContent;
    if (b.dataset.tr === "hide") { TRANSLATED.delete(txt); bubble.querySelector(".tr-out")?.remove(); b.dataset.tr = ""; b.textContent = "Translate to English"; return; }
    if (bubble.querySelector(".tr-out")) return;
    b.disabled = true; b.textContent = "Translating…";
    try {
      const r = await API.post("/api/translate", { text: txt, lang: b.dataset.tr });
      TRANSLATED.set(txt, r.text);
      const out = document.createElement("div"); out.className = "tr-out"; out.lang = "en"; out.textContent = r.text;
      b.before(out); b.dataset.tr = "hide"; b.textContent = "Hide translation";
    } catch (err) { b.textContent = "Couldn't translate. Tap to try again"; }
    b.disabled = false;
  });
  const FIELD_LABEL = { name: "Name", company: "Company", city: "City", business_type: "Business", need: "Need", budget: "Budget", timeline: "Timeline",
    email: "Email", interest_level: "Interest", notes: "Notes", next_step: "Next step", monthly_budget_inr: "Monthly budget (₹)", decision_maker: "Decision maker",
    product_interest: "Plan interest", objection: "Objection", purpose: "Purpose", configuration: "Looking for", preferred_location: "Area",
    home_loan: "Home loan", decision_makers: "Decides with", site_visit: "Site visit" };
  const kv = (obj, skip = []) => {
    const rows = Object.entries(obj || {}).filter(([k, v]) => !skip.includes(k) && v !== null && v !== "" && v !== undefined);
    return rows.length ? `<dl class="kv">${rows.map(([k, v]) => `<dt>${esc(FIELD_LABEL[k] || (k[0].toUpperCase() + k.slice(1)).replace(/_/g, " "))}</dt><dd>${esc(typeof v === "boolean" ? (v ? "Yes" : "No") : v)}</dd>`).join("")}</dl>`
      : '<div class="muted small">Nothing captured yet.</div>';
  };
  function modal(html, { wide = false } = {}) {
    const ov = document.createElement("div"); ov.className = "overlay center";
    ov.innerHTML = `<div class="modal" role="dialog" aria-modal="true" style="${wide ? "width:min(760px,100%)" : ""}">${html}</div>`;
    ov.addEventListener("click", (e) => { if (e.target === ov) ov.remove(); });
    document.body.appendChild(ov);
    const close = () => ov.remove();
    $$("[data-close]", ov).forEach((b) => (b.onclick = close));
    const first = $("input,select,textarea", ov); first && first.focus();
    return { el: ov, close };
  }
  function drawer(html) {
    const ov = document.createElement("div"); ov.className = "overlay";
    ov.innerHTML = `<div class="drawer" role="dialog" aria-modal="true">${html}</div>`;
    ov.addEventListener("click", (e) => { if (e.target === ov) ov.remove(); });
    document.body.appendChild(ov);
    const close = () => ov.remove(); $$("[data-close]", ov).forEach((b) => (b.onclick = close));
    return { el: ov, close };
  }
  function ask(message, okLabel = "Confirm") {
    return new Promise((resolve) => {
      const m = modal(`<h2 style="font-size:18px">${esc(message)}</h2><div class="actions mt" style="justify-content:flex-end">
        <button class="btn" data-no>Cancel</button><button class="btn primary" data-yes>${esc(okLabel)}</button></div>`);
      $("[data-no]", m.el).onclick = () => { m.close(); resolve(false); };
      $("[data-yes]", m.el).onclick = () => { m.close(); resolve(true); };
    });
  }
  const closeBtn = `<button class="btn ghost sm close-x" data-close aria-label="Close">${icon("x")}</button>`;
  const formData = (form) => Object.fromEntries(new FormData(form).entries());

  function bars(byDay) {
    const days = []; const map = Object.fromEntries((byDay || []).map((d) => [d.date, d]));
    for (let i = 13; i >= 0; i--) { const d = new Date(); d.setDate(d.getDate() - i); const k = d.toLocaleDateString("en-CA"); days.push(map[k] || { date: k, dialed: 0, connected: 0, qualified: 0 }); }
    const max = Math.max(1, ...days.map((d) => d.dialed));
    const C = { nc: "color-mix(in oklab, var(--muted) 35%, transparent)", c: "var(--brand)", q: "var(--brand-2)" };
    const h = (n) => (n / max) * 150;
    return `<div class="chart" data-chart><div class="bars" role="img" aria-label="Calls per day, last 14 days">${days.map((d, i) => `
        <div class="col" data-i="${i}" data-day="${fmtDay(d.date)}" data-d="${d.dialed}" data-c="${d.connected}" data-q="${d.qualified}">
          <div class="stack" style="animation-delay:${i * 25}ms">
            ${d.qualified ? `<span style="height:${h(d.qualified)}px;background:${C.q}"></span>` : ""}
            ${d.connected - d.qualified ? `<span style="height:${h(d.connected - d.qualified)}px;background:${C.c}"></span>` : ""}
            ${d.dialed - d.connected ? `<span style="height:${h(d.dialed - d.connected)}px;background:${C.nc}"></span>` : ""}
            ${d.dialed ? "" : '<span style="height:2px;background:var(--line)"></span>'}</div></div>`).join("")}</div>
      <div class="xlabels">${days.map((d, i) => `<span>${i % 2 ? "" : fmtDay(d.date)}</span>`).join("")}</div>
      <div class="tip" style="opacity:0"></div></div>
      <div class="legend mt"><span><i style="background:${C.nc}"></i>Not answered</span><span><i style="background:${C.c}"></i>Answered</span><span><i style="background:${C.q}"></i>Qualified</span></div>`;
  }
  function bindBars(root) {
    $$("[data-chart]", root).forEach((ch) => {
      const tip = $(".tip", ch);
      const hide = () => { tip.style.opacity = 0; $$(".col", ch).forEach((c) => c.classList.remove("dim")); };
      $$(".col", ch).forEach((col) => {
        const show = () => {
          const r = col.getBoundingClientRect(), cr = ch.getBoundingClientRect();
          tip.innerHTML = `<b>${col.dataset.day}</b>${col.dataset.d} dialled<br><i style="background:var(--brand)"></i>${col.dataset.c} answered<br><i style="background:var(--brand-2)"></i>${col.dataset.q} qualified`;
          tip.style.left = Math.min(Math.max(r.left - cr.left + r.width / 2, 70), cr.width - 70) + "px"; tip.style.top = "6px"; tip.style.opacity = 1;
          $$(".col", ch).forEach((c) => c.classList.toggle("dim", c !== col));
        };
        col.addEventListener("pointerenter", (e) => { if (e.pointerType === "mouse") show(); });
        col.addEventListener("pointerdown", show);          // touch / pen: tap a day
      });
      ch.addEventListener("pointerleave", (e) => { if (e.pointerType === "mouse") hide(); });
      document.addEventListener("pointerdown", (e) => { if (!ch.contains(e.target)) hide(); });
    });
  }
  const hbars = (obj, labels, colorFor) => {
    const rows = Object.entries(obj || {}).sort((a, b) => b[1] - a[1]); const max = Math.max(1, ...rows.map((r) => r[1]));
    return rows.length ? rows.map(([k, n]) => `<div class="hbar"><span ${LANG[k] ? `lang="${k}"` : ""}>${esc(labels[k] || k)}</span><span class="track"><b style="width:${n / max * 100}%;${colorFor ? "background:" + colorFor(k) : ""}"></b></span><span class="n">${n}</span></div>`).join("")
      : '<div class="muted small">No data yet.</div>';
  };
  const funnel = (f) => {
    const steps = [["Dialled", f.dialed], ["Connected", f.connected], ["Conversations", f.conversations], ["Interested", f.interested], ["Qualified", f.qualified]];
    const max = Math.max(1, f.dialed);
    return `<div class="funnel">${steps.map(([l, n], i) => `<div class="step"><span>${l}</span><span class="track"><b style="width:${n / max * 100}%;--o:${1 - i * 0.14}"></b></span><span class="num right">${n}</span></div>`).join("")}</div>`;
  };

  // ------------------------------------------------------------------ call results (who to call back, who's interested…)
  const BUCKETS = {
    callback: { label: "Call back", tone: "warn", desc: "Asked you to call them at another time" },
    interested: { label: "Interested", tone: "good", desc: "Booked a demo, asked for a person, or showed strong interest" },
    maybe: { label: "Maybe", tone: "maybe", desc: "Listened and shared details, but didn't commit yet" },
    not_interested: { label: "Not interested", tone: "bad", desc: "Said no, wrong number, or asked not to be called" },
    unreached: { label: "Not reached yet", tone: "faint", desc: "No answer or voicemail. Retried automatically by your campaigns" },
  };
  const BUCKET_ORDER = ["callback", "interested", "maybe", "not_interested"];
  const fmtWhen = (iso) => { const d = parseDate(iso); if (!d) return "";
    const today = new Date(); const tm = new Date(); tm.setDate(today.getDate() + 1);
    const t = d.toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" });
    if (d.toDateString() === today.toDateString()) return "today, " + t;
    if (d.toDateString() === tm.toDateString()) return "tomorrow, " + t;
    return d.toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short" }) + ", " + t; };
  const isOverdue = (iso) => { const d = parseDate(iso); return d && d < new Date(); };
  function resultLine(b, it) {
    const due = it.task && it.task.due_at;
    if (b === "callback") return due ? (isOverdue(due) ? "Overdue: was due " : "Call ") + fmtWhen(due) : (it.next_step || "Asked for a callback");
    if (b === "interested") return (it.outcome === "qualified" && it.task && it.task.type === "site_visit" ? "Site visit booked" : (OUTCOME_HEAD[it.outcome] || [, "Interested"])[1]) + (due ? ", " + fmtWhen(due) : "");
    if (b === "maybe") return it.next_step || "Showed some interest";
    if (b === "not_interested") return OUTCOME_LABEL[it.outcome] || "Not interested";
    return (OUTCOME_LABEL[it.outcome] || "Not reached") + (it.attempts > 1 ? ` · ${it.attempts} tries` : "");
  }
  const langCounts = (obj) => Object.entries(obj || {}).sort((a, b) => b[1] - a[1])
    .map(([l, n]) => `<span class="lc" lang="${l}"><i style="background:var(--${l})"></i>${esc((LANG[l] || {}).native || l)} <b class="num">${n}</b></span>`).join("");

  function resultsBoard(r) {
    const B = r.buckets; const reached = r.reached || 0;
    const pct = (n) => (reached ? Math.round(n / reached * 100) : 0);
    if (!r.people) return `<section class="results empty-r"><div class="r-head"><div><h2>What happened on your calls</h2>
      <p>Once your agent finishes calls, you'll see here who to call back, who's interested, who's a maybe and who said no, in any language.</p></div>
      <a class="btn primary" href="#campaigns-new-1">${icon("plus")}Start a campaign</a></div></section>`;
    const seg = [...BUCKET_ORDER, "unreached"].filter((k) => B[k].count);
    return `<section class="results" aria-labelledby="r-title">
      <div class="r-head"><div><h2 id="r-title">What happened on your calls</h2>
        <p><b class="num">${r.people}</b> people called in the last ${r.days} days · <b class="num">${reached}</b> spoke with the agent</p></div>
        <div class="r-btns"><button class="btn" data-export>${icon("upload")}Export</button><a class="btn" href="#results">${icon("users")}See everyone</a></div></div>
      <div class="r-split" role="img" aria-label="${seg.map((k) => `${BUCKETS[k].label}: ${B[k].count}`).join(", ")}">
        ${seg.map((k, i) => `<a href="#results-${k}" class="t-${BUCKETS[k].tone}" style="flex:${B[k].count};--d:${i * 90}ms" title="${BUCKETS[k].label}: ${B[k].count}"></a>`).join("")}</div>
      <div class="r-cards">${BUCKET_ORDER.map((k) => { const v = B[k];
        return `<a class="r-card t-${BUCKETS[k].tone}" href="#results-${k}">
          <div class="r-top"><span class="r-label"><i></i>${BUCKETS[k].label}</span><span class="r-pct num">${pct(v.count)}%</span></div>
          <div class="r-n num" data-count="${v.count}">${v.count}</div>
          <div class="r-desc">${BUCKETS[k].desc}</div>
          ${v.count ? `<div class="r-langs">${langCounts(v.languages)}</div>` : ""}
          <ul class="r-people">${v.items.slice(0, 3).map((it) => `<li><b>${esc(it.name)}</b><span ${k === "callback" && it.task && isOverdue(it.task.due_at) ? 'class="overdue"' : ""}>${esc(resultLine(k, it))}</span></li>`).join("")
            || '<li class="none">Nobody here yet</li>'}</ul>
          ${v.count > 3 ? `<span class="r-more">See all ${v.count}</span>` : v.count ? '<span class="r-more">Open list</span>' : ""}</a>`; }).join("")}</div>
      <div class="r-all"><a class="btn" href="#results">${icon("users")}See everyone</a><button class="btn" data-export>${icon("upload")}Export</button></div>
      ${B.unreached.count ? `<a class="r-unreached" href="#results-unreached"><span><i></i><b class="num">${B.unreached.count}</b> didn't pick up yet. Your campaigns retry them automatically.</span><span class="r-more">See them</span></a>` : ""}
    </section>`;
  }

/*__EXPORT__*/

  // ------------------------------------------------------------------ pages
  const PAGES = {};

  PAGES.report = async (main) => {
    const d = await gatherAll(); const { res, ov } = d; const B = res.buckets;
    const pct = (n) => (res.reached ? Math.round(n / res.reached * 100) : 0);
    const when = (iso) => (iso ? fmtDate(iso) : "");
    const keys = [...BUCKET_ORDER, "unreached"]; const maxB = Math.max(1, ...keys.map((k) => B[k].count));
    const langs = Object.entries(ov.languages || {}).sort((a, b) => b[1] - a[1]); const maxL = Math.max(1, ...langs.map((x) => x[1]));
    const tbl = (k, cols, limit = 50) => B[k].items.length ? `<table class="rp-t"><thead><tr>${cols.map((c) => `<th>${c[0]}</th>`).join("")}</tr></thead><tbody>
      ${B[k].items.slice(0, limit).map((it) => `<tr>${cols.map((c) => `<td>${c[1](it)}</td>`).join("")}</tr>`).join("")}</tbody></table>${B[k].items.length > limit ? `<p class="small muted">+ ${B[k].items.length - limit} more in the Excel export.</p>` : ""}`
      : `<p class="muted">Nobody in this group.</p>`;
    const nm = (it) => `<b>${esc(it.name)}</b><div class="small muted">${esc(it.phone)}${it.city ? " · " + esc(it.city) : ""}</div>`;
    const lg = (it) => `<span lang="${esc(it.language)}">${esc(langName(it.language))}</span>`;
    const said = (it) => `<div class="small">${esc(it.summary)}</div>${it.next_step ? `<div class="small muted"><b>Next:</b> ${esc(it.next_step)}</div>` : ""}`;
    main.innerHTML = `<div class="page-head no-print"><div><h1>Report</h1><p>Print it or save it as PDF to share. The same numbers are in the Excel and PowerPoint exports.</p></div>
      <div class="actions"><button class="btn primary" id="rp-print">${icon("calls")}Save as PDF / print</button><button class="btn" id="rp-pptx">${icon("megaphone")}PowerPoint</button><button class="btn" id="rp-xlsx">${icon("tasks")}Excel</button></div></div>
      <p class="small muted no-print rp-hint">Tip: in the print window choose "Save as PDF" as the printer. On a phone, use Share > Print. If nothing opens here, download the PowerPoint and save it as PDF.</p>
      <article class="rp">
        <header class="rp-cover"><div class="rp-brand">${esc(d.company)}</div><h1>AI calling report</h1>
          <p>Last ${res.days} days · generated ${new Date().toLocaleString("en-IN", { day: "numeric", month: "long", year: "numeric", hour: "numeric", minute: "2-digit" })}</p></header>
        <section class="rp-s"><h2>At a glance</h2><div class="rp-tiles">
          ${[[res.people, "People called", ov.calls + " calls in total"], [res.reached, "Spoke with the agent", ov.connect_rate + "% answered"], [B.interested.count, "Interested", ov.qualified + " booked or transferred"],
            [B.callback.count, "Call back", "asked for another time"], [ov.language_switch_calls, "Switched language", "agent followed automatically"], [ov.minutes, "Talk minutes", "≈ " + inr(ov.cost_inr) + " estimated"]]
            .map(([n, k, sub]) => `<div class="rp-tile"><div class="n num">${n}</div><div class="k">${k}</div><div class="s">${sub}</div></div>`).join("")}</div></section>
        <section class="rp-s rp-two"><div><h2>How the calls ended</h2><p class="small muted">One row per person, from their latest call.</p>
          ${keys.map((k) => `<div class="rp-bar t-${BUCKETS[k].tone}"><span>${BUCKETS[k].label}</span><span class="track"><b style="width:${B[k].count / maxB * 100}%"></b></span><span class="num">${B[k].count}${k === "unreached" ? "" : ` · ${pct(B[k].count)}%`}</span></div>`).join("")}</div>
          <div><h2>Languages</h2><p class="small muted">Language each answered call ended in.</p>
          ${langs.map(([l, n]) => `<div class="rp-bar"><span lang="${l}">${esc(LANG[l] ? LANG[l].name + (LANG[l].native !== LANG[l].name ? " · " + LANG[l].native : "") : l)}</span><span class="track"><b style="width:${n / maxL * 100}%;background:var(--${l})"></b></span><span class="num">${n}</span></div>`).join("") || '<p class="muted">No answered calls yet.</p>'}</div></section>
        <section class="rp-s"><h2>Interested <span class="num">(${B.interested.count})</span></h2>${tbl("interested", [["Person", nm], ["Language", lg], ["Result", (it) => esc(outcomeText(it.outcome))], ["Booked for", (it) => esc(when(it.task && it.task.due_at))], ["What happened", said], ["Score", (it) => it.score]])}</section>
        <section class="rp-s"><h2>Call back <span class="num">(${B.callback.count})</span></h2>${tbl("callback", [["Person", nm], ["Language", lg], ["When to call", (it) => esc(when(it.task && it.task.due_at) || "Any time")], ["What they said", said]])}</section>
        <section class="rp-s"><h2>Maybe <span class="num">(${B.maybe.count})</span></h2>${tbl("maybe", [["Person", nm], ["Language", lg], ["What they said", said], ["Score", (it) => it.score]])}</section>
        <section class="rp-s"><h2>Not interested <span class="num">(${B.not_interested.count})</span> and not reached <span class="num">(${B.unreached.count})</span></h2>
          ${tbl("not_interested", [["Person", nm], ["Language", lg], ["Reason", (it) => esc(OUTCOME_LABEL[it.outcome] || it.outcome)], ["Last call", (it) => esc(fmtDate(it.when))]])}
          ${B.unreached.count ? tbl("unreached", [["Person", nm], ["Result", (it) => esc(OUTCOME_LABEL[it.outcome] || it.outcome)], ["Tries", (it) => it.attempts], ["Last try", (it) => esc(fmtDate(it.when))]]) : ""}</section>
        <footer class="rp-foot small muted">Prepared with NestWeb CRM. Conclusions are written by the AI after each call; open a call in the app to read the full conversation.</footer>
      </article>`;
    $("#rp-print").onclick = () => { try { window.print(); } catch (e) { toast("Printing isn't allowed here. Download the PowerPoint and save it as PDF.", true); } };
    $("#rp-pptx").onclick = (e) => runExport(e.currentTarget, "pptx", "Presentation", async () => XP.save(`ai-calling-results-${XP.stamp()}.pptx`, await salesDeck(d)));
    $("#rp-xlsx").onclick = (e) => runExport(e.currentTarget, "xlsx", "Workbook", async () => XP.save(`nestweb-crm-export-${XP.stamp()}.xlsx`, fullWorkbook(d)));
  };

  PAGES.results = async (main, bucket, _p, pg) => {
    const [r, agents] = await Promise.all([API.get("/api/analytics/results"), API.get("/api/agents").catch(() => [])]);
    let cur = BUCKETS[bucket] ? bucket : (BUCKET_ORDER.find((k) => r.buckets[k].count) || "callback");
    let lang = "", q = "";
    const tabs = [...BUCKET_ORDER, "unreached"];
    main.innerHTML = `<div class="page-head"><div><h1>Call results</h1><p>Everyone your AI agent called in the last ${r.days} days, grouped by how their latest call ended. Open anyone to read the full conversation.</p></div>
      <div class="actions"><button class="btn" id="r-copy">${icon("tasks")}Copy this list</button><a class="btn" href="#report">${icon("calls")}Report</a><button class="btn primary" id="r-export">${icon("upload")}Export</button></div></div>
      <div class="r-tabs" role="tablist">${tabs.map((k) => `<button role="tab" class="r-tab t-${BUCKETS[k].tone}" data-b="${k}"><i></i>${BUCKETS[k].label}<b class="num">${r.buckets[k].count}</b></button>`).join("")}</div>
      <section class="panel"><div class="toolbar"><input type="search" id="r-q" placeholder="Search name, phone, city, what they said" aria-label="Search people">
        <div class="r-lf" id="r-lf"></div></div><div id="r-list"></div></section>`;
    const items = () => r.buckets[cur].items.filter((it) => (!lang || it.language === lang)
      && (!q || [it.name, it.phone, it.city, it.company, it.summary, it.next_step].join(" ").toLowerCase().includes(q)));
    const draw = () => {
      $$(".r-tab", main).forEach((t) => { t.classList.toggle("on", t.dataset.b === cur); t.setAttribute("aria-selected", t.dataset.b === cur); });
      const langs = r.buckets[cur].languages;
      $("#r-lf").innerHTML = Object.keys(langs).length > 1 ? `<button class="chip ${lang ? "" : "on"}" data-l="">All languages</button>` +
        Object.entries(langs).sort((a, b) => b[1] - a[1]).map(([l, n]) => `<button class="chip ${lang === l ? "on" : ""}" data-l="${l}" lang="${l}">${esc((LANG[l] || {}).native || l)} <span class="num muted">${n}</span></button>`).join("") : "";
      $$("#r-lf .chip").forEach((c) => (c.onclick = () => { lang = c.dataset.l; draw(); }));
      const list = items(); const tone = BUCKETS[cur].tone;
      $("#r-list").innerHTML = list.length ? `<div class="r-desc-line muted small">${BUCKETS[cur].desc}.</div><ul class="r-rows">${list.map((it) => `
        <li class="r-row t-${tone}">
          <div class="r-who"><a href="#lead-${it.lead_id}" class="r-name">${esc(it.name)}</a>
            <a class="r-tel num" href="tel:${esc(it.phone)}">${esc(it.phone)}</a>
            <span class="sub">${esc([it.company, it.city].filter(Boolean).join(", "))}</span></div>
          <div class="r-what"><div class="r-line ${cur === "callback" && it.task && isOverdue(it.task.due_at) ? "overdue" : ""}">${esc(resultLine(cur, it))}</div>
            ${it.summary ? `<div class="clamp small">${esc(it.summary)}</div>` : ""}
            ${it.next_step && cur !== "maybe" && cur !== "callback" ? `<div class="small muted"><b>Next:</b> ${esc(it.next_step)}</div>` : ""}</div>
          <div class="r-meta"><span class="r-langpath">${langPath(it.languages_used.length ? it.languages_used : [it.language])}</span>
            <span class="small muted">${fmtDate(it.when)} · ${dur(it.duration_s)}</span>
            ${["unreached"].includes(cur) ? "" : `<span class="small" title="Lead score">${scoreBar(it.score)}</span>`}</div>
          <div class="r-act"><a class="btn sm primary" href="#call-${it.call_id}">${icon("chat")}Conversation</a>
            ${it.lead_status !== "dnd" && cur !== "not_interested" && agents.length ? `<button class="btn sm" data-dial="${it.lead_id}" data-name="${esc(it.name)}">${icon("live")}AI call now</button>` : ""}</div>
        </li>`).join("")}</ul>`
        : `<div class="empty"><b>${q || lang ? "No one matches" : "Nobody here yet"}</b>${q || lang ? "Try a different search or language." : BUCKETS[cur].desc + "."}</div>`;
      $$("[data-dial]", main).forEach((b) => (b.onclick = async () => {
        b.disabled = true;
        try { const res = await API.post(`/api/leads/${b.dataset.dial}/call`, { agent_id: (agents.find((a) => a.active !== false) || agents[0]).id });
          toast("Calling " + b.dataset.name + "…", false, { href: "#call-" + res.call_id, label: "Watch" }); } catch (e) { toast(e.message, true); b.disabled = false; }
      }));
    };
    $$(".r-tab", main).forEach((t) => (t.onclick = () => { cur = t.dataset.b; lang = ""; history.replaceState(null, "", "#results-" + cur); draw(); }));
    $("#r-q").oninput = (e) => { q = e.target.value.trim().toLowerCase(); draw(); };
    $("#r-export").onclick = () => exportDialog({ bucket: cur, filter: lang || q ? ((it) => (!lang || it.language === lang)
      && (!q || [it.name, it.phone, it.city, it.company, it.summary, it.next_step].join(" ").toLowerCase().includes(q))) : null,
      filterLabel: [lang && langName(lang), q && "search: " + q].filter(Boolean).join(", ") });
    $("#r-copy").onclick = async () => {
      const list = items();
      const txt = [`${BUCKETS[cur].label} (${list.length})`, ...list.map((it, i) => `${i + 1}. ${it.name} ${it.phone}${it.city ? " (" + it.city + ")" : ""} | ${resultLine(cur, it)}${it.summary ? " | " + it.summary : ""}`)].join("\n");
      toast((await copyText(txt)) ? "List copied. Paste it in WhatsApp, email or a sheet." : "Couldn't copy on this browser", false);
    };
    draw();
    pg.onEvent = (ev) => { if (ev.type === "call_completed" && !document.querySelector(".overlay")) {
      API.get("/api/analytics/results").then((n) => { r.buckets = n.buckets; r.reached = n.reached; r.people = n.people;
        tabs.forEach((k) => { const el = $(`.r-tab[data-b="${k}"] b`, main); if (el) el.textContent = n.buckets[k].count; }); draw(); }).catch(() => {}); } };
  };

  PAGES.dashboard = async (main, _id, _p, pg) => {
    const [o, live, tasks, calls, res] = await Promise.all([API.get("/api/analytics/overview"), API.get("/api/live"), API.get("/api/tasks?done=false"), API.get("/api/calls?limit=8"), API.get("/api/analytics/results")]);
    const upcoming = tasks.filter((t) => !t.done).slice(0, 5);
    const series = (k) => { const m = Object.fromEntries((o.by_day || []).map((d) => [d.date, d[k]])); const out = [];
      for (let i = 13; i >= 0; i--) { const d = new Date(); d.setDate(d.getDate() - i); out.push(m[d.toLocaleDateString("en-CA")] || 0); } return out; };
    const hour = new Date().getHours();
    main.innerHTML = `
      <div class="page-head"><div><h1>${hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening"}</h1><p>Here's how your AI agent is doing over the last 30 days.</p></div>
        <div class="actions"><a class="btn" href="#test">${icon("chat")}Test the agent</a><a class="btn primary" href="#campaigns-new-1">${icon("plus")}New campaign</a></div></div>
      ${demoBanner()}
      ${resultsBoard(res)}
      <section class="hero">
        <div class="hero-live ${live.length ? "" : "idle"}"><div class="label">${live.length ? '<span class="pulse"></span>' : ""}On a call right now</div>
          <div class="big" id="hero-count">${live.length}</div>
          <div class="sub" id="hero-sub">${live.length ? "conversations in progress" : "No calls in progress. Start a campaign to see them here live."}</div>
          <div class="meter">${levels(live[0] ? live[0].language : "", 14, "big" + (live.length ? "" : " idle"))}</div></div>
        <div class="stats">
          <div class="stat"><div><div class="v" data-count="${o.calls}">${o.calls}</div><div class="k">Calls made</div><div class="s">${o.connected} answered · ${o.connect_rate}%</div></div>${spark(series("dialed"))}</div>
          <div class="stat"><div><div class="v" data-count="${o.interested}">${o.interested}</div><div class="k">Interested leads</div><div class="s">${o.qualified} booked or transferred</div></div>${spark(series("qualified"))}</div>
          <div class="stat"><div><div class="v" data-count="${o.language_switch_calls}">${o.language_switch_calls}</div><div class="k">Switched language mid-call</div><div class="s">handled automatically</div></div>
            <div>${Object.keys(o.languages || {}).map(langChip).join(" ") || '<span class="small muted">No calls yet</span>'}</div></div>
          <div class="stat"><div><div class="v" data-count="${o.minutes}">${o.minutes}</div><div class="k">Talk minutes</div><div class="s">≈ ${inr(o.cost_inr)} estimated${o.avg_latency_ms ? " · " + o.avg_latency_ms + " ms replies" : ""}</div></div>${spark(series("connected"))}</div>
        </div>
      </section>
      <div class="grid g-main-side">
        <div class="stack">
          <section class="panel"><div class="panel-head"><h2>Calls per day</h2><span class="hint">last 14 days · hover a day</span></div><div class="panel-body">${bars(o.by_day)}</div></section>
          <section class="panel"><div class="panel-head"><h2>Recent calls</h2><a class="small" href="#calls">All calls</a></div>
            <div class="panel-body" style="padding:6px 0 0">${callsTable(calls)}</div></section>
        </div>
        <div class="stack">
          <section class="panel"><div class="panel-head"><h2>Live now</h2><a class="small" href="#live">Open live view</a></div><div class="panel-body" id="dash-live">${liveMini(live)}</div></section>
          <section class="panel"><div class="panel-head"><h2>Coming up</h2><a class="small" href="#tasks">All tasks</a></div><div class="panel-body">
            ${upcoming.length ? upcoming.map((t) => `<div style="padding:8px 0;border-bottom:1px solid var(--line);display:flex;gap:10px"><span class="pill ${t.type === "demo" ? "qualified" : "callback"}" style="align-self:flex-start">${esc(t.type.replace("_", " "))}</span><div><div>${esc(t.title)}</div><div class="small muted">${fmtDate(t.due_at)}</div></div></div>`).join("")
              : '<div class="muted small">No callbacks or demos booked yet.</div>'}</div></section>
          <section class="panel"><div class="panel-head"><h2>Languages customers ended in</h2></div><div class="panel-body">
            ${hbars(o.languages, Object.fromEntries(Object.entries(LANG).map(([k, v]) => [k, v.native])), (k) => `var(--${k})`)}</div></section>
        </div>
      </div>`;
    bindCallRows(main); bindBars(main);
    $$("[data-export]", main).forEach((b) => (b.onclick = () => exportDialog()));
    let t = null;
    pg.onEvent = (ev) => {
      if (["call_started", "call_ended", "call_completed", "transcript", "language_switch"].includes(ev.type)) {
        clearTimeout(t); t = setTimeout(async () => {
          if (ev.type === "call_completed" && !document.querySelector(".overlay")) return route();
          const lv = await API.get("/api/live"); const el = $("#dash-live"); if (!el) return;
          el.innerHTML = liveMini(lv);
          $("#hero-count").textContent = lv.length; $(".hero-live").classList.toggle("idle", !lv.length);
          $("#hero-sub").textContent = lv.length ? "conversations in progress" : "No calls in progress. Start a campaign to see them here live.";
          $(".hero-live .meter").innerHTML = levels(lv[0] ? lv[0].language : "", 14, "big" + (lv.length ? "" : " idle"));
        }, 350);
      }
    };
  };
  function liveMini(live) {
    if (!live.length) return '<div class="muted small">Conversations appear here the moment a call connects.</div>';
    return live.map((s) => { const last = [...s.transcript].reverse().find((t) => t.role !== "system");
      return `<a href="#live" style="display:block;color:inherit;padding:9px 0;border-bottom:1px solid var(--line);text-decoration:none">
        <div style="display:flex;align-items:center;gap:10px">${levels(s.language, 4)}<b style="color:var(--ink)">${esc(s.lead_name || "Test call")}</b>${langChip(s.language)}<span class="small muted num" style="margin-left:auto">${dur(s.elapsed_s)}</span></div>
        <div class="small muted" style="margin-top:3px" ${last ? `lang="${last.lang}"` : ""}>${last ? esc(last.text.slice(0, 110)) : "Ringing…"}</div></a>`; }).join("");
  }
  function callsTable(calls, { showCampaign = false } = {}) {
    if (!calls.length) return '<div class="empty"><b>No calls yet</b>Start a campaign or call a lead to see results here.</div>';
    return `<div class="scroll-x"><table class="table responsive"><thead><tr><th>When</th><th>Lead</th><th>Outcome</th><th>Languages</th><th>Length</th><th>Score</th><th class="hide-mobile">Summary</th></tr></thead><tbody>
      ${calls.map((c) => `<tr class="clickable" data-call="${c.id}"><td class="num nowrap hide-m"><span class="sub">${fmtDate(c.started_at)}</span></td>
        <td class="nowrap"><b>${esc(c.lead_name)}</b>${showCampaign && c.campaign_id ? `<div class="sub">Campaign #${c.campaign_id}</div>` : ""}<div class="sub">${esc(c.channel === "simulator" ? "Text test" : c.channel === "web" ? "Browser voice test" : c.channel === "demo" ? "Simulated call" : "Phone")}</div></td>
        <td class="inl">${pill(c.outcome || c.status)}</td><td class="inl">${langPath(c.languages_used)}</td><td class="num inl" data-l="Length">${dur(c.duration_s)}</td><td class="inl" data-l="Score">${scoreBar(c.score)}</td>
        <td class="summary hide-m"><div class="clamp">${esc(c.summary)}</div></td></tr>`).join("")}</tbody></table></div>`;
  }
  const bindCallRows = (root) => $$("[data-call]", root).forEach((r) => (r.onclick = () => (location.hash = "#call-" + r.dataset.call)));

  // ---------------- live
  PAGES.live = async (main, _id, _p, pg) => {
    const live = await API.get("/api/live");
    main.innerHTML = `<div class="page-head"><div><h1>Live calls</h1><p>Conversations in progress, as they happen. Each line is coloured by the language being spoken.</p></div></div>
      ${demoBanner()}<div class="live-list" id="live-list"></div>
      <section class="finished"><h2>Recently finished</h2><div class="list" id="fin"></div></section>`;
    const fin = $("#fin");
    const finCard = (c) => conclusionCard(c, { compact: true, href: "#call-" + c.id, who: c.lead ? (c.lead.name || c.lead.phone) : "Test call" });
    const loadFinished = async () => {
      const recent = (await API.get("/api/calls?limit=12")).filter((c) => c.outcome && !["queued", "ringing", "in_progress"].includes(c.status)).slice(0, 6);
      const full = await Promise.all(recent.map((c) => API.get("/api/calls/" + c.id)));
      if (!document.body.contains(fin)) return;
      fin.innerHTML = full.length ? full.map(finCard).join("") : '<div class="muted small">Finished calls appear here with their conclusion.</div>';
    };
    loadFinished();
    const list = $("#live-list");
    const tiles = new Map();
    const tileHtml = (s) => `<header><span data-lv>${levels(s.language, 5)}</span><div><div class="who">${esc(s.lead_name || "Test call")}</div><div class="meta">${esc(s.agent)}</div></div>
        <span data-lang style="margin-left:auto">${langChip(s.language)}</span>
        <button class="btn sm danger" data-hang title="Hang up" aria-label="Hang up this call">${icon("end")}</button></header>
      <div class="body"><div data-tr>${renderTranscript(s.transcript, { leadName: s.lead_name })}</div><div class="side-k">Captured so far</div><div data-col>${kv(s.collected)}</div></div>`;
    const add = (s) => {
      const el = document.createElement("article"); el.className = "live-call " + (s.language || ""); el.innerHTML = tileHtml(s); list.prepend(el);
      const st = { el, data: s }; tiles.set(s.call_id, st);
      $("[data-hang]", el).onclick = async () => { try { await API.post(`/api/calls/${s.call_id}/hangup`); } catch (e) { toast(e.message, true); } };
      return st;
    };
    const empty = () => { if (!tiles.size) list.innerHTML = `<div class="panel empty" id="live-empty" style="grid-column:1/-1"><b>No calls in progress</b>Start a campaign on the <a href="#campaigns">Campaigns</a> page, or <a href="#test">test the agent</a>. New calls will appear here automatically.</div>`; };
    live.forEach(add); empty();
    pg.onEvent = async (ev) => {
      if (ev.type === "call_completed") { clearTimeout(pg._fin); pg._fin = setTimeout(loadFinished, 300); return; }
      let st = tiles.get(ev.call_id);
      if (ev.type === "call_started" && !st) {
        const e = $("#live-empty"); if (e) e.remove();
        const snap = (await API.get("/api/live")).find((s) => s.call_id === ev.call_id);
        if (snap && !tiles.get(ev.call_id)) add(snap);
        return;
      }
      if (!st) return;
      const d = st.data;
      if (ev.type === "transcript") {
        const last = d.transcript[d.transcript.length - 1];
        if (!(last && last.role === ev.role && last.text === ev.text)) d.transcript.push({ role: ev.role, text: ev.text, lang: ev.lang });
      } else if (ev.type === "language_switch") {
        d.language = ev.lang; d.transcript.push({ role: "system", text: "Switched to " + LANG[ev.lang].name + " (" + ev.reason + ")", lang: ev.lang });
        $("[data-lang]", st.el).innerHTML = langChip(ev.lang);
        $("[data-lv]", st.el).innerHTML = levels(ev.lang, 5); st.el.className = "live-call " + ev.lang;
      } else if (ev.type === "lead_update") { d.collected = ev.collected; $("[data-col]", st.el).innerHTML = kv(d.collected); }
      else if (ev.type === "call_ended") {
        st.el.classList.add("ended"); $("[data-lv]", st.el).innerHTML = levels("", 5, "idle");
        $("[data-hang]", st.el).outerHTML = `<a class="btn sm" href="#call-${ev.call_id}">Open record</a>`;
        setTimeout(() => { st.el.remove(); tiles.delete(ev.call_id); empty(); }, 2500);
        return;
      } else return;
      $("[data-tr]", st.el).innerHTML = renderTranscript(d.transcript, { leadName: d.lead_name, animateFrom: d.transcript.length - 1 });
      const body = $(".body", st.el); body.scrollTop = body.scrollHeight;
    };
  };

  // ---------------- leads
  PAGES.leads = async (main, _id, params) => {
    main.innerHTML = `<div class="page-head"><div><h1>Leads</h1><p>Everyone your agent can call. Details the agent hears on calls are saved here automatically.</p></div>
      <div class="actions"><button class="btn" id="imp">${icon("upload")}Import CSV</button><button class="btn primary" id="add">${icon("plus")}Add lead</button></div></div>
      <div id="bulk"></div>
      <section class="panel"><div class="toolbar"><input type="search" id="q" placeholder="Search name, phone, city" aria-label="Search leads">
        <select id="st" aria-label="Filter by status"><option value="">All statuses</option>${STATUSES.map((s) => `<option value="${s}">${STATUS_LABEL[s]}</option>`).join("")}</select>
        <span class="small muted" id="count" style="margin-left:auto"></span></div><div id="lead-table">${skeleton()}</div></section>`;
    let leads = [], sort = { key: "updated_at", dir: -1 }; const selected = new Set();
    const SORTS = { name: (l) => (l.name || "").toLowerCase(), city: (l) => (l.city || "").toLowerCase(), status: (l) => STATUSES.indexOf(l.status),
      score: (l) => l.score || 0, last: (l) => l.last_called_at || "", updated_at: (l) => l.updated_at || "" };
    const th = (k, label, cls = "") => `<th class="sortable ${cls}" data-sort="${k}" aria-sort="${sort.key === k ? (sort.dir > 0 ? "ascending" : "descending") : "none"}">${label}${sort.key === k ? `<span class="arrow">${sort.dir > 0 ? "↑" : "↓"}</span>` : ""}</th>`;
    const renderBulk = () => {
      const el = $("#bulk"); if (!el) return;
      if (!selected.size) { el.innerHTML = ""; return; }
      el.innerHTML = `<div class="bulkbar"><b class="num">${selected.size} selected</b>
        <select id="b-status" aria-label="Change status"><option value="">Change status…</option>${STATUSES.map((s) => `<option value="${s}">${STATUS_LABEL[s]}</option>`).join("")}</select>
        <select id="b-camp" aria-label="Add to campaign"><option value="">Add to campaign…</option></select>
        <button class="btn sm danger" id="b-del">Delete</button><button class="btn sm ghost" id="b-clear">Clear</button></div>`;
      API.get("/api/campaigns").then((cs) => { const sel = $("#b-camp"); if (sel) sel.insertAdjacentHTML("beforeend", cs.filter((c) => c.status !== "completed").map((c) => `<option value="${c.id}">${esc(c.name)}</option>`).join("")); });
      $("#b-status").onchange = async (e) => { if (!e.target.value) return; await Promise.all([...selected].map((id) => API.patch("/api/leads/" + id, { status: e.target.value })));
        toast(`Moved ${selected.size} leads to ${STATUS_LABEL[e.target.value]}`); selected.clear(); load(); };
      $("#b-camp").onchange = async (e) => { if (!e.target.value) return; const r = await API.post(`/api/campaigns/${e.target.value}/leads`, { lead_ids: [...selected] });
        toast(`Added ${r.added} leads to the campaign`); selected.clear(); renderBulk(); draw(); };
      $("#b-del").onclick = async () => { if (!(await ask(`Delete ${selected.size} leads? Their call records are kept.`, "Delete"))) return;
        await Promise.all([...selected].map((id) => API.del("/api/leads/" + id))); toast("Leads deleted"); selected.clear(); load(); };
      $("#b-clear").onclick = () => { selected.clear(); renderBulk(); draw(); };
    };
    const draw = () => {
      const f = SORTS[sort.key]; const rows = leads.slice().sort((a, b) => (f(a) > f(b) ? 1 : f(a) < f(b) ? -1 : 0) * sort.dir);
      $("#count").textContent = rows.length + (rows.length === 1 ? " lead" : " leads");
      $("#lead-table").innerHTML = rows.length ? `<div class="scroll-x"><table class="table responsive has-check"><thead><tr><th style="width:36px"><input type="checkbox" id="all" aria-label="Select all" ${selected.size && selected.size === rows.length ? "checked" : ""}></th>
        ${th("name", "Name")}${th("city", "City")}<th>Language</th>${th("status", "Status")}${th("score", "Score")}${th("last", "Last call", "hide-mobile")}</tr></thead><tbody>
        ${rows.map((l) => `<tr class="clickable ${selected.has(l.id) ? "selected" : ""}" data-lead="${l.id}"><td class="check-cell"><input type="checkbox" data-sel="${l.id}" ${selected.has(l.id) ? "checked" : ""} aria-label="Select ${esc(l.name || l.phone)}"></td>
          <td><b>${esc(l.name || "Unnamed")}</b><div class="sub num">${esc(l.phone)}${l.consent ? "" : ' · <span style="color:var(--warn)">no consent</span>'}</div></td>
          <td class="inl">${esc(l.city)}</td><td class="inl">${langChip(l.preferred_language) || '<span class="sub">not set</span>'}</td><td class="inl">${pill(l.status)}</td><td class="inl" data-l="Score">${scoreBar(l.score)}</td>
          <td class="summary hide-m"><div class="clamp">${esc(l.last_summary)}</div></td></tr>`).join("")}</tbody></table></div>`
        : `<div class="empty"><b>No leads match</b>Try another search, or add a lead.</div>`;
      $$("[data-sort]").forEach((h) => (h.onclick = () => { sort = { key: h.dataset.sort, dir: sort.key === h.dataset.sort ? -sort.dir : 1 }; draw(); }));
      $$("[data-sel]").forEach((c) => { c.onclick = (e) => e.stopPropagation(); c.onchange = () => { const id = +c.dataset.sel; c.checked ? selected.add(id) : selected.delete(id); c.closest("tr").classList.toggle("selected", c.checked); renderBulk(); }; });
      const all = $("#all"); if (all) all.onchange = () => { rows.forEach((l) => (all.checked ? selected.add(l.id) : selected.delete(l.id))); renderBulk(); draw(); };
      $$("[data-lead]").forEach((r) => (r.onclick = (e) => { if (e.target.closest("input")) return; openLead(+r.dataset.lead, load); }));
    };
    const load = async () => {
      const q = $("#q").value.trim(), st = $("#st").value;
      leads = await API.get(`/api/leads?q=${encodeURIComponent(q)}&status=${st}`);
      renderBulk(); draw();
    };
    let t; $("#q").oninput = () => { clearTimeout(t); t = setTimeout(load, 250); };
    $("#st").onchange = load;
    if (params.get("status")) $("#st").value = params.get("status");
    $("#add").onclick = () => leadForm(load);
    $("#imp").onclick = () => importForm(load);
    await load();
  };
  function leadForm(done) {
    const m = modal(`${closeBtn}<h2>Add a lead</h2><p class="muted small">Only add people who agreed to be contacted. Calls skip leads without recorded consent.</p>
      <form id="lf"><div class="row"><label class="f"><span>Name</span><input type="text" name="name" required></label><label class="f"><span>Phone</span><input type="tel" name="phone" required placeholder="98765 43210"></label></div>
      <div class="row"><label class="f"><span>Company</span><input type="text" name="company"></label><label class="f"><span>City</span><input type="text" name="city"></label></div>
      <div class="row"><label class="f"><span>Preferred language</span><select name="preferred_language"><option value="">Not known</option>${Object.entries(LANG).map(([k, v]) => `<option value="${k}">${v.name} (${v.native})</option>`).join("")}</select></label>
        <label class="f"><span>Source</span><input type="text" name="source" value="manual"></label></div>
      <label class="check"><input type="checkbox" name="consent" checked> They agreed to be contacted</label>
      <label class="f mt"><span>How they agreed <small>(for your records)</small></span><input type="text" name="consent_source" placeholder="e.g. website form, 5 Dec"></label>
      <div class="actions" style="justify-content:flex-end"><button type="button" class="btn" data-close>Cancel</button><button class="btn primary">Save lead</button></div></form>`);
    $$("[data-close]", m.el).forEach((b) => (b.onclick = m.close));
    $("#lf", m.el).onsubmit = async (e) => {
      e.preventDefault(); const d = formData(e.target); d.consent = !!e.target.consent.checked;
      try { await API.post("/api/leads", d); m.close(); toast("Lead saved"); done(); } catch (err) { toast(err.message, true); }
    };
  }
  function importForm(done) {
    const sample = "name,phone,city,preferred_language,consent,consent_source\nRavi Kumar,9876543210,Hyderabad,te,yes,web form";
    const m = modal(`${closeBtn}<h2>Import leads</h2><p class="muted small">Paste CSV or choose a file. Columns: name, phone, email, company, city, business_type, preferred_language (en/hi/te/kn), consent (yes/no), consent_source, source, tags.</p>
      <label class="f"><span>CSV file</span><input type="file" id="file" accept=".csv,text/csv"></label>
      <label class="f"><span>Or paste CSV</span><textarea id="csv" rows="7" placeholder="${esc(sample)}"></textarea></label>
      <div class="actions" style="justify-content:flex-end"><button class="btn" data-close>Cancel</button><button class="btn primary" id="go">Import leads</button></div>`);
    $$("[data-close]", m.el).forEach((b) => (b.onclick = m.close));
    $("#file", m.el).onchange = async (e) => { const f = e.target.files[0]; if (f) $("#csv", m.el).value = await f.text(); };
    $("#go", m.el).onclick = async () => {
      const text = $("#csv", m.el).value.trim(); if (!text) return toast("Add a CSV first", true);
      try { const r = await API.importCsv(text); m.close(); toast(`Imported ${r.created} leads` + (r.skipped.length ? `, skipped ${r.skipped.length}` : "")); done(); } catch (e) { toast(e.message, true); }
    };
  }
  async function openLead(id, onChange) {
    const [l, agents] = await Promise.all([API.get("/api/leads/" + id), API.get("/api/agents")]);
    const d = drawer(`${closeBtn}<h2>${esc(l.name || "Unnamed lead")}</h2><div class="muted num">${esc(l.phone)}${l.company ? " · " + esc(l.company) : ""}</div>
      <div class="actions mt">
        <select id="agent-sel" style="width:auto" aria-label="Agent">${agents.map((a) => `<option value="${a.id}">${esc(a.name)}</option>`).join("")}</select>
        <button class="btn primary" id="callnow" ${l.dnd ? "disabled" : ""}>${icon("live")}Call now</button>
        <a class="btn" href="#test-lead-${l.id}" id="testas">${icon("chat")}Test as this lead</a></div>
      <section class="panel mt"><div class="panel-body">
        <div class="row"><label class="f"><span>Status</span><select id="status">${STATUSES.map((s) => `<option value="${s}" ${s === l.status ? "selected" : ""}>${STATUS_LABEL[s]}</option>`).join("")}</select></label>
          <label class="f"><span>Preferred language</span><select id="plang"><option value="">Not known</option>${Object.entries(LANG).map(([k, v]) => `<option value="${k}" ${k === l.preferred_language ? "selected" : ""}>${v.name}</option>`).join("")}</select></label></div>
        <label class="check"><input type="checkbox" id="consent" ${l.consent ? "checked" : ""}> Agreed to be contacted${l.consent_source ? ` <span class="muted small">(${esc(l.consent_source)})</span>` : ""}</label>
        <label class="f mt"><span>Notes</span><textarea id="notes" rows="3">${esc(l.notes)}</textarea></label>
        <button class="btn sm" id="save">Save changes</button></div></section>
      <section class="panel mt"><div class="panel-head"><h2>What we know</h2></div><div class="panel-body">
        ${kv({ city: l.city, business_type: l.business_type, ...(l.custom_fields || {}), source: l.source, attempts: l.attempts || "", last_called: fmtDate(l.last_called_at) })}</div></section>
      <section class="panel mt"><div class="panel-head"><h2>Calls</h2></div><div class="panel-body">
        ${l.calls.length ? l.calls.map((c) => `<a href="#call-${c.id}" style="display:block;color:inherit;padding:8px 0;border-bottom:1px solid var(--line)">
          <div style="display:flex;gap:8px;align-items:center">${pill(c.outcome || c.status)} ${langPath(c.languages_used)}<span class="small muted" style="margin-left:auto">${fmtDate(c.started_at)}</span></div>
          <div class="small muted" style="margin-top:3px">${esc(c.summary)}</div></a>`).join("") : '<div class="muted small">Not called yet.</div>'}</div></section>
      <section class="panel mt"><div class="panel-head"><h2>Tasks</h2></div><div class="panel-body">
        ${l.tasks.length ? l.tasks.map((t) => `<div class="small" style="padding:4px 0">${t.done ? "✓ " : ""}${esc(t.title)} <span class="muted">· ${fmtDate(t.due_at)}</span></div>`).join("") : '<div class="muted small">No tasks.</div>'}</div></section>
      <div class="mt"><button class="btn sm danger" id="del">Delete lead</button></div>`);
    $("#testas", d.el).onclick = () => d.close();
    $("#save", d.el).onclick = async () => {
      try { await API.patch("/api/leads/" + id, { status: $("#status", d.el).value, preferred_language: $("#plang", d.el).value, consent: $("#consent", d.el).checked, notes: $("#notes", d.el).value });
        toast("Lead updated"); onChange && onChange(); } catch (e) { toast(e.message, true); }
    };
    $("#callnow", d.el).onclick = async () => {
      try { const r = await API.post(`/api/leads/${id}/call`, { agent_id: +$("#agent-sel", d.el).value }); d.close(); toast("Calling " + (l.name || l.phone) + "…"); location.hash = "#live"; void r; }
      catch (e) { toast(e.message, true); }
    };
    $("#del", d.el).onclick = async () => { if (!(await ask("Delete this lead? Its call records are kept.", "Delete lead"))) return; await API.del("/api/leads/" + id); d.close(); onChange && onChange(); };
  }

  // ---------------- pipeline
  PAGES.pipeline = async (main) => {
    const leads = await API.get("/api/leads?limit=2000");
    main.innerHTML = `<div class="page-head"><div><h1>Pipeline</h1><p>Leads move forward automatically after each call. Drag a card to change its stage yourself.</p></div></div>
      <div class="kanban">${STATUSES.map((s) => { const col = leads.filter((l) => l.status === s);
        return `<div class="kcol" data-status="${s}"><h3>${STATUS_LABEL[s]}<span class="num">${col.length}</span></h3>
          ${col.map((l) => `<div class="kcard" draggable="true" data-id="${l.id}"><b>${esc(l.name || l.phone)}</b><div class="sub">${esc([l.city, l.custom_fields && l.custom_fields.budget].filter(Boolean).join(" · "))}</div>
            <div style="display:flex;gap:8px;align-items:center;margin-top:4px">${langChip(l.preferred_language)}${scoreBar(l.score)}</div>
            <select aria-label="Move to stage">${STATUSES.map((x) => `<option value="${x}" ${x === s ? "selected" : ""}>${STATUS_LABEL[x]}</option>`).join("")}</select></div>`).join("")}</div>`; }).join("")}</div>`;
    const move = async (id, status) => { try { await API.patch("/api/leads/" + id, { status }); route(); } catch (e) { toast(e.message, true); } };
    $$(".kcard").forEach((c) => {
      c.ondragstart = (e) => { e.dataTransfer.setData("text/plain", c.dataset.id); c.classList.add("dragging"); };
      c.ondragend = () => c.classList.remove("dragging");
      c.onclick = (e) => { if (e.target.tagName !== "SELECT" && e.target.tagName !== "OPTION") openLead(+c.dataset.id, route); };
      $("select", c).onchange = (e) => move(c.dataset.id, e.target.value);
    });
    $$(".kcol").forEach((col) => {
      col.ondragover = (e) => { e.preventDefault(); col.classList.add("drop"); };
      col.ondragleave = () => col.classList.remove("drop");
      col.ondrop = (e) => { e.preventDefault(); col.classList.remove("drop"); move(e.dataTransfer.getData("text/plain"), col.dataset.status); };
    });
  };

  // ---------------- campaigns
  PAGES.campaigns = async (main, _id, params, pg) => {
    const camps = await API.get("/api/campaigns");
    main.innerHTML = `<div class="page-head"><div><h1>Campaigns</h1><p>Batch-call a list of leads. The agent respects your calling hours, skips anyone without consent or on the do-not-call list, and retries unanswered calls.</p></div>
      <div class="actions"><button class="btn primary" id="newc">${icon("plus")}New campaign</button></div></div>${demoBanner()}
      <div class="stack" id="clist">${camps.length ? camps.map(campaignPanel).join("") : '<div class="panel empty"><b>No campaigns yet</b>Create one to start calling your leads.</div>'}</div>`;
    bindCampaignButtons(main);
    $("#newc").onclick = () => campaignForm();
    if (params.get("new")) campaignForm();
    let t; pg.onEvent = (ev) => { if (["call_dialing", "call_completed", "campaign_completed", "call_started"].includes(ev.type)) { clearTimeout(t); t = setTimeout(async () => {
      const fresh = await API.get("/api/campaigns"); const el = $("#clist"); if (el) { el.innerHTML = fresh.map(campaignPanel).join(""); bindCampaignButtons(main); } }, 500); } };
  };
  function campaignPanel(c) {
    const s = c.stats; const running = c.status === "running";
    return `<section class="panel"><div class="panel-head"><div><h2><a href="#campaign-${c.id}" style="color:inherit">${esc(c.name)}</a></h2>
        <div class="small muted">${esc(c.agent_name)} · calls ${esc(c.window_start)}–${esc(c.window_end)} · up to ${c.max_concurrent} at once${running && !s.window_open ? ' · <span style="color:var(--warn)">waiting for calling hours</span>' : ""}</div></div>
        <div class="actions">${pill(c.status)}${running ? `<button class="btn sm" data-act="pause" data-id="${c.id}">${icon("pause")}Pause</button>`
          : c.status !== "completed" ? `<button class="btn sm primary" data-act="start" data-id="${c.id}">${icon("play")}Start</button>` : ""}
          <a class="btn sm" href="#campaign-${c.id}">Details</a></div></div>
      <div class="panel-body grid g-2"><div>${funnel(s.funnel)}</div>
        <div class="small"><dl class="kv"><dt>Leads</dt><dd class="num">${s.leads_total} (${s.states.pending || 0} waiting, ${s.states.done || 0} done${s.states.skipped ? ", " + s.states.skipped + " skipped" : ""})</dd>
          <dt>On a call now</dt><dd class="num">${s.active_calls}</dd><dt>Talk time</dt><dd class="num">${s.minutes} min · ≈ ${inr(s.cost_inr)}</dd></dl></div></div></section>`;
  }
  function bindCampaignButtons(root) {
    $$("[data-act]", root).forEach((b) => (b.onclick = async () => {
      try { await API.post(`/api/campaigns/${b.dataset.id}/${b.dataset.act}`); toast(b.dataset.act === "start" ? "Campaign started. Calls will appear in Live calls." : "Campaign paused"); route(); }
      catch (e) { toast(e.message, true); }
    }));
  }
  async function campaignForm() {
    const [agents, pipe] = await Promise.all([API.get("/api/agents"), API.get("/api/pipeline")]);
    const counts = Object.fromEntries(pipe.map((p) => [p.status, p.count]));
    const m = modal(`${closeBtn}<h2>New campaign</h2>
      <form id="cf"><label class="f"><span>Name</span><input type="text" name="name" required placeholder="e.g. December follow-ups"></label>
      <label class="f"><span>AI agent</span><select name="agent_id">${agents.map((a) => `<option value="${a.id}">${esc(a.name)}</option>`).join("")}</select></label>
      <div class="f"><span style="display:block;margin-bottom:4px;color:var(--text);font-weight:500">Call leads in these stages</span>
        ${["new", "contacted", "callback", "interested"].map((s) => `<label class="check"><input type="checkbox" name="st_${s}" ${s === "new" ? "checked" : ""}> ${STATUS_LABEL[s]} <span class="muted small">(${counts[s] || 0})</span></label>`).join("")}</div>
      <div class="row"><label class="f"><span>Call from</span><input type="time" name="window_start" value="10:00"></label><label class="f"><span>Until</span><input type="time" name="window_end" value="19:00"></label></div>
      <div class="f"><span style="display:block;margin-bottom:4px;color:var(--text);font-weight:500">Days</span>${["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((d, i) => `<label class="check"><input type="checkbox" name="d_${i}" ${i < 6 ? "checked" : ""}>${d}</label>`).join("")}</div>
      <div class="row"><label class="f"><span>Calls at once</span><input type="number" name="max_concurrent" value="3" min="1" max="50"></label>
        <label class="f"><span>Tries per lead</span><input type="number" name="max_attempts" value="3" min="1" max="6"></label>
        <label class="f"><span>Retry after (min)</span><input type="number" name="retry_minutes" value="120" min="5"></label></div>
      <label class="f"><span>Offer or notes for the agent <small>(optional, shared with the AI)</small></span><input type="text" name="offer" placeholder="e.g. First month 20% off until 31 Dec"></label>
      <label class="check"><input type="checkbox" name="require_consent" checked> Only call leads who agreed to be contacted</label>
      <p class="small muted">Check the calling hours your telecom provider and TRAI rules allow for your number type before you start a live campaign.</p>
      <div class="actions" style="justify-content:flex-end"><button type="button" class="btn" data-close>Cancel</button><button class="btn" name="save" value="draft">Save as draft</button><button class="btn primary" name="save" value="start">Create and start</button></div></form>`);
    $$("[data-close]", m.el).forEach((b) => (b.onclick = m.close));
    $$("#cf button[name=save]", m.el).forEach((b) => b.addEventListener("click", () => ($("#cf", m.el).dataset.clicked = b.value)));
    $("#cf", m.el).onsubmit = async (e) => {
      e.preventDefault(); const f = e.target; const d = formData(f); const start = (e.submitter ? e.submitter.value : f.dataset.clicked) === "start";
      const body = { name: d.name, agent_id: +d.agent_id, window_start: d.window_start, window_end: d.window_end, days: [0, 1, 2, 3, 4, 5, 6].filter((i) => f["d_" + i].checked),
        max_concurrent: +d.max_concurrent, max_attempts: +d.max_attempts, retry_minutes: +d.retry_minutes, require_consent: f.require_consent.checked,
        variables: d.offer ? { offer: d.offer } : {}, lead_status_filter: ["new", "contacted", "callback", "interested"].filter((s) => f["st_" + s].checked) };
      try { const c = await API.post("/api/campaigns", body); if (start) await API.post(`/api/campaigns/${c.id}/start`); m.close();
        toast(start ? "Campaign started" : "Campaign saved"); location.hash = "#campaign-" + c.id; } catch (err) { toast(err.message, true); }
    };
  }
  PAGES.campaign = async (main, id, _p, pg) => {
    const c = await API.get("/api/campaigns/" + id); const s = c.stats; const calls = await API.get("/api/calls?campaign_id=" + id);
    const STATE = { pending: "Waiting", calling: "On a call", retry: "Will retry", done: "Done", skipped: "Skipped" };
    main.innerHTML = `<div class="page-head"><div><h1>${esc(c.name)}</h1><p>${pill(c.status)} Calls ${esc(c.window_start)}–${esc(c.window_end)}, up to ${c.max_concurrent} at once, ${c.max_attempts} tries per lead.</p></div>
      <div class="actions">${c.status === "running" ? `<button class="btn" data-act="pause" data-id="${c.id}">${icon("pause")}Pause</button>` : c.status !== "completed" ? `<button class="btn primary" data-act="start" data-id="${c.id}">${icon("play")}Start</button>` : ""}
        ${s.states.skipped ? `<button class="btn" data-act="reset" data-id="${c.id}">Re-queue skipped</button>` : ""}<a class="btn" href="#campaigns">All campaigns</a></div></div>
      <div class="grid g-2"><section class="panel"><div class="panel-head"><h2>Results</h2></div><div class="panel-body">${funnel(s.funnel)}</div></section>
        <section class="panel"><div class="panel-head"><h2>Outcomes</h2></div><div class="panel-body">${hbars(s.outcomes, OUTCOME_LABEL)}</div></section></div>
      <section class="panel mt"><div class="panel-head"><h2>Leads in this campaign</h2><span class="hint">${s.leads_total} leads</span></div><div class="panel-body" style="padding:6px 0 0">
        <div class="scroll-x"><table class="table responsive"><thead><tr><th>Lead</th><th>State</th><th>Tries</th><th>Last result</th><th>Lead status</th></tr></thead><tbody>
        ${c.leads.map((x) => `<tr><td><b>${esc(x.lead.name || x.lead.phone)}</b><div class="sub num">${esc(x.lead.phone)}</div></td><td class="inl">${STATE[x.state] || x.state}${x.skip_reason ? `<div class="sub" style="color:var(--warn)">${esc(x.skip_reason)}</div>` : ""}</td>
          <td class="num inl" data-l="Tries">${x.attempts}</td><td class="inl">${pill(x.last_outcome)}</td><td class="inl">${pill(x.lead.status)}</td></tr>`).join("")}</tbody></table></div></div></section>
      <section class="panel mt"><div class="panel-head"><h2>Calls</h2></div><div class="panel-body" style="padding:6px 0 0">${callsTable(calls)}</div></section>`;
    bindCampaignButtons(main); bindCallRows(main);
    let t; pg.onEvent = (ev) => { if (["call_completed", "call_dialing", "campaign_completed"].includes(ev.type)) { clearTimeout(t); t = setTimeout(route, 900); } };
  };

  // ---------------- calls
  PAGES.calls = async (main, _id, params) => {
    const outcome = params.get("outcome") || "";
    const calls = await API.get("/api/calls?outcome=" + outcome);
    main.innerHTML = `<div class="page-head"><div><h1>Call history</h1><p>Every call with its transcript, the languages used, and what the agent captured.</p></div></div>
      <section class="panel"><div class="toolbar"><select id="oc" aria-label="Filter by outcome"><option value="">All outcomes</option>${Object.entries(OUTCOME_LABEL).map(([k, v]) => `<option value="${k}" ${k === outcome ? "selected" : ""}>${v}</option>`).join("")}</select>
        <span class="small muted" style="margin-left:auto">${calls.length} calls</span></div><div style="padding-top:4px">${callsTable(calls, { showCampaign: true })}</div></section>`;
    $("#oc").onchange = (e) => (location.hash = "#calls" + (e.target.value ? "-outcome-" + e.target.value : ""));
    bindCallRows(main);
  };
  // ---------------- call report: conclusion first, then the full conversation
  const OUTCOME_HEAD = {
    qualified: ["good", "Qualified: demo booked"], interested: ["good", "Interested"], transferred: ["good", "Wanted a person: transferred"],
    callback: ["warn", "Asked for a callback"], not_interested: ["neutral", "Not interested"], dnd_request: ["bad", "Asked not to be called again"],
    voicemail: ["neutral", "Reached voicemail"], no_answer: ["neutral", "No answer"], wrong_number: ["bad", "Wrong number"], failed: ["bad", "Call didn't complete"],
  };
  const FACT_KEYS = ["configuration", "purpose", "preferred_location", "business_type", "city", "need", "budget", "timeline", "home_loan", "decision_makers", "site_visit",
    "interest_level", "name", "email", "monthly_budget_inr", "decision_maker", "product_interest", "objection"];
  const BOOK_LABEL = { site_visit: "Site visit", demo: "Demo", callback: "Callback", meeting: "Meeting" };
  function scoreRing(n) {
    const r = 26, c = 2 * Math.PI * r, v = Math.max(0, Math.min(100, n || 0));
    return `<svg class="ring" viewBox="0 0 64 64" role="img" aria-label="Lead score ${v} out of 100"><circle cx="32" cy="32" r="${r}" class="track"/>
      <circle cx="32" cy="32" r="${r}" class="val" style="stroke-dasharray:${c};stroke-dashoffset:${c * (1 - v / 100)}"/><text x="32" y="37" text-anchor="middle">${v}</text></svg>`;
  }
  function conclusionCard(c, { compact = false, href = "", who = "" } = {}) {
    const live = ["queued", "ringing", "in_progress"].includes(c.status);
    if (live) return `<section class="conclusion neutral"><div class="c-main"><div class="c-head">${levels(c.final_language || "", 5)}Call in progress</div>
      <p class="muted">The conclusion appears here as soon as the call ends.</p></div></section>`;
    const booked = (c.tasks || []).filter((t) => ["site_visit", "demo", "callback", "meeting"].includes(t.type));
    let [tone, head] = OUTCOME_HEAD[c.outcome] || ["neutral", OUTCOME_LABEL[c.outcome] || "Call completed"];
    if (c.outcome === "qualified" && booked[0] && booked[0].type === "site_visit") head = "Qualified: site visit booked";
    const ex = c.extracted || {};
    const when = booked[0] ? ` for ${fmtDate(booked[0].due_at)}` : "";
    const facts = FACT_KEYS.filter((k) => ex[k] !== undefined && ex[k] !== null && ex[k] !== "").map((k) =>
      `<span class="fact"><span>${esc(FIELD_LABEL[k] || k.replace(/_/g, " "))}</span>${esc(typeof ex[k] === "boolean" ? (ex[k] ? "Yes" : "No") : ex[k])}</span>`).join("");
    const turns = (c.transcript || []).filter((t) => t.role !== "system").length;
    const tag = href ? "a" : "section";
    if (compact) return `<${tag} class="conclusion compact ${tone}" ${href ? `href="${href}"` : 'aria-label="Call conclusion"'}>
      <div class="c-main"><div class="c-top"><div>${who ? `<div class="who-line">${esc(who)} · ${fmtDate(c.ended_at || c.started_at)}</div>` : ""}
        <div class="c-head">${esc(head)}</div></div>${scoreRing(c.score)}</div>
        ${booked.length ? `<div class="c-line">${icon("tasks")}<span>${esc(BOOK_LABEL[booked[0].type] || "Callback")} on <b>${fmtDate(booked[0].due_at)}</b></span></div>` : ""}
        <p class="c-summary">${esc(c.summary || "No summary recorded.")}</p>
        ${ex.next_step ? `<div class="c-line muted"><b>Next:</b><span>${esc(ex.next_step)}</span></div>` : ""}
        <div class="c-foot"><span>${langPath(c.languages_used)}</span><span class="num muted">${dur(c.duration_s)}</span></div></div></${tag}>`;
    return `<${tag} class="conclusion ${tone}" ${href ? `href="${href}"` : 'aria-label="Call conclusion"'}>
      <div class="c-main">${who ? `<div class="who-line">${esc(who)} · ${fmtDate(c.ended_at || c.started_at)}</div>` : ""}
        <div class="c-head">${esc(head)}${["callback", "qualified"].includes(c.outcome) ? esc(when) : ""}</div>
        <p class="c-summary">${esc(c.summary || "No summary recorded.")}</p>
        ${ex.next_step ? `<div class="c-next"><b>Next step</b>${esc(ex.next_step)}</div>` : ""}
        ${booked.length ? `<div class="c-booked">${booked.map((t) => `<div>${icon("tasks")}<span>${esc(t.title)}</span><b class="num">${fmtDate(t.due_at)}</b></div>`).join("")}</div>` : ""}
        ${booked.length && waLink(c, booked[0]) ? `<a class="btn c-wa" target="_blank" rel="noopener" href="${waLink(c, booked[0])}">${icon("chat")}Send WhatsApp confirmation</a>` : ""}
        ${facts && !compact ? `<div class="facts">${facts}</div>` : ""}
      </div>
      <div class="c-side">${scoreRing(c.score)}<div class="small muted">Lead score</div>
        <dl class="c-meta"><dt>Languages</dt><dd>${langPath(c.languages_used) || "-"}</dd><dt>Length</dt><dd class="num">${dur(c.duration_s)} · ${turns} turns</dd>
        ${c.sentiment ? `<dt>Mood</dt><dd>${esc(c.sentiment[0].toUpperCase() + c.sentiment.slice(1))}</dd>` : ""}</dl></div>
    </${tag}>`;
  }
  /** One tap opens WhatsApp with the confirmation the AI promised, ready to send to the customer. */
  function waLink(c, task) {
    const lead = c.lead || {}; const digits = String(lead.phone || "").replace(/\D/g, "");
    if (digits.length < 10) return "";
    const ex = c.extracted || {}; const company = (c.company || "our team").replace(/\.+$/, "");
    const what = (BOOK_LABEL[task.type] || "appointment").toLowerCase();
    const text = `Hi ${lead.name || ""}, this is ${company}. Your ${what}${ex.project && ex.project !== "None fits" ? " at " + ex.project : ""} is confirmed for ${fmtDate(task.due_at)}. ` +
      "Our sales manager will meet you there. Reply here if you'd like to change the time.";
    return "https://wa.me/" + (digits.length === 10 ? "91" + digits : digits) + "?text=" + encodeURIComponent(text.replace(/\s+/g, " ").trim());
  }
  function conversationText(c) {
    const lead = c.lead || {}; const who = lead.name || lead.phone || "Customer"; const ai = (c.persona || "AI agent") + " (AI)";
    const out = [`Call with ${who} on ${fmtDate(c.started_at)} (${dur(c.duration_s)})`, `Outcome: ${OUTCOME_LABEL[c.outcome] || c.outcome || c.status}  |  Lead score: ${c.score || 0}/100`,
      `Languages: ${(c.languages_used || []).map((l) => (LANG[l] || {}).name || l).join(" -> ")}`, "", "CONCLUSION", c.summary || "-"];
    const ex = c.extracted || {}; if (ex.next_step) out.push("Next step: " + ex.next_step);
    (c.tasks || []).forEach((t) => out.push(`Booked: ${t.title} (${fmtDate(t.due_at)})`));
    const facts = FACT_KEYS.filter((k) => ex[k] !== undefined && ex[k] !== null && ex[k] !== "");
    if (facts.length) { out.push("", "DETAILS"); facts.forEach((k) => out.push(`${FIELD_LABEL[k] || k}: ${ex[k]}`)); }
    out.push("", "CONVERSATION");
    (c.transcript || []).forEach((t) => out.push(t.role === "system" ? `   --- ${t.text} ---` : `[${(LANG[t.lang] || {}).name || ""}] ${t.role === "agent" ? ai : who}: ${t.text}`));
    return out.join("\n");
  }
  async function copyText(text) {
    try { await navigator.clipboard.writeText(text); return true; } catch (e) {
      const ta = document.createElement("textarea"); ta.value = text; ta.style.cssText = "position:fixed;opacity:0"; document.body.appendChild(ta); ta.select();
      let ok = false; try { ok = document.execCommand("copy"); } catch (err) { ok = false; } ta.remove(); return ok;
    }
  }

  PAGES.call = async (main, id, _p, pg) => {
    const c = await API.get("/api/calls/" + id);
    const leadName = c.lead ? c.lead.name || c.lead.phone : (c.direction === "test" ? "Test call" : "Deleted lead");
    const live = ["queued", "ringing", "in_progress"].includes(c.status);
    const ex = c.extracted || {};
    const otherFields = Object.fromEntries(Object.entries(c.live_collected || ex).filter(([k]) => k !== "next_step" && !FACT_KEYS.includes(k)));
    main.innerHTML = `<div class="page-head"><div><h1>${esc(leadName)}</h1><p>${pill(c.outcome || c.status)} <span class="muted">${fmtDate(c.started_at)} · ${dur(c.duration_s)} · ${esc(c.agent_name)}</span></p></div>
      <div class="actions">
        ${!live && (c.transcript || []).length ? `<button class="btn" id="copy">${icon("calls")}Copy conversation</button>` : ""}
        ${!live && API.mode === "server" ? `<a class="btn" id="dl" href="/api/calls/${c.id}/report.txt?token=${encodeURIComponent(API.token)}" download="call-${c.id}-report.txt">${icon("upload")}Download report</a>` : ""}
        ${!live && (c.transcript || []).length > 1 ? `<button class="btn" id="replay">${icon("replay")}Replay</button>` : ""}
        ${c.lead ? `<a class="btn" href="#leads" id="open-lead">Open lead</a>` : ""}<a class="btn" href="#calls">All calls</a></div></div>
      ${conclusionCard(c)}
      ${c.lead && !live ? `<div class="lead-bar"><span class="muted small">Lead status after this call:</span> ${pill(c.lead.status)}
        <select id="lead-status" aria-label="Change lead status">${STATUSES.map((s) => `<option value="${s}" ${s === c.lead.status ? "selected" : ""}>${STATUS_LABEL[s]}</option>`).join("")}</select>
        ${!c.lead.dnd ? `<button class="btn sm" id="call-again">${icon("live")}Call again</button>` : ""}</div>` : ""}
      <div class="grid g-main-side mt">
        <section class="panel"><div class="panel-head"><h2>${live ? "Live conversation" : "Full conversation"}</h2><span class="hint">${(c.transcript || []).filter((t) => t.role !== "system").length} turns${isVoice(c) ? " · reply times shown" : ""}</span></div>
          <div class="panel-body" id="tr">${renderTranscript(c.transcript, { leadName, agentName: (c.persona || "AI agent") + " (AI)", showLatency: isVoice(c) })}</div></section>
        <div class="stack">
          ${Object.keys(otherFields).length || live ? `<section class="panel"><div class="panel-head"><h2>${live ? "Captured so far" : "Other details"}</h2></div><div class="panel-body" id="cap">${kv(live ? (c.live_collected || {}) : otherFields)}</div></section>` : ""}
          <section class="panel"><div class="panel-head"><h2>Call details</h2></div><div class="panel-body">${kv({
            agent: c.agent_name, channel: { phone: "Phone", web: "Browser voice test", simulator: "Text test", demo: "Simulated customer" }[c.channel] || c.channel,
            provider: c.provider, started: fmtDate(c.started_at), ended: fmtDate(c.ended_at), length: dur(c.duration_s), ended_because: (c.end_reason || "").replace(/_/g, " "),
            average_reply_time: isVoice(c) && c.latency_avg_ms ? c.latency_avg_ms + " ms (p95 " + c.latency_p95_ms + " ms)" : "",
            estimated_cost: c.cost_estimate_inr ? "₹" + c.cost_estimate_inr : "" })}</div></section>
        </div></div>`;
    if (c.lead) $("#open-lead").onclick = (e) => { e.preventDefault(); openLead(c.lead.id, route); };
    const cp = $("#copy"); if (cp) cp.onclick = async () => toast((await copyText(conversationText(c))) ? "Conversation and conclusion copied" : "Couldn't copy on this device", false);
    const ls = $("#lead-status"); if (ls) ls.onchange = async () => { try { await API.patch("/api/leads/" + c.lead.id, { status: ls.value }); toast("Lead moved to " + STATUS_LABEL[ls.value]); route(); } catch (e) { toast(e.message, true); } };
    const ca = $("#call-again"); if (ca) ca.onclick = async () => { try { const r = await API.post(`/api/leads/${c.lead.id}/call`, { agent_id: c.agent_id }); toast("Calling " + leadName + "…"); location.hash = "#call-" + r.call_id; } catch (e) { toast(e.message, true); } };
    const rb = $("#replay");
    if (rb) rb.onclick = async () => {
      rb.disabled = true; const tr = $("#tr"); const opts = { leadName, agentName: (c.persona || "AI agent") + " (AI)", showLatency: isVoice(c) };
      for (let i = 1; i <= c.transcript.length; i++) {
        if (!document.body.contains(tr)) return;
        tr.innerHTML = renderTranscript(c.transcript.slice(0, i), { ...opts, animateFrom: i - 1 }) + (i < c.transcript.length ? '<div class="typing"><span class="dots"><i></i><i></i><i></i></span></div>' : "");
        tr.lastElementChild && tr.lastElementChild.scrollIntoView({ block: "nearest", behavior: reduced() ? "auto" : "smooth" });
        await new Promise((r) => setTimeout(r, reduced() ? 0 : Math.min(2600, 500 + (c.transcript[i - 1].text || "").length * 18)));
      }
      rb.disabled = false;
    };
    if (live) pg.onEvent = (ev) => {
      if (ev.call_id === +id && ev.type === "call_ended") { const h = $(".conclusion .c-head"); if (h) h.innerHTML = `<span class="dots"><i></i><i></i><i></i></span>Call ended. Writing the conclusion…`; return; }
      if ((ev.call_id === +id && ["transcript", "language_switch", "lead_update"].includes(ev.type)) || (ev.type === "call_completed" && ev.call && ev.call.id === +id)) {
        clearTimeout(pg._t); pg._t = setTimeout(route, 300); } };
  };

  // ---------------- agents
  PAGES.agents = async (main, id) => {
    if (id) return agentEditor(main, id);
    const agents = await API.get("/api/agents");
    main.innerHTML = `<div class="page-head"><div><h1>AI agents</h1><p>Each agent has a persona, a goal, the facts it may share, and the languages it speaks.</p></div>
      <div class="actions"><a class="btn primary" href="#agent-new">${icon("plus")}New agent</a></div></div>
      <div class="stack">${agents.map((a) => `<section class="panel"><div class="panel-head"><div><h2>${esc(a.name)}</h2><div class="small muted">${esc(a.persona_name)} from ${esc(a.company_name)}</div></div>
        <div class="actions"><button class="btn sm" data-share="${a.id}">${icon("users")}Share link</button><a class="btn sm" href="#test-agent-${a.id}">${icon("chat")}Test</a><a class="btn sm" href="#agent-${a.id}">Edit</a></div></div>
        <div class="panel-body"><p style="margin:0 0 8px;max-width:75ch">${esc(a.goal)}</p><div>${(a.languages || []).map(langChip).join(" ")}</div></div></section>`).join("")}</div>`;
    $$("[data-share]", main).forEach((b) => (b.onclick = () => shareDialog(+b.dataset.share)));
  };

  // "Talk to our AI" link: anyone can test the agent by voice from their own phone or laptop, no phone line needed.
  async function shareDialog(agentId) {
    if (API.mode !== "server") {
      return modal(`${closeBtn}<h2>Share a test link</h2><p>A share link lets anyone talk to your AI agent by voice from their own phone or laptop: no phone line, no login, no access to your CRM. Their calls appear in Call results with the full conversation and conclusion.</p>
        <p class="muted">This needs the app running on your computer or a server with a Sarvam AI key. You're looking at the in-browser demo, so the link can't be made here. See Go live, then come back to this button.</p>
        <div class="row mt"><a class="btn primary" href="#setup">Open Go live</a></div>`);
    }
    let d; try { d = await API.get(`/api/agents/${agentId}/share`); } catch (e) { return toast(e.message, true); }
    const local = /^(localhost|127\.|0\.0\.0\.0|\[::1\])/.test(location.hostname);
    const base0 = d.public_base_url || (local ? "" : location.origin);
    const m = modal(`${closeBtn}<h2>Share a test link</h2>
      <p class="muted">Anyone with this link can talk to the agent by voice from their phone or laptop browser: no phone call, no login, and no access to your CRM. Their calls appear in <b>Call results</b> with the full conversation and the AI conclusion.</p>
      ${d.voice_ready ? "" : `<div class="callout warn">Voice isn't switched on yet: add <code class="env">SARVAM_API_KEY</code> to .env and restart, or people will see "not switched on yet".</div>`}
      <label class="f"><span>Your app's public address</span><input type="text" id="sh-base" value="${esc(base0)}" placeholder="https://something.trycloudflare.com" inputmode="url" autocomplete="off" spellcheck="false"></label>
      <p class="small muted" id="sh-hint"></p>
      <label class="f"><span>Link to send</span><div style="display:flex;gap:8px"><input type="text" id="sh-url" readonly aria-label="Share link" style="flex:1;min-width:0"><button class="btn" id="sh-copy" style="flex:none">Copy</button></div></label>
      <div class="row mt"><a class="btn primary" id="sh-wa" target="_blank" rel="noopener">${icon("chat")}Send on WhatsApp</a><a class="btn" id="sh-open" target="_blank" rel="noopener">${icon("play")}Open it myself</a></div>
      <p class="small muted mt">Limits: ${d.max_concurrent} calls at the same time, ${d.daily_limit} per day (change PUBLIC_CALL_MAX_CONCURRENT / PUBLIC_CALL_DAILY_LIMIT). To switch off every link, set a new SHARE_SECRET and restart.</p>`, { wide: true });
    const upd = () => {
      const base = $("#sh-base", m.el).value.trim().replace(/\/+$/, "");
      const ok = /^https:\/\/[^/\s]+/i.test(base) || (/^http:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/i.test(base));
      const url = ok ? base + d.path : "";
      $("#sh-url", m.el).value = url || "Enter your app's https address above";
      $("#sh-hint", m.el).innerHTML = !base ? "Others can't open <b>localhost</b>. Put the app online first (a free Cloudflare tunnel takes 2 minutes, see the setup guide), then paste its https address here."
        : !ok ? "Use the <b>https://</b> address: phones only allow the microphone on secure pages."
        : /localhost|127\.0\.0\.1/.test(base) ? "This link only works on this computer. Use your https tunnel address to share it." : "Anyone with this link can start a call. Send it only to people you want to test with.";
      $("#sh-copy", m.el).disabled = !url;
      ["#sh-wa", "#sh-open"].forEach((s) => { const a = $(s, m.el); a.classList.toggle("disabled", !url); a.setAttribute("aria-disabled", String(!url)); });
      $("#sh-wa", m.el).href = url ? "https://wa.me/?text=" + encodeURIComponent("Talk to our AI assistant by voice, right in your browser (English, हिन्दी, తెలుగు, ಕನ್ನಡ, தமிழ்): " + url) : "#";
      $("#sh-open", m.el).href = url || "#";
      if (url) { try { localStorage.setItem("nestweb-share-base", base); } catch (e) { /* ignore */ } }
    };
    if (!base0) { try { const saved = localStorage.getItem("nestweb-share-base"); if (saved) $("#sh-base", m.el).value = saved; } catch (e) { /* ignore */ } }
    $("#sh-base", m.el).oninput = upd; upd();
    $("#sh-copy", m.el).onclick = async () => toast((await copyText($("#sh-url", m.el).value)) ? "Link copied" : "Couldn't copy", false);
    ["#sh-wa", "#sh-open"].forEach((s) => ($(s, m.el).onclick = (e) => { if ($(s, m.el).classList.contains("disabled")) e.preventDefault(); }));
  }
  PAGES.agent = (main, id) => agentEditor(main, id);
  async function agentEditor(main, id) {
    const isNew = id === "new";
    const a = isNew ? { name: "", persona_name: "Priya", company_name: "", voice_gender: "female", goal: "", business_context: "", opening_lines: {}, qualification_questions: [], stages: [],
      languages: ["en", "hi", "te", "kn", "ta"], default_language: "en", voices: {}, analysis_fields: [], transfer_number: "", speaking_rate: "+0%", max_call_seconds: 420, default_openings: {} }
      : await API.get("/api/agents/" + id);
    const langs = await API.get("/api/languages");
    const fieldRow = (f = {}) => `<div class="fr"><input type="text" placeholder="field_name" value="${esc(f.name || "")}" data-k="name" aria-label="Field name">
      <select data-k="type" aria-label="Field type">${["text", "number", "boolean", "selector"].map((t) => `<option ${t === f.type ? "selected" : ""}>${t}</option>`).join("")}</select>
      <input type="text" placeholder="options (a, b, c)" value="${esc((f.options || []).join(", "))}" data-k="options" aria-label="Options">
      <input type="text" placeholder="what to capture" value="${esc(f.description || "")}" data-k="description" aria-label="Description">
      <button type="button" class="btn ghost sm" data-rm aria-label="Remove field">${icon("x")}</button></div>`;
    main.innerHTML = `<div class="page-head"><div><h1>${isNew ? "New agent" : esc(a.name)}</h1><p>Changes apply to the next call.</p></div>
      <div class="actions">${isNew ? "" : `<a class="btn" href="#test-agent-${id}">${icon("chat")}Test</a>`}<button class="btn primary" id="save-agent">Save agent</button></div></div>
      <form id="af" class="grid g-2">
        <section class="panel"><div class="panel-head"><h2>Who is calling</h2></div><div class="panel-body">
          <label class="f"><span>Agent name <small>(internal)</small></span><input type="text" name="name" value="${esc(a.name)}" required></label>
          <div class="row"><label class="f"><span>Persona name</span><input type="text" name="persona_name" value="${esc(a.persona_name)}"></label>
            <label class="f"><span>Voice</span><select name="voice_gender"><option value="female" ${a.voice_gender === "female" ? "selected" : ""}>Female</option><option value="male" ${a.voice_gender === "male" ? "selected" : ""}>Male</option></select></label></div>
          <label class="f"><span>Company name</span><input type="text" name="company_name" value="${esc(a.company_name)}" required></label>
          <label class="f"><span>Goal of the call</span><textarea name="goal" rows="3">${esc(a.goal)}</textarea></label>
          <label class="f"><span>Facts the agent may share <small>(products, prices, FAQs; it won't invent anything else)</small></span><textarea name="business_context" rows="7">${esc(a.business_context)}</textarea></label>
        </div></section>
        <section class="panel"><div class="panel-head"><h2>How the conversation goes</h2></div><div class="panel-body">
          <label class="f"><span>Questions to ask <small>(one per line, asked naturally, one at a time)</small></span><textarea name="qualification_questions" rows="6">${esc((a.qualification_questions || []).join("\n"))}</textarea></label>
          <label class="f"><span>Stages <small>(one per line)</small></span><textarea name="stages" rows="6">${esc((a.stages || []).join("\n"))}</textarea></label>
          <div class="row"><label class="f"><span>Transfer to a person at</span><input type="tel" name="transfer_number" value="${esc(a.transfer_number)}" placeholder="+91…"></label>
            <label class="f"><span>Longest call (seconds)</span><input type="number" name="max_call_seconds" value="${a.max_call_seconds}" min="60" max="1800"></label>
            <label class="f"><span>Speaking speed</span><select name="speaking_rate">${["-10%", "+0%", "+10%"].map((r) => `<option ${r === a.speaking_rate ? "selected" : ""}>${r}</option>`).join("")}</select></label></div>
        </div></section>
        <section class="panel" style="grid-column:1/-1"><div class="panel-head"><h2>Languages</h2><span class="hint">The agent switches automatically when the customer does.</span></div><div class="panel-body">
          <div class="row" style="align-items:flex-start"><div class="f" style="flex:2 1 320px;padding-top:26px">${Object.entries(langs).map(([k, v]) => `<label class="check"><input type="checkbox" name="lang_${k}" ${a.languages.includes(k) ? "checked" : ""}> ${v.name} <span lang="${k}" class="muted">${v.native}</span></label>`).join("")}</div>
            <label class="f" style="max-width:240px"><span>Start calls in</span><select name="default_language">${Object.entries(langs).map(([k, v]) => `<option value="${k}" ${k === a.default_language ? "selected" : ""}>${v.name}</option>`).join("")}</select><small>Leads with a known preferred language are greeted in it instead.</small></label></div>
          <div class="grid g-2 mt">${Object.entries(langs).map(([k, v]) => `<div><label class="f"><span><span class="lang ${k}">${v.native}</span> opening line <small>(must say it's an AI assistant)</small></span>
            <textarea name="open_${k}" rows="3" lang="${k}" placeholder="${esc((a.default_openings || {})[k] || "Leave empty to use the built-in greeting")}">${esc((a.opening_lines || {})[k] || "")}</textarea></label>
            <label class="f"><span>${v.name} voice</span><select name="voice_${k}"><option value="">Default (${esc(v.voices[a.voice_gender] || v.voices.female)})</option>${Object.values(v.voices).map((vn) => `<option ${a.voices && a.voices[k] === vn ? "selected" : ""}>${vn}</option>`).join("")}</select></label></div>`).join("")}</div>
        </div></section>
        <section class="panel" style="grid-column:1/-1"><div class="panel-head"><h2>After each call, capture</h2><span class="hint">Saved to the call and the lead, in English.</span></div><div class="panel-body field-rows">
          <div id="fields">${(a.analysis_fields || []).map(fieldRow).join("")}</div><button type="button" class="btn sm" id="addf">${icon("plus")}Add field</button></div></section>
      </form>`;
    const bindRm = () => $$("[data-rm]").forEach((b) => (b.onclick = () => b.parentElement.remove()));
    bindRm();
    $("#addf").onclick = () => { $("#fields").insertAdjacentHTML("beforeend", fieldRow()); bindRm(); };
    $("#save-agent").onclick = async () => {
      const f = $("#af"); if (!f.reportValidity()) return; const d = formData(f);
      const lines = (s) => (s || "").split("\n").map((x) => x.trim()).filter(Boolean);
      const languages = Object.keys(langs).filter((k) => f["lang_" + k].checked);
      const body = { name: d.name, persona_name: d.persona_name, company_name: d.company_name, voice_gender: d.voice_gender, goal: d.goal, business_context: d.business_context,
        qualification_questions: lines(d.qualification_questions), stages: lines(d.stages), languages, default_language: d.default_language,
        opening_lines: Object.fromEntries(Object.keys(langs).map((k) => [k, d["open_" + k] || ""]).filter(([, v]) => v.trim())),
        voices: Object.fromEntries(Object.keys(langs).map((k) => [k, d["voice_" + k] || ""]).filter(([, v]) => v)),
        analysis_fields: $$("#fields .fr").map((r) => { const g = (k) => $(`[data-k=${k}]`, r).value.trim();
          return { name: g("name").replace(/\s+/g, "_").toLowerCase(), type: g("type"), options: g("options") ? g("options").split(",").map((x) => x.trim()) : [], description: g("description") }; }).filter((x) => x.name),
        transfer_number: d.transfer_number, speaking_rate: d.speaking_rate, max_call_seconds: +d.max_call_seconds, voicemail_message: "" };
      try { const r = isNew ? await API.post("/api/agents", body) : await API.put("/api/agents/" + id, body); toast("Agent saved"); location.hash = "#agent-" + r.id; if (!isNew) route(); }
      catch (e) { toast(e.message, true); }
    };
  }

  // ---------------- test (simulator + browser voice)
  PAGES.test = async (main, _id, params, pg) => {
    const [agents, leads] = await Promise.all([API.get("/api/agents"), API.get("/api/leads?limit=200")]);
    const agentId = +(params.get("agent") || (agents[0] && agents[0].id));
    const leadId = params.get("lead") || "";
    if (API.mode === "server") { try { API.health = await API.get("/api/health"); } catch (e) { /* keep the last known status */ } }
    const voiceReady = API.mode === "server" && API.health.voice_ready;
    const QUICK_SALES = [["Yes, tell me.", "en"], ["Telugu lo matladandi", "te"], ["నాకు బట్టల షాప్ ఉంది.", "te"], ["ಹೌದು, ಹೇಳಿ. ನನ್ನದು ಬೇಕರಿ ಇದೆ.", "kn"],
      ["हाँ बोलिए, पर अभी मैं बिज़ी हूँ।", "hi"], ["कल शाम 4 बजे", "hi"], ["Hyderabad", "en"], ["10 వేలు", "te"], ["Are you a robot?", "en"],
      ["How much does it cost?", "en"], ["ನಾಳೆ ಬೆಳಿಗ್ಗೆ 11 ಗಂಟೆಗೆ", "kn"], ["Please don't call me again.", "en"]];
    const QUICK_HOMES = [["Yes, tell me.", "en"], ["Telugu lo matladandi", "te"], ["మాకు 2 BHK కావాలి, సొంతానికి.", "te"], ["ಬೆಂಗಳೂರಲ್ಲಿ 3 BHK ಬೇಕು, Whitefield ಕಡೆ.", "kn"], ["Looking for a flat in Chennai.", "en"], ["I want a plot, budget 30 lakhs.", "en"],
      ["बजट 90 लाख तक है।", "hi"], ["Price is too high.", "en"], ["When is possession?", "en"], ["Do you help with home loans?", "en"],
      ["I need to ask my wife.", "en"], ["Send details on WhatsApp.", "en"], ["శనివారం 11 గంటలకు సైట్ విజిట్ ఓకే.", "te"], ["Are you a robot?", "en"], ["Not interested.", "en"], ["Tamil la pesunga", "ta"], ["சென்னையில 2 BHK வேணும், OMR பக்கம்.", "ta"]];
    const isHomes = (id) => { const a = agents.find((x) => x.id === id); return !!a && (/real estate|site visit/i.test(a.name) || (a.analysis_fields || []).some((f) => f.name === "configuration")); };
    const chipsFor = (id) => (isHomes(id) ? QUICK_HOMES : QUICK_SALES).map(([q, l]) => `<button type="button" class="chip" lang="${l}" data-q="${esc(q)}">${esc(q)}</button>`).join("");
    main.innerHTML = `<div class="page-head"><div><h1>Test the agent</h1><p>Type as the customer, in any of the four languages, and watch the agent switch. It uses the same engine as real calls${voiceReady ? ", or talk to it out loud with Voice test" : ""}.</p></div>
      <div class="actions test-controls"><select id="t-agent" style="width:auto" aria-label="Agent">${agents.map((a) => `<option value="${a.id}" ${a.id === agentId ? "selected" : ""}>${esc(a.name)}</option>`).join("")}</select>
        <select id="t-lead" style="width:auto" aria-label="Pretend to be">${['<option value="">As a new contact</option>'].concat(leads.map((l) => `<option value="${l.id}" ${String(l.id) === leadId ? "selected" : ""}>As ${esc(l.name || l.phone)}${l.preferred_language ? " (" + LANG[l.preferred_language].name + ")" : ""}</option>`)).join("")}</select>
        <button class="btn ${voiceReady ? "" : "primary"}" id="t-start" title="Text only: you type, the agent replies in text">${icon("chat")}Typed test</button>
        <button class="btn ${voiceReady ? "primary" : ""}" id="t-voice" aria-disabled="${voiceReady ? "false" : "true"}" title="${voiceReady ? "Talk using your microphone" : "Needs the server with a Sarvam AI key (or Azure Speech)"}">${icon("mic")}Voice test</button><button class="btn" id="t-share" title="Let anyone test the agent by voice from their own phone or laptop">${icon("users")}Share a test link</button>${voiceReady ? "" : `<span class="voice-hint">Voice test turns on once the server runs with a Sarvam AI key or Azure Speech (see Go live).</span>`}</div></div>
      <div class="sim"><section class="panel sim-chat"><div class="body" id="t-body"><div class="empty sim-start"><b>Ready when you are</b>${voiceReady ? "Talk out loud with your microphone, or chat in text (no sound). The agent speaks first, the way it would on a real call." : (API.mode === "server" ? "Voice is off: this server has no Sarvam key yet (add SARVAM_API_KEY in Cloudflare, then reload). You can test in text meanwhile." : "This is the in-browser demo: test in text. Voice works on the real server with a Sarvam key.")}
          <div class="sim-start-btns"><button type="button" class="btn ${voiceReady ? "primary" : ""}" data-go="voice" aria-disabled="${voiceReady ? "false" : "true"}">${icon("mic")}Start voice call</button><button type="button" class="btn ${voiceReady ? "" : "primary"}" data-go="text">${icon("chat")}Typed test</button></div></div></div>
          <div class="chips" id="t-chips" aria-label="Quick replies">${chipsFor(agentId)}</div>
          <div class="vol-row" id="t-vol" hidden><label for="t-vol-in">${icon("volume")}Agent volume</label><input type="range" id="t-vol-in" min="0" max="150" step="5" aria-label="Agent voice volume"><span id="t-vol-v" class="num">100%</span></div>
          <form id="t-form"><input type="text" id="t-input" placeholder="Reply as the customer…" autocomplete="off" disabled aria-label="Your reply"><button class="btn primary" id="t-send" disabled>Send</button>
          <button type="button" class="btn danger" id="t-end" disabled aria-label="End call">${icon("end")}<span class="end-label">End call</span></button></form></section>
        <aside class="panel"><div class="panel-body">
          <div class="side-k">Speaking now</div><div id="t-lang" class="big-lang muted">Not started</div>
          <div class="side-k">Captured so far</div><div id="t-col"><div class="muted small">Nothing yet.</div></div>
          <div class="side-k">Actions the agent took</div><div class="tool-log" id="t-tools"><div class="muted">None yet.</div></div>
          <label class="check mt"><input type="checkbox" id="t-tts"> Read replies aloud <span class="muted small">(browser voice)</span></label>
          <div id="t-after" class="mt"></div></div></aside></div>`;
    let sim = null, turns = [], collected = {}, tools = [];
    const body = $("#t-body");
    let shown = 0;
    const draw = (typing) => { body.innerHTML = renderTranscript(turns, { agentName: "AI agent", leadName: "You", animateFrom: shown }) + (typing ? '<div class="typing"><span class="dots"><i></i><i></i><i></i></span>Agent is replying</div>' : ""); shown = turns.length; body.scrollTop = body.scrollHeight; };
    const setLang = (l) => { $("#t-lang").innerHTML = `${levels(l, 6)}<span lang="${l}" style="color:var(--${l})">${esc(LANG[l].native)}</span> <span class="small muted">${LANG[l].name}</span>`; };
    const speak = (text, lang) => {
      if (!$("#t-tts").checked || !("speechSynthesis" in window)) return;
      const u = new SpeechSynthesisUtterance(text); const loc = { en: "en-IN", hi: "hi-IN", te: "te-IN", kn: "kn-IN", ta: "ta-IN" }[lang]; u.lang = loc;
      const v = speechSynthesis.getVoices().find((x) => x.lang === loc); if (v) u.voice = v; speechSynthesis.speak(u);
    };
    const enable = (on) => { if (!$("#t-start")) return; ["#t-input", "#t-send", "#t-end"].forEach((s) => ($(s).disabled = !on)); $("#t-start").disabled = on; if (on) $("#t-input").focus(); };
    const onEvent = (ev) => {
      if (ev.type === "call_started") { setLang(ev.language); pg.callId = ev.call_id; }
      else if (ev.type === "transcript") { turns.push({ role: ev.role, text: ev.text, lang: ev.lang }); draw(false); if (ev.role === "agent") speak(ev.text, ev.lang); }
      else if (ev.type === "language_switch") { turns.push({ role: "system", text: "Switched to " + LANG[ev.lang].name + " (" + ev.reason + ")", lang: ev.lang }); setLang(ev.lang); draw(true); }
      else if (ev.type === "user_signal") {
        const why = { noise: "sounded like a sneeze, cough or laugh, so Priya ignored it", background: "sounded like someone else nearby, so Priya ignored it", backchannel: "you're listening, so Priya kept talking", thinking: "you're thinking, so Priya is waiting", hold: "you asked her to wait", line_check: "you checked the line" }[ev.kind];
        if (why) { turns.push({ role: "system", text: "Heard “" + ev.text + "”: " + why, lang: "en" }); draw(true); }
      }
      else if (ev.type === "lead_update") { collected = ev.collected; $("#t-col").innerHTML = kv(collected); }
      else if (ev.type === "tool") { tools.unshift(ev); $("#t-tools").innerHTML = tools.map((t) => `<div><code>${esc(t.name)}</code> ${esc(Object.entries(t.arguments || {}).map(([k, v]) => k + ": " + v).join(", "))}</div>`).join(""); }
      else if (ev.type === "error") toast(ev.message === "voice_service_unavailable"
        ? "Sarvam AI stopped working mid-call" + (/credit|402|quota/i.test(ev.detail || "") ? ": your Sarvam credits are used up. Add credits at dashboard.sarvam.ai." : ": " + (ev.detail || "check your key on Go live.")) : ev.message, true);
      else if (ev.type === "hangup" || ev.type === "call_ended") {
        if (!sim) return; sim = null; enable(false); if (!$("#t-after")) return;
        $("#t-after").innerHTML = `<div class="small muted"><span class="dots"><i></i><i></i><i></i></span> Call ended. Writing the conclusion…</div>`;
        const cid = pg.callId; if (!cid) return;
        (async () => { for (let i = 0; i < 40; i++) {      // wait for post-call analysis (a few seconds with a real AI)
          const c = await API.get("/api/calls/" + cid).catch(() => null);
          if (c && c.outcome && !["queued", "ringing", "in_progress"].includes(c.status)) {
            const box = $("#t-after"); if (!box) return;
            box.innerHTML = `<div class="side-k">Conclusion</div>${conclusionCard(c, { compact: true })}<a class="btn primary mt" style="width:100%;justify-content:center" href="#call-${cid}">Open full conversation & report</a>`;
            box.scrollIntoView({ block: "nearest", behavior: reduced() ? "auto" : "smooth" }); return; }
          await new Promise((r) => setTimeout(r, 500)); } })();
      }
    };
    $("#t-agent").onchange = $("#t-lead").onchange = () => { if (sim) { sim.hangup(); sim = null; } };
    $("#t-start").onclick = () => {
      turns = []; collected = {}; tools = []; shown = 0; $("#t-col").innerHTML = '<div class="muted small">Nothing yet.</div>'; $("#t-tools").innerHTML = '<div class="muted">None yet.</div>'; $("#t-after").innerHTML = "";
      draw(true); enable(true);
      sim = API.simulator(+$("#t-agent").value, $("#t-lead").value ? +$("#t-lead").value : null, onEvent);
    };
    const send = (text) => { if (!sim || !text.trim()) return; sim.send(text.trim()); draw(true); };
    $("#t-form").onsubmit = (e) => { e.preventDefault(); send($("#t-input").value); $("#t-input").value = ""; };
    const bindChips = () => $$("#t-chips [data-q]").forEach((c) => (c.onclick = () => { if (!sim) $("#t-start").click(); setTimeout(() => send(c.dataset.q), sim ? 0 : 900); }));
    bindChips();
    $("#t-agent").addEventListener("change", () => { $("#t-chips").innerHTML = chipsFor(+$("#t-agent").value); bindChips(); });
    $("#t-body").addEventListener("click", (e) => { const b = e.target.closest("[data-go]"); if (b) $(b.dataset.go === "voice" ? "#t-voice" : "#t-start").click(); });
    $("#t-end").onclick = () => sim && sim.hangup();
    $("#t-share").onclick = () => shareDialog(+$("#t-agent").value);
    const voiceOff = () => toast(API.mode === "server"
      ? "Voice is off: the server has no Sarvam key. Add SARVAM_API_KEY in Cloudflare (Settings > Variables and Secrets), then reload this page."
      : "Voice needs the real server with a Sarvam key. This is the in-browser demo.", true);
    $("#t-voice").onclick = () => voiceReady ? startVoice() : voiceOff();
    const showVol = (s) => {
      const box = $("#t-vol"), inp = $("#t-vol-in"); if (!box) return; box.hidden = false;
      inp.value = Math.round(getVolume() * 100); $("#t-vol-v").textContent = inp.value + "%";
      inp.oninput = () => { const v = inp.value / 100; $("#t-vol-v").textContent = inp.value + "%"; saveVolume(v); s.setVolume && s.setVolume(v); };
    };
    const startVoice = () => voiceTest(+$("#t-agent").value, $("#t-lead").value ? +$("#t-lead").value : null, (ev) => { if (ev.type === "hangup") { if ($("#t-vol")) $("#t-vol").hidden = true; if ($(".sim-chat")) $(".sim-chat").classList.remove("voice-mode"); } onEvent(ev); },
      (s) => { sim = s; turns = []; draw(true); enable(true); $("#t-input").disabled = true; $("#t-send").disabled = true; $(".sim-chat").classList.add("voice-mode"); showVol(s); });
    pg.leave = () => { if (sim) sim.hangup(); if ("speechSynthesis" in window) speechSynthesis.cancel(); };
  };

  // Browser voice call: mic -> PCM16 16 kHz -> server; server audio -> speakers. Needs the Python server + Sarvam AI or Azure Speech.
  const getVolume = () => { try { const v = parseFloat(localStorage.getItem("nestweb-volume")); return isFinite(v) ? Math.min(1.5, Math.max(0, v)) : 1; } catch (e) { return 1; } };
  const saveVolume = (v) => { try { localStorage.setItem("nestweb-volume", String(v)); } catch (e) { /* ignore */ } };

  async function voiceTest(agentId, leadId, onEvent, onStart) {
    if (!window.isSecureContext) return toast("Voice test needs a secure page: open the dashboard over https:// (or http://localhost on this computer).", true);
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) return toast("This browser can't use the microphone. Try Chrome, Edge, Safari or Firefox.", true);
    let stream; try { stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, voiceIsolation: true, channelCount: 1 } }); }
    catch (e) { return toast("Microphone permission is needed for a voice test", true); }
    const AC = window.AudioContext || window.webkitAudioContext;
    const ctx = new AC();                       // device's native rate (44.1/48 kHz); we resample to 16 kHz ourselves
    if (ctx.state === "suspended") { try { await ctx.resume(); } catch (e) { /* iOS needs a tap: this runs from one */ } }
    const inRate = ctx.sampleRate, OUT = 16000;
    const ws = new WebSocket(API.wsUrl(`/ws/browser-call?agent_id=${agentId}` + (leadId ? `&lead_id=${leadId}` : "")));
    ws.binaryType = "arraybuffer";
    let playAt = 0; const sources = new Set();
    // Phones route browser audio to the "call" channel while the mic is on, where the volume keys often do nothing,
    // so the agent's loudness is also controlled in the page.
    const out = ctx.createGain(); out.gain.value = getVolume(); out.connect(ctx.destination);
    const voiceBand = (ctx, src) => { const hp = ctx.createBiquadFilter(); hp.type = "highpass"; hp.frequency.value = 120; const lp = ctx.createBiquadFilter(); lp.type = "lowpass"; lp.frequency.value = 4000; src.connect(hp); hp.connect(lp); return lp; }; // cut engine/road rumble and hiss outside the voice range
    const src = ctx.createMediaStreamSource(stream); const proc = ctx.createScriptProcessor(4096, 1, 1);
    const mute = ctx.createGain(); mute.gain.value = 0;  // keep the processor running without echoing the mic
    proc.onaudioprocess = (e) => {
      if (ws.readyState !== 1) return;
      const f = e.inputBuffer.getChannelData(0); const ratio = inRate / OUT; const n = Math.floor(f.length / ratio); const pcm = new Int16Array(n);
      for (let i = 0; i < n; i++) { const a = Math.floor(i * ratio), b = Math.min(f.length, Math.floor((i + 1) * ratio)); let sum = 0;
        for (let j = a; j < b; j++) sum += f[j]; const v = sum / Math.max(1, b - a); pcm[i] = Math.max(-1, Math.min(1, v)) * 0x7fff; }
      ws.send(pcm.buffer);
    };
    voiceBand(ctx, src).connect(proc); proc.connect(mute); mute.connect(ctx.destination);
    const stop = () => { try { proc.disconnect(); src.disconnect(); stream.getTracks().forEach((t) => t.stop()); ctx.close(); } catch (e) { /* ignore */ } };
    ws.onmessage = (m) => {
      if (typeof m.data === "string") { const ev = JSON.parse(m.data);
        if (ev.type === "clear") { sources.forEach((s) => { try { s.stop(); } catch (e) { /* ignore */ } }); sources.clear(); playAt = 0; }
        if (ev.type === "hangup") stop(); onEvent(ev); return; }
      const pcm = new Int16Array(m.data); if (!pcm.length) return;
      const buf = ctx.createBuffer(1, pcm.length, OUT); const ch = buf.getChannelData(0);   // browser resamples 16 kHz -> device rate
      for (let i = 0; i < pcm.length; i++) ch[i] = pcm[i] / 0x8000;
      const s = ctx.createBufferSource(); s.buffer = buf; s.connect(out); playAt = Math.max(playAt, ctx.currentTime + 0.05); s.start(playAt); playAt += buf.duration;
      sources.add(s); s.onended = () => sources.delete(s);
    };
    ws.onerror = () => toast("Couldn't connect the voice test to the server", true);
    ws.onclose = () => { stop(); onEvent({ type: "hangup" }); };
    onStart({ send: () => {}, setVolume: (v) => { out.gain.setTargetAtTime(v, ctx.currentTime, 0.03); }, hangup: () => { try { ws.send(JSON.stringify({ type: "hangup" })); } catch (e) { /* ignore */ } setTimeout(() => ws.close(), 300); } });
  }

  // ---------------- tasks
  PAGES.tasks = async (main) => {
    const tasks = await API.get("/api/tasks");
    const row = (t) => `<label style="display:flex;gap:10px;align-items:flex-start;padding:10px 18px;border-bottom:1px solid var(--line);cursor:pointer">
      <input type="checkbox" data-task="${t.id}" ${t.done ? "checked" : ""} style="margin-top:4px"><span style="flex:1"><span style="${t.done ? "text-decoration:line-through;color:var(--faint)" : ""}">${esc(t.title)}</span>
      <span class="small muted" style="display:block">${fmtDate(t.due_at)} · ${esc(t.type.replace("_", " "))}${t.lead_name ? " · " + esc(t.lead_name) : ""}</span></span></label>`;
    const open = tasks.filter((t) => !t.done), done = tasks.filter((t) => t.done);
    main.innerHTML = `<div class="page-head"><div><h1>Tasks</h1><p>Site visits, demos, callbacks and follow-ups the agent booked, sorted by due time.</p></div></div>
      <section class="panel"><div class="panel-head"><h2>To do</h2><span class="hint num">${open.length}</span></div><div style="padding-top:8px">${open.length ? open.map(row).join("") : '<div class="empty"><b>All caught up</b>New callbacks and demos appear here after calls.</div>'}</div></section>
      ${done.length ? `<section class="panel mt"><div class="panel-head"><h2>Done</h2></div><div style="padding-top:8px">${done.map(row).join("")}</div></section>` : ""}`;
    $$("[data-task]").forEach((c) => (c.onchange = async () => { await API.patch(`/api/tasks/${c.dataset.task}?done=${c.checked}`); route(); }));
  };

  // ---------------- compliance
  PAGES.compliance = async (main) => {
    const [dnd, auditLog] = await Promise.all([API.get("/api/dnd"), API.get("/api/audit")]);
    const rules = [
      ["Says it's an AI", "Every opening line must say the caller is an AI assistant; the agent also answers honestly if asked."],
      ["Consent first", "Campaigns only call leads with recorded consent (on by default)."],
      ["Do-not-call list", "Anyone who says “don't call me” in any of the four languages is added here instantly and never called again."],
      ["Calling hours", "Each campaign calls only inside its time window and days."],
      ["Limited retries", "Unanswered calls are retried a set number of times, with a gap."],
      ["No sensitive data", "The agent never asks for OTPs, passwords, card or Aadhaar numbers. Optional PII masking in transcripts."],
      ["Audit trail", "Consent, opt-outs, campaign actions and skipped calls are logged below."],
    ];
    main.innerHTML = `<div class="page-head"><div><h1>Compliance</h1><p>Guard-rails built into every call. You still need to register with your telecom provider and use an approved number series before calling real customers. See Go live.</p></div></div>
      <div class="grid g-2"><section class="panel"><div class="panel-head"><h2>Enforced on every call</h2></div><div class="panel-body">
        ${rules.map(([t, d]) => `<div style="display:flex;gap:10px;padding:6px 0"><span style="color:var(--good);font-weight:600" aria-hidden="true">✓</span><div><b>${t}</b><div class="small muted">${d}</div></div></div>`).join("")}</div></section>
      <section class="panel"><div class="panel-head"><h2>Do-not-call list</h2><span class="hint num">${dnd.length} numbers</span></div><div class="panel-body">
        <form id="dndf" class="row" style="align-items:flex-end"><label class="f" style="margin:0"><span>Phone</span><input type="tel" name="phone" required></label>
          <label class="f" style="margin:0"><span>Reason</span><input type="text" name="reason" value="requested by customer"></label><button class="btn" style="flex:0 0 auto">Add</button></form>
        <div class="mt">${dnd.length ? dnd.map((d) => `<div style="display:flex;gap:10px;align-items:center;padding:6px 0;border-bottom:1px solid var(--line)"><span class="num">${esc(d.phone)}</span>
          <span class="small muted" style="flex:1">${esc(d.reason)} · ${fmtDate(d.created_at)}</span><button class="btn ghost sm" data-undnd="${d.id}" aria-label="Remove">${icon("x")}</button></div>`).join("") : '<div class="muted small">Nobody yet.</div>'}</div></div></section></div>
      <section class="panel mt"><div class="panel-head"><h2>Audit log</h2></div><div class="panel-body" style="padding:6px 0 0">
        <div class="scroll-x"><table class="table responsive"><thead><tr><th>When</th><th>What</th><th>Item</th><th>Detail</th></tr></thead><tbody>
        ${auditLog.slice(0, 60).map((a) => `<tr><td class="sub num">${fmtDate(a.ts)}</td><td>${esc(a.action.replace(/_/g, " "))}</td><td class="sub">${esc(a.entity)}</td><td class="sub">${esc(a.detail)}</td></tr>`).join("") || '<tr><td colspan="4" class="muted">Empty.</td></tr>'}</tbody></table></div></div></section>`;
    $("#dndf").onsubmit = async (e) => { e.preventDefault(); try { await API.post("/api/dnd", formData(e.target)); toast("Added to do-not-call list"); route(); } catch (err) { toast(err.message, true); } };
    $$("[data-undnd]").forEach((b) => (b.onclick = async () => { if (await ask("Remove this number from the do-not-call list?", "Remove")) { await API.del("/api/dnd/" + b.dataset.undnd); route(); } }));
  };

  // ---------------- go live
  /** A suggested private ntfy topic, kept the same on this device so the steps don't change on reload. */
  function alertTopic() {
    let t = ""; try { t = localStorage.getItem("nestweb-alert-topic") || ""; } catch (e) { /* storage off */ }
    if (!t) { t = "nestweb-" + Math.random().toString(36).slice(2, 8) + Math.random().toString(36).slice(2, 8); try { localStorage.setItem("nestweb-alert-topic", t); } catch (e) { /* ignore */ } }
    return t;
  }
  async function runDiagnostics(btn, out) {
    btn.disabled = true; const old = btn.innerHTML; btn.innerHTML = '<span class="spin" aria-hidden="true"></span>Checking… (up to 25 s)';
    out.innerHTML = "";
    try {
      const d = await API.get("/api/diagnostics");
      out.innerHTML = [["AI brain", d.llm], ["Speaking", d.tts], ["Listening", d.stt]].map(([k, r]) =>
        `<div style="padding:8px 0;border-bottom:1px solid var(--line)"><b style="color:${r.ok ? "var(--good)" : "var(--bad)"}">${r.ok ? "Working" : "Not working"}</b> · ${k} <span class="muted">${r.ms} ms</span>
          <div class="${r.ok ? "muted" : ""}" style="word-break:break-word">${esc(r.ok ? r.detail : r.error)}</div></div>`).join("")
        + `<p class="muted">Send a screenshot of this to get help with anything that isn't working.</p>`;
    } catch (e) { out.textContent = "Check failed: " + e.message; }
    finally { btn.disabled = false; btn.innerHTML = old; }
  }

  PAGES.setup = async (main) => {
    const h = API.mode === "server" ? await API.get("/api/health") : API.health;
    const p = h.providers; const browser = API.mode === "demo";
    const ok = (v) => v && !/not|mock|demo|built-in|simulated|browser/i.test(v);
    main.innerHTML = `<div class="page-head"><div><h1>Go live</h1><p>${browser ? "You're looking at the in-browser demo. Run the server from the project files, then add your keys to call real customers." : "Add these keys to the server's .env file and restart it."}</p></div></div>
      <div class="grid g-main-side"><section class="panel"><div class="panel-head"><h2>Steps to your first real call</h2></div><div class="panel-body"><ol class="steps">
        <li class="${browser ? "" : "done"}"><b>Run the server.</b> <span class="muted">On any machine with Python 3.11+: <code class="env">pip install -r requirements.txt</code> then <code class="env">uvicorn app.main:app</code>. Full guide in README.md.</span></li>
        <li class="${ok(p.stt) ? "done" : ""}"><b>Connect speech: one Sarvam AI key does it all.</b> <span class="muted">Sign up at dashboard.sarvam.ai (no card needed), create an API key and set <code class="env">SARVAM_API_KEY</code>. That one key gives listening, speaking and the AI brain in English, Hindi, Telugu and Kannada. See docs/SETUP_SARVAM.md. Azure AI Speech also works (docs/SETUP_AZURE.md).</span></li>
        <li class="${ok(p.llm) ? "done" : ""}"><b>Pick the AI brain.</b> <span class="muted">With only a Sarvam key, Sarvam's own model is used. For the smartest conversations you can add Anthropic (<code class="env">ANTHROPIC_API_KEY</code>), OpenAI or Azure OpenAI instead; Sarvam still handles the voice.</span></li>
        <li><b>Try a voice test</b> on the Test the agent page. <span class="muted">Talk to the agent through your microphone, with no phone line needed.</span></li>
        <li class="${p.telephony === "exotel" || p.telephony === "twilio" ? "done" : ""}"><b>Connect a phone provider.</b> <span class="muted">Exotel for Indian numbers: set <code class="env">TELEPHONY_PROVIDER=exotel</code> and the <code class="env">EXOTEL_*</code> keys, and create the Voicebot flow. See docs/TELEPHONY.md.</span></li>
        <li><b>Complete telecom registration.</b> <span class="muted">Register as a business sender with your provider, use the commercial number series they allot, and declare automated calling. See docs/COMPLIANCE.md.</span></li>
        <li class="${h.auth ? "done" : ""}"><b>Put it online securely.</b> <span class="muted">Deploy behind HTTPS, set <code class="env">PUBLIC_BASE_URL</code> and an <code class="env">ADMIN_TOKEN</code> so only your team can open the dashboard.</span></li>
      </ol></div></section>
      <div class="stack"><section class="panel"><div class="panel-head"><h2>Connected now</h2></div><div class="panel-body">
        ${[["Listening (speech to text)", p.stt], ["Speaking (text to speech)", p.tts], ["AI brain", p.llm], ["Phone line", p.telephony]].map(([k, v]) =>
          `<div style="display:flex;justify-content:space-between;gap:10px;padding:7px 0;border-bottom:1px solid var(--line)"><span>${k}</span><span class="small" style="color:${ok(v) ? "var(--good)" : "var(--warn)"};text-align:right">${esc(v)}</span></div>`).join("")}
        ${browser ? "" : `<button class="btn mt" id="diag">${icon("plug")}Check connections</button><div id="diag-out" class="small" aria-live="polite"></div>`}</div></section>
      ${browser || !h.voices ? "" : `<section class="panel" id="voice-panel"><div class="panel-head"><h2>Priya's voice</h2></div><div class="panel-body small">
        <p style="margin-top:0">${h.voices.mode === "one" ? "One voice speaks every language, so when a caller moves from Telugu to Kannada or Hindi, Priya follows in the same voice. Pick a language to hear each voice in it, then tap <b>Use</b>." : `${esc(h.voices.provider)}. Pick a language, listen, and tap <b>Use</b> on the one you like.`} It applies to every call from now on.</p>
        <div class="seg voice-langs" role="tablist">${["te", "kn", "ta", "hi", "en"].map((l, i) => `<button class="btn${i ? "" : " active"}" role="tab" aria-selected="${!i}" data-vlang="${l}">${esc(LANG[l].native)}</button>`).join("")}</div>
        <div id="voice-list" class="voice-list" aria-live="polite"><p class="muted">Loading voices…</p></div>
        <form class="voice-clone" id="voice-clone" autocomplete="off">
          <h3>Use your own voice</h3>
          <p class="muted" style="margin:0 0 10px">Record 10 to 15 seconds of natural speech in a quiet room (any phone recording works). Sarvam makes a voice from it that speaks Telugu, Kannada, Tamil, Hindi and English.</p>
          <label class="field"><span>Recording</span><input type="file" id="vc-file" accept="audio/*,.m4a,.mp3,.wav,.aac,.ogg,.opus" required></label>
          <div class="vc-row">
            <label class="field"><span>Voice name</span><input type="text" id="vc-name" maxlength="60" placeholder="e.g. Harsha" required></label>
            <label class="field"><span>Voice</span><select id="vc-gender"><option value="male">Male</option><option value="female">Female</option></select></label>
            <label class="field"><span>Recorded in</span><select id="vc-lang">${["te", "kn", "ta", "hi", "en"].map((l) => `<option value="${l}">${esc(LANG[l].native)}</option>`).join("")}</select></label>
          </div>
          <label class="check"><input type="checkbox" id="vc-consent" required> This is my own voice, or the speaker has given permission to use it for calls.</label>
          <button class="btn primary" type="submit" id="vc-go">Make my voice</button>
          <p class="small muted" id="vc-status" aria-live="polite" style="margin:8px 0 0"></p>
        </form></div></section>`}
      ${browser ? "" : (() => { const vi = h.voice_isolation || {}; return `<section class="panel"><div class="panel-head"><h2>Hear only the caller</h2></div><div class="panel-body small">
        <p style="margin-top:0">${vi.on ? `<b style="color:var(--good)">Voice isolation on</b> (${esc(vi.provider)}). TV, people nearby and street noise are removed before Priya listens.`
          : `<b style="color:var(--warn)">Basic filtering.</b> Priya ignores voices much quieter than the caller and sneeze/cough sounds. For TV and people talking right next to the caller, turn on voice isolation (the same kind of model LiveKit, Vapi and Retell use).`}</p>
        ${vi.on ? "" : `<ol class="steps" style="margin:0">
          <li><b>Create a free ai-coustics account</b> <span class="muted">at developers.ai-coustics.com (30-day free trial, no card) and create an SDK key.</span></li>
          <li><b>In Cloudflare</b> <span class="muted">add a Secret <code class="env">AIC_SDK_LICENSE</code> with that key. Calls use it from the next minute.</span></li></ol>
          ${vi.detail && /:/.test(vi.detail) ? `<p class="muted" style="margin:8px 0 0">Status: ${esc(vi.detail)}</p>` : ""}`}</div></section>`; })()}
      ${browser ? "" : `<section class="panel"><div class="panel-head"><h2>Booking alerts</h2></div><div class="panel-body small">
        <p style="margin-top:0">${(h.alerts || []).length ? `<b style="color:var(--good)">On</b> (${esc(h.alerts.join(" and "))}). Your phone gets a notification the moment a caller books a site visit or asks for a callback.`
          : `<b style="color:var(--warn)">Off.</b> Get a notification on your phone the moment a caller books a site visit or asks for a callback.`}</p>
        ${(h.alerts || []).length ? "" : `<ol class="steps" style="margin:0 0 10px">
          <li><b>Install the free ntfy app</b> <span class="muted">(Play Store / App Store, no account needed).</span></li>
          <li><b>Pick a private topic name</b> <span class="muted">that nobody can guess, e.g. <code class="env">${esc(alertTopic())}</code>, and subscribe to it in the app.</span></li>
          <li><b>In Cloudflare</b> <span class="muted">add a Secret <code class="env">ALERT_NTFY_TOPIC</code> with that name. Telegram also works: <code class="env">ALERT_TELEGRAM_BOT_TOKEN</code> + <code class="env">ALERT_TELEGRAM_CHAT_ID</code>.</span></li></ol>`}
        <button class="btn" id="alert-test" ${(h.alerts || []).length ? "" : "disabled"}>${icon("chat")}Send test alert</button><div id="alert-out" class="small" aria-live="polite"></div></div></section>`}
      <section class="panel"><div class="panel-head"><h2>Recommended stack</h2></div><div class="panel-body small">
        <p style="margin-top:0"><b>Sarvam AI</b> for listening and speaking: built in India for Indian languages, detects when the caller switches language, and signs up in minutes with free starter credits.</p>
        <p><b>Claude or Sarvam-105B</b> as the AI brain. Claude follows the sales script most reliably; Sarvam-105B is cheapest and needs no extra account.</p>
        <p><b>Exotel or Plivo</b> for Indian phone numbers.</p>
        <p class="muted">Azure AI Speech is still supported if your company prefers Microsoft.</p></div></section>
      <section class="panel" id="appearance"><div class="panel-head"><h2>Appearance</h2><span class="hint">saved in this browser</span></div><div class="panel-body">
        <div class="side-k">Theme</div><div class="theme-toggle" role="group" aria-label="Theme" style="background:var(--surface-2);border-color:var(--line)"><button data-mode="dark">Dark</button><button data-mode="light">Light</button></div>
        <div class="side-k">Brand colours <span class="small">(paste your website's hex codes)</span></div>
        <div class="swatches">${PRESETS.map((p, i) => `<button class="swatch ${theme.brand === p.brand ? "on" : ""}" data-preset="${i}" title="${p.name}" aria-label="${p.name}" style="background:linear-gradient(135deg, ${p.brand} 55%, ${p.brand2} 55%)"></button>`).join("")}</div>
        <div class="row mt" style="align-items:flex-end">
          <label class="f" style="margin:0"><span>Main colour</span><span style="display:flex;gap:8px"><input type="color" id="c1" value="${hexOk(theme.brand) ? theme.brand : "#8b7cf6"}"><input type="text" id="h1" value="${esc(theme.brand || "#8b7cf6")}" maxlength="7" aria-label="Main colour hex"></span></label>
          <label class="f" style="margin:0"><span>Second colour</span><span style="display:flex;gap:8px"><input type="color" id="c2" value="${hexOk(theme.brand2) ? theme.brand2 : "#22d3ee"}"><input type="text" id="h2" value="${esc(theme.brand2 || "#22d3ee")}" maxlength="7" aria-label="Second colour hex"></span></label></div>
        <div class="actions mt"><button class="btn sm" id="c-reset">Reset to default</button></div></div></section>
      ${browser ? `<section class="panel"><div class="panel-body"><button class="btn danger" id="reset">Reset demo data</button><div class="small muted mt">Restores the sample leads and calls in this browser.</div></div></section>` : ""}</div></div>`;
    $$("#appearance .theme-toggle button").forEach((b) => (b.onclick = () => setTheme({ mode: b.dataset.mode })));
    if ($("#diag")) $("#diag").onclick = () => runDiagnostics($("#diag"), $("#diag-out"));
    if ($("#voice-panel")) {
      let voices = null, vlang = "te", playing = null;
      const auth = () => (API.token ? { Authorization: "Bearer " + API.token } : {});
      const draw = () => {
        const v = voices && voices[vlang]; if (!v) return;
        $("#voice-list").innerHTML = v.voices.map((x) => `<div class="voice-row${x.speaker === v.current ? " on" : ""}">
          <button class="btn" data-play="${esc(x.speaker)}" aria-label="Play ${esc(x.label)}">${icon("volume")}</button>
          <span class="voice-name">${esc(x.label)}</span>
          ${x.speaker === v.current ? `<span class="pill good">In use</span>` : `<button class="btn" data-use="${esc(x.speaker)}">Use</button>`}</div>`).join("");
        $$("[data-play]").forEach((b) => b.onclick = async () => {
          const sp = b.dataset.play; b.disabled = true;
          try {
            const r = await fetch(`/api/voices/preview?lang=${vlang}&speaker=${encodeURIComponent(sp)}`, { headers: auth() });
            if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || "Couldn't load the voice");
            if (playing) playing.pause();
            playing = new Audio(URL.createObjectURL(await r.blob())); await playing.play();
          } catch (e) { toast(e.message, true); } finally { b.disabled = false; }
        });
        $$("[data-use]").forEach((b) => b.onclick = async () => {
          b.disabled = true;
          const one = voices.mode === "one" || b.dataset.use.startsWith("clone:");
          try {
            await API.post("/api/voices/choose", { lang: one ? "all" : vlang, speaker: b.dataset.use });
            for (const l of one ? ["te", "kn", "ta", "hi", "en"] : [vlang]) voices[l].current = b.dataset.use;
            draw(); toast(one ? "Priya now uses this voice in every language" : "Voice updated for " + LANG[vlang].name);
          }
          catch (e) { toast(e.message, true); b.disabled = false; }
        });
      };
      $$("[data-vlang]").forEach((b) => b.onclick = () => {
        vlang = b.dataset.vlang;
        $$("[data-vlang]").forEach((x) => { x.classList.toggle("active", x === b); x.setAttribute("aria-selected", String(x === b)); });
        draw();
      });
      API.get("/api/voices").then((v) => { voices = v; draw(); }).catch((e) => { $("#voice-list").innerHTML = `<p class="muted">${esc(e.message)}</p>`; });
      // Own voice: the browser turns any phone recording (m4a, mp3...) into a clean 24 kHz mono WAV of at most
      // 15 seconds, starting where the speech starts, so the server needs no audio tools.
      const vcForm = $("#voice-clone");
      if (vcForm) vcForm.onsubmit = async (e) => {
        e.preventDefault();
        const st = $("#vc-status"), go = $("#vc-go"), f = $("#vc-file").files[0];
        if (!f) return;
        go.disabled = true; st.textContent = "Preparing the recording…";
        try {
          const wav = await toCloneWav(f);
          st.textContent = "Making your voice with Sarvam (about 10 seconds)…";
          const res = await API.post("/api/voices/clone", { audio_b64: wav, name: $("#vc-name").value.trim(),
            gender: $("#vc-gender").value, language: $("#vc-lang").value, consent: $("#vc-consent").checked });
          const v = await API.get("/api/voices"); voices = v; draw();
          st.innerHTML = `Done. <b>${esc(res.name)}</b> is at the top of the list: tap ▶ in each language to hear it, then <b>Use</b>.`;
          vcForm.reset();
        } catch (err) { st.textContent = err.message; } finally { go.disabled = false; }
      };
    }
    if ($("#alert-test")) $("#alert-test").onclick = async () => {
      const b = $("#alert-test"); b.disabled = true;
      try { const r = await API.post("/api/alerts/test"); $("#alert-out").textContent = r.ok ? "Sent. Check your phone." : r.message; }
      catch (e) { $("#alert-out").textContent = e.message; } finally { b.disabled = false; } };
    applyTheme();
    const setBrand = (b1, b2) => { if (b1 !== undefined) theme.brand = b1; if (b2 !== undefined) theme.brand2 = b2; applyTheme(); saveTheme();
      if (hexOk(theme.brand)) { $("#c1").value = theme.brand; $("#h1").value = theme.brand; } if (hexOk(theme.brand2)) { $("#c2").value = theme.brand2; $("#h2").value = theme.brand2; }
      $$("[data-preset]").forEach((sw) => sw.classList.toggle("on", PRESETS[+sw.dataset.preset].brand === theme.brand)); };
    $$("[data-preset]").forEach((sw) => (sw.onclick = () => { const p = PRESETS[+sw.dataset.preset]; setBrand(p.brand, p.brand2); }));
    $("#c1").oninput = (e) => setBrand(e.target.value); $("#c2").oninput = (e) => setBrand(undefined, e.target.value);
    $("#h1").oninput = (e) => { const v = e.target.value.trim(); if (hexOk(v)) setBrand(v); };
    $("#h2").oninput = (e) => { const v = e.target.value.trim(); if (hexOk(v)) setBrand(undefined, v); };
    $("#c-reset").onclick = () => { setTheme({ brand: undefined, brand2: undefined }); route(); };
    if (browser) $("#reset").onclick = async () => { if (await ask("Reset all demo data in this browser?", "Reset")) { window.NestWebDemo.reset(); toast("Demo data reset"); location.hash = "#dashboard"; route(); } };
  };

  // ------------------------------------------------------------------ command palette (Ctrl/Cmd + K)
  let paletteOpen = false;
  async function openPalette() {
    if (paletteOpen) return; paletteOpen = true;
    const ov = document.createElement("div"); ov.className = "overlay top";
    ov.innerHTML = `<div class="palette" role="dialog" aria-modal="true" aria-label="Search"><input type="text" placeholder="Search leads, pages and actions…" aria-label="Search" autocomplete="off"><ul role="listbox"></ul></div>`;
    document.body.appendChild(ov);
    const input = $("input", ov), ul = $("ul", ov);
    const close = () => { ov.remove(); paletteOpen = false; };
    ov.addEventListener("click", (e) => { if (e.target === ov) close(); });
    const base = [
      ...NAV.map(([k, l, ic]) => ({ group: "Go to", label: l, icon: ic, run: () => (location.hash = "#" + k) })),
      { group: "Actions", label: "Share a test link (voice call in the browser)", icon: "users", run: async () => { const a = await API.get("/api/agents"); if (a[0]) shareDialog(a[0].id); } },
      { group: "Actions", label: "Export data (Excel, CSV, PowerPoint)", icon: "upload", run: () => exportDialog() },
      { group: "Actions", label: "Open the printable report (PDF)", icon: "calls", run: () => (location.hash = "#report") },
      { group: "Actions", label: "Start a new campaign", icon: "megaphone", run: () => (location.hash = "#campaigns-new-1") },
      { group: "Actions", label: "Add a lead", icon: "plus", run: () => { location.hash = "#leads"; setTimeout(() => $("#add") && $("#add").click(), 400); } },
      { group: "Actions", label: "Start a typed test call", icon: "chat", run: () => { location.hash = "#test"; setTimeout(() => $("#t-start") && $("#t-start").click(), 500); } },
      { group: "Actions", label: theme.mode === "light" ? "Switch to dark theme" : "Switch to light theme", icon: theme.mode === "light" ? "moon" : "sun", run: toggleMode },
      { group: "Actions", label: "Change brand colours", icon: "palette", run: () => { location.hash = "#setup"; setTimeout(() => $("#appearance") && $("#appearance").scrollIntoView({ behavior: "smooth" }), 500); } },
    ];
    let items = [], idx = 0, seq = 0;
    const paint = () => {
      let g = ""; ul.innerHTML = items.length ? items.map((it, i) => { const head = it.group !== g ? `<li class="group" role="presentation">${esc(it.group)}</li>` : ""; g = it.group;
        return head + `<li role="option" data-i="${i}" class="${i === idx ? "on" : ""}" aria-selected="${i === idx}">${icon(it.icon)}<span>${esc(it.label)}</span>${it.hint ? `<span class="hint">${esc(it.hint)}</span>` : ""}</li>`; }).join("")
        : '<li class="group">No matches</li>';
      $$("li[data-i]", ul).forEach((li) => { li.onmouseenter = () => { idx = +li.dataset.i; paint(); }; li.onclick = () => { close(); items[+li.dataset.i].run(); }; });
      const on = $("li.on", ul); on && on.scrollIntoView({ block: "nearest" });
    };
    const search = async () => {
      const q = input.value.trim().toLowerCase(); const my = ++seq;
      let list = base.filter((b) => !q || b.label.toLowerCase().includes(q));
      if (q.length >= 2) {
        try { const leads = await API.get("/api/leads?limit=8&q=" + encodeURIComponent(q)); if (my !== seq) return;
          list = leads.slice(0, 6).map((l) => ({ group: "Leads", label: l.name || l.phone, hint: [l.city, STATUS_LABEL[l.status]].filter(Boolean).join(" · "), icon: "users",
            run: () => { location.hash = "#leads"; setTimeout(() => openLead(l.id), 450); } })).concat(list); } catch (e) { /* ignore */ }
      }
      items = list; idx = 0; paint();
    };
    input.oninput = search;
    input.onkeydown = (e) => {
      if (e.key === "ArrowDown") { e.preventDefault(); idx = Math.min(items.length - 1, idx + 1); paint(); }
      else if (e.key === "ArrowUp") { e.preventDefault(); idx = Math.max(0, idx - 1); paint(); }
      else if (e.key === "Enter" && items[idx]) { e.preventDefault(); close(); items[idx].run(); }
      else if (e.key === "Escape") close();
    };
    await search(); input.focus();
  }
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); openPalette(); }
    else if (e.key === "Escape") { const ov = $$(".overlay").pop(); if (ov && !paletteOpen) ov.remove(); }
  });

  // ------------------------------------------------------------------ boot
  async function refreshLiveCount() { try { liveCount = (await API.get("/api/live")).length; } catch (e) { liveCount = 0; } const k = (location.hash.replace(/^#\/?/, "") || "dashboard").split(/[-/?]/)[0]; renderNav({ lead: "leads", campaign: "campaigns", call: "calls", agent: "agents" }[k] || k); }
  async function boot() {
    $("#search-btn").onclick = openPalette; $("#m-search").onclick = openPalette; $("#m-theme").onclick = toggleMode;
    if (/Mac|iPhone|iPad/.test(navigator.platform)) { const k = $("#search-btn kbd"); if (k) k.textContent = "⌘K"; }
    await API.init();
    let t;
    API.subscribe((ev) => {
      if (page && page.onEvent) page.onEvent(ev);
      if (["call_started", "call_ended"].includes(ev.type)) { clearTimeout(t); t = setTimeout(refreshLiveCount, 300); }
      if (ev.type === "call_completed" && ev.call && !location.hash.startsWith("#test")) {
        const o = OUTCOME_LABEL[ev.call.outcome] || ev.call.outcome; if (["qualified", "callback", "transferred", "interested"].includes(ev.call.outcome)) toast("New result: " + o + ". " + (ev.call.summary || "").slice(0, 90), false, { href: "#call-" + ev.call.id, label: "View" });
      }
      if (ev.type === "campaign_completed") toast("A campaign finished calling its list");
    });
    await route();
    refreshLiveCount();
  }
  boot();
})();
