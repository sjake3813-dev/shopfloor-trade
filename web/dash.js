/* Dashboard home (both tracks) and the Crosswalks page, in the FEWA brief's look.
   Loaded after app.js: it replaces the home view and adds one page; every other page is unchanged. */
TABS.audit.push("crosswalk"); TABS.trade.push("crosswalk");

// One live tile per capability in the brief. href opens a page; onclick runs an action (e.g. the mock auditor).
function feat({ href, onclick, ico, c = "c-sky", title, val, cap, extra = "", brief = false }) {
  const open = href ? `<a class="feat ${brief ? "brief " : ""}${c}" href="${href}"${onclick ? ` onclick="${onclick}"` : ""}>` : `<button type="button" class="feat ${brief ? "brief " : ""}${c}" onclick="${onclick}">`;
  return `${open}<h3>${title}</h3><div class="val">${val}</div><div class="cap">${cap}</div>${extra}${href ? "</a>" : "</button>"}`;
}
const stackbar = parts => `<div class="stackbar">${parts.filter(p => p.n > 0).map(p => `<i style="flex:${p.n};background:${p.col}" title="${esc(p.label)}: ${p.n}"></i>`).join("")}</div>`;
const scrollToId = id => `document.getElementById('${id}')?.scrollIntoView({behavior:'smooth',block:'start'});return false`;

// ---------------- Precision radial gauge ----------------
// A thin 270° arc: a neutral track, the reading drawn in one status colour, quarter ticks, and notches at the
// thresholds where the status changes. Used for the overview, the ISO readiness page and the part meters.
// dir "up": higher is better (warn/good thresholds). dir "down": lower is better (warn/bad thresholds).
function gaugeLevel(v, { dir = "up", warn, good, bad }) {
  if (v == null) return "none";
  return dir === "up" ? (v >= good ? "good" : v >= warn ? "warn" : "bad") : (v > bad ? "bad" : v > warn ? "warn" : "good");
}
function rgauge(value, { max = 100, warn, good, bad, dir = "up", unit = "", size = "lg", label = "" }) {
  const sm = size === "sm", S = sm ? 64 : 200, cx = S / 2, cy = S / 2, r = sm ? 25 : 82, sw = sm ? 5 : 6;
  const a0 = -135, sweep = 270, f = value == null ? 0 : Math.max(0, Math.min(max, value)) / max;
  const pt = (a, rr) => [cx + rr * Math.sin(a * Math.PI / 180), cy - rr * Math.cos(a * Math.PI / 180)];
  const full = (() => { const [x0, y0] = pt(a0, r), [x1, y1] = pt(a0 + sweep, r); return `M${x0.toFixed(2)} ${y0.toFixed(2)} A${r} ${r} 0 1 1 ${x1.toFixed(2)} ${y1.toFixed(2)}`; })();
  const lv = gaugeLevel(value, { dir, warn, good, bad });
  let marks = "";
  if (!sm) {
    for (let i = 0; i <= 4; i++) { const a = a0 + sweep * i / 4, [x0, y0] = pt(a, r + 8), [x1, y1] = pt(a, r + 12); marks += `<line class="g-tick" x1="${x0.toFixed(1)}" y1="${y0.toFixed(1)}" x2="${x1.toFixed(1)}" y2="${y1.toFixed(1)}"/>`; }
    for (const t of [warn, dir === "up" ? good : bad].filter(x => x != null && x < max)) {
      const a = a0 + sweep * Math.min(1, t / max), [x0, y0] = pt(a, r - sw / 2 - 3), [x1, y1] = pt(a, r + sw / 2 + 3);
      marks += `<line class="g-notch" x1="${x0.toFixed(1)}" y1="${y0.toFixed(1)}" x2="${x1.toFixed(1)}" y2="${y1.toFixed(1)}"><title>Threshold ${t}</title></line>`;
    }
    const [lx, ly] = pt(a0, r), [rx, ry] = pt(a0 + sweep, r);
    marks += `<text class="g-scale" x="${lx.toFixed(1)}" y="${(ly + 18).toFixed(1)}" text-anchor="middle">0</text><text class="g-scale" x="${rx.toFixed(1)}" y="${(ry + 18).toFixed(1)}" text-anchor="middle">${max}</text>`;
  }
  return `<svg class="rg rg-${sm ? "sm" : "lg"} lv-${lv}" viewBox="0 0 ${S} ${sm ? 56 : 182}" role="img" aria-label="${esc(label)}: ${value ?? "not measured"}${esc(unit.startsWith("%") ? " percent" : "")}">
    <path class="g-track" d="${full}" stroke-width="${sw}"/>
    ${value == null || f === 0 ? "" : `<path class="g-val" d="${full}" pathLength="100" stroke-width="${sw}" stroke-dasharray="${(100 * f).toFixed(2)} 100"/>`}
    ${marks}
    <text class="g-num" x="${cx}" y="${cy + (sm ? 5 : 10)}" text-anchor="middle">${value ?? "—"}</text>
    ${sm ? "" : `<text class="g-unit" x="${cx}" y="${cy + 32}" text-anchor="middle">${esc(unit)}</text>`}</svg>`;
}
// The app's readiness dial and the part meters, redrawn as precision gauges (same arguments as before).
function dial(score, label = "ready") { return `<div class="dial">${rgauge(score, { max: 100, warn: 60, good: 85, unit: "out of 100", label: "ISO 9001 readiness" })}</div>`; }
function miniMeter(v, label = "Ready to ship") { return rgauge(v, { max: 100, warn: 60, good: 85, size: "sm", label }); }
// One overview instrument: gauge, then label, what it measures and a plain explanation.
function ccPanel({ value, max, warn, good, bad, dir, label, unit, desc, expl, href }) {
  const body = `${rgauge(value, { max, warn, good, bad, dir, unit, label })}
    <figcaption><div class="cc-label">${esc(label)}</div><div class="cc-unit">${esc(desc)}</div><p class="cc-expl">${expl}</p></figcaption>`;
  return href ? `<a class="cc-panel" href="${href}" aria-label="${esc(label)}: ${value ?? "not measured"} ${esc(unit.replace(/^%/, "percent"))}. Open details"><figure>${body}</figure></a>`
              : `<figure class="cc-panel">${body}</figure>`;
}

// ---------------- Track B: ShopFloor Audit ----------------
V.overview = async () => {
  if (TRACK() === "trade") return tradeDash();
  const [s, living, iso, conf, c, coach, stds, cw, log, docs, qi] = await Promise.all([
    api("/api/status"), api("/api/living"), api("/api/results/iso_readiness"), api("/api/results/conflicts"), api("/api/company"),
    api("/api/coach").catch(() => null), api("/api/standards").catch(() => null), api("/api/crosswalk").catch(() => null),
    api("/api/egress").catch(() => []), api("/api/corpus").catch(() => []), queueItems().catch(() => [])]);
  S.status = s;
  const confl = (conf.result?.conflicts || []).filter(conflictInTrack);
  const clauses = iso.result?.clauses || [];
  const score = clauses.length ? Math.round(clauses.reduce((a, x) => a + x.score, 0) / clauses.length) : null;
  const count = st_ => clauses.filter(x => x.status === st_).length;
  const days = Math.round((new Date(c.audit_target) - new Date(c.today)) / 864e5);
  const crit = living.filter(x => x.severity === "critical" && !x.resolved), open = living.filter(x => !x.resolved);
  const notRun = Object.entries(s.analyses).filter(([, v]) => v.state !== "done").map(([k]) => k);
  const acts = clauses.flatMap(x => x.actions), p1 = acts.filter(a => a.priority === "P1");
  const qs = clauses.reduce((a, x) => a + (x.auditor_questions?.length || 0), 0);
  const waiting = qi.filter(i => !(S.reviews[i.id] || []).length).length;
  const withheld = docs.filter(d => d.blocked).length;
  const m = S.money || {}, hag = m.harrowgate, reg = m.registrar, was = m.consultant, dup = (m.paid_twice || [])[0];
  const top = coach?.people?.[0], i14 = stds?.standards?.[0];
  // Days left to Stage 1, drawn against the days of open work in the coach plan: the arc is full when time covers the work.
  const work = coach?.total_effort != null ? Math.round(coach.total_effort) : null, short = work != null ? work - days : null;
  // Financial exposure: Harrowgate's yearly sales on conditional approval, as a share of all sales (costing sheet).
  const expPct = hag?.sales_cad && m.sales_total_cad ? Math.round(100 * hag.sales_cad / m.sales_total_cad) : null;
  const expLevel = expPct == null ? "" : expPct >= 50 ? "High" : expPct >= 20 ? "Elevated" : "Low";
  // The priority corrective action: the overdue customer CAR, its plan action (with a ready draft) and its finding.
  const carCl = hag?.car ? clauses.find(cl => cl.actions.some(a => (a.draft_we_can_write || "").includes(hag.car) && /root cause/i.test(a.draft_we_can_write)))
                        || clauses.find(cl => cl.actions.some(a => (a.draft_we_can_write || a.action || "").includes(hag.car))) : null;
  const carAct = carCl?.actions.find(a => (a.draft_we_can_write || a.action || "").includes(hag.car));
  const carFind = hag?.car ? confl.find(x => x.title.includes(hag.car)) : null;
  const fmtDate = d => d ? new Date(d + "T12:00").toLocaleDateString("en-CA", { year: "numeric", month: "short", day: "numeric" }) : "";
  const headline = score === null ? "Avonbrook isn't measured against ISO 9001 yet" : score >= 85 ? "Avonbrook is close to audit-ready" : "Avonbrook isn't audit-ready yet";
  return `
    <section class="cc" aria-labelledby="cc-title">
      <div class="cc-top">
        <div class="cc-head">
          <p class="cc-eyebrow">ISO 9001:2015 · Executive overview</p>
          <h1 id="cc-title" class="cc-title">${headline}</h1>
          <p class="cc-sub">${esc(c.audit_label)}${c.registrar ? ` · ${esc(c.registrar)}` : ""}</p>
        </div>
        ${expPct != null ? `<button class="cc-risk" onclick='openDoc(${J(hag.source.doc_id)})' aria-label="Financial risk ${expLevel}: ${expPct} percent of annual sales on conditional approval. Open the Harrowgate audit report">
          <span class="cc-risk-k"><span class="cc-risk-dot" aria-hidden="true"></span>Money at risk · ${expLevel}</span>
          <span class="cc-risk-v">${expPct}%<small> of yearly sales</small></span>
          <span class="cc-risk-bar" aria-hidden="true"><i style="width:${expPct}%"></i></span>
          <span class="cc-risk-s">Harrowgate buys ${cad(hag.sales_cad, true)} of the ${cad(m.sales_total_cad, true)} a year, and has only approved Avonbrook on conditions</span>
        </button>` : ""}
      </div>

      <div class="cc-gauges">
        ${ccPanel({ value: score, max: 100, warn: 60, good: 85, dir: "up", label: "Audit readiness", unit: "out of 100", desc: "How much of ISO 9001 Avonbrook can prove today", href: "#iso",
          expl: `Of ${clauses.length} requirements: ${count("met")} fully proven, ${count("partly")} partly, ${count("missing")} with no proof at all. 85 or more is ready.` })}
        ${ccPanel({ value: Math.max(0, days), max: Math.max(days, work ?? days, 1), warn: work != null ? Math.round(work * .9) : null, good: work ?? 0, dir: "up",
          label: "Days to Stage 1", unit: "days left", desc: `Audit on ${fmtDate(c.audit_target)}`, href: "#coach",
          expl: work == null ? "Open work is counted from the coach plan once clauses are assessed."
            : short > 0 ? `${work} days of work still open. That's ${short} days more than the time left.`
            : `${work} days of work still open, with ${-short} days to spare.` })}
      </div>

      <div class="cc-kpis">
        ${work != null ? `<a class="cc-kpi${short > 0 ? " warn" : ""}" href="#coach" aria-label="Open work: ${work} days. Open the coach plan">
          <span class="cc-kpi-k">Work still open</span><span class="cc-kpi-v">${work}<small> days</small></span>
          <span class="cc-kpi-s">${short > 0 ? `${short} days more than the time left` : `${-short} days to spare`}</span></a>`
        : `<button class="cc-kpi" onclick='openSource(${J(c.audit_source)})' aria-label="Days until audit: ${days}. Open the registrar quote">
          <span class="cc-kpi-k">Days until audit</span><span class="cc-kpi-v">${days}<small> days</small></span>
          <span class="cc-kpi-s">Stage 1 · ${esc(fmtDate(c.audit_target))}</span></button>`}
        ${hag?.car ? `<button class="cc-kpi bad" onclick='openDoc(${J(hag.source.doc_id)})' aria-label="Overdue corrective action ${esc(hag.car)}: ${hag.days_overdue} days overdue. Open the audit report">
          <span class="cc-kpi-k">Late fix owed to Harrowgate</span><span class="cc-kpi-v">${Math.max(0, hag.days_overdue)}<small> days late</small></span>
          <span class="cc-kpi-s">Corrective action ${esc(hag.car)}, due ${esc(fmtDate(hag.car_due))}</span></button>` : ""}
        ${hag?.sales_cad ? `<button class="cc-kpi warn" onclick='openDoc(${J((hag.po_source || hag.source).doc_id)})' aria-label="Annual financial exposure ${cad(hag.sales_cad)}. Open the Harrowgate blanket order">
          <span class="cc-kpi-k">Sales at risk</span><span class="cc-kpi-v">${cad(hag.sales_cad, true)}<small> a year</small></span>
          <span class="cc-kpi-s">What Harrowgate buys while its approval is conditional</span></button>` : ""}
      </div>

      ${hag?.car ? `<div class="cc-priority" role="region" aria-labelledby="cc-pri">
        <div class="cc-pri-head"><span class="cc-tag">Priority 1</span><h2 id="cc-pri">Priority corrective action</h2><span class="cc-pri-id">${esc(hag.car)}</span></div>
        <p class="cc-pri-what">${esc(carAct?.action || carFind?.title || `Answer ${hag.car} for Harrowgate.`)}</p>
        <dl class="cc-meta">
          ${carAct?.suggested_owner ? `<div><dt>Owner</dt><dd>${esc(carAct.suggested_owner)}</dd></div>` : ""}
          <div><dt>Due</dt><dd>${esc(fmtDate(hag.car_due))} · <span class="cc-red">${hag.days_overdue} days overdue</span></dd></div>
          <div><dt>Customer status</dt><dd>Harrowgate: ${esc(hag.status || "")}${hag.score ? ` (scored Avonbrook ${hag.score} out of 100)` : ""}</dd></div>
          ${carAct?.effort_days ? `<div><dt>Effort</dt><dd>About ${esc(carAct.effort_days)} days</dd></div>` : ""}
        </dl>
        <div class="cc-actions">
          <button class="cc-btn primary" onclick='openDoc(${J(hag.source.doc_id)})'>Open the audit report (${esc(hag.source.doc_id)})</button>
          ${carAct?.draft_we_can_write ? `<button class="cc-btn" onclick='makeDraft(${J(carAct.draft_we_can_write)}, ${J(carCl.clause)})'>Draft the ${esc(hag.car)} response</button>` : ""}
          ${carFind ? `<a class="cc-btn" href="#queue">Review the finding</a>` : ""}
        </div>
      </div>` : ""}
    </section>
    ${notRun.length ? `<h2>Finish the first read <small>${notRun.length} AI analyses not run yet</small></h2>
      ${s.ai_available ? `<div class="invite"><div><h3>Read everything once, then ask anything</h3><p>Every call shows up under Data control.</p></div>
        <button class="btn" id="runall" onclick='runAll(${J(notRun)})'>Run ${notRun.length} analyses</button></div>`
        : `<div class="invite"><div><h3>Turn on AI analysis</h3><p>Rules already run on this computer. Add a key to map every clause.</p>${keyBox()}</div></div>`}` : ""}

    <h2>Time and money <small>from Avonbrook's own records</small></h2>
    <div class="stakes">
      ${reg ? stakeTile(cad(reg.initial_cad), `to certify, then ${cad(reg.annual_cad)} a year`, reg.source) : ""}
      ${was ? stakeTile(`${score ?? "—"}<small> out of 100</small>`, `ready today. ${was.months_ago} months ago it was ${was.readiness_pct}, and a consultant promised ready in ${esc(was.promised)}.`, was.source, score - was.readiness_pct < 10 ? "bad" : "") : ""}
      ${dup ? stakeTile(`C$${Math.round(dup.low_cad).toLocaleString("en-CA")}–${Math.round(dup.high_cad).toLocaleString("en-CA")}`, `possibly paid twice to ${esc(dup.vendor.split(" ")[0])}`, dup.source, "warn") : ""}
      ${m.first_read?.minutes ? `<a class="stake good" href="#control"><b class="num">${m.first_read.minutes} min</b><span>for the AI to read all ${m.first_read.files} files</span></a>` : ""}
    </div>

    <h2>Capabilities <small>live status · select to open</small></h2>
    <div class="features">
      ${feat({ href: "#iso", ico: "§", c: "c-yellow", brief: true, title: "Readiness map", val: `${score ?? "—"}<small> out of 100</small>`, cap: `${count("met")} proven, ${count("partly")} partly, ${count("missing")} missing`,
        extra: stackbar([{ n: count("met"), col: "var(--pass)", label: "met" }, { n: count("partly"), col: "var(--tag-yellow)", label: "partly" }, { n: count("missing") + count("exclusion_questionable"), col: "var(--red)", label: "missing" }]) })}
      ${feat({ href: "#iso", ico: "➜", c: "c-cream", brief: true, title: "Urgent tasks", val: `${p1.length}`, cap: `about ${Math.round(p1.reduce((a, x) => a + (x.effort_days || 0), 0))} days of work, drafts ready` })}
      ${feat({ href: "#coach", ico: "☺", c: "c-sky", brief: true, title: "Workload", val: top ? `${top.days_per_week}<small> days a week</small>` : "—", cap: top ? `${esc(top.name.split(",")[0])} would need to spend on this` : "Builds each person's plan" })}
      ${feat({ href: "#overview", onclick: scrollToId("redtags"), ico: "!", c: "c-pink", brief: true, title: "Problems found today", val: `${open.length}`, cap: `${crit.length} serious: overdue, expired or missing records` })}
      ${feat({ onclick: "mockAudit()", ico: "?", c: "c-cream", brief: true, title: "Mock auditor", val: `${qs}<small> questions ready</small>`, cap: "Practise with a mock auditor" })}
      ${feat({ href: "#standards", ico: "⊕", c: "c-yellow", brief: true, title: "Reuse it", val: i14 ? `${i14.share_pct}%` : "—", cap: i14 ? `of this work also counts for ${esc(i14.standard)}` : "ISO 14001, 45001, IATF 16949, AS9100" })}
      ${feat({ href: "#conflicts", ico: "≠", c: "c-pink", title: "Files that disagree", val: `${confl.length}`, cap: "places your records contradict" })}
      ${feat({ href: "#crosswalk", ico: "⤧", c: "c-sky", title: "Prove it once", val: cw ? `${cw.summary.reused}<small> files</small>` : "—", cap: "each used for more than one standard" })}
      ${feat({ href: "#queue", ico: "✓", c: "c-teal", title: "Waiting for you", val: `${waiting}`, cap: "findings to approve or reject" })}
      ${feat({ href: "#control", ico: "⛨", c: "c-cream", title: "Your data stays yours", val: `${log.length}<small> AI calls</small>`, cap: `logged · ${withheld} private file${withheld === 1 ? "" : "s"} kept back` })}
    </div>

    <h2 id="redtags">Red tags <small>checked today by rules, no AI</small></h2>
    <div class="tags">${crit.map(hangtag).join("")}</div>
    <details class="more"><summary>${living.length - crit.length} more red tags</summary>
      <div class="tags">${living.filter(x => x.severity !== "critical" || x.resolved).map(hangtag).join("")}</div></details>
    ${askBox("Who signs off our management review?")}`;
};

// ---------------- Track A: ShopFloor Trade ----------------
// One part in plain words: can it ship, what is in the way, what the two percentages mean, and the next step.
// Same numbers as the CUSMA page (readiness checks, the content calculation, the costing sheet); only the wording is new.
const shipVerdict = v => v == null ? ["none", "Not checked yet"] : v >= 85 ? ["good", "Ready to ship"] : v >= 60 ? ["warn", "Almost ready to ship"] : ["bad", "Not ready to ship"];
function partCard(c, r, mp, pub, onclick) {
  const [lv, verdict] = shipVerdict(r?.score);
  const ck = k => r?.checks.find(x => x.key === k);
  const n = c.lines.length, ok = c.lines.filter(l => l.status === "proven").length, half = c.lines.filter(l => l.status === "supported_needs_check").length;
  const probs = ck("findings")?.items || [], serious = probs.filter(i => i.severity === "critical").length;
  const forms = ck("paperwork")?.items || [], done = forms.filter(i => i.ok).length;
  const plural = (k, w) => `${k} ${w}${k === 1 ? "" : "s"}`;
  const rows = [
    [ok === n, `${ok} of ${n} materials have proof of where they were made${half ? ` (${half} more nearly there)` : ""}`],
    [!probs.length, probs.length ? `${plural(probs.length, "quality problem")} still open${serious ? `, ${serious} serious` : ""}` : "No open quality problems"],
    [done === forms.length, forms.length ? `${done} of ${plural(forms.length, "customer form")} done` : "No customer forms waiting"]];
  const next = c.lines.find(l => !l.originating && l.next_step)?.next_step;
  const sent = pub ? `Sent to ${esc(c.customer)}: “${esc(pub.statement)}”` : `Nothing sent to ${esc(c.customer)} yet`;
  return `<a class="pc ${lv}" href="#trade" onclick="${onclick}" aria-label="${esc(c.part)}: ${verdict}, ${r?.score ?? "no"} out of 100. Open the part">
    <div class="pc-h"><b>${esc(c.part)}</b> <span>${esc(c.name)}</span>
      <div>${esc(c.customer)} buys ${mp ? `${cad(mp.sales_cad, true)} a year` : "this part"}</div></div>
    <div class="pc-v"><strong>${verdict}</strong><span>${r ? `${r.score} out of 100` : ""}</span></div>
    ${r ? `<div class="pc-bar" aria-hidden="true"><i style="width:${r.score}%"></i></div>` : ""}
    <ul class="pc-checks">${rows.map(([good, t]) => `<li class="${good ? "ok" : ""}">${t}</li>`).join("")}</ul>
    <div class="pc-nums">
      <div><b>${c.rvc_transaction_value_pct}%</b><span>of the ${cad(c.price_cad)} price is North American</span></div>
      <div><b>${c.canadian_content_pct}%</b><span>of the price is made in Canada</span></div></div>
    ${mp?.unproven_per_year_cad ? `<p class="pc-risk">${cad(mp.unproven_per_year_cad, true)} a year of materials can't be proven, so they count against Avonbrook.</p>` : ""}
    ${next ? `<p class="pc-next"><b>Next step:</b> ${esc(next)}</p>` : ""}
    <p class="pc-sent">${sent}</p></a>`;
}

async function tradeDash() {
  const parts = ["AMB-210", "AMB-220", "AMB-230", "AMB-240", "AMB-250"];
  const [living, conf, pub, reqs, pp, rd, cw, acc, docs, inp, us, log, ...cs] = await Promise.all([
    api("/api/living"), api("/api/results/conflicts"), api("/api/published"), api("/api/requests"), api("/api/results/passport_amb230"),
    api("/api/ready").catch(() => ({ parts: [] })), api("/api/crosswalk").catch(() => null), api("/api/access").catch(() => []),
    api("/api/corpus").catch(() => []), api("/api/results/trade_inputs"), api("/api/us-tariff/AMB-240").catch(() => null),
    api("/api/egress").catch(() => []), ...parts.map(p => api(`/api/cusma/${p}`))]);
  const m = S.money || {}, byPart = Object.fromEntries((m.parts || []).map(p => [p.part, p])), ready = Object.fromEntries(rd.parts.map(r => [r.part, r]));
  const tags = living.filter(tagInTrack), crit = tags.filter(x => ["critical", "high"].includes(x.severity) && !x.resolved);
  const issues = (conf.result?.conflicts || []).filter(isTradeFinding);
  const lines = cs.flatMap(c => c.lines), proven = new Set(lines.filter(l => l.status === "proven").map(l => l.pn)).size, allPn = new Set(lines.map(l => l.pn)).size;
  const fields = (pp.result?.fields || []).filter(f => f.public), ok = fields.filter(f => (S.reviews["passport:" + f.key] || []).slice(-1)[0]?.decision === "approved").length;
  const hs = inp.result?.finished_goods_hs || [], hsOk = hs.filter(h => (S.reviews["hs:" + String(h.part).split(" ")[0]] || []).slice(-1)[0]?.decision === "approved").length;
  const fr = docs.filter(d => d.catalog?.language === "fr").length, openReq = reqs.filter(r => r.status !== "answered").length;
  const goPart = p => `PART='${esc(p)}';store.set('sfr_part',PART)`;   // used inside double-quoted onclick attributes
  const nReady = parts.filter(p => (ready[p]?.score ?? 0) >= 85).length;
  const headline = nReady === parts.length ? "All five parts are ready to ship" : nReady ? `${nReady} of ${parts.length} parts are ready to ship` : `None of the ${parts.length} parts is ready to ship yet`;
  return `
    <section class="cc tr-head" aria-labelledby="tr-title">
      <div class="cc-top">
        <div class="cc-head">
          <p class="cc-eyebrow">Trade overview</p>
          <h1 id="tr-title" class="cc-title">${headline}</h1>
          <p class="cc-sub">To cross the border without duty, Avonbrook has to prove where each part's materials were made. Each card says what's missing.</p>
        </div>
        <div class="tr-total"><span class="cc-kpi-k">Sales from these five parts</span><span class="cc-kpi-v">${cad(m.sales_total_cad, true)}<small> a year</small></span><span class="cc-kpi-s">Price × yearly volume, 2026 costing sheet</span></div>
      </div>
    </section>

    <h2>Your parts <small>select a card to see every material and its proof</small></h2>
    <p class="pcs-note">The score out of 100 combines three things: proof of where materials were made, open quality problems, and customer forms.
      The North American share is what CUSMA uses to decide if a part crosses the border duty-free.</p>
    <div class="pcs">${cs.map(c => partCard(c, ready[c.part], byPart[c.part], pub.cusma[c.part], goPart(c.part))).join("")}</div>

    <h2>Time and money <small>from Avonbrook's own records</small></h2>
    <div class="stakes">
      ${m.us_tariffs ? stakeTile(`${cad(m.us_tariffs.sales_cad, true)}<small> a year</small>`, "of sales to Brennick could pay U.S. tariffs", m.us_tariffs.source, "bad") : ""}
      ${m.unproven_per_year_cad != null ? stakeTile(`${cad(m.unproven_per_year_cad, true)}<small> a year</small>`, "of materials with no proof of where they were made", m.sales_source, "warn") : ""}
      ${m.passport_order ? stakeTile(cad(m.passport_order.sales_cad), "order from Lindqvist & Haag on hold until the product passport is done", m.passport_order.source) : ""}
      ${m.surtax?.net_cad > 0 ? stakeTile(cad(m.surtax.net_cad), `tax Avonbrook can claim back, after paying the broker ${cad(m.surtax.fee_cad)}`, m.surtax.source, "good") : ""}
    </div>

    <h2>Capabilities <small>live status · select to open</small></h2>
    <div class="features">
      ${feat({ href: "#trade", ico: "⌖", c: "c-sky", brief: true, title: "Proof of where it's made", val: `${proven}<small> of ${allPn}</small>`, cap: "materials have the paperwork" })}
      ${feat({ href: "#trade", ico: "#", c: "c-cream", brief: true, title: "Customs codes", val: `${hsOk}<small> of ${hs.length}</small>`, cap: "codes checked by a person" })}
      ${feat({ href: "#passport", ico: "▣", c: "c-yellow", brief: true, title: "EU product passport", val: `${ok}<small> of ${fields.length}</small>`, cap: "facts approved for the QR code" })}
      ${feat({ href: "#crosswalk", ico: "⤧", c: "c-pink", brief: true, title: "Prove it once", val: cw ? `${cw.summary.reused}<small> files</small>` : "—", cap: "each used for more than one rule" })}
      ${feat({ href: "#customers", ico: "⇄", c: "c-sky", brief: true, title: "Customer AI questions", val: `${acc.length}`, cap: "answered, same rules as people" })}
      ${feat({ href: "#conflicts", ico: "≠", c: "c-pink", brief: true, title: "Files that disagree", val: `${issues.length}`, cap: "places your records contradict" })}
      ${feat({ href: "#passport", ico: "FR", c: "c-cream", brief: true, title: "French files", val: `${fr}`, cap: "read as written; passport in both" })}
      ${feat({ href: "#trade", onclick: goPart("AMB-240"), ico: "$", c: "c-red", title: "U.S. tariff reply", val: us ? `${us.flags.length}<small> problems</small>` : "—", cap: "to fix before Brennick sees it" })}
      ${feat({ href: "#customers", ico: "✉", c: "c-teal", title: "Customer requests", val: `${openReq}<small> open</small>`, cap: "from Brennick" })}
      ${feat({ href: "#control", ico: "⛨", c: "c-cream", title: "Your data stays yours", val: `${log.length}<small> AI calls</small>`, cap: "all logged, private files kept back" })}
    </div>

    <h2 id="redtags">Red tags <small>supplier certificates and origin</small></h2>
    <div class="tags">${crit.map(hangtag).join("") || `<p class="small muted">None today.</p>`}</div>
    ${askBox("Where was the aluminium in AMB-230 cast, and can we prove it?")}`;
}

// ---------------- Crosswalks ----------------
let CW = store.get("sfr_cw", "D054");
const CW_SYS = {
  "HS code": { x: 30, y: 26, fill: "#FFFFFF", dot: "#667085", sub: "customs" },
  "CUSMA": { x: 500, y: 26, fill: "#FFFFFF", dot: "#2D55A6", sub: "origin" },
  "EU passport": { x: 30, y: 286, fill: "#FFFFFF", dot: "#0E7A46", sub: "DPP field" },
  "ISO 9001": { x: 500, y: 286, fill: "#FFFFFF", dot: "#B54708", sub: "quality clause" },
};
function cwHub(r) {
  const cx = 360, cy = 180, W = 190, H = 86;
  const by = Object.fromEntries(Object.keys(CW_SYS).map(k => [k, r.mappings.filter(m => m.system === k)]));
  const mode = ms => { const c = {}; ms.forEach(m => c[m.relation] = (c[m.relation] || 0) + 1); return Object.entries(c).sort((a, b) => b[1] - a[1])[0]?.[0] || ""; };
  const words = String(r.label).split(" "), l1 = [], l2 = [];
  words.forEach(w => ((l1.join(" ") + " " + w).length <= 16 && !l2.length ? l1 : l2).push(w));
  const line2 = l2.join(" ");
  const edges = Object.entries(CW_SYS).map(([k, b]) => {
    const ms = by[k], bx = b.x + W / 2, byy = b.y + H / 2, mx = (cx + bx) / 2, my = (cy + byy) / 2;
    return `<line class="edge ${ms.length ? "" : "off"}" x1="${cx}" y1="${cy}" x2="${bx}" y2="${byy}"/>${ms.length ? `<text class="rel" x="${mx}" y="${my - 6}" text-anchor="middle">${esc(mode(ms))}</text>` : ""}`;
  }).join("");
  const boxes = Object.entries(CW_SYS).map(([k, b]) => {
    const ms = by[k], hv = ms.filter(m => m.provenance === "human-verified").length;
    const t = ms[0]?.target || "no link yet";
    return `<g class="${ms.length ? "" : "box off"}"><rect class="box" x="${b.x}" y="${b.y}" width="${W}" height="${H}" rx="14" fill="${b.fill}"/>
      <text class="bt" x="${b.x + 14}" y="${b.y + 26}">${esc(k)}</text>
      <text class="bs" x="${b.x + 14}" y="${b.y + 46}">${ms.length ? `${ms.length} link${ms.length === 1 ? "" : "s"}${hv ? ` · ${hv} verified` : ""}` : esc(b.sub)}</text>
      <text class="bs" x="${b.x + 14}" y="${b.y + 66}">${esc(t.length > 26 ? t.slice(0, 25) + "…" : t)}</text></g>`;
  }).join("");
  return `<div class="cw-hub"><svg viewBox="0 0 720 400" role="img" aria-label="${esc(r.label)} linked to ${r.systems.join(", ") || "no systems yet"}">
    ${edges}${boxes}
    <circle class="core" cx="${cx}" cy="${cy}" r="78"/>
    <text class="ct" x="${cx}" y="${cy - (line2 ? 8 : 0)}" text-anchor="middle">${esc(l1.join(" "))}</text>
    ${line2 ? `<text class="ct" x="${cx}" y="${cy + 12}" text-anchor="middle">${esc(line2.length > 18 ? line2.slice(0, 17) + "…" : line2)}</text>` : ""}
    <text class="cs" x="${cx}" y="${cy + (line2 ? 34 : 24)}" text-anchor="middle">${esc(r.sub)}</text></svg></div>`;
}
function cwTable(r) {
  const row = m => `<tr><td><b>${esc(m.system)}</b></td><td>${esc(m.target)}${m.note ? `<div class="small muted">${esc(m.note)}</div>` : ""}</td>
    <td><span class="rel-tag">${esc(m.relation)}</span></td><td><span class="prov ${esc(m.provenance)}">${esc(m.provenance)}</span></td>
    <td class="num"><span class="confbar"><i style="width:${Math.round(100 * m.confidence)}%"></i></span>${m.confidence.toFixed(2)}</td>
    <td>${r.kind === "document" && m.quote ? `<button class="cite" onclick='openDoc(${J(r.id)}, ${J(m.quote)})'><b>${esc(r.id)}</b><q>${esc(m.quote)}</q></button>` : ""}
      ${m.link ? `<a class="small" href="${m.link}"${m.part ? ` onclick="PART='${esc(m.part)}';store.set('sfr_part',PART)"` : ""}>open →</a>` : ""}</td></tr>`;
  return `<div class="tablewrap" style="margin-top:16px"><table class="table"><tr><th>System</th><th>Linked to</th><th>Relation</th><th>Provenance</th><th>Confidence</th><th>Proof</th></tr>
    ${r.mappings.map(row).join("") || `<tr><td colspan=6 class="muted">No links yet.</td></tr>`}</table></div>`;
}
function pickCw(id) { CW = id; store.set("sfr_cw", id); render(); }
V.crosswalk = async () => {
  const d = await api("/api/crosswalk");
  const reusedOnly = store.get("sfr_cw_reused", "1") === "1";
  const r = d.records.find(x => x.id === CW) || d.records.find(x => x.kind === "document" && x.systems.length >= 2) || d.records[0];
  const list = d.records.filter(x => x.kind === "product" || !reusedOnly || x.systems.length >= 2);
  const dots = x => `<div class="cw-dots">${d.systems.map(k => `<i class="${x.systems.includes(k) ? "on" : ""}" style="--c:${CW_SYS[k].dot}" title="${esc(k)}"></i>`).join("")}</div>`;
  const item = x => `<button class="cw-item ${x.id === r.id ? "on" : ""}" onclick='pickCw(${J(x.id)})'><b>${esc(x.kind === "document" ? `${x.id} · ${x.label}` : x.label)}</b><span>${esc(x.sub)} · ${x.mappings.length} link${x.mappings.length === 1 ? "" : "s"}</span>${dots(x)}</button>`;
  return `<h1>Crosswalks</h1>
    <p class="lede">One record, many systems. A single certificate can prove CUSMA origin, fill a passport field and count for ISO 9001.</p>
    <div class="legend-chips">${st("info", `${d.summary.documents} files`)} ${st("info", `${d.summary.mappings} links`)} ${st("warn", `${d.summary.reused} files reused in 2+ systems`)} ${st("good", `${d.summary.human_verified} verified by a person`)}
      <span class="prov rule-checked">rule-checked</span> <span class="prov AI-suggested">AI-suggested</span> <span class="prov human-verified">human-verified</span></div>
    <div class="cw" style="margin-top:16px">
      <div>
        <label class="small" style="display:flex;gap:6px;align-items:center;margin:0 0 8px 6px"><input type="checkbox" ${reusedOnly ? "checked" : ""} onchange='store.set("sfr_cw_reused", this.checked ? "1" : "0"); render()'> Only files reused in 2+ systems</label>
        <div class="cw-list">${list.map(item).join("")}</div>
      </div>
      <div>
        ${cwHub(r)}
        <div style="display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin-top:12px">
          <span class="cw-note">${r.systems.length >= 2 ? `Proved once, used ${r.systems.length} ways.` : r.systems.length ? "Used in one system so far." : "Not linked yet."}</span>
          ${r.kind === "document" ? `<span class="small muted">Valid ${esc(r.valid_from || "?")} → ${esc(r.valid_to || "no expiry on file")}${r.language ? ` · ${esc(r.language.toUpperCase())}` : ""}</span>
            <button class="btn line sm" onclick='openDoc(${J(r.id)})'>Open the file</button>` : ""}
        </div>
        ${cwTable(r)}
      </div>
    </div>`;
};
