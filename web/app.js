// ShopFloor Ready — front end. Plain JS, no build step.
const $ = (s, el = document) => el.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const J = v => esc(JSON.stringify(v));
async function api(path, opts = {}) {
  const r = await fetch(path, { headers: { "Content-Type": "application/json" }, ...opts });
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText);
  return r.json();
}
const post = (p, body) => api(p, { method: "POST", body: JSON.stringify(body || {}) });
// Slow AI work comes back as {job}; wait for it, reporting progress.
async function postWait(p, body, onTick) {
  let r = await post(p, body);
  if (!r || !r.job) return r;
  for (;;) {
    await new Promise(res => setTimeout(res, 3000));
    const j = await api(`/api/job/${r.job}`);
    if (j.state === "done") return j.result;
    if (j.state === "error") throw new Error(j.error);
    onTick && onTick(j.seconds);
  }
}
const store = { get: (k, d) => { try { return localStorage.getItem(k) ?? d; } catch { return d; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch { } } };
const REVIEWER = () => store.get("sfr_reviewer", "Teresa Lindgren");
const S = { status: null, reviews: {}, company: null };

// ---------- which app this is: ShopFloor Audit (ISO 9001) or ShopFloor Trade (CUSMA + passport) ----------
const TRACK = () => S.status?.track || "";
const TABS = {
  audit: ["overview", "queue", "inbox", "iso", "coach", "standards", "conflicts", "evidence", "control"],
  trade: ["overview", "queue", "inbox", "trade", "passport", "customers", "conflicts", "evidence", "control"],
};
const tabInTrack = t => !TRACK() || TABS[TRACK()].includes(t);
const isTradeFinding = c => (c.affects || []).some(a => a === "cusma" || a === "passport");
const conflictInTrack = c => TRACK() === "trade" ? isTradeFinding(c) : TRACK() === "audit" ? ((c.affects || []).includes("iso9001") || !isTradeFinding(c)) : true;
const tagInTrack = x => TRACK() !== "trade" || ["Suppliers", "Certificates"].includes(x.area);

// ---------- small components ----------
const TONE = {
  good: "met proven evidenced yes verified approved current done ok originating",
  warn: "partly supported_needs_check typical_value_only to_confirm partial medium needs_info draft superseded due",
  bad: "missing conflicting conflict unproven unknown no not_found high rejected expired non-orig",
  crit: "critical exclusion_questionable",
};
function tone(v) { const k = String(v).toLowerCase(); for (const [t, list] of Object.entries(TONE)) if (list.split(" ").includes(k)) return t; return ""; }
const st = (v, label) => `<span class="st ${tone(v)}">${esc(label ?? String(v).replaceAll("_", " "))}</span>`;
const words = { exclusion_questionable: "exclusion in doubt", typical_value_only: "typical value only", supported_needs_check: "needs a check", to_confirm: "to confirm", not_checked: "not checked yet" };
const stw = v => st(v, words[v] || String(v).replaceAll("_", " "));

// ---------- reason first: every rated problem leads with a short reason, then why it got that rating ----------
const SEV_WORD = { critical: "Critical", high: "High", medium: "Medium", low: "Low" };
const SEV_MEANS = {
  critical: "Critical means it can fail the audit or lose a customer on its own.",
  high: "High means it breaks an ISO 9001 rule or one of Avonbrook's own procedures, so it must be fixed before the audit.",
  medium: "Medium means it should be fixed, but it won't stop the audit by itself.",
  low: "Low means it's a small tidy-up or just needs a sign-off.",
};
// [pattern, reason, why it matters when no better explanation is on file]. First match wins, so the order matters.
const REASONS = [
  [/welder|ticket/i, "Welder tickets expired", "Welds made by a welder without a current ticket fall outside the welding certification, so customers can't rely on them."],
  [/outside its ISO 9001 scope|scope of/i, "Supplier's certificate doesn't cover it", "Their certificate only covers other products, so it doesn't prove they can make this one."],
  [/website claims.*ISO 9001|claims every job|not certified|certification claimed/i, "Claims a certificate Avonbrook doesn't hold", "Telling customers Avonbrook is certified when it isn't is a false claim. An auditor or customer would see it straight away."],
  [/claims.*certification|certificate covers/i, "Claims a certificate Avonbrook doesn't hold", "Parts are being sold under a certificate that doesn't cover them. Anyone who checks the certificate will find out."],
  [/certificate expired|expired/i, "Certificate expired", "Avonbrook keeps buying from them as if the certificate were still valid. ISO 9001 needs proof that every supplier is still fit to use."],
  [/calibrat|overdue instrument|thermocouple|gauges/i, "Equipment not calibrated", "Measurements from tools that haven't been checked can't be trusted, so parts already accepted with them may be wrong."],
  [/WPDS|welding parameters/i, "Wrong welding settings posted", "Welders follow the posted sheet, so welds may have been made outside the approved settings."],
  [/HS classification|HS code|customs code/i, "Wrong customs code", "The customs code sets the duty rate. A wrong or missing one can cancel the duty-free claim."],
  [/criterion|CUSMA certification/i, "Trade certificate not backed up", "Avonbrook signed that the part crosses the border duty-free before the proof was finished. If customs checks, the claim fails."],
  [/North American/i, "\"Made in North America\" claim is wrong", "Some materials come from overseas or from unknown places, so the claim misleads customers."],
  [/Section 232|232 response/i, "Wrong answer on U.S. tariff form", "The U.S. customer pays tariffs based on this form, so a wrong answer can cost them money."],
  [/origin|melt/i, "Origin not proven", "Without proof of where a material was made, it counts against duty-free status under CUSMA."],
  [/approved suppliers?|unevaluated|before supplier approval|not on the approved/i, "Supplier not approved", "Avonbrook's own rules say buy only from approved suppliers. Buying from unchecked suppliers is a direct ISO 9001 failure."],
  [/CAR-|corrective action/i, "Customer fix overdue", "The customer is waiting on this fix and has threatened to downgrade Avonbrook."],
  [/complaint/i, "Complaint not followed up", "Every customer complaint needs a formal fix with a deadline. Skipping it is an ISO 9001 failure."],
  [/NCR/i, "Problem report left open", "A known problem has been sitting unresolved far past the deadline in Avonbrook's procedure."],
  [/internal audit/i, "Internal audits skipped", "ISO 9001 requires Avonbrook to audit itself on schedule. The customer already flagged this gap."],
  [/management review/i, "Management review not recorded", "Without minutes there's no proof the meeting happened, and ISO 9001 requires written outputs."],
  [/payment|invoice|paid/i, "Possible double payment", "Money may have gone out twice for one delivery."],
  [/recycled|CO2|carbon/i, "Wrong environmental numbers", "The numbers going to the customer don't match the actual material, so the claim would be false."],
  [/mass|weight/i, "Wrong weight on product passport", "The weight feeds the carbon figure too, so the mistake would spread through the passport."],
];
function reasonOf(text) {
  const r = REASONS.find(([re]) => re.test(text || ""));
  return r ? { reason: r[1], why: r[2] } : { reason: "Records disagree", why: "Two documents say different things, so nobody can be sure which one is right." };
}
// Rating, short reason, then why it got that rating. `detail` is the full finding, kept under the reason.
function reasonTop(sev, reason, whyText, detail, extra = "") {
  const w = SEV_WORD[sev] || String(sev);
  return `<div class="card-head">${st(sev, w)}<b>${esc(reason)}</b>${extra}</div>
    <p class="rz-why"><b>Why it's ${esc(w.toLowerCase())}:</b> ${esc(whyText)} <span class="rz-means">${esc(SEV_MEANS[sev] || "")}</span></p>
    ${detail ? `<p class="rz-detail">${esc(detail)}</p>` : ""}`;
}

function toast(msg) {
  const t = document.createElement("div"); t.className = "toast"; t.textContent = msg;
  $("#toasts").append(t); setTimeout(() => t.remove(), 3200);
}

function cites(list) {
  if (!list || !list.length) return `<span class="small muted">No source cited.</span>`;
  return list.map(e => {
    const ck = e.check || "";
    const sym = { verified: "✓", partial: "≈", not_found: "?" }[ck] || "";
    const tip = { verified: "Quote found word for word in the source", partial: "Most words found in the source", not_found: "Quote not found in the source: check it by hand" }[ck] || "";
    const name = (e.path || "").split("/").pop();
    return `<button class="cite" title="${esc(tip)}" onclick='openDoc(${J(e.doc_id)}, ${J(e.quote || "")})'>
      ${sym ? `<span class="ck ${ck}">${sym}</span>` : ""}<b>${esc(e.doc_id)}</b><span>${esc(name)}</span>${e.quote ? `<q>${esc(e.quote)}</q>` : ""}</button>`;
  }).join("");
}

async function openDoc(id, quote) {
  drawer(`<div class="skel" style="width:40%"></div><div class="skel"></div><div class="skel" style="width:80%"></div>`);
  const d = await api(`/api/doc/${id}`);
  let body = esc(d.text || "No text could be read from this file.");
  if (quote) {
    const q = esc(quote.trim()), i = body.toLowerCase().indexOf(q.toLowerCase());
    if (i >= 0) body = body.slice(0, i) + "<mark id=hit>" + body.slice(i, i + q.length) + "</mark>" + body.slice(i + q.length);
  }
  const raw = `/api/raw/${encodeURI(d.path)}`;
  const isImg = /\.(jpe?g|png)$/i.test(d.path), isPdf = /\.pdf$/i.test(d.path);
  const open = d.kind === "file" ? `<a class="btn line sm" target=_blank href="${raw}">Open original</a>` : `<a class="btn line sm" target=_blank href="${esc(d.path)}">Open web page</a>`;
  drawer(`<h2 style="margin-top:0">${esc(d.path.split("/").pop())}</h2>
    <p class="small muted">${esc(d.id)} in ${esc(d.path.split("/").slice(0, -1).join(" / ") || "website")}. Read by ${esc(d.method)}.
      ${d.blocked ? st("bad", "withheld from AI") : ""}</p>
    <div class="keybox">${open}</div>
    ${quote ? `<p class="small">Cited: <mark>${esc(quote)}</mark></p>` : ""}
    ${isImg ? `<img src="${raw}" alt="${esc(d.path)}" style="max-width:100%;border-radius:9px;margin-top:10px">` : ""}
    ${isPdf && !quote ? `<iframe class="docframe" src="${raw}" title="Original PDF"></iframe>` : ""}
    <h3>Extracted text</h3><pre class="doc">${body}</pre>`);
  setTimeout(() => $("#hit")?.scrollIntoView({ block: "center", behavior: "smooth" }), 60);
}
function drawer(html) { $("#drawer-body").innerHTML = html; $("#drawer").classList.remove("hidden"); }
function closeDrawer() { $("#drawer").classList.add("hidden"); }
$("#drawer").addEventListener("click", e => { if (e.target.id === "drawer") closeDrawer(); });

// ---------- human sign-off ----------
// Less reading: cards show the headline; the explanation and quotes sit behind a toggle.
function why(html, label = "Details") {
  return html && html.replace(/<[^>]*>/g, "").trim() ? `<details class="why"><summary>${label}</summary><div class="why-in">${html}</div></details>` : "";
}
function moreList(items, n, render, label = "more") {
  const head = items.slice(0, n).map(render).join(""), rest = items.slice(n);
  return head + (rest.length ? `<details class="more"><summary>Show ${rest.length} ${label}</summary><div class="stack">${rest.map(render).join("")}</div></details>` : "");
}
// ---------- time and money ----------
// Figures come from /api/money, read from Avonbrook's own records; each tile links to its source file.
const cad = (n, short) => n == null ? "—" : short && Math.abs(n) >= 10000 ? `C$${Math.round(n / 1000)}k` : "C$" + Number(n).toLocaleString("en-CA", { minimumFractionDigits: n % 1 ? 2 : 0, maximumFractionDigits: 2 });
const srcChip = s => s ? `<button class="cite" onclick='event.stopPropagation();openDoc(${J(s.doc_id)})' title="${esc(s.path)}"><b>${esc(s.doc_id)}</b><span>source</span></button>` : "";
const stakeTile = (big, label, src, tone = "") => `<div class="stake ${tone}"><b class="num">${big}</b><span>${label}</span>${srcChip(src)}</div>`;
// Which customers a finding touches (by name, part number or PO prefix), and what they buy a year.
function stakeOf(text) {
  const t = String(text || "").toLowerCase();
  return Object.values(S.money?.customers || {}).filter(c => c.words.some(w => t.includes(w.toLowerCase())));
}
const stakeSum = text => stakeOf(text).reduce((a, c) => a + c.sales_cad, 0);
function stakeChip(text) {
  const cs = stakeOf(text);
  return cs.length ? `<span class="stakechip" title="${esc(cs.map(c => `${c.customer} buys ${cad(c.sales_cad)} a year`).join(" · "))}">${cad(stakeSum(text), true)}/yr</span>` : "";
}
function reviewBox(id, ask = "") {
  const h = S.reviews[id] || [], last = h[h.length - 1];
  const said = last
    ? `<span class="signed">${stw(last.decision)} <span class="muted">${esc(last.by)}, ${esc(last.at)}${last.note ? `: “${esc(last.note)}”` : ""}</span></span>`
    : `<span>${esc(ask)}</span>`;
  return `<div class="review" data-rv="${esc(id)}"><span class="who-said">${said}</span>
    <button class="btn pass sm" onclick='decide(${J(id)},"approved")'>Approve</button>
    <button class="btn quiet sm" onclick='decide(${J(id)},"needs_info")'>Needs info</button>
    <button class="btn quiet sm" onclick='decide(${J(id)},"rejected")'>Reject</button></div>`;
}
async function decide(id, decision) {
  let note = "";
  if (decision !== "approved") { note = prompt(decision === "rejected" ? "Why reject it?" : "What's missing?") ?? null; if (note === null) return; }
  await post("/api/review", { item_id: id, decision, by: REVIEWER(), note });
  S.reviews = await api("/api/reviews");
  document.querySelectorAll(`[data-rv="${CSS.escape(id)}"]`).forEach(el => el.outerHTML = reviewBox(id));
  toast({ approved: "Approved", needs_info: "Marked as needs info", rejected: "Rejected" }[decision] + ` by ${REVIEWER()}`);
  queueCount();
}

// ---------- AI runs ----------
function invite(name, title, why, label) {
  const off = !S.status?.ai_available;
  return `<div class="invite"><div><h3>${esc(title)}</h3><p>${esc(why)}</p>${off ? keyBox() : ""}</div>
    <button class="btn" id="run-${name}" ${off ? "disabled" : ""} onclick='runAnalysis(${J(name)})'>${esc(label)}</button></div>`;
}
function keyBox() {
  return `<div class="keybox"><input type="password" id="apikey" placeholder="Paste an API key: Anthropic (sk-ant-…) or Spur (sk-spur-…)" autocomplete="off">
    <button class="btn line" onclick="saveKey()">Save key on this computer</button></div>
    <details class="small" style="margin-top:6px"><summary class="muted" style="cursor:pointer">Another OpenAI-compatible provider?</summary>
      <div class="keybox"><input type="text" id="apibase" placeholder="Base URL, e.g. https://api.example.com/v1"><input type="text" id="apimodel" placeholder="Model name"></div></details>
    <p class="small muted" style="margin-top:6px">Stored in <code>.env</code> in the project folder. Never shown again. Spur keys are set up automatically.</p>`;
}
async function saveKey() {
  const k = $("#apikey").value.trim(); if (!k) return;
  try {
    const r = await post("/api/key", { key: k, base_url: $("#apibase")?.value || "", model: $("#apimodel")?.value || "" });
    $("#apikey").value = "";
    toast(`Key saved. Testing ${r.model}…`);
    const t = await post("/api/ai-test");
    toast(`AI is on: ${t.model} replied “${t.reply}”`);
    S.status = null; render();
  } catch (e) { toast(e.message); S.status = null; render(); }
}
async function runAnalysis(name, quiet) {
  try { await post(`/api/run/${name}`); } catch (e) { toast(e.message); return; }
  const b = document.getElementById("run-" + name);
  if (b) { b.disabled = true; b.textContent = "Reading the evidence…"; }
  const tick = async () => {
    const r = await api(`/api/results/${name}`);
    if (r.job?.state === "running") return setTimeout(tick, 3000);
    if (r.job?.state === "error") toast(`${name}: ${r.job.error}`);
    else if (!quiet) toast("Analysis finished");
    S.status = null; render();
  };
  tick();
}
async function runAll(names) {
  const b = $("#runall"); if (b) { b.disabled = true; }
  await post(`/api/run/${names[0]}`).catch(() => { });
  const first = async () => {
    const s = await api("/api/status");
    if (s.analyses[names[0]].state === "running") { if (b) b.textContent = "Reading all 200 documents…"; return setTimeout(first, 3000); }
    for (const n of names.slice(1)) await post(`/api/run/${n}`).catch(() => { });
    const rest = async () => {
      const s2 = await api("/api/status");
      const done = Object.values(s2.analyses).filter(v => v.state === "done").length;
      if (Object.values(s2.analyses).some(v => v.state === "running")) { if (b) b.textContent = `Analysing… ${done} of ${Object.keys(s2.analyses).length} done`; return setTimeout(rest, 3500); }
      toast("All analyses finished"); S.status = null; render();
    };
    rest();
  };
  first();
}

// ---------- signature: dial indicator ----------
function dial(score, label = "ready") {
  const has = score !== null && score !== undefined;
  const ang = has ? -90 + 180 * Math.max(0, Math.min(100, score)) / 100 : -96;
  const ticks = [];
  for (let i = 0; i <= 50; i++) {
    const a = Math.PI * (1 - i / 50), major = i % 5 === 0;
    const r1 = 118, r2 = major ? 102 : 110;
    ticks.push(`<line class="tick ${major ? "major" : ""}" x1="${150 + r1 * Math.cos(a)}" y1="${150 - r1 * Math.sin(a)}" x2="${150 + r2 * Math.cos(a)}" y2="${150 - r2 * Math.sin(a)}" stroke-width="${major ? 2 : 1}"/>`);
    if (major && i % 10 === 0) ticks.push(`<text class="lbl" x="${150 + 88 * Math.cos(a)}" y="${154 - 88 * Math.sin(a)}" text-anchor="middle">${i * 2}</text>`);
  }
  const arc = (from, to, cls) => { const a1 = Math.PI * (1 - from / 100), a2 = Math.PI * (1 - to / 100), r = 126; return `<path class="${cls}" d="M${150 + r * Math.cos(a1)} ${150 - r * Math.sin(a1)} A${r} ${r} 0 0 1 ${150 + r * Math.cos(a2)} ${150 - r * Math.sin(a2)}" fill="none" stroke-width="5"/>`; };
  return `<div class="dial"><svg viewBox="0 0 300 186" role="img" aria-label="${has ? `ISO 9001 readiness ${score} percent` : "ISO 9001 readiness not measured yet"}">
    <path class="face" d="M18 150 A132 132 0 0 1 282 150 Z"/>${arc(0, 60, "band-bad")}${arc(60, 85, "band-warn")}${arc(85, 100, "band-good")}${ticks.join("")}
    <line class="needle" x1="150" y1="150" x2="150" y2="44" style="transform:rotate(${ang}deg)"/><circle class="hub" cx="150" cy="150" r="7"/>
    <text class="read" x="150" y="138" text-anchor="middle">${has ? score : "—"}</text>
    <text class="unit" x="150" y="178" text-anchor="middle">${has ? "% " + esc(label) : "not measured yet"}</text></svg></div>`;
}

// ---------- ready-to-ship meter ----------
// Same bands as the readiness dial: red under 60, yellow to 85, green above.
const band = v => v >= 85 ? "var(--pass)" : v >= 60 ? "var(--tag-yellow)" : "var(--tag-red)";
function miniMeter(v, label = "Ready to ship") {
  const s = Math.max(0, Math.min(100, v)), a = Math.PI * (1 - s / 100), x = 32 + 26 * Math.cos(a), y = 32 - 26 * Math.sin(a);
  return `<svg class="minimeter" viewBox="0 0 64 38" role="img" aria-label="${esc(label)} ${s} percent">
    <path d="M6 32 A26 26 0 0 1 58 32" fill="none" stroke="var(--rule)" stroke-width="6" stroke-linecap="round"/>
    ${s > 0 ? `<path d="M6 32 A26 26 0 0 1 ${x.toFixed(2)} ${y.toFixed(2)}" fill="none" stroke="${band(s)}" stroke-width="6" stroke-linecap="round"/>` : ""}
    <text x="32" y="33" text-anchor="middle">${s}</text></svg>`;
}
// One part's meter with the three checks behind it, for the CUSMA content page.
function readyPanel(r) {
  const plain = { origin: "Proof of where materials were made", findings: "Open quality problems", paperwork: "Customer forms" };
  const row = c => `<div class="rcheck"><div class="rhead"><b>${esc(plain[c.key] || c.label)}</b><span class="small muted">${esc(c.detail)}</span><span class="num">${c.score} out of 100</span></div>
      <div class="rbar"><i style="width:${c.score}%;background:${band(c.score)}"></i></div>
      ${c.items?.length ? why(c.items.map(i => i.severity
        ? `<div class="flagrow">${st(i.severity, i.severity)}<span>${esc(i.what)}</span></div>`
        : `<div class="flagrow"><span class="ck ${i.ok ? "verified" : "not_found"}">${i.ok ? "✓" : "✗"}</span><span>${esc(i.label)}</span></div>`).join(""), c.key === "findings" ? "What's open" : "What's needed") : ""}</div>`;
  return `<div class="panel ready"><div class="ready-dial">${miniMeter(r.score)}<span>${shipVerdict(r.score)[1]}<br>${r.score} out of 100</span></div>
    <div class="ready-checks">${r.checks.map(row).join("")}</div></div>`;
}

// ---------- inspection hang-tag ----------
// A red tag is a headline and a status. The detail and the source open on click, so the board reads at a glance.
function hangtag(a) {
  return `<button class="hangtag sev-${a.resolved ? "info" : esc(a.severity)}" style="text-align:left;cursor:pointer;${a.resolved ? "opacity:.7" : ""}" title="${esc(a.detail || "")}" onclick='openSource(${J(a.source)})'><div class="stub" style="${a.resolved ? "background:var(--pass)" : ""}"></div><div class="body">
    <div class="what">${esc(a.item)}</div><div class="state">${a.resolved ? `<span style="color:var(--pass)">Cleared by ${esc(a.resolved.by)}</span> · ` : ""}${esc(a.status)}</div></div></button>`;
}
async function openSource(path) {
  const docs = S.docs || (S.docs = await api("/api/corpus"));
  const d = docs.find(x => x.path === path); if (d) openDoc(d.id);
}

// ---------- views ----------
const V = {};

V.overview = async () => {
  if (TRACK() === "trade") return tradeHome();
  const [s, living, iso, conf, c, coach] = await Promise.all([api("/api/status"), api("/api/living"), api("/api/results/iso_readiness"), api("/api/results/conflicts"), api("/api/company"), api("/api/coach").catch(() => null)]);
  const m = S.money || {}, hag = m.harrowgate, reg = m.registrar, was = m.consultant, dup = (m.paid_twice || [])[0];
  S.status = s;
  if (conf.result) conf.result.conflicts = conf.result.conflicts.filter(conflictInTrack);
  const clauses = iso.result?.clauses || [];
  const score = clauses.length ? Math.round(clauses.reduce((a, x) => a + x.score, 0) / clauses.length) : null;
  const days = Math.round((new Date(c.audit_target) - new Date(c.today)) / 864e5);
  const crit = living.filter(x => x.severity === "critical" && !x.resolved);
  const notRun = Object.entries(s.analyses).filter(([, v]) => v.state !== "done").map(([k]) => k);
  const calOver = living.filter(x => x.area === "Calibration" && /overdue|never/.test(x.status)).length;
  return `
    <section class="hero">
      ${dial(score)}
      <div>
        <h1>${score === null ? "Avonbrook isn't measured against ISO 9001 yet." : score >= 85 ? "Avonbrook is close to audit-ready." : "Avonbrook isn't audit-ready yet."}</h1>
        <p class="lede" style="margin:0">${esc(c.audit_label)}. <button class="cite" onclick='openSource(${J(c.audit_source)})'><span>registrar quote</span></button></p>
        <div class="facts">
          ${hag?.sales_cad ? `<button class="fact bad" onclick='openDoc(${J(hag.source.doc_id)})' title="Harrowgate supplier audit: ${esc(hag.status)}, score ${hag.score}/100"><b class="num">${cad(hag.sales_cad, true)}</b><span>a year of Harrowgate work on conditional approval</span></button>` : ""}
          ${hag?.days_overdue > 0 ? `<button class="fact bad" onclick='openDoc(${J(hag.source.doc_id)})'><b class="num">${hag.days_overdue}</b><span>days overdue: ${esc(hag.car)}</span></button>` : ""}
          <div class="fact"><b class="num">${days}</b><span>days to Stage 1</span></div>
          ${coach ? `<a class="fact ${coach.total_effort > days ? "bad" : ""}" href="#coach"><b class="num">${coach.total_effort}</b><span>days of work left</span></a>` : ""}
        </div>
      </div>
    </section>
    <h2>Time and money <small>from Avonbrook's own records</small></h2>
    <div class="stakes">
      ${reg ? stakeTile(cad(reg.initial_cad), `to certify, then ${cad(reg.annual_cad)} a year`, reg.source) : ""}
      ${was ? stakeTile(`${was.readiness_pct}% → ${score ?? "—"}%`, `ready, ${was.months_ago} months after the consultant said ${esc(was.promised)}`, was.source, score - was.readiness_pct < 10 ? "bad" : "") : ""}
      ${dup ? stakeTile(`C$${Math.round(dup.low_cad).toLocaleString("en-CA")}–${Math.round(dup.high_cad).toLocaleString("en-CA")}`, `possibly paid twice to ${esc(dup.vendor.split(" ")[0])}`, dup.source, "warn") : ""}
      ${m.first_read?.minutes ? `<a class="stake good" href="#control"><b class="num">${m.first_read.minutes} min</b><span>for the AI to read all ${m.first_read.files} files</span></a>` : ""}
    </div>
    ${notRun.length ? `<h2>Finish the first read <small>${notRun.length} AI analyses not run yet</small></h2>
      ${s.ai_available
        ? `<div class="invite"><div><h3>Read everything once, then ask anything</h3><p>${s.provider === "anthropic" ? "The full evidence room goes to Claude once and is cached, so each analysis after the first costs a fraction." : `Running on ${esc(s.model)}. Each analysis sends only the folders it needs, and big jobs are split into smaller calls.`} Every call shows up under Data control.</p></div>
           <button class="btn" id="runall" onclick='runAll(${J(notRun)})'>Run ${notRun.length} analyses</button></div>`
        : `<div class="invite"><div><h3>Turn on AI analysis</h3><p>Everything on this page so far comes from rules that run on your own computer. Add a key to map every ISO clause, trace each input's origin and build the passport.</p>${keyBox()}</div></div>`}` : ""}
    <h2>Red tags <small>checked today, no AI</small></h2>
    <div class="tags">${crit.map(hangtag).join("")}</div>
    <details class="more"><summary>${living.length - crit.length} more red tags</summary>
      <div class="tags">${living.filter(x => x.severity !== "critical" || x.resolved).map(hangtag).join("")}</div></details>
    ${askBox("Who signs off our management review?")}`;
};
const askBox = ph => `<h2>Ask the evidence</h2>
    <div class="panel"><div class="keybox" style="margin:0"><input type="search" id="askq" placeholder="${esc(ph)}" onkeydown="if(event.key==='Enter')askQ()">
      <button class="btn" onclick="askQ()" ${S.status?.ai_available ? "" : "disabled"}>Ask</button></div><div id="askout"></div></div>`;

// ShopFloor Trade home: the five parts at a glance, then what needs attention.
async function tradeHome() {
  const parts = ["AMB-210", "AMB-220", "AMB-230", "AMB-240", "AMB-250"];
  const [living, conf, pub, reqs, pp, rd, ...cs] = await Promise.all([api("/api/living"), api("/api/results/conflicts"), api("/api/published"),
    api("/api/requests"), api("/api/results/passport_amb230"), api("/api/ready").catch(() => ({ parts: [] })), ...parts.map(p => api(`/api/cusma/${p}`))]);
  const ready = Object.fromEntries(rd.parts.map(r => [r.part, r]));
  const tags = living.filter(tagInTrack), crit = tags.filter(x => ["critical", "high"].includes(x.severity) && !x.resolved);
  const issues = (conf.result?.conflicts || []).filter(isTradeFinding);
  const lines = cs.flatMap(c => c.lines), proven = new Set(lines.filter(l => l.status === "proven").map(l => l.pn)).size;
  const allPn = new Set(lines.map(l => l.pn)).size, open = reqs.filter(r => r.status !== "answered").length;
  const fields = (pp.result?.fields || []).filter(f => f.public), ok = fields.filter(f => (S.reviews["passport:" + f.key] || []).slice(-1)[0]?.decision === "approved").length;
  const unproven = c => new Set(c.lines.filter(l => !l.originating && /unknown|unproven|conflicting|not_checked/.test(l.status)).map(l => l.pn)).size;
  const m = S.money || {}, byPart = Object.fromEntries((m.parts || []).map(p => [p.part, p]));
  return `<h1>Trade-ready status</h1>
    <p class="lede">Five parts, ${cad(m.sales_total_cad, true)} a year in sales. Every input traced to its proof.</p>
    <div class="stakes">
      ${m.us_tariffs ? stakeTile(`${cad(m.us_tariffs.sales_cad, true)}<small>/yr</small>`, "Brennick sales facing U.S. tariffs", m.us_tariffs.source, "bad") : ""}
      ${m.unproven_per_year_cad != null ? stakeTile(`${cad(m.unproven_per_year_cad, true)}<small>/yr</small>`, "of inputs with origin unproven", m.sales_source, "warn") : ""}
      ${m.passport_order ? stakeTile(cad(m.passport_order.sales_cad), "Lindqvist & Haag order waiting on the passport", m.passport_order.source) : ""}
      ${m.surtax?.net_cad > 0 ? stakeTile(cad(m.surtax.net_cad), `surtax refund after the ${cad(m.surtax.fee_cad)} broker fee`, m.surtax.source, "good") : ""}
    </div>
    <div class="cols" style="grid-template-columns:repeat(auto-fit,minmax(150px,1fr));margin-top:14px">
      <div class="panel"><div class="big num">${proven}<span class="small muted"> of ${allPn}</span></div><div class="small muted">inputs with origin proven</div></div>
      <div class="panel"><div class="big num" style="color:var(--bad)">${issues.length}</div><div class="small muted">trade contradictions</div></div>
      <div class="panel"><div class="big num">${ok}<span class="small muted"> of ${fields.length}</span></div><div class="small muted">passport fields approved</div></div>
      <div class="panel"><div class="big num" style="color:${open ? "var(--warn)" : "inherit"}">${open}</div><div class="small muted">customer requests open</div></div>
    </div>
    <h2>Parts</h2>
    <div class="panel">
      <div class="partrow small muted"><span>Part</span><span>Ready to ship</span><span>Sales a year</span><span>Regional value</span><span>Canadian</span><span>Unproven inputs</span><span>Published to customer</span></div>
      ${cs.map(c => { const p = pub.cusma[c.part], mp = byPart[c.part], r = ready[c.part]; return `<a class="partrow" href="#trade" style="color:inherit;text-decoration:none" onclick='PART=${J(c.part)};store.set("sfr_part",PART)'>
        <span><b>${esc(c.part)}</b> <span class="small muted">${esc(c.customer)}</span><br><span class="small">${esc(c.name)}</span></span>
        <span title="${r ? esc(r.checks.map(k => `${k.label}: ${k.score}`).join(" · ")) : ""}">${r ? miniMeter(r.score) : "—"}</span>
        <span class="big">${mp ? cad(mp.sales_cad, true) : "—"}</span>
        <span class="big">${c.rvc_transaction_value_pct}%</span><span class="big">${c.canadian_content_pct}%</span>
        <span><span class="big" style="color:${unproven(c) ? "var(--bad)" : "var(--pass)"}">${unproven(c)}</span>${mp?.unproven_per_year_cad ? `<br><span class="small muted">${cad(mp.unproven_per_year_cad, true)}/yr</span>` : ""}</span>
        <span>${p ? st(p.statement.startsWith("Originating") ? "approved" : p.statement === "Not originating" ? "rejected" : "due", p.statement) : `<span class="small muted">not yet</span>`}</span></a>`; }).join("")}
    </div>
    <h2>Red tags <small>supplier certificates and origin</small></h2>
    <div class="tags">${crit.map(hangtag).join("") || `<p class="small muted">None today.</p>`}</div>
    ${askBox("Where was the aluminium in AMB-230 cast, and can we prove it?")}`;
}
async function askQ() {
  const q = $("#askq").value.trim(); if (!q) return;
  $("#askout").innerHTML = `<p class="small muted" id="askwait">Finding the right documents and reading them…</p><div class="skel"></div><div class="skel" style="width:70%"></div>`;
  try {
    const a = await postWait("/api/ask", { question: q }, s => { const w = $("#askwait"); if (w) w.textContent = `Reading the evidence… ${s} s (the AI model can take a minute or two)`; });
    $("#askout").innerHTML = `<p style="font-size:15px;margin:14px 0 6px">${esc(a.answer)}</p><div>${cites(a.evidence)}</div>
      ${a.caveats.length ? `<ul class="small muted">${a.caveats.map(c => `<li>${esc(c)}</li>`).join("")}</ul>` : ""}`;
  } catch (e) { $("#askout").innerHTML = `<p class="small">${esc(e.message)}</p>`; }
}

// Review queue: everything awaiting a human call, in one place.
async function queueItems() {
  const [sen, conf, iso, pp, inp] = await Promise.all([api("/api/sentinel"), api("/api/results/conflicts"), api("/api/results/iso_readiness"), api("/api/results/passport_amb230"), api("/api/results/trade_inputs")]);
  const items = [];
  sen.register_vs_source.forEach(x => items.push({ id: "rule:asl:" + x.supplier, kind: "Supplier register", title: `${x.supplier}: listed as valid, certificate ${x.source_says}`, sev: "critical", body: x.detail, ev: [{ doc_id: x.doc_id, quote: x.quote, path: x.path, check: "verified" }] }));
  if (TRACK() !== "trade") sen.payables.forEach(p => items.push({ id: "rule:ap:" + p.entries.map(e => e.entry).join("-"), kind: "Payables", title: `Possible duplicate payment to ${p.vendor}`, sev: p.severity, body: p.entries.map(e => `${e.invoice}: ${e.total} ${e.cur}, paid ${e.paid}`).join(" · "), ev: [] }));
  (conf.result?.conflicts || []).filter(conflictInTrack).forEach(c => items.push({ id: "conflict:" + c.title.slice(0, 60), kind: "Contradiction", title: c.title, sev: c.severity, body: c.what_disagrees, ev: c.evidence, why: c.why_it_matters }));
  if (TRACK() === "trade") iso.result = null;
  if (TRACK() === "audit") { inp.result = null; pp.result = null; }
  const clauseWhy = { met: ["Requirement proven", "The proof is on file. It just needs someone to sign it off."],
    partly: ["Requirement only partly proven", "Some proof is on file, but the auditor will ask about the gaps."],
    none: ["No proof for this requirement", "The auditor will check this at Stage 1, and nothing on file shows it's done."] };
  (iso.result?.clauses || []).forEach(c => { const [reason, why] = clauseWhy[c.status] || clauseWhy.none;
    items.push({ id: "iso:" + c.clause, kind: "ISO clause " + c.clause.split(" ")[0], title: `${c.title || c.clause}: ${words[c.status] || c.status} (${c.score} out of 100)`, sev: c.status === "met" ? "low" : c.status === "partly" ? "medium" : "high", body: c.plain_summary, ev: c.evidence_for.slice(0, 2), reason, why }); });
  (inp.result?.finished_goods_hs || []).forEach(h => items.push({ id: "hs:" + h.part, kind: "HS code", title: `${h.part}: suggested ${h.suggested_hs6}`, sev: "medium", body: h.reasoning, ev: h.codes_seen_in_documents.slice(0, 3),
    reason: "Customs code to confirm", why: "The customs code sets the duty rate. A wrong one can cancel the duty-free claim." }));
  const fieldReason = { evidenced: "Passport field proven", conflict: "Passport field contradicts its source", missing: "Passport field missing" };
  (pp.result?.fields || []).forEach(f => items.push({ id: "passport:" + f.key, kind: "Passport field", title: `${f.label}: ${f.value}`, sev: f.status === "evidenced" ? "low" : f.status === "conflict" || f.status === "missing" ? "high" : "medium", body: f.note, ev: f.evidence,
    reason: fieldReason[f.status] || "Passport field needs checking", why: f.status === "evidenced" ? "The proof is on file. It just needs someone to sign it off." : "The EU customer will rely on this field, so it has to match the proof." }));
  return items;
}
async function queueCount() {
  try { const items = await queueItems(); const n = items.filter(i => !(S.reviews[i.id] || []).length).length; $("#qcount").textContent = n || ""; } catch { }
}
V.queue = async () => {
  const items = await queueItems();
  const open = items.filter(i => !(S.reviews[i.id] || []).length), done = items.filter(i => (S.reviews[i.id] || []).length);
  const sev = { critical: 0, high: 1, medium: 2, low: 3 };
  const card = i => { const r = reasonOf(i.title);
    return `<div class="panel flat card">${reasonTop(i.sev, i.reason || r.reason, i.why || r.why, i.title, stakeChip(i.title + " " + i.body) + `<span class="tagline">${esc(i.kind)}</span>`)}
    ${why(`<p>${esc(i.body)}</p><div>${cites(i.ev)}</div>`)}${reviewBox(i.id)}</div>`; };
  const rank = (a, b) => sev[a.sev] - sev[b.sev] || stakeSum(b.title + " " + b.body) - stakeSum(a.title + " " + a.body);
  return `<h1>Review queue</h1>
    <p class="lede">${open.length} to sign off, ${done.length} decided. Most urgent and most money first.</p>
    ${open.length ? `<div class="stack">${moreList(open.sort(rank), 8, card)}</div>` : `<div class="invite"><div><h3>Nothing waiting</h3><p>Every finding has a decision.</p></div></div>`}
    ${done.length ? `<details class="more"><summary>Decided (${done.length})</summary><div class="stack">${done.map(card).join("")}</div></details>` : ""}`;
};

V.inbox = async () => {
  const [items, living] = await Promise.all([api("/api/inbox"), api("/api/living")]);
  const url = location.origin + "/scan.html";
  const open = living.filter(a => !a.resolved);
  const card = it => {
    const t = it.triage;
    const failed = it.triage_state.startsWith("failed");
    const state = it.triage_state === "done" ? "" : it.triage_state.startsWith("duplicate") ? `${st("warn", "already on file")} <button class="cite" onclick='openDoc(${J(it.duplicate_of)})'><b>${esc(it.duplicate_of)}</b><span>open the original</span></button>` : failed ? `${st("bad", "AI check failed")} <button class="btn quiet sm" onclick='retryTriage(${J(it.id)})'>Try again</button>` : it.triage_state.startsWith("skipped") ? st("warn", "withheld from AI") : st("info", "AI reading…");
    return `<div class="panel flat"><div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap"><button class="cite" onclick='openDoc(${J(it.id)})'><b>${esc(it.id)}</b><span>${esc(it.path.split("/").pop())}</span></button>${state}<span class="small muted" style="margin-left:auto">${esc(it.received)} by ${esc(it.by)}</span></div>
      ${it.note ? `<p class="small" style="margin:6px 0 0">Note: ${esc(it.note)}</p>` : ""}
      ${t ? `<h3 style="margin:10px 0 2px">${esc(t.title)}</h3><p class="small muted" style="margin:0">${esc(t.doc_type)}${t.language ? " · " + esc(t.language) : ""}${t.part_numbers.length ? " · " + t.part_numbers.map(esc).join(", ") : ""}</p><p>${esc(t.summary_en)}</p>
        ${t.key_dates.length ? `<p class="small">${t.key_dates.map(d => `${esc(d.what)}: <b>${esc(d.date)}</b>`).join(" · ")}</p>` : ""}
        ${t.resolves.map(r => `<div class="panel flat" style="margin:8px 0;background:var(--pass-wash);border-color:transparent"><div class="small"><b>Could clear:</b> ${esc(r.alert)} <span class="muted">(${Math.round(r.confidence * 100)}% sure)</span></div><div class="small">${esc(r.why)}</div>${reviewBox("resolve:" + r.alert, "Approve to clear this red tag.")}</div>`).join("")}
        ${t.raises.map(r => `<div class="small" style="margin:4px 0">${st(r.severity, r.severity)} ${esc(r.issue)}: ${esc(r.why)}</div>`).join("")}
        <div>${cites(t.evidence)}</div><p class="small" style="margin-bottom:0"><b>Next:</b> ${esc(t.next_step)}</p>`
      : `<pre class="doc" style="max-height:140px;overflow:auto">${esc(it.text_preview || "No text read yet.")}</pre>`}
      ${it.rule_hits.length ? `<p class="small">${it.rule_hits.map(h => `${st(h.days < 0 ? "bad" : "warn", h.days < 0 ? "expired" : "due soon")} ${esc(h.phrase)}`).join(" ")}</p>` : ""}</div>`;
  };
  if (items.some(i => ["queued", "running"].includes(i.triage_state))) setTimeout(() => { if (TAB === "inbox") render(); }, 6000);
  return `<h1>Inbox and scanner</h1><p class="lede">Photograph paperwork with a phone. It's read, filed and checked against the red tags.</p>
    <div class="split"><div class="panel" style="display:flex;gap:18px;align-items:center">
      <img src="/api/qr?url=${encodeURIComponent(url)}" width="132" height="132" alt="QR code to open the scanner on a phone" style="border-radius:8px;background:#fff;padding:4px">
      <div><h3 style="margin:0 0 4px">Scan with your phone</h3><p class="small" style="margin:0">Point your camera at this code, then photograph a certificate, invoice or packing slip.</p><p class="small"><a href="/scan.html" target=_blank>${esc(url)}</a></p></div></div>
      <div class="panel"><h3 style="margin:0 0 6px">Or upload a file here</h3><form id="up" class="keybox" style="margin:0" onsubmit="upload(event)"><input type="file" id="upfile" accept="image/*,application/pdf,.docx,.xlsx,.csv,.txt,.eml" required><button class="btn">Send</button></form>
        <p class="small muted" style="margin-bottom:0">Photos are straightened and read on this server. Nothing goes to the AI if the data policy withholds it.</p></div></div>
    <h2>Arrivals <small>${items.length}</small></h2>
    ${items.length ? `<div class="stack">${items.map(card).join("")}</div>` : `<div class="invite"><div><h3>Nothing scanned yet</h3><p>Try a renewed certificate: if it’s Alumarel’s ISO 9001, it should offer to clear that red tag.</p></div></div>`}`;
};
async function retryTriage(id) { await post(`/api/inbox/${id}/retry`); toast("Checking it again"); render(); }
async function upload(e) {
  e.preventDefault();
  const f = $("#upfile").files[0]; if (!f) return;
  const fd = new FormData(); fd.append("file", f); fd.append("by", REVIEWER());
  toast("Uploading " + f.name + "…");
  const r = await fetch("/api/scan", { method: "POST", body: fd });
  if (!r.ok) { toast((await r.json().catch(() => ({}))).detail || "Upload failed"); return; }
  const it = await r.json(); toast(`Filed as ${it.id}. The AI is reading it.`); S.docs = null; render();
}

V.iso = async () => {
  const [r, living] = await Promise.all([api("/api/results/iso_readiness"), api("/api/living")]);
  const res = r.result;
  const rel = living.filter(x => x.clause && x.clause !== "-");
  const liveHtml = `<h2>Live evidence <small>registers re-checked against today's date</small></h2><div class="tags">${rel.map(hangtag).join("")}</div>`;
  if (!res) return `<h1>ISO 9001:2015 readiness</h1><p class="lede">Clauses 4 to 10, against Avonbrook's own records.</p>
    ${invite("iso_readiness", "Map every clause to the evidence", "Find what's in place, what's missing, what the auditor will ask, and draft the documents that don't exist yet.", "Assess clauses 4–10")}${liveHtml}`;
  const avg = Math.round(res.clauses.reduce((a, c) => a + c.score, 0) / res.clauses.length);
  const acts = res.clauses.flatMap(c => c.actions.map(a => ({ ...a, clause: c.clause })));
  const p1 = acts.filter(a => a.priority === "P1");
  const count = s => res.clauses.filter(c => c.status === s).length;
  return `<h1>ISO 9001:2015 readiness</h1><p class="lede">Clauses 4 to 10, checked against Avonbrook's own records.</p>
    <div class="split">
      <div class="hero" style="grid-template-columns:1fr;padding:18px">${dial(avg)}
        <div class="legend" style="justify-content:center">${st("met", `${count("met")} met`)} ${st("partly", `${count("partly")} partly`)} ${st("missing", `${count("missing")} missing`)} ${count("exclusion_questionable") ? st("critical", `${count("exclusion_questionable")} exclusion in doubt`) : ""}</div></div>
      <div class="panel"><h3 style="margin-top:0">What blocks Stage 1</h3>
        ${moreList(res.stage1_blockers, 3, b => `<div style="padding:8px 0;border-bottom:1px solid var(--rule-2)"><span>${esc(b.blocker)}</span>${why(cites(b.evidence), "Proof")}</div>`, "more blockers")}
        <div class="keybox"><button class="btn line" onclick="mockAudit()">Run a mock audit</button><button class="btn quiet" onclick="window.print()">Print report</button></div>
        <p class="small muted">${p1.length} priority-one actions, about ${p1.reduce((a, x) => a + (x.effort_days || 0), 0)} person-days.</p></div>
    </div>
    <h2>Clause by clause <small>click one to open it</small></h2>
    <div class="ledger">${res.clauses.map(clauseRow).join("")}</div>
    ${liveHtml}
    <details class="more"><summary>Full action plan (${acts.length} actions)</summary>
    <div class="tablewrap"><table class="table"><tr><th>Priority</th><th>Action</th><th>Clause</th><th>Owner</th><th class="num">Days</th><th></th></tr>
    ${acts.sort((a, b) => a.priority.localeCompare(b.priority)).map(a => `<tr><td>${st(a.priority === "P1" ? "high" : a.priority === "P2" ? "medium" : "low", a.priority)}</td><td>${esc(a.action)}</td><td class="num">${esc(a.clause)}</td><td>${esc(a.suggested_owner)}</td><td class="num">${esc(a.effort_days)}</td>
      <td>${a.draft_we_can_write ? `<button class="btn line sm" onclick='makeDraft(${J(a.draft_we_can_write)}, ${J(a.clause)})'>Draft it</button>` : ""}</td></tr>`).join("")}</table></div></details>`;
};
function clauseRow(c) {
  const col = c.score >= 85 ? "var(--pass)" : c.score >= 60 ? "var(--tag-yellow)" : "var(--tag-red)";
  const [cno, ...rest] = String(c.clause).split(" "), ctitle = c.title || rest.join(" ");   // the AI sometimes puts the name in "clause"
  return `<details class="clause"><summary><span class="cno">${esc(cno)}</span><span>${esc(ctitle)}</span>
      <span class="meter" title="${c.score}%"><i style="width:${c.score}%;background:${col}"></i></span><span style="text-align:right">${stw(c.status)}</span></summary>
    <div class="inside">
      <p style="font-size:15px">${esc(c.plain_summary)}</p>
      <h3>Gaps</h3>${c.gaps.length ? `<ul>${c.gaps.map(g => `<li>${esc(g.gap)}</li>`).join("")}</ul>` : `<p class="muted">None found.</p>`}
      ${why(`<h3>In place</h3><div>${cites(c.evidence_for)}</div><h3>Gap evidence</h3><div>${cites(c.gaps.flatMap(g => g.evidence))}</div><h3>The auditor will ask</h3><ul>${c.auditor_questions.map(q => `<li>${esc(q)}</li>`).join("")}</ul>`, "Evidence and auditor questions")}
      <h3>Do next</h3><ul>${c.actions.map(a => `<li>${st(a.priority === "P1" ? "high" : "medium", a.priority)} ${esc(a.action)} <span class="small muted">${esc(a.suggested_owner)}, about ${esc(a.effort_days)} days</span>
        ${a.draft_we_can_write ? ` <button class="btn line sm" onclick='makeDraft(${J(a.draft_we_can_write)}, ${J(c.clause)})'>Draft ${esc(a.draft_we_can_write)}</button>` : ""}</li>`).join("")}</ul>
      ${c.reuse?.length ? `<p class="small muted">The same evidence counts toward ${c.reuse.map(s => `<span class="tagline">${esc(s)}</span>`).join("")} <a href="#standards">See what carries over</a></p>` : ""}
      ${c.auditor_questions?.length ? `<p><button class="btn line sm" onclick='mockAudit(${J(c.clause.split(" ")[0])})'>Rehearse this clause with the auditor</button></p>` : ""}
      ${reviewBox("iso:" + c.clause, "Agree with this assessment?")}
    </div></details>`;
}
// Audit rehearsal: the auditor asks, a person answers in their own words, the AI checks the answer against the records.
let RQ = [];
async function mockAudit(clauseFilter) {
  const r = await api("/api/results/iso_readiness");
  const pool = r.result.clauses.filter(c => !clauseFilter || c.clause.startsWith(clauseFilter)).flatMap(c => c.auditor_questions.map(q => ({ q, c })));
  RQ = pool.sort(() => Math.random() - .5).slice(0, clauseFilter ? 3 : 4).map(x => ({ ...x, n: 0 }));
  drawer(`<h2 style="margin-top:0">Audit rehearsal</h2><p class="lede">Answer like it's audit day. The AI checks your answer against the records.</p>
    ${RQ.map((x, i) => `<div class="panel flat rq" id="rq${i}" style="margin-bottom:12px">${rqBody(i)}</div>`).join("")}
    <button class="btn line" onclick="mockAudit(${J(clauseFilter || "")})">New questions</button>`);
}
function rqBody(i) {
  const x = RQ[i];
  return `<div class="small muted">Clause ${esc(x.c.clause)}${x.n ? ` · follow-up ${x.n}` : ""}</div><p style="font-size:16px;font-weight:600;margin:6px 0 8px">“${esc(x.q)}”</p>
    <textarea id="ra${i}" rows="3" style="width:100%" placeholder="Your answer, as you'd say it to the auditor"></textarea>
    <div style="display:flex;gap:8px;margin-top:6px;flex-wrap:wrap"><button class="btn sm" onclick="rehearse(${i})">Check my answer</button><button class="btn quiet sm" onclick="rehearse(${i}, true)">I don't know</button></div>
    <div id="rr${i}"></div>`;
}
async function rehearse(i, dunno) {
  const x = RQ[i], answer = dunno ? "" : $(`#ra${i}`).value.trim();
  if (!dunno && !answer) return toast("Type an answer first, or press I don't know");
  $(`#rr${i}`).innerHTML = `<p class="small muted" id="rw${i}" style="margin-top:8px">The auditor is checking the records…</p><div class="skel"></div>`;
  try {
    const v = await postWait("/api/rehearse", { clause: x.c.clause, question: x.q, answer }, s => { const w = $(`#rw${i}`); if (w) w.textContent = `The auditor is checking the records… ${s} s`; });
    const tone = { accepted: ["approved", "Auditor accepts"], needs_evidence: ["due", "Show me the record"], finding: ["rejected", "That's a finding"] }[v.verdict] || ["due", v.verdict];
    x.last = v;
    $(`#rr${i}`).innerHTML = `<div style="margin-top:10px;padding-top:10px;border-top:1px solid var(--rule-2)">${st(tone[0], tone[1])}
      <p style="margin:8px 0"><b>Auditor:</b> ${esc(v.auditor_says)}</p>
      ${v.finding?.grade && v.finding.grade !== "none" ? `<div class="hangtag sev-${v.finding.grade === "major" ? "critical" : "high"}" style="margin:8px 0"><div class="stub"></div><div class="body"><div class="what">${esc(v.finding.grade)} nonconformity</div><div class="detail">${esc(v.finding.statement)}</div></div></div>` : ""}
      ${v.records_to_show?.length ? `<div class="small muted">What the records show</div><div>${cites(v.records_to_show)}</div>` : ""}
      <p class="small" style="margin:8px 0"><b>Coach:</b> ${esc(v.coaching)}</p>
      ${v.follow_up_question ? `<button class="btn line sm" onclick="followUp(${i})">Answer the follow-up: “${esc(v.follow_up_question.slice(0, 90))}${v.follow_up_question.length > 90 ? "…" : ""}”</button>` : ""}</div>`;
  } catch (e) { $(`#rr${i}`).innerHTML = `<p class="small" style="color:var(--bad)">${esc(e.message)}</p>`; }
}
function followUp(i) { const x = RQ[i]; x.q = x.last.follow_up_question; x.n++; $(`#rq${i}`).innerHTML = rqBody(i); $(`#ra${i}`).focus(); }

// Coach: each person's next steps, in the order that unblocks the most for the least work.
V.coach = async () => {
  const c = await api("/api/coach");
  if (!c.people.length) return `<h1>Coach</h1>${invite("iso_readiness", "Map the clauses first", "The coach builds each person's plan from the readiness assessment.", "Assess clauses 4–10")}`;
  const who = store.get("sfr_coach", c.people[0].name), p = c.people.find(x => x.name === who) || c.people[0];
  const top = c.people[0], share = Math.round(100 * top.effort_days / Math.max(1, c.total_effort));
  const byId = Object.fromEntries(p.tasks.map(t => [t.id, t]));
  const groups = [["P1", "Before the Stage 1 audit can happen"], ["P2", "Next"], ["P3", "When there's time"]];
  const row = t => `<div class="task ${t.done ? "done" : ""}"><label><input type="checkbox" ${t.done ? "checked" : ""} onchange='taskDone(${J(t.id)}, this.checked)' aria-label="Mark done">
      <span>${esc(t.action)}</span></label><div class="small muted" style="margin:4px 0 0 28px">${st(t.priority === "P1" ? "high" : t.priority === "P2" ? "medium" : "low", t.priority)} <a href="#iso">clause ${esc(t.clause.split(" ")[0])}</a> · about ${esc(t.effort_days)} day${t.effort_days == 1 ? "" : "s"}${t.done ? ` · done by ${esc(t.done_by)} ${esc(t.done_at)}` : ""}
      ${t.draft && !t.done ? ` <button class="btn line sm" onclick='makeDraft(${J(t.draft)}, ${J(t.clause)})'>Draft ${esc(t.draft.length > 48 ? t.draft.slice(0, 46) + "…" : t.draft)}</button>` : ""}</div></div>`;
  return `<h1>Coach</h1>
    <p class="lede">Who does what before the audit on ${esc(c.audit_date)}.</p>
    <div class="panel" style="border-left:4px solid var(--tag-yellow)"><div class="cols" style="grid-template-columns:repeat(auto-fit,minmax(150px,1fr))">
      <div><div class="big num">${c.total_effort}</div><div class="small muted">days of work left</div></div>
      <div><div class="big num">${c.days_left}</div><div class="small muted">days to Stage 1</div></div>
      <div><div class="big num" style="color:${top.days_per_week > 3 ? "var(--bad)" : "inherit"}">${top.days_per_week}</div><div class="small muted">days a week for ${esc(top.name.split(" ")[0])}</div></div></div>
      <p style="margin:12px 0 0">${top.days_per_week > 3 ? `<b>${esc(top.name)} carries ${share}% of the work.</b> Hand some off, or the date slips.` : `On pace to make the date.`}</p></div>
    <div class="seg" role="tablist" style="margin-top:18px;flex-wrap:wrap">${c.people.map(x => `<button class="${x.name === p.name ? "on" : ""}" onclick='store.set("sfr_coach", ${J(x.name)}); render()'>${esc(x.name)} <span class="muted">${x.open}</span></button>`).join("")}</div>
    <div class="panel" style="margin-top:14px">
      <div class="small muted">${esc(p.role || "Named in the action plan")}</div><h2 style="margin:4px 0">${esc(p.name)}</h2>
      <p class="small" style="margin:0">${p.open} open · ${p.done} done · about ${p.effort_days} days of work</p>
      ${p.first.length ? `<h3 style="margin-top:16px">Start here</h3>${p.first.map(id => row(byId[id])).join("")}` : `<p>Everything on this list is done.</p>`}
      ${groups.map(([pr, label]) => { const ts = p.tasks.filter(t => t.priority === pr && !p.first.includes(t.id)); return ts.length ? `<details class="more"><summary>${label} (${ts.length})</summary>${ts.map(row).join("")}</details>` : ""; }).join("")}
    </div>
    <p><button class="btn line sm" onclick="mockAudit()">Start an audit rehearsal</button></p>`;
};
async function taskDone(id, done) { await post("/api/coach/done", { id, done, by: REVIEWER() }); toast(done ? `Done, signed by ${REVIEWER()}` : "Reopened"); render(); }

// Beyond ISO 9001: how much of the same evidence carries over.
V.standards = async () => {
  const s = await api("/api/standards");
  return `<h1>Beyond ISO 9001</h1>
    <p class="lede">How much of this work counts again for the next standard.</p>
    <div class="cols" style="grid-template-columns:repeat(auto-fit,minmax(min(100%,420px),1fr))">
    ${s.standards.map(x => `<div class="panel">
      <div class="small muted">${esc(x.what)}</div><h2 style="margin:4px 0 6px">${esc(x.standard)}</h2>
      <p class="small" style="margin:0 0 12px">${esc(x.why)}</p>
      <div class="meter" aria-label="${x.share_pct}% of ISO 9001 clauses shared" style="height:10px;border-radius:6px;background:var(--sunk);overflow:hidden"><div style="height:100%;width:${x.share_pct}%;background:var(--dye)"></div></div>
      <div class="cols" style="grid-template-columns:1fr 1fr;margin-top:10px">
        <div><div class="big num">${x.share_pct}%</div><div class="small muted">carries over (${x.shared_clauses.length} of ${s.iso9001_clauses} clauses)</div></div>
        <div><div class="big num">${x.shared_readiness}%</div><div class="small muted">ready today</div></div></div>
      ${why(`<h3>What it adds</h3><ul class="small" style="margin:0;padding-left:18px">${x.adds.map(a => `<li>${esc(a)}</li>`).join("")}</ul>
      <h3>Already in Avonbrook's files</h3><div>${x.on_file.map(f => `<button class="cite" onclick='openDoc(${J(f.doc_id)})'>${esc(f.path.split("/").pop())}</button>`).join("")}</div>`, "What it adds")}
    </div>`).join("")}</div>`;
};
async function makeDraft(kind, clause) {
  drawer(`<h2 style="margin-top:0">Drafting ${esc(kind)}</h2><p class="muted">Pre-filling it from Avonbrook's records…</p><div class="skel"></div><div class="skel" style="width:85%"></div><div class="skel" style="width:60%"></div>`);
  try {
    const d = await postWait("/api/draft", { kind, clause }, s => { const m = $("#drawer-body .muted"); if (m) m.textContent = `Pre-filling it from Avonbrook’s records… ${s} s. Drafts can take a few minutes on this model; you can close this and come back.`; });
    window._draft = d;
    drawer(`<h2 style="margin-top:0">${esc(d.title)}</h2><p class="small muted">${esc(d.doc_number_suggestion)}. Draft for the Quality Coordinator to review.</p>
      <div class="keybox"><button class="btn" onclick="downloadDraft()">Download as Word</button></div>
      <p>${esc(d.purpose)}</p><div class="panel flat md">${md(d.body_markdown)}</div>
      <h3>Filled in from</h3><div>${cites(d.filled_from)}</div>
      <h3>Answer these before approving</h3><ol>${d.open_questions_for_human.map(q => `<li>${esc(q)}</li>`).join("")}</ol>
      ${reviewBox("draft:" + kind, "Approve this draft for use?")}`);
  } catch (e) { drawer(`<h2 style="margin-top:0">Couldn't draft ${esc(kind)}</h2><p>${esc(e.message)}</p>`); }
}
async function downloadDraft() {
  const r = await fetch("/api/draft/docx", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(window._draft) });
  const a = document.createElement("a"); a.href = URL.createObjectURL(await r.blob());
  a.download = (window._draft.doc_number_suggestion || "draft") + ".docx"; a.click(); toast("Downloaded " + a.download);
}
function md(s) {
  const lines = esc(s || "").split("\n"); let out = "", tb = false, ul = false;
  for (const l of lines) {
    if (/^\s*\|/.test(l)) { if (/^\s*\|[\s:|-]+\|\s*$/.test(l)) continue; if (!tb) { out += "<table>"; tb = true; } out += "<tr>" + l.trim().replace(/^\||\|$/g, "").split("|").map(c => `<td>${c.trim()}</td>`).join("") + "</tr>"; continue; }
    if (tb) { out += "</table>"; tb = false; }
    if (/^\s*([-*]|\d+\.)\s/.test(l)) { if (!ul) { out += "<ul>"; ul = true; } out += `<li>${l.replace(/^\s*([-*]|\d+\.)\s/, "")}</li>`; continue; }
    if (ul) { out += "</ul>"; ul = false; }
    const h = l.match(/^(#{1,4})\s(.*)/);
    out += h ? `<h${h[1].length + 1}>${h[2]}</h${h[1].length + 1}>` : l.trim() ? `<p>${l}</p>` : "";
  }
  if (tb) out += "</table>"; if (ul) out += "</ul>";
  return out.replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/\[TO CONFIRM\]/g, "<mark>[TO CONFIRM]</mark>");
}

let PART = store.get("sfr_part", "AMB-240");
V.trade = async () => {
  const [inp, c, us, rd] = await Promise.all([api("/api/results/trade_inputs"), api(`/api/cusma/${PART}`), api(`/api/us-tariff/${PART}`).catch(() => null), api("/api/ready").catch(() => ({ parts: [] }))]);
  const ready = rd.parts.find(r => r.part === PART);
  const hs = inp.result?.finished_goods_hs?.find(h => h.part === PART);
  const parts = ["AMB-210", "AMB-220", "AMB-230", "AMB-240", "AMB-250"];
  const orig = c.lines.filter(l => l.originating).reduce((a, l) => a + l.ext_cad, 0);
  const unp = c.lines.filter(l => !l.originating && ["unproven", "unknown", "conflicting", "not_checked"].includes(l.status) && /unknown|unproven/i.test(l.origin_used + l.status)).reduce((a, l) => a + l.ext_cad, 0);
  const non = c.vnm_cad - unp, conv = c.price_cad - c.material_cad;
  const pct = v => (100 * v / c.price_cad).toFixed(1);
  const mp = (S.money?.parts || []).find(p => p.part === PART);
  return `<h1>CUSMA content</h1>
    <p class="lede">Every input traced to its proof. Unproven counts against you.</p>
    <div class="seg" role="tablist">${parts.map(p => `<button class="${p === PART ? "on" : ""}" onclick='PART=${J(p)};store.set("sfr_part",PART);render()'>${p}</button>`).join("")}</div>
    ${ready ? readyPanel(ready) : ""}
    <div class="split" style="margin-top:16px">
      <div class="panel"><div class="small muted">${esc(c.customer)} buys ${mp ? `about ${mp.volume.toLocaleString("en-CA")} a year at ${cad(c.price_cad)}: <b>${cad(mp.sales_cad)} a year</b>` : `this at ${cad(c.price_cad)}`}</div><h2 style="margin:4px 0 10px">${esc(c.name)}</h2>
        ${mp?.unproven_per_year_cad ? `<p class="small" style="margin:0 0 10px;color:var(--bad)">${cad(mp.unproven_per_part_cad)} a part has no proof of origin: <b>${cad(mp.unproven_per_year_cad)} a year</b> counted against Avonbrook.</p>` : ""}
        <div class="valuebar" aria-label="Where the price goes">
          <span class="conv" style="width:${pct(conv)}%" title="Labour, overhead and margin">${pct(conv) > 14 ? "made at Avonbrook" : ""}</span><span class="orig" style="width:${pct(orig)}%" title="Proven North American inputs">${pct(orig) > 14 ? "N.A. inputs" : ""}</span><span class="non" style="width:${pct(non)}%" title="Non-CUSMA inputs">${pct(non) > 14 ? "non-CUSMA" : ""}</span><span class="unp" style="width:${pct(unp)}%" title="Origin unproven">${pct(unp) > 14 ? "unproven" : ""}</span></div>
        <div class="legend"><span><i style="background:var(--dye)"></i>Made at Avonbrook ${conv.toFixed(2)}</span><span><i style="background:var(--pass)"></i>Proven North American ${orig.toFixed(2)}</span><span><i style="background:var(--tag-red)"></i>Non-CUSMA ${non.toFixed(2)}</span><span><i style="background:#E0703A"></i>Origin unproven ${unp.toFixed(2)}</span></div>
      </div>
      <div class="panel"><div class="cols" style="grid-template-columns:repeat(auto-fit,minmax(130px,1fr))">
        <div><div class="big num">${c.rvc_transaction_value_pct}%</div><div class="small muted">of the ${cad(c.price_cad)} price is North American. CUSMA uses this to decide if the part crosses duty-free.</div></div>
        <div><div class="big num">${c.rvc_net_cost_pct_approx}%</div><div class="small muted">the same share worked out on cost instead of price (rough)</div></div>
        <div><div class="big num">${c.canadian_content_pct}%</div><div class="small muted">of the price is made in Canada</div></div></div>
        ${why(`<p class="small muted" style="margin:0">${esc(c.formula)} Canadian content = (work done in Stratford ${c.made_in_canada_cad.toFixed(2)} + inputs proven Canadian ${c.canadian_inputs_cad.toFixed(2)}) / price.</p>`, "How it's calculated")}</div>
    </div>
    ${hs ? `<div class="panel" style="margin-top:14px"><div style="display:flex;gap:10px;align-items:baseline;flex-wrap:wrap"><h3 style="margin:0">Suggested HS ${esc(hs.suggested_hs6)}</h3>${st("to_confirm", "broker to confirm")}<span class="small muted">${Math.round(hs.confidence * 100)}% confident</span></div>
      ${why(`<p>${esc(hs.reasoning)}</p><p class="small muted">Also considered ${hs.alternatives.map(esc).join(", ")}</p><div>${cites(hs.codes_seen_in_documents)}</div>`, "Why this code")}${reviewBox("hs:" + PART, "Confirm this code?")}</div>` : ""}
    ${c.customer === "Brennick" ? `<p class="small" style="margin-top:12px"><a href="#customers">Publish to Brennick's portal</a></p>` : ""}
    ${c.tariff_shift_flags.map(f => `<div class="hangtag sev-high" style="margin-top:10px"><div class="stub"></div><div class="body"><div class="what">Tariff-shift screen</div><div class="detail">${esc(f.why)}</div></div></div>`).join("")}
    ${inp.result ? "" : `<div style="margin-top:14px">${invite("trade_inputs", "Check every origin against the paperwork", "Right now origins come from the BOM spreadsheet alone. The trace reads invoices, mill certs, supplier certifications and carton photos for each input.", "Trace origins")}</div>`}
    ${us?.applies ? usTariffPanel(us) : ""}
    <h2>Inputs <small>change an origin to see the content move</small></h2>
    <div class="tablewrap"><table class="table"><tr><th>Input</th><th>Supplier</th><th class="num">CAD</th><th>Origin used</th><th>Evidence</th><th>Your call</th></tr>
    ${c.lines.map(l => `<tr><td><b>${esc(l.pn)}</b><div class="small muted">${esc(l.desc)}</div><div class="small muted">HS ${esc(l.hs)}</div></td><td>${esc(l.supplier)}</td><td class="num">${l.ext_cad.toFixed(2)}</td>
      <td>${esc(l.origin_used)}<div>${st(l.originating ? "originating" : "non-orig", l.originating ? "originating" : "not originating")}</div><div class="small muted">${esc(l.basis)}</div></td>
      <td style="max-width:360px">${stw(l.status)}${why(`${l.issues.map(i => `<div class="small" style="margin-top:3px">${esc(i)}</div>`).join("")}<div>${cites(l.evidence)}</div>${l.next_step ? `<div class="small" style="margin-top:4px"><b>Next:</b> ${esc(l.next_step)}</div>` : ""}`, "Proof")}</td>
      <td><select aria-label="Origin for ${esc(l.pn)}" onchange='setOrigin(${J(l.pn)}, this.value)'><option value="">Follow evidence</option>${["Canada", "USA", "Mexico", "Taiwan", "South Korea", "China", "Unknown"].map(o => `<option ${l.basis.startsWith("human") && l.origin_used === o ? "selected" : ""}>${o}</option>`).join("")}</select></td></tr>`).join("")}
    </table></div>
    <p class="small muted">${esc(c.disclaimer)}</p>`;
};
// U.S. tariffs for a part Brennick imports: which measure applies, the Section 232 metal data, and the April reply checked.
function usTariffPanel(t) {
  const m = t.metal, kg = v => v == null ? "—" : `${v} kg`;
  const ask = q => `<label class="usq"><span>${esc(q.label)}</span>
      <select onchange='setTariff(${J(t.part)}, ${J(q.key)}, this.value)' aria-label="${esc(q.label)}">${["not checked", "yes", "no"].map(o => `<option ${q.answer === o ? "selected" : ""}>${o}</option>`).join("")}</select>
      ${q.by ? `<span class="small muted">${esc(q.by)}, ${esc(q.at)}</span>` : `<span class="small muted">ask the broker</span>`}</label>`;
  const tick = l => l.melt_proven ? `<span class="ck verified">✓ mill cert</span>` : l.partly ? `<span class="ck partial">≈ some lots</span>` : `<span class="ck not_found">✗ none</span>`;
  return `<h2>U.S. tariffs <small>Brennick imports ${esc(t.part)} as ${esc(t.customer_pn)}</small></h2>
    <div class="cols us" style="grid-template-columns:repeat(auto-fit,minmax(min(100%,320px),1fr))">
      <div class="panel"><h3 style="margin-top:0">Which tariff applies</h3>
        <div class="codes">${t.measure.codes.map(x => `<div><span class="small muted">${esc(x.who)}</span><b class="num">${esc(x.hs)}</b>${srcChip(x.source)}</div>`).join("")}</div>
        <p class="small" style="margin:8px 0">The importer's code decides. ${t.measure.conflict ? st("critical", "codes disagree") : ""}</p>
        ${t.measure.questions.map(ask).join("")}
        <p class="small" style="margin:10px 0 0;color:var(--bad)"><b>A CUSMA certificate does not remove Section 338's 50%.</b> ${srcChip(t.measure.bulletin)}${t.measure.myth ? ` <span class="muted">The office was told it does:</span> ${srcChip(t.measure.myth)}` : ""}</p>
      </div>
      <div class="panel"><h3 style="margin-top:0">Section 232 metal, per part</h3>
        <div class="metal">
          <div><b class="num">${kg(m.net_kg)}</b><span>net, drawing rev ${esc(m.drawing?.rev || "?")}</span>${srcChip(m.drawing?.source)}</div>
          <div><b class="num">${kg(m.steel_kg)}</b><span>steel weighed</span></div>
          <div><b class="num">${kg(m.alu_kg)}</b><span>aluminium</span></div>
          <div class="${m.unweighed_kg > 0 ? "warn" : ""}"><b class="num">${kg(m.unweighed_kg)}</b><span>not weighed: ${m.unweighed.length} parts</span></div>
        </div>
        ${why(`<table class="table"><tr><th>Input</th><th class="num">kg</th><th>Melted / cast in</th><th>Proof</th></tr>${m.lines.filter(l => l.kind !== "coating").map(l => `<tr><td><b>${esc(l.pn)}</b><div class="small muted">${esc(l.kind)}</div></td><td class="num">${l.kg ?? `<span class="muted">${esc(l.qty)}</span>`}</td><td class="small">${esc(l.melt)}</td><td>${tick(l)}${cites(l.evidence.slice(0, 1))}</td></tr>`).join("")}</table>`, "Melt country by input")}
      </div>
    </div>
    ${t.reply ? `<div class="panel" style="margin-top:12px"><div class="card-head"><h3 style="margin:0;flex:1">April reply to Brennick</h3>${t.flags.length ? st("critical", `${t.flags.length} to fix`) : st("approved", "matches the evidence")}${srcChip(t.reply.source)}</div>
      <p class="small muted" style="margin:6px 0 8px">Sent: steel ${t.reply.steel_kg} kg, aluminium ${t.reply.alu_kg} kg · steel from ${esc(t.reply.steel_country)} · aluminium from ${esc(t.reply.alu_country)}</p>
      ${t.flags.map(f => `<div class="flagrow"><span class="ck not_found">✗</span><span>${esc(f.what)}</span>${srcChip(f.source)}</div>`).join("")}</div>` : ""}
    ${t.if_halved_cad ? `<p class="small" style="margin-top:10px">If Brennick's volume halves: <b style="color:var(--bad)">${cad(t.if_halved_cad)} a year</b> less on this part. ${srcChip(t.meg)}</p>` : ""}`;
}
async function setTariff(part, question, answer) {
  await post(`/api/us-tariff/${part}`, { question, answer, by: REVIEWER() });
  toast(`${part}: ${answer}, recorded by ${REVIEWER()}`); render();
}
async function setOrigin(pn, origin) {
  if (!origin) await api(`/api/origin/${encodeURIComponent(pn)}`, { method: "DELETE" });
  else await post("/api/origin", { pn, origin, by: REVIEWER(), note: "set in CUSMA content" });
  toast(origin ? `${pn} set to ${origin} by ${REVIEWER()}` : `${pn} follows the evidence again`); render();
}

V.passport = async () => {
  const r = await api("/api/results/passport_amb230");
  const head = `<h1>Product passport, AMB-230</h1><p class="lede">What the EU buyer sees behind the QR code.</p>`;
  if (!r.result) return head + invite("passport_amb230", "Build the passport from the evidence", "Fill every field the EU buyer asked for and check the current draft spreadsheet against its sources.", "Build passport");
  const url = location.origin + "/passport/AMB-230", f = r.result.fields;
  const n = s => f.filter(x => x.status === s).length;
  const approved = f.filter(x => (S.reviews["passport:" + x.key] || []).slice(-1)[0]?.decision === "approved").length;
  return `${head}
    <div class="split"><div class="panel">
      <div class="legend" style="margin-top:0">${stw("evidenced")} ${n("evidenced")} ${stw("typical_value_only")} ${n("typical_value_only")} ${stw("conflict")} ${n("conflict")} ${stw("missing")} ${n("missing")} ${stw("to_confirm")} ${n("to_confirm")}</div>
      <p class="small muted">${approved} of ${f.length} fields approved for publishing.</p>${why(`<p>${esc(r.result.summary)}</p>`, "AI summary")}</div>
      <div class="panel" style="display:flex;gap:16px;align-items:center"><img src="/api/qr?url=${encodeURIComponent(url)}" width="120" height="120" alt="QR code for the public passport" style="border-radius:8px;background:#fff;padding:4px">
        <div><b>Public page</b><div class="small"><a href="${url}" target=_blank>${esc(url)}</a></div><div class="small muted">Shows approved, public fields only.</div></div></div></div>
    <h2>Fields</h2><div class="stack">
    ${f.map(x => `<div class="panel flat"><div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap"><b style="flex:1">${esc(x.label)}</b>${stw(x.status)}<span class="tagline">${x.public ? "public" : "internal only"}</span></div>
      <p style="margin:6px 0;font-size:15px">${esc(x.value)}</p>${why(`${x.note ? `<p class="small muted" style="margin:0">${esc(x.note)}</p>` : ""}<div>${cites(x.evidence)}</div>`, "Proof")}${reviewBox("passport:" + x.key)}</div>`).join("")}</div>`;
};

function conflictCard(c) {
  return `<div class="panel flat card">${reasonTop(c.severity, reasonOf(c.title).reason, c.why_it_matters || reasonOf(c.title).why, c.title,
      stakeChip(c.title + " " + c.what_disagrees) + c.affects.map(a => `<span class="tagline">${esc(a.replaceAll("_", " "))}</span>`).join(""))}
    ${why(`<p style="margin:0 0 4px">${esc(c.what_disagrees)}</p>
    <div>${cites(c.evidence)}</div><p class="small" style="margin:8px 0 0"><b>Next step:</b> ${esc(c.recommended_action)} <span class="muted">Decided by ${esc(c.who_should_decide)}.</span></p>`)}
    ${reviewBox("conflict:" + c.title.slice(0, 60))}</div>`;
}
V.conflicts = async () => {
  const [r, s] = await Promise.all([api("/api/results/conflicts"), api("/api/sentinel")]);
  if (r.result) r.result.conflicts = r.result.conflicts.filter(conflictInTrack);
  if (TRACK() === "trade") { s.payables = []; s.revisions = []; }
  return `<h1>Contradictions</h1><p class="lede">Where documents disagree with each other or with the website.</p>
    <h2>Found by rules <small>no AI</small></h2><div class="stack">
    ${moreList([...s.register_vs_source.map(x => `<div class="panel flat card">${reasonTop("critical", "Certificate expired", reasonOf("expired").why,
        `${x.supplier}: the approved supplier list says “${x.register_says}”, but the certificate ${x.source_says}.`, `<span class="tagline">ISO 9001 clause 8.4</span>`)}
      ${why(`<p class="small" style="margin:0 0 6px">${esc(x.detail)}</p><div>${cites([{ doc_id: x.doc_id, quote: x.quote, path: x.path, check: "verified" }])}</div>`)}${reviewBox("rule:asl:" + x.supplier)}</div>`),
    ...s.payables.map(p => `<div class="panel flat card">${reasonTop(p.severity, "Possible double payment", "Money may have gone out twice for one delivery. Accounts payable needs to check before the books close.",
        `${p.vendor}: two entries look like the same invoice.`, `<span class="tagline">payables</span>`)}
      ${why(`<table class="table"><tr><th>Entry</th><th>Invoice</th><th class="num">Total</th><th>Paid</th></tr>${p.entries.map(e => `<tr><td class="num">${e.entry}</td><td>${esc(e.invoice)}</td><td class="num">${e.total} ${esc(e.cur)}</td><td>${esc(e.paid)}</td></tr>`).join("")}</table>`)}
      ${reviewBox("rule:ap:" + p.entries.map(e => e.entry).join("-"))}</div>`),
    ...s.revisions.map(v => `<div class="panel flat card">${reasonTop("medium", "Two versions of one document", "People may be working from the wrong copy.", v.note, `<span class="tagline">ISO 9001 clause 7.5</span>`)}
      ${why(`<div>${v.files.map(f => `<button class="cite" onclick='openDoc(${J(f.doc_id)})'><b>${esc(f.doc_id)}</b><span>${esc(f.path.split("/").pop())}</span></button>`).join("")}</div>`, "Files")}</div>`)], 4, h => h)}</div>
    <h2>Found by the AI <small>every quote checked</small></h2>
    ${r.result ? `<div class="stack">${moreList(r.result.conflicts, 8, conflictCard)}</div>` : invite("conflicts", "Cross-read all 200 documents", "Compare invoices, certificates, drawings, emails and the website against each other, in English and French.", "Find contradictions")}`;
};

V.evidence = async () => {
  const docs = S.docs = await api("/api/corpus");
  const types = [...new Set(docs.map(d => d.catalog?.doc_type || d.kind))].sort();
  return `<h1>Evidence room</h1><p class="lede">All ${docs.length} files and web pages, each with the ID findings cite.</p>
    <div class="keybox" style="margin-bottom:12px"><input type="search" id="q" placeholder="Filter by file, part number, supplier…" oninput="filterDocs()">
      <select id="qt" onchange="filterDocs()"><option value="">All types</option>${types.map(t => `<option>${esc(t)}</option>`).join("")}</select></div>
    <div class="tablewrap"><table class="table" id="docs"><tr><th>ID</th><th>Document</th><th>Type</th><th>Standing</th><th>AI may read</th></tr>
    ${docs.map(d => { const c = d.catalog || {}; return `<tr class="row-link" data-t="${esc(c.doc_type || d.kind)}" data-s="${esc((d.path + " " + (c.part_numbers || []).join(" ") + " " + (c.summary_en || "") + " " + (c.parties || []).join(" ")).toLowerCase())}" onclick='openDoc(${J(d.id)})'>
      <td class="num muted">${d.id}</td><td><b>${esc(d.path.split("/").pop())}</b><div class="small muted">${esc(c.summary_en || d.path.split("/").slice(0, -1).join(" / ") || "website")}</div></td>
      <td class="small">${esc((c.doc_type || d.kind).replaceAll("_", " "))}${c.language && c.language !== "en" ? ` <span class="tagline">${esc(c.language)}</span>` : ""}</td>
      <td>${c.standing ? stw(c.standing) : ""}${d.exact_duplicate_of ? st("warn", "copy of " + d.exact_duplicate_of) : ""}${c.standing_note ? `<div class="small muted">${esc(c.standing_note)}</div>` : ""}</td>
      <td onclick="event.stopPropagation()">${d.kind === "file" ? `<label class="small" style="display:flex;gap:6px;align-items:center"><input type="checkbox" ${d.blocked ? "" : "checked"} onchange='setPrivacy(${J(d.path)}, !this.checked)'>${d.blocked ? `<span class="st bad">withheld</span>` : "yes"}</label>${d.blocked ? `<div class="small muted">${esc(d.block_reason)}</div>` : ""}` : `<span class="small muted">public</span>`}</td></tr>`; }).join("")}
    </table></div>`;
};
function filterDocs() {
  const q = $("#q").value.toLowerCase(), t = $("#qt").value;
  document.querySelectorAll("#docs tr[data-s]").forEach(tr => tr.style.display = (!q || tr.dataset.s.includes(q)) && (!t || tr.dataset.t === t) ? "" : "none");
}
async function setPrivacy(path, blocked) {
  try { await post("/api/privacy", { path, blocked, reason: blocked ? "blocked by " + REVIEWER() : "" }); }
  catch (e) { return toast(e.message); }
  toast(blocked ? "Withheld from AI" : "AI may read this file"); S.docs = null; render();
}

V.control = async () => {
  const [log, docs, rv, acc] = await Promise.all([api("/api/egress"), api("/api/corpus"), api("/api/reviews"), api("/api/access")]);
  const tin = log.reduce((a, x) => a + x.input_tokens + x.cache_read_tokens + x.cache_write_tokens, 0);
  const cached = log.reduce((a, x) => a + x.cache_read_tokens, 0);
  const withheld = docs.filter(d => d.blocked);
  const decisions = Object.entries(rv).flatMap(([k, h]) => h.map(x => ({ k, ...x }))).sort((a, b) => b.at.localeCompare(a.at));
  return `<h1>Data control</h1><p class="lede">What the AI may read, and a record of everything it did.</p>
    <div class="cols">
      <div class="panel"><div class="small muted">Withheld from AI</div><div class="big num">${withheld.length}</div><div class="small">${withheld.map(d => esc(d.path.split("/").pop())).join(", ") || "none"}</div></div>
      <div class="panel"><div class="small muted">AI calls</div><div class="big num">${log.length}</div><div class="small">${tin.toLocaleString()} tokens read, ${tin ? Math.round(100 * cached / tin) : 0}% from cache</div></div>
      <div class="panel"><div class="small muted">Agent calls through MCP</div><div class="big num">${acc.length}</div><div class="small">Agents get tools, never the folder</div></div>
      <div class="panel"><div class="small muted">Human decisions</div><div class="big num">${decisions.length}</div><div class="small">Saved in <code>data/store/reviews.json</code></div></div>
    </div>
    <h2>AI provider <small>${esc(S.status?.provider === "openai" ? "OpenAI-compatible gateway" : "Anthropic")} · ${esc(S.status?.model || "")}</small></h2>
    <div class="panel">${keyBox()}</div>
    <details class="more"><summary>What left the building (${log.length} AI calls)</summary>
    <div class="tablewrap"><table class="table"><tr><th>When</th><th>Why</th><th>Model</th><th class="num">Files</th><th class="num">New tokens</th><th class="num">Cached</th><th class="num">Out</th></tr>
    ${log.slice().reverse().map(x => `<tr><td class="num">${esc(x.ts)}</td><td>${esc(x.purpose.replaceAll("_", " "))}</td><td class="small">${esc(x.model)}</td><td class="num">${x.files_sent}</td><td class="num">${(x.input_tokens + x.cache_write_tokens).toLocaleString()}</td><td class="num">${x.cache_read_tokens.toLocaleString()}</td><td class="num">${x.output_tokens.toLocaleString()}</td></tr>`).join("") || `<tr><td colspan=7 class="muted">Nothing has been sent to an AI model yet.</td></tr>`}</table></div></details>
    <details class="more"><summary>Agent calls through MCP (${acc.length})</summary>
    <div class="tablewrap"><table class="table"><tr><th>When</th><th>Tool</th><th>Asked for</th></tr>
    ${acc.slice(-25).reverse().map(x => `<tr><td class="num">${esc(x.ts)}</td><td>${esc(x.tool.replaceAll("_", " "))}</td><td class="small">${esc(JSON.stringify(x.args))}</td></tr>`).join("") || `<tr><td colspan=3 class="muted">No agent has connected yet.</td></tr>`}</table></div></details>
    <details class="more"><summary>Decision log (${decisions.length})</summary>
    <div class="tablewrap"><table class="table"><tr><th>When</th><th>Item</th><th>Decision</th><th>By</th><th>Note</th></tr>
    ${decisions.map(d => `<tr><td class="num">${esc(d.at)}</td><td>${esc(d.k)}</td><td>${stw(d.decision)}</td><td>${esc(d.by)}</td><td>${esc(d.note)}</td></tr>`).join("") || `<tr><td colspan=5 class="muted">No decisions yet.</td></tr>`}</table></div></details>`;
};

// Customer portal: what Brennick's buyer sees, and the requests they send.
const STATEMENTS = ["Originating under CUSMA", "Not originating", "Under review"];
V.customers = async () => {
  const [reqs, pub, portal] = await Promise.all([api("/api/requests"), api("/api/published"), api("/api/portal?c=Brennick")]);
  const figs = await Promise.all(portal.parts.map(p => api(`/api/cusma/${p.part}`)));
  const open = reqs.filter(r => r.status !== "answered"), done = reqs.filter(r => r.status === "answered");
  const reqCard = r => `<div class="panel" style="margin-bottom:10px">
      <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap"><b>${esc(r.kind)}</b>${r.part ? `<span class="small muted">${esc(r.part)}</span>` : ""}${st(r.status === "answered" ? "done" : "due", r.status === "answered" ? "answered" : "open")}<span class="small muted" style="margin-left:auto">${esc(r.id)} · ${esc(r.by)} · ${esc(r.at)}</span></div>
      ${r.message ? `<p style="margin:8px 0 0">${esc(r.message)}</p>` : ""}
      ${r.status === "answered"
        ? `<div class="small" style="margin-top:8px;color:var(--ink-2)"><b>${esc(r.answered_by)}:</b> ${esc(r.reply)}${r.doc_id ? ` <span class="muted">(sent ${esc(r.doc_id)}, ${esc(r.doc_name)})</span>` : ""}</div>`
        : `<div style="margin-top:10px"><textarea id="rep-${esc(r.id)}" rows="2" style="width:100%" placeholder="Reply to ${esc(portal.name)}"></textarea>
          <div style="display:flex;gap:8px;margin-top:6px;flex-wrap:wrap"><input id="doc-${esc(r.id)}" size="10" placeholder="Attach e.g. D045" aria-label="Evidence room file ID to attach">
          <button class="btn sm" onclick='answerReq(${J(r.id)})'>Send reply</button><span class="small muted" style="align-self:center">Attach a file by its evidence-room ID. Withheld files can't be sent.</span></div></div>`}
    </div>`;
  return `<h1>Customer portal</h1>
    <p class="lede">${esc(portal.name)} sees only what you publish here.</p>
    <p><a class="btn line" style="text-decoration:none" href="/portal.html?c=Brennick" target="_blank" rel="noopener">See what Brennick sees</a></p>
    <div class="panel flat" style="margin-bottom:14px"><b>Brennick's AI agent can ask too:</b> <code class="small">${esc(location.origin)}/buyer/brennick/mcp</code></div>
    <h2>Requests from customers <small>${open.length} open</small></h2>
    ${open.map(reqCard).join("") || `<p class="small muted">No open requests. When Brennick asks for a certificate, it lands here.</p>`}
    <h2>Origin statements <small>published to ${esc(portal.name)}</small></h2>
    <div class="cols" style="grid-template-columns:repeat(auto-fit,minmax(min(100%,380px),1fr))">
    ${portal.parts.map((p, i) => { const c = figs[i], cur = pub.cusma[p.part]; return `<div class="panel">
        <div class="small muted">${esc(p.part)} · their PN ${esc(p.customer_pn)}</div><h3 style="margin:4px 0">${esc(p.name)}</h3>
        <p class="small">Today's estimate: <b>${c.rvc_transaction_value_pct}%</b> transaction value, <b>${c.rvc_net_cost_pct_approx}%</b> net cost. <a href="#trade" onclick='PART=${J(p.part)};store.set("sfr_part",PART)'>Check the inputs</a></p>
        ${cur ? `<p class="small">${st(cur.statement.startsWith("Originating") ? "approved" : cur.statement === "Not originating" ? "rejected" : "due", "published")} <b>${esc(cur.statement)}</b> on ${esc(cur.at)} by ${esc(cur.by)} at ${cur.rvc_tv}%. <button class="btn quiet sm" onclick='unpublish(${J(p.part)})'>Withdraw</button></p>` : `<p class="small muted">Nothing published. Brennick sees "Not published yet".</p>`}
        <select id="stmt-${esc(p.part)}" aria-label="Origin statement for ${esc(p.part)}">${STATEMENTS.map(s => `<option ${(cur?.statement || "Under review") === s ? "selected" : ""}>${s}</option>`).join("")}</select>
        <input id="pnote-${esc(p.part)}" style="width:100%;margin-top:6px" placeholder="Note for the customer (optional)" value="${esc(cur?.note || "")}">
        <button class="btn sm" style="margin-top:8px" onclick='publish(${J(p.part)})'>${cur ? "Publish update" : "Publish to Brennick"}</button>
      </div>`; }).join("")}</div>
    ${done.length ? `<h2>Answered</h2>${done.map(reqCard).join("")}` : ""}`;
};
async function answerReq(id) {
  const reply = $(`#rep-${CSS.escape(id)}`).value.trim();
  if (!reply) return toast("Write a reply first");
  try { await post(`/api/requests/${id}/answer`, { reply, doc_id: $(`#doc-${CSS.escape(id)}`).value, by: REVIEWER() }); toast(`Reply sent to Brennick for ${id}`); render(); }
  catch (e) { toast(e.message); }
}
async function publish(part) {
  const statement = $(`#stmt-${CSS.escape(part)}`).value;
  await post(`/api/publish/cusma/${part}`, { statement, note: $(`#pnote-${CSS.escape(part)}`).value, by: REVIEWER() });
  toast(`${part}: "${statement}" published to Brennick`); render();
}
async function unpublish(part) { await api(`/api/publish/cusma/${part}`, { method: "DELETE" }); toast(`${part} withdrawn from the portal`); render(); }
async function requestCount() { try { const n = (await api("/api/requests")).filter(r => r.status !== "answered").length; $("#rcount").textContent = n || ""; } catch { } }

// ---------- command palette ----------
const NAV = [["overview", "Today"], ["queue", "Review queue"], ["inbox", "Inbox and scanner"], ["iso", "ISO 9001 readiness"], ["coach", "Coach"], ["standards", "Beyond ISO 9001"], ["conflicts", "Contradictions"], ["trade", "CUSMA content"], ["passport", "Product passport"], ["customers", "Customer portal"], ["evidence", "Evidence room"], ["control", "Data control"]];
let PI = 0, PRES = [];
function openPalette() { $("#palette").classList.remove("hidden"); $("#pq").value = ""; paletteSearch(); $("#pq").focus(); }
function closePalette() { $("#palette").classList.add("hidden"); }
let pt;
async function paletteSearch() {
  const q = $("#pq").value.trim();
  const nav = NAV.filter(([k, n]) => tabInTrack(k) && (!q || n.toLowerCase().includes(q.toLowerCase()))).map(([k, n]) => ({ kind: "nav", k, title: n, sub: "Go to section" }));
  let docs = [];
  if (q.length > 1) docs = (await api(`/api/search?q=${encodeURIComponent(q)}`)).map(h => ({ kind: "doc", k: h.doc_id, title: h.path.split("/").pop(), sub: h.snippet || "Photo: open to view" }));
  PRES = [...nav, ...docs]; PI = 0; paintPalette();
}
function paintPalette() {
  $("#presults").innerHTML = PRES.map((r, i) => `<button class="pr ${i === PI ? "on" : ""}" onclick="pickPalette(${i})"><b>${esc(r.title)}</b><small>${r.kind === "doc" ? esc(r.k) + " · " : ""}${esc(r.sub)}</small></button>`).join("") || `<div class="pr muted">No matches. Try a part number, supplier or person.</div>`;
}
function pickPalette(i) { const r = PRES[i]; closePalette(); if (!r) return; if (r.kind === "nav") location.hash = r.k; else openDoc(r.k); }
$("#pq").addEventListener("input", () => { clearTimeout(pt); pt = setTimeout(paletteSearch, 160); });
$("#pq").addEventListener("keydown", e => {
  if (e.key === "ArrowDown") { PI = Math.min(PI + 1, PRES.length - 1); paintPalette(); e.preventDefault(); }
  if (e.key === "ArrowUp") { PI = Math.max(PI - 1, 0); paintPalette(); e.preventDefault(); }
  if (e.key === "Enter") pickPalette(PI);
});
$("#palette").addEventListener("click", e => { if (e.target.id === "palette") closePalette(); });
document.addEventListener("keydown", e => {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); openPalette(); }
  if (e.key === "Escape") { closePalette(); closeDrawer(); }
});

// ---------- shell ----------
// "#suppliers/hartwell" → tab "suppliers", sub-page "hartwell". Views get the sub-page as their argument.
const route = () => { const [t, ...r] = (location.hash.slice(1) || "overview").split("/"); return [t || "overview", decodeURIComponent(r.join("/"))]; };
let [TAB, SUB] = route();
const navOn = a => a.dataset.tab === TAB && (a.dataset.sub === undefined || a.dataset.sub === SUB);
async function paintShell() {
  const s = S.status || (S.status = await api("/api/status"));
  $("#aistate").innerHTML = s.ai_available
    ? `<span class="dot on"></span><span>AI on · ${esc(s.model)}</span>`
    : `<span class="dot"></span><span>AI off. Rules and the evidence room still work.</span>`;
  $("#today").textContent = new Date(s.today + "T12:00").toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric", year: "numeric" });
  if (s.product) {
    $(".mark b").textContent = s.product; $(".mark span").textContent = s.tagline; document.title = s.product;
    document.querySelectorAll("#tabs a").forEach(a => a.hidden = !tabInTrack(a.dataset.tab));
    document.querySelectorAll("#tabs .navgroup[data-only]").forEach(g => g.hidden = !!TRACK() && g.dataset.only !== TRACK());
  }
  if (!S.me) {
    S.me = await api("/api/me");
    if (S.me.user !== "local") $("#signout").innerHTML = `<a href="/logout" class="small" title="Signed in as ${esc(S.me.user)}">Sign out</a>`;
  }
}
async function render() {
  document.querySelectorAll("#tabs a").forEach(a => a.classList.toggle("on", navOn(a)));
  document.body.classList.remove("railopen");
  const view = $("#view");
  view.innerHTML = `<div class="skel" style="width:35%;height:28px"></div><div class="skel" style="width:60%"></div><div class="skel"></div><div class="skel" style="width:80%"></div>`;
  try {
    await paintShell();
    if (!tabInTrack(TAB)) { TAB = "overview"; history.replaceState(null, "", "#overview"); }
    document.querySelectorAll("#tabs a").forEach(a => a.classList.toggle("on", navOn(a)));
    [S.reviews, S.money] = await Promise.all([api("/api/reviews"), api("/api/money").catch(() => null)]);
    view.innerHTML = await V[TAB](SUB);
    queueCount(); requestCount();
  } catch (e) { view.innerHTML = `<div class="invite"><div><h3>This page couldn't load</h3><p>${esc(e.message)}. Check the server is running, then reload.</p></div></div>`; console.error(e); }
}
window.addEventListener("hashchange", () => { [TAB, SUB] = route(); if (V[TAB]) { render(); $("#view").focus({ preventScroll: true }); window.scrollTo(0, 0); } });
$("#reviewer").value = REVIEWER();
$("#reviewer").addEventListener("change", e => { store.set("sfr_reviewer", e.target.value.trim() || "Teresa Lindgren"); toast("Reviewing as " + REVIEWER()); });
$("#theme").addEventListener("click", () => {
  const cur = document.documentElement.dataset.theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  const next = cur === "dark" ? "light" : "dark"; document.documentElement.dataset.theme = next; store.set("sfr_theme", next);
});
render();
