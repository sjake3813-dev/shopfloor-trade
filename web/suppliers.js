/* Suppliers: a chart of who has problems, then one page per supplier with each problem beside its fix.
   The side menu's Suppliers item folds out into the list of suppliers; each opens #suppliers/<name>.
   Data from /api/suppliers (approved supplier list, BOM origin proof, red tags, findings). Loaded after app.js. */
TABS.audit.push("suppliers"); TABS.trade.push("suppliers");

const SP_SEV = { critical: ["Critical", "bad"], high: ["High", "bad"], medium: ["Medium", "warn"], low: ["Low", "none"] };
const spSlug = s => s.name.toLowerCase().replace(/[^a-z0-9]+/g, "-");
let SP_CACHE = null;
const spData = fresh => {
  if (fresh || !SP_CACHE) SP_CACHE = api("/api/suppliers").catch(e => { SP_CACHE = null; throw e; });
  return SP_CACHE;
};

function spSource(src) {
  if (!src) return "";
  if (typeof src === "string") return `<button class="cite" onclick='openSource(${J(src)})'><b>file</b>${esc(src.split("/").pop())}</button>`;
  return src.doc_id ? `<button class="cite" onclick='openDoc(${J(src.doc_id)})'><b>${esc(src.doc_id)}</b>${esc((src.path || "").split("/").pop())}</button>` : "";
}
// Stacked bar: one segment per problem, coloured by how urgent it is.
function spBar(s) {
  return `<span class="sp-bar" aria-hidden="true">${s.issues.map(i => `<i class="lv-${SP_SEV[i.severity]?.[1] || "none"}"></i>`).join("")}</span>`;
}
function spIssue(i) {
  const [word, lv] = SP_SEV[i.severity] || ["Check", "none"], r = reasonOf(i.what);
  return `<div class="sp-row">
    <span class="sp-sev lv-${lv}"><i></i>${word}</span>
    <div class="sp-what"><b>${esc(i.reason || r.reason)}</b><span class="sp-what-d">${esc(i.what)}</span>
      <span class="sp-whyline"><b>Why it's ${esc(word.toLowerCase())}:</b> ${esc(i.why || r.why)}</span>
      ${i.kind === "finding" ? `<span class="sp-ai">Found by AI in your files</span>` : ""}
      ${i.parts.length ? `<span class="sp-parts">Used in ${i.parts.map(esc).join(", ")}</span>` : ""}</div>
    <div class="sp-fix"><span class="sp-k">How to fix</span>${esc(i.fix)}</div>
    <div class="sp-src">${spSource(i.source)}</div></div>`;
}
const spUrgent = s => s.issues.filter(i => SP_SEV[i.severity]?.[1] === "bad").length;

// ---------- side menu: Suppliers folds out into the list of suppliers ----------
function spOpen(open) {
  const box = $("#supnav"), caret = $("#supcaret");
  if (!box || !caret) return;
  box.hidden = !open; caret.setAttribute("aria-expanded", String(open));
  caret.setAttribute("aria-label", open ? "Hide the list of suppliers" : "Show the list of suppliers");
}
async function spNav() {
  const box = $("#supnav");
  if (!box) return;
  try {
    const d = await spData();
    box.innerHTML = d.suppliers.map(s => `<a data-tab="suppliers" data-sub="${spSlug(s)}" href="#suppliers/${spSlug(s)}">
      <span>${esc(s.name)}</span><em class="lv-${s.level}" title="${s.issues.length} problem${s.issues.length === 1 ? "" : "s"} to fix">${s.issues.length || ""}</em></a>`).join("");
    box.querySelectorAll("a").forEach(a => a.classList.toggle("on", navOn(a)));
  } catch (e) { box.innerHTML = ""; }
}
$("#supcaret")?.addEventListener("click", e => { e.preventDefault(); spOpen($("#supnav").hidden); });
window.addEventListener("hashchange", () => { if (TAB === "suppliers") spOpen(true); });
if (TAB === "suppliers") spOpen(true);
spNav();

// ---------- pages ----------
function spOverview(d) {
  const sm = d.summary, top = s => s.issues[0] ? esc(s.issues[0].what) : "No problems found";
  return `<h1>Suppliers</h1>
    <p class="lede">Who Avonbrook buys from, and how many problems each one has. Pick a supplier to see each problem and how to fix it.</p>
    <div class="cc-kpis sp-kpis">
      <div class="cc-kpi"><span class="cc-kpi-k">Suppliers</span><span class="cc-kpi-v">${sm.suppliers}</span><span class="cc-kpi-s">on the parts lists</span></div>
      <div class="cc-kpi ${sm.with_problems ? "warn" : ""}"><span class="cc-kpi-k">With problems</span><span class="cc-kpi-v">${sm.with_problems}</span><span class="cc-kpi-s">need at least one fix</span></div>
      <div class="cc-kpi ${sm.issues ? "warn" : ""}"><span class="cc-kpi-k">Problems to fix</span><span class="cc-kpi-v">${sm.issues}</span><span class="cc-kpi-s">across all suppliers</span></div>
      <div class="cc-kpi ${sm.not_approved ? "bad" : ""}"><span class="cc-kpi-k">Not approved</span><span class="cc-kpi-v">${sm.not_approved}</span><span class="cc-kpi-s">bought from anyway</span></div>
    </div>

    <h2>Problems by supplier <small>pick one to open its page</small></h2>
    <div class="sp-chart" role="table" aria-label="Problems by supplier">
      <div class="sp-crow sp-th" role="row"><span role="columnheader">Supplier</span><span role="columnheader">Problems</span><span role="columnheader">Most urgent problem</span><span role="columnheader">Avonbrook spends</span></div>
      ${d.suppliers.map(s => `<a class="sp-crow lv-${s.level}" role="row" href="#suppliers/${spSlug(s)}">
        <span role="cell" class="sp-cname"><b>${esc(s.name)}</b>${s.approved ? "" : `<em>Not approved</em>`}</span>
        <span role="cell" class="sp-ccount"><b>${s.issues.length}</b>${spBar(s)}</span>
        <span role="cell" class="sp-ctop">${top(s)}</span>
        <span role="cell" class="sp-cspend">${s.spend_cad ? `${cad(s.spend_cad, true)}<small> a year</small>` : "—"}</span>
        <span class="sp-go" aria-hidden="true">›</span></a>`).join("")}
    </div>
    <div class="sp-legend" aria-hidden="true"><span><i class="lv-bad"></i>Critical or high</span><span><i class="lv-warn"></i>Medium</span><span><i class="lv-none"></i>Low</span></div>
    ${spMeans()}`;
}
// What each rating means, said once per page instead of on every row.
function spMeans() {
  return `<dl class="sp-means">${Object.entries(SEV_WORD).map(([k, w]) => `<div><dt>${st(k, w)}</dt><dd>${esc(SEV_MEANS[k].replace(/^\w+ means /, ""))}</dd></div>`).join("")}</dl>`;
}

function spPage(d, s) {
  const i = d.suppliers.indexOf(s), prev = d.suppliers[i - 1], next = d.suppliers[i + 1];
  const mats = [...new Set(s.materials.map(m => m.name))], urgent = spUrgent(s);
  return `<a class="sp-back" href="#suppliers">‹ All suppliers</a>
    <header class="sp-head sp-pagehead">
      <div><h1>${esc(s.name)}</h1>${s.full_name !== s.name ? `<div class="sp-full">${esc(s.full_name)}</div>` : ""}</div>
      ${st(s.approved ? "approved" : "rejected", s.approved ? "On the approved list" : "Not approved")}
    </header>
    <p class="lede">Sells Avonbrook ${mats.map(esc).join(", ")}${s.parts.length ? `, used in ${s.parts.map(esc).join(", ")}` : ""}.</p>
    <div class="cc-kpis sp-kpis sp-kpis3">
      <div class="cc-kpi ${s.issues.length ? "warn" : ""}"><span class="cc-kpi-k">Problems to fix</span><span class="cc-kpi-v">${s.issues.length}</span><span class="cc-kpi-s">listed below, each with its fix</span></div>
      <div class="cc-kpi ${urgent ? "bad" : ""}"><span class="cc-kpi-k">Critical or high</span><span class="cc-kpi-v">${urgent}</span><span class="cc-kpi-s">${urgent ? "fix these first" : "nothing pressing"}</span></div>
      <div class="cc-kpi"><span class="cc-kpi-k">Avonbrook spends</span><span class="cc-kpi-v">${s.spend_cad ? cad(s.spend_cad, true) : "—"}</span><span class="cc-kpi-s">a year with them, from the parts lists</span></div>
    </div>
    <section class="sp-card lv-${s.level}" aria-label="Problems and fixes">
      ${s.issues.length ? `<div class="sp-issues"><div class="sp-row sp-th" aria-hidden="true"><span>How urgent</span><span>What's wrong</span><span>How to fix</span><span>Proof</span></div>
        ${s.issues.map(spIssue).join("")}</div>` : `<p class="sp-ok">No problems found.</p>`}
    </section>
    ${spMeans()}
    <nav class="sp-pager" aria-label="Other suppliers">
      ${prev ? `<a href="#suppliers/${spSlug(prev)}"><small>Previous supplier</small>‹ ${esc(prev.name)}</a>` : "<span></span>"}
      ${next ? `<a class="nx" href="#suppliers/${spSlug(next)}"><small>Next supplier</small>${esc(next.name)} ›</a>` : "<span></span>"}
    </nav>`;
}

V.suppliers = async sub => {
  const d = await spData(true);
  spNav();
  if (!sub) return spOverview(d);
  const s = d.suppliers.find(x => spSlug(x) === sub);
  return s ? spPage(d, s)
    : `<a class="sp-back" href="#suppliers">‹ All suppliers</a><div class="invite"><div><h3>No supplier called "${esc(sub)}"</h3><p>Pick one from the list.</p></div></div>`;
};
