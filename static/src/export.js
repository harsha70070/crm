  // ------------------------------------------------------------------ exports: CSV, Excel, PowerPoint, PDF (print)
  // Inlined into app.js by scripts/build_frontend.py. Everything is built in the browser from the same API the
  // pages use, so it works the same against the real server and the in-browser demo.
  const XP = (() => {
    // ---- saving a file: the artifact viewer's downloads capability when present, else a normal browser download
    let dl = null;
    const downloadsNS = () => {
      if (dl) return dl;
      dl = (async () => {
        try {
          if (!window.claude || typeof window.claude.use !== "function") return null;
          return await Promise.race([window.claude.use("downloads"), new Promise((r) => setTimeout(() => r(null), 4000))]);
        } catch (e) { return null; }
      })();
      return dl;
    };
    const MIME = { csv: "text/csv;charset=utf-8", xlsx: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
      pptx: "application/vnd.openxmlformats-officedocument.presentationml.presentation", txt: "text/plain;charset=utf-8" };
    async function save(filename, data) {
      const ext = filename.split(".").pop();
      const ns = await downloadsNS();
      if (ns) {
        try { await ns.save({ filename, data: data instanceof Uint8Array ? data.slice() : data }); return "saved"; } catch (e) {
          if (e && e.code === "declined") return "declined";
          if (e && e.code === "host_unavailable") throw new Error("This app can't save files. Open the page in a browser or on a computer to download.");
          if (e && !["unavailable", "not_granted", "capability_disabled", "capability_removed"].includes(e.code)) throw new Error(e.message || "Couldn't save the file");
        }
      }
      const blob = new Blob([data], { type: MIME[ext] || "application/octet-stream" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a"); a.href = url; a.download = filename; a.rel = "noopener";
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 30000);
      return "saved";
    }

    // ---- tiny ZIP writer (stored, no compression) for .xlsx
    const CRC = (() => { const t = new Uint32Array(256); for (let n = 0; n < 256; n++) { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; t[n] = c >>> 0; } return t; })();
    const crc32 = (u8) => { let c = 0xffffffff; for (let i = 0; i < u8.length; i++) c = CRC[(c ^ u8[i]) & 0xff] ^ (c >>> 8); return (c ^ 0xffffffff) >>> 0; };
    const enc = new TextEncoder();
    function zip(files) {
      const parts = [], central = []; let offset = 0;
      const d = new Date(); const time = (d.getHours() << 11) | (d.getMinutes() << 5) | (d.getSeconds() >> 1);
      const date = ((d.getFullYear() - 1980) << 9) | ((d.getMonth() + 1) << 5) | d.getDate();
      for (const f of files) {
        const name = enc.encode(f.name), data = typeof f.data === "string" ? enc.encode(f.data) : f.data, crc = crc32(data);
        const h = new DataView(new ArrayBuffer(30));
        h.setUint32(0, 0x04034b50, true); h.setUint16(4, 20, true); h.setUint16(6, 0x0800, true); h.setUint16(8, 0, true);
        h.setUint16(10, time, true); h.setUint16(12, date, true); h.setUint32(14, crc, true); h.setUint32(18, data.length, true);
        h.setUint32(22, data.length, true); h.setUint16(26, name.length, true); h.setUint16(28, 0, true);
        parts.push(new Uint8Array(h.buffer), name, data);
        const c = new DataView(new ArrayBuffer(46));
        c.setUint32(0, 0x02014b50, true); c.setUint16(4, 20, true); c.setUint16(6, 20, true); c.setUint16(8, 0x0800, true); c.setUint16(10, 0, true);
        c.setUint16(12, time, true); c.setUint16(14, date, true); c.setUint32(16, crc, true); c.setUint32(20, data.length, true); c.setUint32(24, data.length, true);
        c.setUint16(28, name.length, true); c.setUint32(42, offset, true);
        central.push(new Uint8Array(c.buffer), name);
        offset += 30 + name.length + data.length;
      }
      const cdSize = central.reduce((a, p) => a + p.length, 0);
      const e = new DataView(new ArrayBuffer(22));
      e.setUint32(0, 0x06054b50, true); e.setUint16(8, files.length, true); e.setUint16(10, files.length, true);
      e.setUint32(12, cdSize, true); e.setUint32(16, offset, true);
      const all = [...parts, ...central, new Uint8Array(e.buffer)];
      const out = new Uint8Array(all.reduce((a, p) => a + p.length, 0)); let o = 0; all.forEach((p) => { out.set(p, o); o += p.length; });
      return out;
    }

    // ---- Excel (.xlsx) writer. A cell is a string, number, Date, null, or {v, s} with s: "head" | "title" | "bold" | "wrap"
    const xesc = (s) => String(s).replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f￾￿]/g, "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
    const colName = (i) => { let s = ""; i++; while (i) { const m = (i - 1) % 26; s = String.fromCharCode(65 + m) + s; i = Math.floor((i - 1) / 26); } return s; };
    const STYLE = { head: 1, title: 3, bold: 4, wrap: 2, date: 5, pct: 6 };
    function xlsx(sheets) {
      const used = new Set();
      const safeName = (n) => { let s = String(n).replace(/[\[\]:*?/\\]/g, " ").slice(0, 31).trim() || "Sheet"; let k = s, i = 2; while (used.has(k.toLowerCase())) k = s.slice(0, 28) + " " + i++; used.add(k.toLowerCase()); return k; };
      const names = sheets.map((s) => safeName(s.name));
      const sheetXml = (sh) => {
        const rows = sh.rows || []; const wrap = new Set(sh.wrap || []); const head = sh.headerRow ?? 0;
        let maxC = 0;
        const body = rows.map((row, r) => {
          maxC = Math.max(maxC, row.length);
          return `<row r="${r + 1}">${row.map((cell, c) => {
            if (cell === null || cell === undefined || cell === "") return "";
            const ref = colName(c) + (r + 1);
            let v = cell, s = 0;
            if (cell && typeof cell === "object" && !(cell instanceof Date)) { v = cell.v; s = STYLE[cell.s] || 0; }
            if (!s && r === head && sh.header !== false) s = STYLE.head;
            if (!s && wrap.has(c) && r > head) s = STYLE.wrap;
            if (v instanceof Date) { if (isNaN(v)) return ""; const serial = (v.getTime() - v.getTimezoneOffset() * 60000) / 864e5 + 25569; return `<c r="${ref}" s="${STYLE.date}"><v>${serial}</v></c>`; }
            if (typeof v === "number" && isFinite(v)) return `<c r="${ref}"${s ? ` s="${s}"` : ""}><v>${v}</v></c>`;
            const t = xesc(String(v).slice(0, 32000));
            return `<c r="${ref}" t="inlineStr"${s ? ` s="${s}"` : ""}><is><t xml:space="preserve">${t}</t></is></c>`;
          }).join("")}</row>`;
        }).join("");
        const widths = (sh.widths || []).map((w, i) => `<col min="${i + 1}" max="${i + 1}" width="${w}" customWidth="1"/>`).join("");
        const freeze = sh.header !== false && rows.length > head + 1
          ? `<sheetViews><sheetView workbookViewId="0"><pane ySplit="${head + 1}" topLeftCell="A${head + 2}" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>` : "";
        const filter = sh.header !== false && rows.length > head + 1 && maxC ? `<autoFilter ref="A${head + 1}:${colName(maxC - 1)}${rows.length}"/>` : "";
        return `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">${freeze}<sheetFormatPr defaultRowHeight="15"/>${widths ? `<cols>${widths}</cols>` : ""}<sheetData>${body}</sheetData>${filter}</worksheet>`;
      };
      const files = [
        { name: "[Content_Types].xml", data: `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/><Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>${sheets.map((_, i) => `<Override PartName="/xl/worksheets/sheet${i + 1}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>`).join("")}</Types>` },
        { name: "_rels/.rels", data: `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/></Relationships>` },
        { name: "docProps/core.xml", data: `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"><dc:title>NestWeb CRM export</dc:title><dc:creator>NestWeb CRM</dc:creator><dcterms:created xsi:type="dcterms:W3CDTF">${new Date().toISOString().replace(/\.\d+Z$/, "Z")}</dcterms:created></cp:coreProperties>` },
        { name: "xl/workbook.xml", data: `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><bookViews><workbookView/></bookViews><sheets>${names.map((n, i) => `<sheet name="${xesc(n)}" sheetId="${i + 1}" r:id="rId${i + 1}"/>`).join("")}</sheets></workbook>` },
        { name: "xl/_rels/workbook.xml.rels", data: `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">${sheets.map((_, i) => `<Relationship Id="rId${i + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet${i + 1}.xml"/>`).join("")}<Relationship Id="rId${sheets.length + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>` },
        { name: "xl/styles.xml", data: `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><numFmts count="1"><numFmt numFmtId="164" formatCode="dd mmm yyyy, h:mm AM/PM"/></numFmts><fonts count="4"><font><sz val="11"/><name val="Calibri"/><family val="2"/></font><font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/><family val="2"/></font><font><b/><sz val="16"/><name val="Calibri"/><family val="2"/></font><font><b/><sz val="11"/><name val="Calibri"/><family val="2"/></font></fonts><fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FF4A3AD0"/><bgColor indexed="64"/></patternFill></fill></fills><borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="7"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1" applyAlignment="1"><alignment vertical="center"/></xf><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1"><alignment wrapText="1" vertical="top"/></xf><xf numFmtId="0" fontId="2" fillId="0" borderId="0" xfId="0" applyFont="1"/><xf numFmtId="0" fontId="3" fillId="0" borderId="0" xfId="0" applyFont="1"/><xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1" applyAlignment="1"><alignment horizontal="left" vertical="top"/></xf><xf numFmtId="9" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/></cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>` },
        ...sheets.map((sh, i) => ({ name: `xl/worksheets/sheet${i + 1}.xml`, data: sheetXml(sh) })),
      ];
      return zip(files);
    }

    // ---- CSV (UTF-8 with BOM so Excel shows Indian scripts correctly)
    const pad = (n) => String(n).padStart(2, "0");
    const csvDate = (d) => (d instanceof Date && !isNaN(d) ? `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}` : "");
    function csv(rows) {
      return "﻿" + rows.map((row) => row.map((cell) => {
        let v = cell && typeof cell === "object" && !(cell instanceof Date) ? cell.v : cell;
        if (v instanceof Date) v = csvDate(v);
        v = v === null || v === undefined ? "" : String(v);
        return /[",\r\n]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v;
      }).join(",")).join("\r\n") + "\r\n";
    }

    const stamp = () => { const d = new Date(); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`; };
    return { save, xlsx, csv, stamp, zip };
  })();

  // ---- the data behind every export
  const langName = (l) => (LANG[l] ? LANG[l].name : l || "");
  const outcomeText = (o) => (OUTCOME_HEAD[o] ? OUTCOME_HEAD[o][1] : OUTCOME_LABEL[o] || (o || "").replace(/_/g, " "));
  const D_ = (iso) => { const d = parseDate(iso); return d && !isNaN(d) ? d : null; };
  const PERSON_HEAD = ["Name", "Phone", "Language", "Outcome", "Scheduled for", "AI conclusion", "Next step", "Lead score", "City", "Company", "Last call", "Call length (s)", "Attempts", "Call ID"];
  const PERSON_W = [22, 16, 11, 30, 22, 60, 36, 10, 14, 18, 22, 12, 9, 8];
  const personRow = (it) => [it.name, it.phone, langName(it.language), outcomeText(it.outcome), D_(it.task && it.task.due_at), it.summary, it.next_step,
    it.score, it.city, it.company, D_(it.when), it.duration_s, it.attempts, it.call_id];
  async function gatherAll() {
    const [res, ov, calls, leads, tasks, agents] = await Promise.all([API.get("/api/analytics/results"), API.get("/api/analytics/overview"),
      API.get("/api/calls?limit=2000&transcript=1"), API.get("/api/leads"), API.get("/api/tasks"), API.get("/api/agents").catch(() => [])]);
    return { res, ov, calls, leads, tasks, company: (agents[0] && agents[0].company_name) || "Your company" };
  }
  function summaryRows(d) {
    const { res, ov } = d; const B = res.buckets; const pct = (n) => (res.reached ? n / res.reached : 0);
    const rows = [[{ v: "AI calling results", s: "title" }], [`${d.company} · last ${res.days} days · exported ${new Date().toLocaleString("en-IN")}`], [],
      [{ v: "Where people stand (one row per person, latest call)", s: "bold" }], ["Group", "People", "Share of people reached"]];
    [...BUCKET_ORDER, "unreached"].forEach((k) => rows.push([BUCKETS[k].label, B[k].count, k === "unreached" ? "" : { v: pct(B[k].count), s: "pct" }]));
    rows.push(["People called", res.people], ["Spoke with the agent", res.reached], [],
      [{ v: "Activity", s: "bold" }], ["Metric", "Value"],
      ["Calls made", ov.calls], ["Answered", ov.connected], ["Answer rate", { v: ov.connect_rate / 100, s: "pct" }], ["Interested (incl. callbacks)", ov.interested],
      ["Demos booked or transferred", ov.qualified], ["Switched language mid-call", ov.language_switch_calls], ["Talk minutes", ov.minutes], ["Estimated cost (INR)", ov.cost_inr], [],
      [{ v: "Language customers ended in", s: "bold" }], ["Language", "Calls"]);
    Object.entries(ov.languages || {}).sort((a, b) => b[1] - a[1]).forEach(([l, n]) => rows.push([langName(l), n]));
    return rows;
  }
  function fullWorkbook(d) {
    const sheets = [{ name: "Summary", rows: summaryRows(d), header: false, widths: [36, 16, 22] }];
    [...BUCKET_ORDER, "unreached"].forEach((k) => sheets.push({ name: BUCKETS[k].label, rows: [PERSON_HEAD, ...d.res.buckets[k].items.map(personRow)], widths: PERSON_W, wrap: [5, 6] }));
    const leadById = Object.fromEntries(d.leads.map((l) => [l.id, l]));
    sheets.push({ name: "All calls", widths: [8, 22, 22, 16, 12, 22, 22, 10, 10, 10, 60, 36, 18, 14, 26, 14, 14, 10, 16],
      wrap: [10, 11], rows: [["Call ID", "Started", "Lead", "Phone", "Channel", "Outcome", "Languages", "Length (s)", "Lead score", "Sentiment", "AI conclusion", "Next step",
        "Business", "City", "Need", "Budget", "Timeline", "Interest", "Ended because"],
      ...d.calls.map((c) => { const ex = c.extracted || {}; const l = leadById[c.lead_id];
        return [c.id, D_(c.started_at), c.lead_name, l ? l.phone : "", c.channel, outcomeText(c.outcome || c.status), (c.languages_used || []).map(langName).join(" > "),
          c.duration_s || 0, c.score || 0, c.sentiment || "", c.summary || "", ex.next_step || "", ex.business_type || "", ex.city || "", ex.need || "", ex.budget || "",
          ex.timeline || "", ex.interest_level || "", (c.end_reason || "").replace(/_/g, " ")]; })] });
    const conv = [["Call ID", "Lead", "Turn", "Speaker", "Language", "What was said"]];
    d.calls.forEach((c) => (c.transcript || []).filter((t) => t.role !== "system").forEach((t, i) =>
      conv.push([c.id, c.lead_name, i + 1, t.role === "user" ? "Customer" : "AI agent", langName(t.lang), t.text])));
    sheets.push({ name: "Conversations", rows: conv, widths: [8, 22, 6, 11, 11, 100], wrap: [5] });
    sheets.push({ name: "Leads", widths: [7, 22, 16, 24, 20, 14, 18, 11, 12, 8, 16, 9, 9, 22, 60, 16, 22], wrap: [14],
      rows: [["Lead ID", "Name", "Phone", "Email", "Company", "City", "Business type", "Language", "Status", "Score", "Tags", "Consent", "Do not call", "Last called", "Last summary", "Source", "Created"],
        ...d.leads.map((l) => [l.id, l.name, l.phone, l.email, l.company, l.city, l.business_type, langName(l.preferred_language), STATUS_LABEL[l.status] || l.status, l.score || 0,
          (l.tags || []).join("; "), l.consent ? "yes" : "no", l.dnd ? "yes" : "no", D_(l.last_called_at), l.last_summary || "", l.source || "", D_(l.created_at)])] });
    sheets.push({ name: "Tasks", widths: [7, 50, 12, 22, 22, 8], wrap: [1],
      rows: [["Task ID", "Task", "Type", "Due", "Lead", "Done"], ...d.tasks.map((t) => [t.id, t.title, (t.type || "").replace(/_/g, " "), D_(t.due_at), t.lead_name || "", t.done ? "yes" : "no"])] });
    return XP.xlsx(sheets);
  }

  // ---- PowerPoint sales deck (PptxGenJS, loaded on first use: local copy on the server, CDN in the demo)
  let pptxLib = null;
  function loadPptx() {
    if (window.PptxGenJS) return Promise.resolve(window.PptxGenJS);
    if (pptxLib) return pptxLib;
    const srcs = (API.mode === "server" ? ["/static/vendor/pptxgen.bundle.js"] : ["vendor/pptxgen.bundle.js"]).concat(["https://cdn.jsdelivr.net/npm/pptxgenjs@3.12.0/dist/pptxgen.bundle.js",
      "https://cdnjs.cloudflare.com/ajax/libs/pptxgenjs/3.12.0/pptxgen.bundle.js"]);
    pptxLib = (async () => {
      for (const src of srcs) {
        try { await new Promise((ok, bad) => { const s = document.createElement("script"); s.src = src; s.onload = ok; s.onerror = bad; document.head.appendChild(s); });
          if (window.PptxGenJS) return window.PptxGenJS; } catch (e) { /* try next */ }
      }
      pptxLib = null; throw new Error("Couldn't load the PowerPoint builder. Check your internet connection and try again.");
    })();
    return pptxLib;
  }
  async function salesDeck(d) {
    const PptxGenJS = await loadPptx();
    const p = new PptxGenJS(); p.layout = "LAYOUT_WIDE"; p.author = "NestWeb CRM"; p.company = d.company; p.title = "AI calling results";
    const { res, ov } = d; const B = res.buckets;
    const C = { ink: "1B1E29", muted: "5E6578", line: "E3E6EE", soft: "F4F5F8", brand: "4A3AD0" };
    const TONE = { callback: "C98A00", interested: "128A55", maybe: "4A3AD0", not_interested: "C0352B", unreached: "9AA1B4" };
    const LCOL = { en: "257DE0", hi: "F47230", te: "00A888", kn: "C98A00", ta: "9B3FB0" };
    const F = "Segoe UI";
    const W = 13.333;
    const base = (title, sub) => {
      const s = p.addSlide(); s.background = { color: "FFFFFF" };
      s.addShape(p.ShapeType.rect, { x: 0, y: 0, w: 0.12, h: 7.5, fill: { color: C.brand }, line: { color: C.brand } });
      if (title) s.addText(title, { x: 0.6, y: 0.35, w: W - 1.2, h: 0.7, fontFace: F, fontSize: 28, bold: true, color: C.ink, margin: 0 });
      if (sub) s.addText(sub, { x: 0.6, y: 1.02, w: W - 1.2, h: 0.4, fontFace: F, fontSize: 14, color: C.muted, margin: 0 });
      s.addText(`${d.company} · AI calling results`, { x: 0.6, y: 7.0, w: 8, h: 0.3, fontFace: F, fontSize: 10, color: "9AA1B4", margin: 0 });
      return s;
    };
    const pct = (n) => (res.reached ? Math.round(n / res.reached * 100) : 0);
    const when = (iso) => { const t = D_(iso); return t ? t.toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }) : ""; };

    // 1. title
    let s = p.addSlide(); s.background = { color: C.brand };
    s.addText("AI calling results", { x: 0.8, y: 2.3, w: 11.5, h: 1.1, fontFace: F, fontSize: 48, bold: true, color: "FFFFFF", margin: 0 });
    s.addText(`${d.company} · last ${res.days} days`, { x: 0.8, y: 3.45, w: 11.5, h: 0.6, fontFace: F, fontSize: 22, color: "E4E0FF", margin: 0 });
    s.addText(`${res.people} people called in English, Hindi, Telugu and Kannada · generated ${new Date().toLocaleDateString("en-IN", { day: "numeric", month: "long", year: "numeric" })}`,
      { x: 0.8, y: 4.2, w: 11.5, h: 0.5, fontFace: F, fontSize: 14, color: "C9C2FF", margin: 0 });

    // 2. at a glance
    s = base("At a glance", `What the AI agent did in the last ${res.days} days`);
    const tiles = [[res.people, "People called", `${ov.calls} calls in total`], [res.reached, "Spoke with the agent", `${ov.connect_rate}% answered`],
      [B.interested.count, "Interested", `${ov.qualified} demos booked or transferred`], [B.callback.count, "Asked for a callback", "time saved in your tasks"],
      [ov.language_switch_calls, "Switched language mid-call", "the agent followed automatically"], [ov.minutes, "Talk minutes", `about ₹${Math.round(ov.cost_inr).toLocaleString("en-IN")} estimated`]];
    tiles.forEach(([n, k, sub], i) => {
      const x = 0.6 + (i % 3) * 4.1, y = 1.75 + Math.floor(i / 3) * 2.55;
      s.addShape(p.ShapeType.roundRect, { x, y, w: 3.85, h: 2.3, fill: { color: C.soft }, line: { color: C.line }, rectRadius: 0.12 });
      s.addText(String(n), { x: x + 0.3, y: y + 0.25, w: 3.3, h: 1.0, fontFace: F, fontSize: 44, bold: true, color: C.ink, margin: 0 });
      s.addText(k, { x: x + 0.3, y: y + 1.25, w: 3.3, h: 0.45, fontFace: F, fontSize: 16, bold: true, color: C.ink, margin: 0 });
      s.addText(sub, { x: x + 0.3, y: y + 1.68, w: 3.3, h: 0.4, fontFace: F, fontSize: 12, color: C.muted, margin: 0 });
    });

    // 3. how calls ended
    s = base("How the calls ended", "One row per person, from their latest call");
    const keys = [...BUCKET_ORDER, "unreached"];
    s.addChart(p.ChartType.bar, [{ name: "People", labels: keys.map((k) => BUCKETS[k].label), values: keys.map((k) => B[k].count) }], {
      x: 0.5, y: 1.6, w: 7.2, h: 5.1, barDir: "bar", chartColors: keys.map((k) => TONE[k]), valAxisHidden: true, valGridLine: { style: "none" },
      catAxisLabelFontFace: F, catAxisLabelFontSize: 14, catAxisLabelColor: C.ink, catAxisOrientation: "maxMin", showValue: true, dataLabelFontSize: 14,
      dataLabelColor: C.ink, dataLabelFontFace: F, barGapWidthPct: 45, catAxisLineShow: false });
    keys.forEach((k, i) => {
      const y = 1.75 + i * 0.98;
      s.addShape(p.ShapeType.rect, { x: 8.1, y: y + 0.08, w: 0.08, h: 0.72, fill: { color: TONE[k] }, line: { color: TONE[k] } });
      s.addText([{ text: `${BUCKETS[k].label}  `, options: { bold: true, color: C.ink } }, { text: k === "unreached" ? `${B[k].count}` : `${B[k].count} · ${pct(B[k].count)}%`, options: { color: C.muted } }],
        { x: 8.35, y, w: 4.5, h: 0.4, fontFace: F, fontSize: 15, margin: 0 });
      s.addText(BUCKETS[k].desc, { x: 8.35, y: y + 0.4, w: 4.5, h: 0.45, fontFace: F, fontSize: 11, color: C.muted, margin: 0, valign: "top" });
    });

    // 4. languages
    s = base("Customers answered in their own language", `${ov.language_switch_calls} of ${ov.connected} answered calls switched language mid-call, and the agent switched with them`);
    const langs = Object.entries(ov.languages || {}).sort((a, b) => b[1] - a[1]);
    if (langs.length) {
      s.addChart(p.ChartType.doughnut, [{ name: "Calls", labels: langs.map(([l]) => langName(l)), values: langs.map(([, n]) => n) }], {
        x: 0.6, y: 1.6, w: 6, h: 5.1, holeSize: 58, chartColors: langs.map(([l]) => LCOL[l] || "9AA1B4"), showLegend: false, showPercent: true, showValue: false,
        dataLabelColor: "FFFFFF", dataLabelFontSize: 13, dataLabelFontFace: F });
      langs.forEach(([l, n], i) => {
        const y = 2.1 + i * 1.0;
        s.addShape(p.ShapeType.ellipse, { x: 7.3, y: y + 0.12, w: 0.28, h: 0.28, fill: { color: LCOL[l] || "9AA1B4" }, line: { color: LCOL[l] || "9AA1B4" } });
        s.addText([{ text: `${langName(l)}  `, options: { bold: true, color: C.ink } }, { text: LANG[l] ? LANG[l].native : "", options: { color: C.muted } }],
          { x: 7.75, y, w: 3.6, h: 0.52, fontFace: F, fontSize: 18, margin: 0 });
        s.addText(`${n} call${n === 1 ? "" : "s"}`, { x: 11.1, y, w: 1.6, h: 0.52, fontFace: F, fontSize: 18, bold: true, color: C.ink, align: "right", margin: 0 });
      });
    } else s.addText("No answered calls yet.", { x: 0.6, y: 2, w: 8, h: 0.6, fontFace: F, fontSize: 18, color: C.muted });

    // 5. funnel + per day
    s = base("From dial to demo", "The conversion funnel and daily activity");
    s.addChart(p.ChartType.bar, [{ name: "People", labels: ["Dialled", "Answered", "Interested or callback", "Booked / transferred"], values: [ov.calls, ov.connected, ov.interested, ov.qualified] }], {
      x: 0.5, y: 1.6, w: 6.1, h: 5.0, barDir: "bar", catAxisOrientation: "maxMin", chartColors: [C.brand], valAxisHidden: true, valGridLine: { style: "none" }, showValue: true,
      dataLabelFontSize: 13, dataLabelFontFace: F, catAxisLabelFontFace: F, catAxisLabelFontSize: 13, catAxisLabelColor: C.ink, catAxisLineShow: false, barGapWidthPct: 40 });
    const days = []; const m = Object.fromEntries((ov.by_day || []).map((x) => [x.date, x]));
    for (let i = 13; i >= 0; i--) { const t = new Date(); t.setDate(t.getDate() - i); const k = t.toLocaleDateString("en-CA"); days.push([t.toLocaleDateString("en-IN", { day: "numeric", month: "short" }), m[k] || {}]); }
    s.addChart(p.ChartType.bar, [{ name: "Dialled", labels: days.map((x) => x[0]), values: days.map((x) => x[1].dialed || 0) },
      { name: "Answered", labels: days.map((x) => x[0]), values: days.map((x) => x[1].connected || 0) }], {
      x: 6.9, y: 1.6, w: 6.0, h: 5.0, barDir: "col", chartColors: ["C9C2FF", C.brand], showLegend: true, legendPos: "t", legendFontFace: F, legendFontSize: 12,
      catAxisLabelFontSize: 9, catAxisLabelFontFace: F, valAxisLabelFontSize: 10, valAxisLabelFormatCode: "0",
      ...(Math.max(0, ...days.map((x) => x[1].dialed || 0)) < 10 ? { valAxisMajorUnit: 1 } : {}), valGridLine: { color: C.line, size: 0.5 }, barGapWidthPct: 30,
      showTitle: true, title: "Calls per day, last 14 days", titleFontFace: F, titleFontSize: 13, titleColor: C.ink });

    // 6/7. people tables
    const table = (title, sub, items, cols, empty) => {
      const sl = base(title, sub);
      if (!items.length) { sl.addText(empty, { x: 0.6, y: 2, w: 10, h: 0.6, fontFace: F, fontSize: 18, color: C.muted }); return; }
      const head = cols.map((c) => ({ text: c[0], options: { bold: true, color: "FFFFFF", fill: { color: C.brand } } }));
      const body = items.slice(0, 9).map((it, r) => cols.map((c) => ({ text: String(c[1](it) ?? ""), options: { fill: { color: r % 2 ? "FFFFFF" : C.soft } } })));
      sl.addTable([head, ...body], { x: 0.6, y: 1.65, w: W - 1.2, colW: cols.map((c) => c[2]), fontFace: F, fontSize: 12, color: C.ink, border: { type: "solid", color: C.line, pt: 0.5 },
        valign: "middle", rowH: 0.48, margin: [0.04, 0.1, 0.04, 0.1] });
      if (items.length > 9) sl.addText(`+ ${items.length - 9} more in the Excel export`, { x: 0.6, y: 6.55, w: 8, h: 0.35, fontFace: F, fontSize: 12, color: C.muted, margin: 0 });
    };
    table("Hot leads", `${B.interested.count} people are interested. Here are the strongest.`, B.interested.items,
      [["Name", (i) => i.name, 2.2], ["City", (i) => i.city, 1.5], ["Language", (i) => langName(i.language), 1.2], ["Result", (i) => outcomeText(i.outcome), 2.8],
        ["Booked for", (i) => when(i.task && i.task.due_at), 1.8], ["Score", (i) => i.score, 0.8], ["Phone", (i) => i.phone, 1.63]], "No interested leads yet.");
    table("People to call back", `${B.callback.count} asked for a callback · ${B.maybe.count} more are a maybe`, [...B.callback.items, ...B.maybe.items],
      [["Name", (i) => i.name, 2.1], ["Phone", (i) => i.phone, 1.8], ["Language", (i) => langName(i.language), 1.2], ["When", (i) => when(i.task && i.task.due_at) || "Any time", 1.8],
        ["What they said", (i) => (i.next_step || i.summary || "").slice(0, 90), 5.03]], "No callbacks pending.");

    // 8. a real conversation
    const best = d.calls.filter((c) => (c.transcript || []).length > 4 && c.outcome).sort((a, b) =>
      (new Set(b.languages_used || []).size - new Set(a.languages_used || []).size) || (b.score || 0) - (a.score || 0))[0];
    if (best) {
      s = base("What a real call sounds like", `${best.lead_name} · ${outcomeText(best.outcome)} · ${(best.languages_used || []).map(langName).join(" > ")}`);
      const turns = best.transcript.filter((t) => t.role !== "system").slice(0, 10);
      const rows = turns.map((t) => [{ text: t.role === "user" ? "Customer" : "AI agent", options: { bold: true, color: t.role === "user" ? C.ink : C.brand } },
        { text: langName(t.lang), options: { color: LCOL[t.lang] || C.muted } }, { text: t.text.length > 150 ? t.text.slice(0, 147) + "…" : t.text, options: { color: C.ink } }]);
      s.addTable(rows, { x: 0.6, y: 1.6, w: W - 1.2, colW: [1.4, 1.2, W - 1.2 - 2.6], fontFace: F, fontSize: 12, border: { type: "none" }, valign: "top", margin: [0.03, 0.08, 0.03, 0.08] });
      if (best.summary) s.addText("AI conclusion: " + best.summary, { x: 0.6, y: 6.3, w: W - 1.2, h: 0.55, fontFace: F, fontSize: 12, italic: true, color: C.muted, margin: 0 });
    }

    // 9. next steps
    s = base("Next steps", "Generated from the call results");
    const booked = B.interested.items.filter((i) => i.outcome === "qualified" && i.task && i.task.due_at).sort((a, b) => a.task.due_at.localeCompare(b.task.due_at));
    const upcoming = booked.filter((i) => !isOverdue(i.task.due_at));
    const transfers = B.interested.items.filter((i) => i.outcome === "transferred").length;
    const steps = [
      booked.length && `Run the ${booked.length} booked demo${booked.length === 1 ? "" : "s"}${upcoming.length ? `; the next one is ${when(upcoming[0].task.due_at)} with ${upcoming[0].name}` : ""}.`,
      transfers && `Follow up with ${transfers} ${transfers === 1 ? "person" : "people"} who asked to talk to your team.`,
      B.callback.count && `Call back ${B.callback.count} ${B.callback.count === 1 ? "person" : "people"} at the time they asked for.`,
      B.maybe.count && `Send details on WhatsApp to ${B.maybe.count} "maybe" ${B.maybe.count === 1 ? "lead" : "leads"} and follow up in 2 to 3 days.`,
      B.unreached.count && `${B.unreached.count} didn't pick up; campaigns retry them automatically within the calling window.`,
      B.not_interested.count && `${B.not_interested.count} said no; respect do-not-call requests and revisit the rest next quarter.`,
      ov.language_switch_calls && `Keep all four languages on: ${ov.language_switch_calls} customers switched language during the call.`,
    ].filter(Boolean);
    s.addText((steps.length ? steps : ["Start a campaign to get your first results."]).map((t) => ({ text: t, options: { bullet: { indent: 22 }, paraSpaceAfter: 14 } })),
      { x: 0.7, y: 1.7, w: 11.8, h: 4.9, fontFace: F, fontSize: 20, color: C.ink, valign: "top", margin: 0 });

    return new Uint8Array(await p.write({ outputType: "arraybuffer" }));
  }

  // ---- the export dialog
  async function runExport(btn, what, label, fn) {
    const old = btn && btn.innerHTML; if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spin" aria-hidden="true"></span>Preparing…'; }
    try { const r = await fn(); if (r === "saved") toast(label + " downloaded"); else if (r === "declined") toast("Download cancelled"); }
    catch (e) { toast(e.message || "Export failed", true); }
    finally { if (btn) { btn.disabled = false; btn.innerHTML = old; } }
  }
  const exportPeople = async (bucket, fmt, filterFn) => {
    const res = await API.get("/api/analytics/results");
    const keys = bucket ? [bucket] : [...BUCKET_ORDER, "unreached"];
    const rows = [["Group", ...PERSON_HEAD]]; keys.forEach((k) => res.buckets[k].items.filter(filterFn || (() => true)).forEach((it) => rows.push([BUCKETS[k].label, ...personRow(it)])));
    const base = `${bucket ? BUCKETS[bucket].label.toLowerCase().replace(/\s+/g, "-") : "call-results"}-${XP.stamp()}`;
    if (fmt === "csv") return XP.save(base + ".csv", XP.csv(rows));
    return XP.save(base + ".xlsx", XP.xlsx([{ name: bucket ? BUCKETS[bucket].label : "Call results", rows, widths: [14, ...PERSON_W], wrap: [6, 7] }]));
  };
  function exportDialog({ bucket = "", filter = null, filterLabel = "" } = {}) {
    const server = API.mode === "server";
    const feed = (p) => { const u = new URL(p, location.origin); if (API.token) u.searchParams.set("token", API.token); return u.toString(); };
    const cb = bucket || "callback";
    const m = modal(`${closeBtn}<h2>Export and share</h2><p class="muted small">Download your call results to work in Excel or Google Sheets, load into a dialer, or present them.</p>
      <div class="xp-list">
        <div class="xp"><div class="xp-i t-warn">${icon("live")}</div><div class="xp-t"><b>${bucket ? BUCKETS[bucket].label : "Call-back"} list${filterLabel ? " (" + esc(filterLabel) + ")" : ""}</b>
          <span>Names, phone numbers, language, when to call and what they said. CSV works with dialers and any CRM.</span></div>
          <div class="xp-b"><button class="btn sm" data-x="list-xlsx">Excel</button><button class="btn sm" data-x="list-csv">CSV</button></div></div>
        <div class="xp"><div class="xp-i t-good">${icon("tasks")}</div><div class="xp-t"><b>Everything, in one workbook</b>
          <span>Summary, each group (call back, interested, maybe, not interested, not reached), all calls, every conversation line by line, leads and tasks.</span></div>
          <div class="xp-b"><button class="btn sm primary" data-x="all-xlsx">Excel</button><button class="btn sm" data-x="all-csv" title="CSV holds one table: everyone with their group">CSV of people</button></div></div>
        <div class="xp"><div class="xp-i t-maybe">${icon("megaphone")}</div><div class="xp-t"><b>Sales presentation</b>
          <span>A 9-slide PowerPoint: results, languages, funnel, hot leads, callbacks, a real conversation and next steps. Charts stay editable. Opens in PowerPoint, Google Slides and Keynote.</span></div>
          <div class="xp-b"><button class="btn sm primary" data-x="pptx">PowerPoint</button></div></div>
        <div class="xp"><div class="xp-i t-bad">${icon("calls")}</div><div class="xp-t"><b>PDF report</b>
          <span>A clean report with every group and the AI conclusions. Print it or save it as PDF to send on WhatsApp or email.</span></div>
          <div class="xp-b"><a class="btn sm" href="#report">Open report</a></div></div>
        ${server ? `<details class="xp-feeds"><summary>Live data links for Google Sheets, Excel or Power BI</summary>
          <p class="small muted">These links always return the latest data as CSV. In Google Sheets use <code>=IMPORTDATA("link")</code>; in Excel use Data > From Web; in Power BI use Get data > Web. Treat them like a password${API.token ? ": they include your access token" : ""}.</p>
          ${[["Call results (one row per person)", "/api/export/results.csv"], ["Call-back list only", "/api/export/results.csv?bucket=callback"], ["All calls", "/api/export/calls.csv"], ["All leads", "/api/export/leads.csv"]]
            .map(([l, u]) => { const url = feed(u);
              return `<div class="feed"><span>${l}</span><input readonly value="${esc(url)}" aria-label="${l} link"><button class="btn sm" data-copy="${esc(url)}">Copy</button></div>`; }).join("")}
          <p class="small muted">To push every finished call to another system as it happens, set <code>OUTBOUND_WEBHOOK_URL</code> (see docs).</p></details>` : ""}
      </div>`, { wide: true });
    const go = (b, label, fn) => runExport(b, b.dataset.x, label, fn);
    $$("[data-x]", m.el).forEach((b) => (b.onclick = () => {
      const x = b.dataset.x;
      if (x === "list-xlsx") go(b, "List", () => exportPeople(cb, "xlsx", filter));
      if (x === "list-csv") go(b, "List", () => exportPeople(cb, "csv", filter));
      if (x === "all-xlsx") go(b, "Workbook", async () => XP.save(`nestweb-crm-export-${XP.stamp()}.xlsx`, fullWorkbook(await gatherAll())));
      if (x === "all-csv") go(b, "Results", () => exportPeople("", "csv"));
      if (x === "pptx") go(b, "Presentation", async () => XP.save(`ai-calling-results-${XP.stamp()}.pptx`, await salesDeck(await gatherAll())));
    }));
    $$("[data-copy]", m.el).forEach((b) => (b.onclick = async () => toast((await copyText(b.dataset.copy)) ? "Link copied" : "Couldn't copy", false)));
    $$("a[href='#report']", m.el).forEach((a) => (a.onclick = () => m.close()));
  }
