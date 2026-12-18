/* NestWeb CRM - in-browser demo backend.
 * When the page can't reach the Python server (e.g. opened as a standalone file or a
 * hosted preview), this file plays the server's role: the same REST API, a live event
 * feed, the text simulator and a campaign dialer calling simulated customers.
 * Phrase bank, language rules, personas and seed data are exported from the Python app
 * at build time (scripts/build_frontend.py), so both behave the same way.
 */
(function () {
  "use strict";
  const D = JSON.parse(document.getElementById("demo-data").textContent || "{}");
  const STORE_KEY = "nestweb-demo-v1";
  const LANGS = D.langs || {};
  const P = D.phrases || {};

  // ------------------------------------------------------------------ helpers
  const nowIso = () => new Date().toISOString();
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const clone = (o) => JSON.parse(JSON.stringify(o));
  const rx = (src, flags = "i") => new RegExp(src, flags);
  const REQ = Object.fromEntries(Object.entries(D.requestPatterns || {}).map(([l, ps]) => [l, rx(ps.join("|"))]));
  const OPT_OUT = rx(D.optOut || "$^");
  const VOICEMAIL = rx(D.voicemail || "$^");
  const NEUTRAL = new Set(["ok", "okay", "haan", "ha", "han", "hmm", "hm", "yes", "no", "ji", "achha", "acha", "sari", "sare",
    "avunu", "howdu", "illa", "ledu", "nahi", "hello", "hi", "thanks", "thank", "you", "bye", "sure", "right"]);

  function phrase(key, lang, kw = {}) {
    const t = (P[key] || {})[lang] || (P[key] || {}).en || "";
    return t.replace(/\{(\w+)\}/g, (m, k) => (k in kw ? kw[k] : m)).replace(/(^|[^.])\.\.(?!\.)/g, "$1."); // "Co.." -> "Co." (no lookbehind: older Safari)
  }
  function defaultOpening(lang, persona, company, leadName) {
    const first = (leadName || "").split(" ")[0];
    const name_part = first ? " " + first + ((D.nameSuffix || {})[lang] || "") : "";
    const pitches = {};
    ["en", "hi", "te", "kn"].forEach((l) => (pitches["pitch_" + l] = phrase("pitch", l)));
    return phrase("opening", lang, { name_part, persona, company, ...pitches });
  }
  function scriptLang(text) {
    const counts = {}; let letters = 0;
    for (const ch of text) {
      if (!/\p{L}/u.test(ch)) continue;
      letters++;
      const cp = ch.codePointAt(0);
      for (const [code, info] of Object.entries(LANGS)) {
        if (info.script && cp >= info.script[0] && cp <= info.script[1]) { counts[code] = (counts[code] || 0) + 1; break; }
      }
    }
    const best = Object.entries(counts).sort((a, b) => b[1] - a[1])[0];
    return best && letters && best[1] / letters >= 0.4 ? best[0] : null;
  }
  const langRequest = (text) => { for (const [l, r] of Object.entries(REQ)) if (r.test(text)) return l; return null; };
  const latinWords = (t) => (t.match(/[A-Za-z']+/g) || []).filter((w) => !NEUTRAL.has(w.toLowerCase())).length;
  const meaningful = (t) => (t.toLowerCase().match(/[\p{L}\p{M}\p{N}_]+/gu) || []).filter((w) => !NEUTRAL.has(w)).length;

  class LanguageTracker {
    constructor(current, allowed) { this.current = current; this.allowed = allowed; this.pending = null; this.history = [current]; }
    update(text) {
      const before = this.current;
      const req = langRequest(text);
      if (req && this.allowed.includes(req)) return this.set(req, before, "explicit request");
      const s = scriptLang(text);
      let cand = s;
      if (!cand && latinWords(text) >= 3) cand = "en";
      if (!cand || !this.allowed.includes(cand) || cand === this.current) { this.pending = null; return { lang: this.current, switched: false }; }
      if (s && s !== "en" && meaningful(text) >= 1) return this.set(s, before, "script");
      if (meaningful(text) >= 2) return this.set(cand, before, "language detected");
      if (this.pending === cand) return this.set(cand, before, "repeated short utterances");
      this.pending = cand;
      return { lang: this.current, switched: false };
    }
    set(l, before, reason) { this.pending = null; this.current = l; if (!this.history.includes(l)) this.history.push(l); return { lang: l, switched: l !== before, reason }; }
  }

  // ------------------------------------------------------------------ time parsing (port of tools.parse_when)
  function parseWhen(text) {
    if (!text) return null;
    const t = text.toLowerCase();
    const base = new Date();
    const days = [[2, /day after tomorrow|\bparson\b|परसों|ఎల్లుండి|\bellundi\b|ನಾಡಿದ್ದು/], [0, /\btoday\b|\baaj\b|आज|ఈరోజు|ఇవాళ|ಇವತ್ತು|ಇಂದು/],
      [1, /\btomorrow\b|\bkal\b|कल|\brepu\b|రేపు|\bnaale\b|\bnale\b|ನಾಳೆ/]];
    let off = null;
    for (const [o, r] of days) if (r.test(t)) { off = o; break; }
    const evening = /\b(pm|evening|shaam|sham)\b|शाम|సాయంత్రం|ಸಂಜೆ/i, morning = /\b(am|morning|subah)\b|सुबह|ఉదయం|ಬೆಳಿಗ್ಗೆ/i,
      afternoon = /\b(afternoon|dopahar)\b|दोपहर|మధ్యాహ్నం|ಮಧ್ಯಾಹ್ನ/i;
    const m = t.match(/(\d{1,2})(?::(\d{2}))?\s*(am|pm)?/);
    let hour = null, minute = 0;
    if (m) {
      hour = +m[1]; minute = +(m[2] || 0);
      if (m[3] === "pm" && hour < 12) hour += 12;
      else if (m[3] === "am" && hour === 12) hour = 0;
      else if (!m[3]) {
        if (evening.test(t) && hour < 12) hour += 12;
        else if (afternoon.test(t) && hour < 6) hour += 12;
        else if (!morning.test(t) && hour >= 1 && hour <= 7) hour += 12;
      }
    } else if (evening.test(t)) hour = 17; else if (afternoon.test(t)) hour = 14; else if (morning.test(t)) hour = 11;
    if (hour === null && off === null) return null;
    if (hour === null) hour = 11;
    const d = new Date(base); d.setDate(d.getDate() + (off || 0)); d.setHours(hour, minute, 0, 0);
    if (d <= base) d.setDate(d.getDate() + 1);
    return d;
  }
  const fmtWhen = (d) => d.toLocaleString("en-IN", { weekday: "short", day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });

  // ------------------------------------------------------------------ mock agent (port of mock_llm.py)
  const R = (s) => new RegExp(s, "i");
  const BUSY = R("\\b(busy|later|not now|call back|driving|in a meeting|baad|abhi nahi|tarvata|taruvata|amele|nantara)\\b|बाद में|अभी नहीं|बिज़ी|बिजी|తర్వాత|బిజీ|ఇప్పుడు కాదు|ನಂತರ|ಬ್ಯುಸಿ|ಆಮೇಲೆ");
  const NOT_INT = R("not interested|no thanks|no need|don'?t need|interest nahi|nahi chahiye|avasaram ledu|vaddu|beda|agatya illa|नहीं चाहिए|ज़रूरत नहीं|जरूरत नहीं|इंटरेस्ट नहीं|అవసరం లేదు|వద్దు|ఆసక్తి లేదు|ಬೇಡ|ಅಗತ್ಯವಿಲ್ಲ|ಆಸಕ್ತಿ ಇಲ್ಲ");
  const HUMAN = R("\\b(human|real person|someone from|talk to (a )?(person|someone|manager)|manager|executive|insaan)\\b|इंसान|किसी व्यक्ति|मैनेजर|మనిషి|మేనేజర్|ವ್ಯಕ್ತಿ|ಮ್ಯಾನೇಜರ್");
  const IS_AI = R("\\b(robot|bot|machine|are you (an? )?ai|are you human|are you real|recorded)\\b|रोबोट|मशीन|రోబో|ರೋಬೋ");
  const PRICE = R("\\b(price|pricing|cost|how much|charges?|fees?|kitna|kitne|entha|eshtu|rate)\\b|कितना|कितने|कीमत|दाम|ఎంత|ధర|ಎಷ್ಟು|ಬೆಲೆ");
  const NAME = R("(?:my name is|mera naam|naa peru|nanna hesaru)\\s+([A-Za-z]+)|(?:मेरा नाम|నా పేరు|ನನ್ನ ಹೆಸರು)\\s+(\\S+)");
  const CITY_MAP = { hyderabad: "Hyderabad", bengaluru: "Bengaluru", bangalore: "Bengaluru", mysuru: "Mysuru", mysore: "Mysuru",
    vijayawada: "Vijayawada", visakhapatnam: "Visakhapatnam", vizag: "Visakhapatnam", warangal: "Warangal", guntur: "Guntur",
    tirupati: "Tirupati", hubli: "Hubballi", hubballi: "Hubballi", mangaluru: "Mangaluru", chennai: "Chennai", mumbai: "Mumbai",
    delhi: "Delhi", pune: "Pune", "హైదరాబాద్": "Hyderabad", "బెంగళూరు": "Bengaluru", "విజయవాడ": "Vijayawada", "వరంగల్": "Warangal",
    "ಬೆಂಗಳೂರು": "Bengaluru", "ಮೈಸೂರು": "Mysuru", "ಹುಬ್ಬಳ್ಳಿ": "Hubballi", "हैदराबाद": "Hyderabad", "मुंबई": "Mumbai", "पुणे": "Pune" };
  const ORDER = ["business_type", "city", "need", "budget", "timeline"];
  const QP = { business_type: "ask_business", city: "ask_city", need: "ask_need", budget: "ask_budget", timeline: "ask_timeline" };

  function money(t) {
    const m = t.match(/(\d[\d,]*(?:\.\d+)?)\s*(k|thousand|hazaar|hazar|हज़ार|हजार|వేలు|వేల|ಸಾವಿರ|lakh|lac|लाख|లక్ష|ಲಕ್ಷ)?/i);
    if (!m) return null;
    let n = parseFloat(m[1].replace(/,/g, "")); const u = (m[2] || "").toLowerCase();
    if (["k", "thousand", "hazaar", "hazar", "हज़ार", "हजार", "వేలు", "వేల", "ಸಾವಿರ"].includes(u)) n *= 1000;
    else if (["lakh", "lac", "लाख", "లక్ష", "ಲಕ್ಷ"].includes(u)) n *= 100000;
    return n >= 100 ? "₹" + Math.round(n).toLocaleString("en-IN") + "/month" : null;
  }
  const city = (t) => { for (const [k, v] of Object.entries(CITY_MAP)) if (t.toLowerCase().includes(k)) return v; return t.trim().slice(0, 60); };
  const need = (t) => /more customer|new customer|leads|grahak|zyada|కొత్త|ಹೊಸ|ज़्यादा|ज्यादा|ग्राहक/i.test(t) ? "Get more customers / leads"
    : /manag|existing|ఉన్న|ಇರುವ|संभाल|मौजूदा/i.test(t) ? "Manage existing customers" : t.trim().slice(0, 120);
  const cleanBiz = (t) => { const s = t.trim().replace(/^\s*(i|we)\s+(run|have|own|sell|install|manage|do)\s+(a|an|the)?\s*/i, "").replace(/[ .!।]+$/, ""); return s ? s[0].toUpperCase() + s.slice(1) : t; };
  function onlyLangRequest(t) {
    const l = langRequest(t); if (!l) return false;
    const rest = t.replace(new RegExp(REQ[l].source, "gi"), " ");
    return (rest.match(/[\p{L}\p{M}\p{N}_]+/gu) || []).filter((w) => !["please", "plz", "baat", "karein", "kariye", "karo", "can", "you", "we", "matladandi", "cheppandi"].includes(w.toLowerCase())).length < 2;
  }

  function mockAgent(state, text, lang, ctx) {
    const out = { text: "", tools: [] };
    const tool = (name, args = {}) => out.tools.push({ name, arguments: args });
    const say = (k, kw = {}) => phrase(k, lang, { company: ctx.company, persona: ctx.persona, ...kw });
    state.n++;
    const nm = text.match(NAME);
    if (nm && !state.col.name) { state.col.name = nm[1] || nm[2]; tool("update_lead", { name: state.col.name }); }
    const next = () => { for (const k of ORDER) if (!(k in state.col)) { state.asked = k; return say(QP[k]); } state.asked = null; state.stage = "proposed"; return say("propose_demo"); };
    const store = () => {
      const k = state.asked; if (!k) return;
      const v = k === "business_type" ? cleanBiz(text) : k === "city" ? city(text) : k === "need" ? need(text) : k === "budget" ? (money(text) || text.trim().slice(0, 60)) : text.trim().slice(0, 60);
      state.col[k] = v;
      const extra = k === "need" ? { interest_level: "medium" } : k === "timeline" ? { interest_level: "high" } : {};
      tool("update_lead", { [k]: v, ...extra });
    };
    if (HUMAN.test(text)) { out.text = say("transfer"); tool("update_lead", { interest_level: "high", notes: "Asked to speak with a person" }); tool("transfer_call", {}); }
    else if (IS_AI.test(text)) out.text = say("is_ai");
    else if (state.stage === "await_callback_time" || state.stage === "await_demo_time") {
      const when = parseWhen(text); const kind = state.stage === "await_demo_time" ? "demo" : "callback";
      if (when || /\d/.test(text)) {
        const label = when ? fmtWhen(when) : text.trim();
        tool("schedule_callback", { type: kind, when_text: text.trim().slice(0, 60), when_iso: when ? when.toISOString() : null });
        if (kind === "demo") { tool("update_lead", { interest_level: "high" }); out.text = say("confirm_demo", { when: label }); tool("end_call", { outcome: "qualified" }); }
        else { out.text = say("confirm_callback", { when: label }); tool("end_call", { outcome: "callback" }); }
        state.stage = "done";
      } else out.text = say(kind === "demo" ? "ask_demo_time" : "ask_callback_time");
    } else if (state.stage === "greeting") {
      if (NOT_INT.test(text)) { out.text = say("not_interested"); tool("end_call", { outcome: "not_interested" }); state.stage = "done"; }
      else if (BUSY.test(text)) { out.text = say("ask_callback_time"); state.stage = "await_callback_time"; }
      else { state.stage = "qualifying"; out.text = next(); }
    } else if (state.stage === "qualifying") {
      if (NOT_INT.test(text) && state.asked !== "need") { out.text = say("not_interested"); tool("update_lead", { interest_level: "low" }); tool("end_call", { outcome: "not_interested" }); state.stage = "done"; }
      else if (onlyLangRequest(text) && state.asked) out.text = say(QP[state.asked]);
      else { let pre = ""; if (PRICE.test(text)) pre = say("price") + " "; else store(); out.text = pre + next(); }
    } else if (state.stage === "proposed") {
      if (NOT_INT.test(text) || /\b(no|nahi|ledu|illa)\b|नहीं|లేదు|ಇಲ್ಲ/i.test(text)) { out.text = say("ask_callback_time"); tool("update_lead", { interest_level: "medium" }); state.stage = "await_callback_time"; }
      else if (parseWhen(text)) { state.stage = "await_demo_time"; state.n--; return mockAgent(state, text, lang, ctx); }
      else { out.text = say("ask_demo_time"); state.stage = "await_demo_time"; }
    } else out.text = say("ack");
    return out;
  }

  // ------------------------------------------------------------------ store
  let S;
  function freshState() {
    const seed = clone(D.seed || {});
    return { agents: seed.agents || [], leads: seed.leads || [], campaigns: seed.campaigns || [], campaign_leads: seed.campaign_leads || [],
      calls: seed.calls || [], tasks: seed.tasks || [], dnd: seed.dnd || [], audit: seed.audit || [], seq: seed.seq || {} };
  }
  function load() {
    try { const raw = localStorage.getItem(STORE_KEY); if (raw) { S = JSON.parse(raw); return; } } catch (e) { /* storage unavailable */ }
    S = freshState();
  }
  let saveTimer = null;
  function save() { clearTimeout(saveTimer); saveTimer = setTimeout(() => { try { localStorage.setItem(STORE_KEY, JSON.stringify(S)); } catch (e) { /* ignore */ } }, 300); }
  function nextId(table) { const max = Math.max(0, ...S[table].map((r) => r.id || 0)); return max + 1; }
  const byId = (table, id) => S[table].find((r) => r.id === +id);
  function audit(action, entity = "", detail = "") { S.audit.unshift({ id: nextId("audit"), ts: nowIso(), actor: "system", action, entity, detail }); S.audit = S.audit.slice(0, 300); }
  const normPhone = (p) => { let d = (p || "").replace(/\D/g, ""); if (d.length === 10) d = "91" + d; if (d.length === 11 && d[0] === "0") d = "91" + d.slice(1); return d.length >= 11 && d.length <= 15 ? "+" + d : ""; };
  const onDnd = (phone) => S.dnd.some((d) => d.phone === normPhone(phone));
  function addDnd(phone, reason) {
    const p = normPhone(phone); if (!p) return;
    if (!onDnd(p)) S.dnd.unshift({ id: nextId("dnd"), phone: p, reason, created_at: nowIso() });
    const l = S.leads.find((x) => x.phone === p); if (l) { l.dnd = true; l.status = "dnd"; }
    audit("dnd_added", "phone:" + p, reason);
  }

  // ------------------------------------------------------------------ events
  const listeners = new Set();
  function publish(ev) { listeners.forEach((fn) => { try { fn(ev); } catch (e) { console.error(e); } }); }

  // ------------------------------------------------------------------ call session (text mode)
  const ACTIVE = new Map();
  class Session {
    constructor(call, agent, lead, transport) {
      this.call = call; this.agent = agent; this.lead = lead; this.t = transport;
      const start = lead && lead.preferred_language && agent.languages.includes(lead.preferred_language) ? lead.preferred_language : agent.default_language;
      this.tracker = new LanguageTracker(start, agent.languages);
      this.transcript = []; this.collected = {}; this.scheduled = []; this.outcome = ""; this.ended = false; this.userTurns = 0;
      this.state = { stage: "greeting", asked: null, col: {}, n: 0 }; this.t0 = Date.now();
    }
    get lang() { return this.tracker.current; }
    emit(ev) { ev = { ...ev, call_id: this.call.id }; publish(ev); this.t.event && this.t.event(ev); }
    stamp() { return Math.round((Date.now() - this.t0) / 100) / 10; }
    async start() {
      ACTIVE.set(this.call.id, this);
      this.call.status = "in_progress"; this.call.answered_at = nowIso();
      this.emit({ type: "call_started", language: this.lang });
      const custom = (this.agent.opening_lines || {})[this.lang];
      const name = this.lead ? this.lead.name : "";
      let text = custom ? custom.replace("{name}", name.split(" ")[0] || "").replace("{persona}", this.agent.persona_name).replace("{company}", this.agent.company_name)
        : defaultOpening(this.lang, this.agent.persona_name, this.agent.company_name, name);
      if (!/\bAI\b|artificial|virtual assistant/i.test(text)) text = defaultOpening(this.lang, this.agent.persona_name, this.agent.company_name, name);
      this.agentSay(text);
    }
    agentSay(text) {
      this.transcript.push({ role: "agent", text, lang: this.lang, t: this.stamp() });
      this.emit({ type: "transcript", role: "agent", text, lang: this.lang });
      this.t.agentSaid && this.t.agentSaid(text, this.lang);
    }
    async userSaid(text) {
      text = (text || "").trim(); if (!text || this.ended) return;
      this.userTurns++;
      const d = this.tracker.update(text);
      const ul = d.switched ? d.lang : (scriptLang(text) || this.lang);
      this.transcript.push({ role: "user", text, lang: ul, t: this.stamp() });
      this.emit({ type: "transcript", role: "user", text, lang: ul });
      if (d.switched) {
        this.transcript.push({ role: "system", text: "Language switched to " + LANGS[d.lang].name + " (" + d.reason + ")", lang: d.lang, t: this.stamp() });
        this.emit({ type: "language_switch", lang: d.lang, reason: d.reason });
      }
      await sleep(this.t.thinkMs || 350);
      if (this.ended) return;
      if (this.userTurns === 1 && VOICEMAIL.test(text)) { this.outcome = "voicemail"; this.agentSay(phrase("voicemail", this.lang, { persona: this.agent.persona_name, company: this.agent.company_name })); return this.endSoon("voicemail"); }
      if (OPT_OUT.test(text)) { this.outcome = "dnd_request"; if (this.lead) addDnd(this.lead.phone, "asked not to be called (detected on call)"); this.agentSay(phrase("opt_out", this.lang)); return this.endSoon("opt_out"); }
      const r = mockAgent(this.state, text, this.lang, { company: this.agent.company_name, persona: this.agent.persona_name });
      if (r.text) this.agentSay(r.text);
      let end = false;
      for (const tc of r.tools) {
        this.emit({ type: "tool", name: tc.name, arguments: tc.arguments });
        const a = tc.arguments;
        if (tc.name === "update_lead") { Object.assign(this.collected, Object.fromEntries(Object.entries(a).filter(([, v]) => v))); this.emit({ type: "lead_update", collected: this.collected }); }
        else if (tc.name === "schedule_callback") { this.scheduled.push({ type: a.type, when: a.when_iso, when_text: a.when_text }); this.outcome = a.type === "demo" ? "qualified" : "callback"; }
        else if (tc.name === "transfer_call") { this.outcome = "transferred"; end = true; }
        else if (tc.name === "end_call") { if (!["qualified", "dnd_request", "transferred"].includes(this.outcome)) this.outcome = a.outcome; end = true; }
      }
      if (end) this.endSoon(this.outcome === "transferred" ? "transfer_requested" : "agent_ended");
    }
    endSoon(reason) { setTimeout(() => this.end(reason), this.t.endDelayMs ?? 1500); }
    end(reason = "completed") {
      if (this.ended) return; this.ended = true; ACTIVE.delete(this.call.id);
      if (!this.outcome) this.outcome = this.userTurns === 0 ? "no_answer" : Object.keys(this.collected).length ? "interested" : "not_interested";
      this.emit({ type: "call_ended", reason, outcome: this.outcome });
      this.t.hangup && this.t.hangup();
      finalize(this.call, this.transcript, this.collected, this.outcome, reason, this.tracker.history, this.scheduled);
    }
    snapshot() {
      return { call_id: this.call.id, language: this.lang, transcript: this.transcript.slice(-30), collected: this.collected,
        lead_name: this.lead ? this.lead.name : "", agent: this.agent.name, elapsed_s: Math.round((Date.now() - this.t0) / 1000), channel: this.t.kind };
    }
  }

  // ------------------------------------------------------------------ analysis (port of analysis.py heuristics)
  const STATUS = { qualified: "qualified", interested: "interested", transferred: "interested", callback: "callback", not_interested: "not_interested",
    dnd_request: "dnd", wrong_number: "lost", voicemail: "contacted", no_answer: "contacted", failed: "contacted" };
  const RANK = { new: 0, contacted: 1, callback: 2, interested: 3, qualified: 4, won: 5 };
  const BASE = { qualified: 85, transferred: 80, interested: 65, callback: 45, not_interested: 8 };
  function analyse(outcome, col) {
    let score = BASE[outcome] ?? (["voicemail", "no_answer", "dnd_request", "wrong_number", "failed"].includes(outcome) ? 0 : 20);
    score += { high: 10, medium: 4, low: -5 }[col.interest_level] || 0;
    score += 3 * ["budget", "timeline", "need", "city", "business_type"].filter((k) => col[k]).length;
    score = Math.max(0, Math.min(100, score));
    const labels = [["business_type", "Business"], ["city", "City"], ["need", "Need"], ["budget", "Budget"], ["timeline", "Timeline"]];
    const facts = labels.filter(([k]) => col[k]).map(([k, l]) => l + ": " + String(col[k]).replace(/[ .।]+$/, "")).join("; ");
    const o = { qualified: "Qualified and booked a demo.", callback: "Asked for a callback.", not_interested: "Not interested at this time.",
      dnd_request: "Asked not to be called again.", voicemail: "Reached voicemail / carrier message.", transferred: "Asked to speak with a person; transferred.",
      interested: "Showed interest.", no_answer: "No answer." }[outcome] || "Call completed.";
    const next = { qualified: "Prepare and run the booked demo.", callback: "Call back at the scheduled time.", transferred: "Follow up on the live conversation.",
      interested: "Send details on WhatsApp and follow up.", voicemail: "Retry later.", no_answer: "Retry later." }[outcome] || "No action.";
    return { summary: o + (facts ? " " + facts + "." : ""), score, next_step: next,
      sentiment: score >= 60 ? "positive" : ["not_interested", "dnd_request"].includes(outcome) ? "negative" : "neutral" };
  }
  function finalize(call, transcript, col, outcome, reason, langs, scheduled) {
    const a = analyse(outcome, col);
    call.ended_at = nowIso();
    const start = call.answered_at || call.started_at;
    call.duration_s = start ? Math.max(0, Math.round((Date.parse(call.ended_at) - Date.parse(start)) / 1000)) : 0;
    Object.assign(call, { transcript, summary: a.summary, outcome, sentiment: a.sentiment, score: a.score, extracted: { ...col, next_step: a.next_step },
      end_reason: reason, languages_used: langs, final_language: langs[langs.length - 1] || "", cost_estimate_inr: +(call.duration_s / 60 * 2.5).toFixed(2) });
    if (!["failed", "no_answer"].includes(call.status)) call.status = "completed";
    const lead = call.lead_id && byId("leads", call.lead_id);
    if (lead) {
      ["name", "company", "city", "business_type", "email"].forEach((f) => { if (col[f] && !lead[f]) lead[f] = col[f]; });
      lead.custom_fields = { ...(lead.custom_fields || {}) };
      ["need", "budget", "timeline", "interest_level"].forEach((k) => { if (col[k]) lead.custom_fields[k] = col[k]; });
      lead.score = a.score; lead.last_summary = a.summary; lead.last_called_at = nowIso(); lead.updated_at = nowIso();
      if (call.final_language) lead.preferred_language = call.final_language;
      const ns = STATUS[outcome];
      if (ns && lead.status !== "won") { if (["not_interested", "dnd", "lost"].includes(ns)) lead.status = ns; else if ((RANK[ns] || 0) >= (RANK[lead.status] || 0)) lead.status = ns; }
      for (const s of scheduled) S.tasks.push({ id: nextId("tasks"), lead_id: lead.id, call_id: call.id, type: s.type || "callback", done: false, assignee: "", created_at: nowIso(),
        title: (s.type === "demo" ? "Demo with " : "Call back ") + (lead.name || lead.phone) + (s.when_text ? " (" + s.when_text + ")" : ""),
        due_at: s.when || new Date(Date.now() + 864e5).toISOString() });
      if (["interested", "transferred"].includes(outcome) && !scheduled.length) S.tasks.push({ id: nextId("tasks"), lead_id: lead.id, call_id: call.id, type: "follow_up", done: false,
        assignee: "", created_at: nowIso(), title: "Follow up with " + (lead.name || lead.phone), due_at: new Date(Date.now() + 4 * 36e5).toISOString() });
    }
    save();
    publish({ type: "call_completed", call: { id: call.id, lead_id: call.lead_id, outcome, score: a.score, summary: a.summary, languages_used: langs } });
  }

  // ------------------------------------------------------------------ dialer + simulated customers
  function newCall(lead_id, agent_id, campaign_id, channel, provider, direction = "outbound") {
    const c = { id: nextId("calls"), lead_id, agent_id, campaign_id, channel, provider, direction, provider_call_id: "", status: "queued",
      started_at: nowIso(), answered_at: null, ended_at: null, duration_s: 0, languages_used: [], final_language: "", transcript: [], summary: "",
      outcome: "", sentiment: "", score: 0, extracted: {}, latency_avg_ms: 0, latency_p95_ms: 0, recording_url: "", end_reason: "", cost_estimate_inr: 0 };
    S.calls.unshift(c); save(); return c;
  }
  function customerTransport(persona) {
    const lines = persona.lines.slice();
    let timer = null; const tr = { kind: "DemoTransport", thinkMs: 600 + Math.random() * 500, endDelayMs: 2200, session: null };
    tr.agentSaid = (text) => {
      clearTimeout(timer);
      timer = setTimeout(() => {
        const s = tr.session; if (!s || s.ended) return;
        if (!lines.length) { setTimeout(() => s.end("customer_hung_up"), 1000); return; }
        s.userSaid(lines.shift());
      }, Math.min(6000, text.length * 35) + 900 + Math.random() * 900);
    };
    return tr;
  }
  async function placeDemoCall(call, persona) {
    call.status = "ringing"; call.provider_call_id = "demo-" + call.id;
    publish({ type: "call_dialing", call_id: call.id, lead_id: call.lead_id, campaign_id: call.campaign_id });
    await sleep(1500 + Math.random() * 2000);
    if (!persona && Math.random() < 0.15) { call.status = "no_answer"; finalize(call, [], {}, "no_answer", "no_answer", [], []); return; }
    persona = persona || D.personas[Math.floor(Math.random() * D.personas.length)];
    const tr = customerTransport(persona);
    const s = new Session(call, byId("agents", call.agent_id), call.lead_id ? byId("leads", call.lead_id) : null, tr);
    tr.session = s; await s.start();
  }
  function canCall(lead, camp, attempts) {
    if (!lead.phone) return [false, "no phone number"];
    if (lead.dnd || onDnd(lead.phone)) return [false, "on do-not-call list"];
    if (camp) { if (camp.require_consent && !lead.consent) return [false, "no recorded consent"]; if (attempts >= camp.max_attempts) return [false, "max attempts reached"]; }
    return [true, ""];
  }
  function windowOpen(c) {
    const d = new Date(); const wd = (d.getDay() + 6) % 7;
    if (c.days && c.days.length && !c.days.includes(wd)) return false;
    const hm = d.toTimeString().slice(0, 5); return hm >= c.window_start && hm < c.window_end;
  }
  const isActive = (c) => ["queued", "ringing", "in_progress"].includes(c.status);
  function dialerTick() {
    for (const cl of S.campaign_leads.filter((x) => x.state === "calling")) {
      const last = S.calls.find((c) => c.campaign_id === cl.campaign_id && c.lead_id === cl.lead_id);
      if (!last || isActive(last) || (last.status === "completed" && !last.outcome)) continue;
      const camp = byId("campaigns", cl.campaign_id); cl.last_outcome = last.outcome || last.status;
      if ((["no_answer", "voicemail", "failed", ""].includes(last.outcome) || ["no_answer", "failed"].includes(last.status)) && cl.attempts < camp.max_attempts) {
        cl.state = "retry"; cl.next_attempt_at = new Date(Date.now() + camp.retry_minutes * 6e4).toISOString();
      } else cl.state = "done";
    }
    for (const camp of S.campaigns.filter((c) => c.status === "running")) {
      const active = S.calls.filter((c) => c.campaign_id === camp.id && isActive(c)).length;
      let slots = Math.max(0, camp.max_concurrent - active);
      const now = Date.now();
      for (const cl of S.campaign_leads.filter((x) => x.campaign_id === camp.id && ["pending", "retry"].includes(x.state) && (!x.next_attempt_at || Date.parse(x.next_attempt_at) <= now))) {
        if (!slots) break;
        const lead = byId("leads", cl.lead_id); if (!lead) { cl.state = "skipped"; continue; }
        const [ok, why] = canCall(lead, camp, cl.attempts);
        if (!ok) { cl.state = "skipped"; cl.skip_reason = why; audit("call_skipped", "lead:" + lead.id, why); continue; }
        cl.state = "calling"; cl.attempts++; lead.attempts = (lead.attempts || 0) + 1; slots--;
        placeDemoCall(newCall(lead.id, camp.agent_id, camp.id, "demo", "demo"));
      }
      const remaining = S.campaign_leads.filter((x) => x.campaign_id === camp.id && ["pending", "retry", "calling"].includes(x.state)).length;
      if (!remaining && !S.calls.some((c) => c.campaign_id === camp.id && isActive(c))) { camp.status = "completed"; publish({ type: "campaign_completed", campaign_id: camp.id }); }
    }
    save();
  }

  // ------------------------------------------------------------------ API routes
  function campaignStats(camp) {
    const states = {}; S.campaign_leads.filter((x) => x.campaign_id === camp.id).forEach((x) => (states[x.state] = (states[x.state] || 0) + 1));
    const calls = S.calls.filter((c) => c.campaign_id === camp.id); const conn = calls.filter((c) => c.answered_at);
    const oc = {}; calls.forEach((c) => c.outcome && (oc[c.outcome] = (oc[c.outcome] || 0) + 1));
    const sum = (ks) => ks.reduce((a, k) => a + (oc[k] || 0), 0);
    return { leads_total: Object.values(states).reduce((a, b) => a + b, 0), states,
      funnel: { dialed: calls.length, connected: conn.length, conversations: conn.filter((c) => c.duration_s >= 20 && c.outcome !== "voicemail").length,
        interested: sum(["interested", "qualified", "callback", "transferred"]), qualified: sum(["qualified", "transferred"]) },
      outcomes: oc, active_calls: calls.filter(isActive).length, minutes: +(calls.reduce((a, c) => a + c.duration_s, 0) / 60).toFixed(1),
      cost_inr: +calls.reduce((a, c) => a + (c.cost_estimate_inr || 0), 0).toFixed(2), window_open: windowOpen(camp) };
  }
  const noTranscript = (c) => { const { transcript, ...rest } = c; return rest; };
  const leadName = (id) => { const l = byId("leads", id); return l ? (l.name || l.phone) : "Deleted lead"; };
  const err = (status, detail) => { const e = new Error(detail); e.status = status; throw e; };

  const routes = [
    ["GET", /^\/api\/health$/, () => ({ ok: true, app: "NestWeb CRM", demo_browser: true, demo_mode: true, voice_ready: false, auth: false, timezone: "Asia/Kolkata",
      providers: { stt: "not connected (browser demo)", tts: "browser demo", llm: "built-in demo agent", telephony: "simulated customers" } })],
    ["GET", /^\/api\/analytics\/overview$/, () => {
      const since = Date.now() - 30 * 864e5; const calls = S.calls.filter((c) => Date.parse(c.started_at) >= since && c.direction === "outbound");
      const conn = calls.filter((c) => c.answered_at); const oc = {}; calls.forEach((c) => c.outcome && (oc[c.outcome] = (oc[c.outcome] || 0) + 1));
      const langs = {}; conn.forEach((c) => { const l = (c.languages_used || []).slice(-1)[0]; if (l) langs[l] = (langs[l] || 0) + 1; });
      const byDay = {}; calls.forEach((c) => { const k = c.started_at.slice(0, 10); const d = byDay[k] || (byDay[k] = { date: k, dialed: 0, connected: 0, qualified: 0 });
        d.dialed++; if (c.answered_at) d.connected++; if (["qualified", "transferred"].includes(c.outcome)) d.qualified++; });
      return { calls: calls.length, connected: conn.length, connect_rate: calls.length ? +(conn.length / calls.length * 100).toFixed(1) : 0,
        qualified: (oc.qualified || 0) + (oc.transferred || 0), interested: ["interested", "qualified", "callback", "transferred"].reduce((a, k) => a + (oc[k] || 0), 0),
        avg_duration_s: conn.length ? Math.round(conn.reduce((a, c) => a + c.duration_s, 0) / conn.length) : 0, avg_latency_ms: 0,
        minutes: +(calls.reduce((a, c) => a + c.duration_s, 0) / 60).toFixed(1), cost_inr: +calls.reduce((a, c) => a + (c.cost_estimate_inr || 0), 0).toFixed(2),
        outcomes: oc, languages: langs, language_switch_calls: conn.filter((c) => new Set(c.languages_used || []).size > 1).length,
        by_day: Object.values(byDay).sort((a, b) => a.date.localeCompare(b.date)), open_tasks: S.tasks.filter((t) => !t.done).length, live_calls: ACTIVE.size };
    }],
    ["GET", /^\/api\/analytics\/results$/, () => {
      const since = Date.now() - 30 * 864e5;
      const bucketOf = (o, ex) => { const lv = String((ex || {}).interest_level || "").toLowerCase();
        if (o === "callback") return "callback";
        if (o === "qualified" || o === "transferred" || (o === "interested" && lv === "high")) return "interested";
        if (o === "interested") return "maybe";
        if (["not_interested", "dnd_request", "wrong_number"].includes(o)) return "not_interested";
        if (["no_answer", "voicemail", "failed", "busy"].includes(o)) return "unreached";
        return ""; };
      const calls = S.calls.filter((c) => Date.parse(c.started_at) >= since && (c.direction === "outbound" || c.direction === "web") && c.lead_id && c.outcome)
        .sort((a, b) => b.started_at.localeCompare(a.started_at) || b.id - a.id);
      const latest = new Map(), attempts = {};
      calls.forEach((c) => { attempts[c.lead_id] = (attempts[c.lead_id] || 0) + 1; if (!latest.has(c.lead_id)) latest.set(c.lead_id, c); });
      const open = S.tasks.filter((t) => !t.done && t.lead_id).sort((a, b) => (a.due_at || "").localeCompare(b.due_at || ""));
      const B = {}; ["callback", "interested", "maybe", "not_interested", "unreached"].forEach((k) => (B[k] = { count: 0, languages: {}, items: [] }));
      latest.forEach((c, lid) => {
        const lead = byId("leads", lid), b = bucketOf(c.outcome, c.extracted); if (!lead || !b) return;
        const ex = c.extracted || {}; const lang = c.final_language || (c.languages_used || []).slice(-1)[0] || lead.preferred_language || "";
        const t = open.find((x) => x.lead_id === lid);
        B[b].count++; if (lang) B[b].languages[lang] = (B[b].languages[lang] || 0) + 1;
        B[b].items.push({ lead_id: lid, name: lead.name || lead.phone, phone: lead.phone, company: lead.company, city: ex.city || lead.city || "", lead_status: lead.status,
          call_id: c.id, outcome: c.outcome, score: c.score || 0, summary: c.summary || "", next_step: ex.next_step || "", interest_level: ex.interest_level || "",
          language: lang, languages_used: c.languages_used || [], when: c.started_at, duration_s: c.duration_s || 0, attempts: attempts[lid],
          task: t ? { id: t.id, title: t.title, type: t.type, due_at: t.due_at || null } : null });
      });
      Object.entries(B).forEach(([k, v]) => {
        if (k === "callback") v.items.sort((a, b) => ((a.task || {}).due_at || "9999").localeCompare((b.task || {}).due_at || "9999") || b.score - a.score);
        else if (k === "interested" || k === "maybe") v.items.sort((a, b) => b.score - a.score || b.when.localeCompare(a.when));
        else v.items.sort((a, b) => b.when.localeCompare(a.when));
      });
      const reached = ["callback", "interested", "maybe", "not_interested"].reduce((a, k) => a + B[k].count, 0);
      return { days: 30, people: reached + B.unreached.count, reached, buckets: B };
    }],
    ["GET", /^\/api\/leads$/, (m, b, q) => {
      let r = S.leads.slice().sort((a, b) => (b.updated_at || "").localeCompare(a.updated_at || ""));
      if (q.get("status")) r = r.filter((l) => l.status === q.get("status"));
      const s = (q.get("q") || "").toLowerCase(); if (s) r = r.filter((l) => [l.name, l.phone, l.company, l.city].join(" ").toLowerCase().includes(s));
      return r;
    }],
    ["POST", /^\/api\/leads$/, (m, b) => createLead(b)],
    ["POST", /^\/api\/leads\/import$/, (m, b) => {
      const lines = String(b.csv || "").trim().split(/\r?\n/); const head = (lines.shift() || "").split(",").map((h) => h.trim().toLowerCase());
      let created = 0; const skipped = [];
      lines.forEach((line, i) => {
        const cells = line.split(","); const row = Object.fromEntries(head.map((h, j) => [h, (cells[j] || "").trim()]));
        const phone = normPhone(row.phone); if (!phone) return skipped.push({ row: i + 2, reason: "invalid phone" });
        if (S.leads.some((l) => l.phone === phone)) return skipped.push({ row: i + 2, reason: "duplicate" });
        const consent = ["1", "yes", "true", "y"].includes((row.consent || "").toLowerCase());
        createLead({ name: row.name || "", phone, email: row.email || "", company: row.company || "", city: row.city || "", business_type: row.business_type || "",
          preferred_language: (row.preferred_language || "").slice(0, 2).toLowerCase(), source: row.source || "csv import", consent, consent_source: row.consent_source || "",
          tags: (row.tags || "").split(";").filter(Boolean) });
        created++;
      });
      audit("leads_imported", "", "created=" + created); save(); return { created, skipped };
    }],
    ["GET", /^\/api\/leads\/(\d+)$/, (m) => {
      const l = byId("leads", m[1]); if (!l) err(404, "Not found");
      return { ...l, calls: S.calls.filter((c) => c.lead_id === l.id).map(noTranscript), tasks: S.tasks.filter((t) => t.lead_id === l.id).sort((a, b) => b.id - a.id) };
    }],
    ["PATCH", /^\/api\/leads\/(\d+)$/, (m, b) => {
      const l = byId("leads", m[1]); if (!l) err(404, "Not found");
      if (b.consent && !l.consent) l.consent_at = nowIso(); Object.assign(l, b); l.updated_at = nowIso();
      if (b.status === "dnd") addDnd(l.phone, "marked DND in CRM"); save(); return l;
    }],
    ["DELETE", /^\/api\/leads\/(\d+)$/, (m) => { const id = +m[1]; S.leads = S.leads.filter((l) => l.id !== id);
      S.campaign_leads = S.campaign_leads.filter((x) => x.lead_id !== id); S.tasks = S.tasks.filter((t) => t.lead_id !== id);
      S.calls.forEach((c) => { if (c.lead_id === id) c.lead_id = null; }); audit("lead_deleted", "lead:" + id); save(); return { ok: true }; }],
    ["POST", /^\/api\/leads\/(\d+)\/call$/, (m, b) => {
      const l = byId("leads", m[1]); if (!l) err(404, "Not found"); const [ok, why] = canCall(l, null, 0); if (!ok) err(400, "Cannot call: " + why);
      const c = newCall(l.id, +b.agent_id, null, "demo", "demo"); placeDemoCall(c); audit("manual_call", "lead:" + l.id); return { call_id: c.id };
    }],
    ["GET", /^\/api\/pipeline$/, () => (D.statuses || []).map((s) => ({ status: s, count: S.leads.filter((l) => l.status === s).length }))],
    ["GET", /^\/api\/tasks$/, () => S.tasks.slice().sort((a, b) => (a.done - b.done) || (a.due_at || "").localeCompare(b.due_at || "")).map((t) => ({ ...t, lead_name: t.lead_id ? leadName(t.lead_id) : "" }))],
    ["POST", /^\/api\/tasks$/, (m, b) => { const t = { id: nextId("tasks"), done: false, type: "follow_up", created_at: nowIso(), ...b }; S.tasks.push(t); save(); return t; }],
    ["PATCH", /^\/api\/tasks\/(\d+)$/, (m, b, q) => { const t = byId("tasks", m[1]); if (!t) err(404, "Not found"); t.done = q.get("done") !== "false"; save(); return t; }],
    ["GET", /^\/api\/dnd$/, () => S.dnd],
    ["POST", /^\/api\/dnd$/, (m, b) => { addDnd(b.phone, b.reason || "manual"); save(); return { ok: true }; }],
    ["DELETE", /^\/api\/dnd\/(\d+)$/, (m) => { const e = byId("dnd", m[1]); if (e) audit("dnd_removed", "phone:" + e.phone); S.dnd = S.dnd.filter((d) => d.id !== +m[1]); save(); return { ok: true }; }],
    ["GET", /^\/api\/audit$/, () => S.audit.slice(0, 200)],
    ["GET", /^\/api\/agents$/, () => S.agents],
    ["GET", /^\/api\/agents\/(\d+)$/, (m) => { const a = byId("agents", m[1]); if (!a) err(404, "Not found");
      return { ...a, default_openings: Object.fromEntries(Object.keys(LANGS).map((l) => [l, defaultOpening(l, a.persona_name, a.company_name, "{name}")])) }; }],
    ["POST", /^\/api\/agents$/, (m, b) => { validateAgent(b); const a = { id: nextId("agents"), created_at: nowIso(), ...b }; S.agents.push(a); save(); return a; }],
    ["PUT", /^\/api\/agents\/(\d+)$/, (m, b) => { validateAgent(b); const a = byId("agents", m[1]); if (!a) err(404, "Not found"); Object.assign(a, b); save(); return a; }],
    ["DELETE", /^\/api\/agents\/(\d+)$/, (m) => { S.agents = S.agents.filter((a) => a.id !== +m[1]); save(); return { ok: true }; }],
    ["GET", /^\/api\/languages$/, () => Object.fromEntries(Object.entries(LANGS).map(([k, v]) => [k, { name: v.name, native: v.native, azure_locale: v.azure_locale, voices: v.voices }]))],
    ["GET", /^\/api\/campaigns$/, () => S.campaigns.slice().sort((a, b) => b.id - a.id).map((c) => ({ ...c, agent_name: (byId("agents", c.agent_id) || {}).name || "", stats: campaignStats(c) }))],
    ["POST", /^\/api\/campaigns$/, (m, b) => {
      const { lead_ids = [], lead_status_filter = [], ...rest } = b;
      const c = { id: nextId("campaigns"), status: "draft", created_at: nowIso(), started_at: null, ...rest }; S.campaigns.push(c);
      attach(c, lead_ids, lead_status_filter); audit("campaign_created", "campaign:" + c.id, c.name); save(); return { ...c, stats: campaignStats(c) };
    }],
    ["GET", /^\/api\/campaigns\/(\d+)$/, (m) => { const c = byId("campaigns", m[1]); if (!c) err(404, "Not found");
      const leads = S.campaign_leads.filter((x) => x.campaign_id === c.id).map((x) => { const l = byId("leads", x.lead_id) || {}; return { ...x, lead: { id: l.id, name: l.name, phone: l.phone, status: l.status, score: l.score, consent: l.consent } }; });
      return { ...c, stats: campaignStats(c), leads }; }],
    ["POST", /^\/api\/campaigns\/(\d+)\/leads$/, (m, b) => { const c = byId("campaigns", m[1]); return { added: attach(c, b.lead_ids || [], b.lead_status_filter || []) }; }],
    ["POST", /^\/api\/campaigns\/(\d+)\/(start|pause|reset)$/, (m) => {
      const c = byId("campaigns", m[1]); if (!c) err(404, "Not found");
      if (m[2] === "start") { c.status = "running"; c.started_at = c.started_at || nowIso(); setTimeout(dialerTick, 50); }
      else if (m[2] === "pause") c.status = "paused";
      else { S.campaign_leads.filter((x) => x.campaign_id === c.id && x.state === "skipped").forEach((x) => { x.state = "pending"; x.skip_reason = ""; }); if (c.status === "completed") c.status = "paused"; }
      audit("campaign_" + m[2], "campaign:" + c.id); save(); return { ...c, stats: campaignStats(c) };
    }],
    ["DELETE", /^\/api\/campaigns\/(\d+)$/, (m) => { S.campaigns = S.campaigns.filter((c) => c.id !== +m[1]); S.campaign_leads = S.campaign_leads.filter((x) => x.campaign_id !== +m[1]); save(); return { ok: true }; }],
    ["GET", /^\/api\/calls$/, (m, b, q) => {
      let r = S.calls.slice(); if (q.get("lead_id")) r = r.filter((c) => c.lead_id === +q.get("lead_id"));
      if (q.get("campaign_id")) r = r.filter((c) => c.campaign_id === +q.get("campaign_id")); if (q.get("outcome")) r = r.filter((c) => c.outcome === q.get("outcome"));
      const withTr = q.get("transcript") === "1";
      return r.sort((a, b) => b.id - a.id).map((c) => ({ ...(withTr ? c : noTranscript(c)), lead_name: c.lead_id ? leadName(c.lead_id) : (c.direction === "test" ? "Test call" : "Deleted lead") }));
    }],
    ["GET", /^\/api\/calls\/(\d+)$/, (m) => { const c = byId("calls", m[1]); if (!c) err(404, "Not found"); const live = ACTIVE.get(c.id); const ag = byId("agents", c.agent_id) || {};
      return { ...c, transcript: live ? live.transcript : c.transcript, live_collected: live ? live.collected : undefined, lead: c.lead_id ? byId("leads", c.lead_id) : null,
        agent_name: ag.name || "", persona: ag.persona_name || "", tasks: S.tasks.filter((t) => t.call_id === c.id).sort((a, b) => (a.due_at || "").localeCompare(b.due_at || "")) }; }],
    ["POST", /^\/api\/calls\/(\d+)\/hangup$/, (m) => { const s = ACTIVE.get(+m[1]); if (!s) err(404, "call not live"); s.end("supervisor_hangup"); return { ok: true }; }],
    ["GET", /^\/api\/live$/, () => [...ACTIVE.values()].map((s) => s.snapshot())],
  ];
  function createLead(b) {
    const phone = normPhone(b.phone); if (!phone) err(400, "Invalid phone number"); if (S.leads.some((l) => l.phone === phone)) err(409, "A lead with this phone already exists");
    const l = { id: nextId("leads"), name: "", email: "", company: "", city: "", business_type: "", preferred_language: "", source: "manual", status: "new", score: 0, tags: [],
      custom_fields: {}, consent: false, consent_source: "", consent_at: null, dnd: false, notes: "", owner: "", attempts: 0, last_called_at: null, last_summary: "",
      created_at: nowIso(), updated_at: nowIso(), ...b, phone };
    if (l.consent) l.consent_at = nowIso(); S.leads.unshift(l); audit("lead_created", "lead:" + phone, l.source); save(); return l;
  }
  function attach(c, ids, statuses) {
    const set = new Set(ids.map(Number)); if (statuses.length) S.leads.filter((l) => statuses.includes(l.status)).forEach((l) => set.add(l.id));
    const existing = new Set(S.campaign_leads.filter((x) => x.campaign_id === c.id).map((x) => x.lead_id)); let added = 0;
    for (const id of set) if (!existing.has(id)) { S.campaign_leads.push({ id: nextId("campaign_leads"), campaign_id: c.id, lead_id: id, state: "pending", attempts: 0, next_attempt_at: null, last_outcome: "", skip_reason: "" }); added++; }
    return added;
  }
  function validateAgent(b) {
    if (!b.languages || !b.languages.length) err(400, "Pick at least one language");
    if (!b.languages.includes(b.default_language)) err(400, "default_language must be one of languages");
    for (const [l, line] of Object.entries(b.opening_lines || {})) if (line.trim() && !/\bAI\b|artificial|virtual assistant|एआई|ఏఐ|ಎಐ/i.test(line)) err(400, "Opening line (" + l + ") must say the caller is an AI assistant");
  }

  async function handle(method, path, body) {
    const u = new URL(path, "http://x"); await sleep(60);
    for (const [m, re, fn] of routes) { if (m !== method) continue; const mm = u.pathname.match(re); if (mm) return clone(fn(mm, body || {}, u.searchParams)); }
    err(404, "No route " + method + " " + u.pathname);
  }

  // simulator: same contract as /ws/simulator
  function openSimulator(agentId, leadId, onEvent) {
    const agent = byId("agents", agentId); const lead = leadId ? byId("leads", leadId) : null;
    const call = newCall(lead ? lead.id : null, agent.id, null, "simulator", "simulator", "test");
    const tr = { kind: "SimulatorTransport", thinkMs: 450, endDelayMs: 1200, event: (ev) => onEvent(ev), hangup: () => onEvent({ type: "hangup" }) };
    tr.agentSaid = (text, lang) => onEvent({ type: "agent_say", text, lang });
    const s = new Session(call, agent, lead, tr); setTimeout(() => s.start(), 50);
    return { send: (text) => s.userSaid(text), hangup: () => s.end("tester_hung_up"), callId: call.id };
  }

  load();
  (function recoverStale() {   // a reload ends every in-browser call: close them so campaigns don't stall
    let n = 0;
    S.calls.forEach((c) => { if (["queued", "ringing", "in_progress"].includes(c.status)) {
      Object.assign(c, { status: "failed", outcome: c.outcome || "failed", end_reason: "page_reloaded", ended_at: c.ended_at || nowIso(),
        summary: c.summary || "Call was interrupted because the page was closed or reloaded." }); n++; } });
    S.campaign_leads.forEach((x) => { if (x.state === "calling") { x.state = "retry"; x.next_attempt_at = null; } });
    if (n) save();
  })();
  setInterval(dialerTick, 3000);
  window.NestWebDemo = { handle, subscribe: (fn) => { listeners.add(fn); return () => listeners.delete(fn); }, openSimulator,
    reset: () => { try { localStorage.removeItem(STORE_KEY); } catch (e) { /* ignore */ } S = freshState(); save(); } };
})();
