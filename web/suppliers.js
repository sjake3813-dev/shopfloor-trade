/* Suppliers: one chart of who has problems, then each supplier's problems with the fix beside each one.
   Data from /api/suppliers (approved supplier list, BOM origin proof, red tags, findings). Loaded after app.js. */
TABS.audit.push("suppliers"); TABS.trade.push("suppliers");

const SP_SEV = { critical: ["Urgent", "bad"], high: ["Important", "bad"], medium: ["Soon", "warn"], low: ["Routine", "none"] };
const spId = s => "sup-" + s.name.toLowerCase().replace(/[^a-z0-9]+/g, "-");
const spGo = s => `document.getElementById('${spId(s)}')?.scrollIntoView({behavior:'smooth',block:'start'})`;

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
  const [word, lv] = SP_SEV[i.severity] || ["Check", "none"];
  return `<div class="sp-row">
    <span class="sp-sev lv-${lv}"><i></i>${word}</span>
    <div class="sp-what"><b>${esc(i.what)}</b>${i.kind === "finding" ? `<span class="sp-ai">Found by AI in your files</span>` : ""}
      ${i.parts.length ? `<span class="sp-parts">Used in ${i.parts.map(esc).join(", ")}</span>` : ""}</div>
    <div class="sp-fix"><span class="sp-k">How to fix</span>${esc(i.fix)}</div>
    <div class="sp-src">${spSource(i.source)}</div></div>`;
}
function spCard(s) {
  const mats = [...new Set(s.materials.map(m => m.name))];
  return `<section class="sp-card lv-${s.level}" id="${spId(s)}" aria-labelledby="${spId(s)}-h">
    <header class="sp-head">
      <div><h2 id="${spId(s)}-h">${esc(s.name)}</h2>${s.full_name !== s.name ? `<div class="sp-full">${esc(s.full_name)}</div>` : ""}</div>
      ${st(s.approved ? "approved" : "rejected", s.approved ? "On the approved list" : "Not approved")}
    </header>
    <p class="sp-sup">Sells Avonbrook ${mats.map(esc).join(", ")}${s.parts.length ? `, used in ${s.parts.map(esc).join(", ")}` : ""}.
      ${s.spend_cad ? `About <b>${cad(s.spend_cad, true)} a year</b>.` : ""}</p>
    ${s.issues.length ? `<div class="sp-issues"><div class="sp-row sp-th" aria-hidden="true"><span>How urgent</span><span>What's wrong</span><span>How to fix</span><span>Proof</span></div>
      ${s.issues.map(spIssue).join("")}</div>` : `<p class="sp-ok">No problems found.</p>`}
  </section>`;
}

V.suppliers = async () => {
  const d = await api("/api/suppliers"), sm = d.summary;
  const top = s => s.issues[0] ? esc(s.issues[0].what) : "No problems found";
  return `<h1>Suppliers</h1>
    <p class="lede">Who Avonbrook buys from, what's wrong with each one, and how to fix it.</p>
    <div class="cc-kpis sp-kpis">
      <div class="cc-kpi"><span class="cc-kpi-k">Suppliers</span><span class="cc-kpi-v">${sm.suppliers}</span><span class="cc-kpi-s">on the parts lists</span></div>
      <div class="cc-kpi ${sm.with_problems ? "warn" : ""}"><span class="cc-kpi-k">With problems</span><span class="cc-kpi-v">${sm.with_problems}</span><span class="cc-kpi-s">need at least one fix</span></div>
      <div class="cc-kpi ${sm.issues ? "warn" : ""}"><span class="cc-kpi-k">Problems to fix</span><span class="cc-kpi-v">${sm.issues}</span><span class="cc-kpi-s">across all suppliers</span></div>
      <div class="cc-kpi ${sm.not_approved ? "bad" : ""}"><span class="cc-kpi-k">Not approved</span><span class="cc-kpi-v">${sm.not_approved}</span><span class="cc-kpi-s">bought from anyway</span></div>
    </div>

    <h2>Problems by supplier <small>select a supplier to see each problem and its fix</small></h2>
    <div class="sp-chart" role="table" aria-label="Problems by supplier">
      <div class="sp-crow sp-th" role="row"><span role="columnheader">Supplier</span><span role="columnheader">Problems</span><span role="columnheader">Most urgent problem</span><span role="columnheader">Avonbrook spends</span></div>
      ${d.suppliers.map(s => `<button class="sp-crow lv-${s.level}" role="row" onclick="${spGo(s)}">
        <span role="cell" class="sp-cname"><b>${esc(s.name)}</b>${s.approved ? "" : `<em>Not approved</em>`}</span>
        <span role="cell" class="sp-ccount"><b>${s.issues.length}</b>${spBar(s)}</span>
        <span role="cell" class="sp-ctop">${top(s)}</span>
        <span role="cell" class="sp-cspend">${s.spend_cad ? `${cad(s.spend_cad, true)}<small> a year</small>` : "—"}</span></button>`).join("")}
    </div>
    <div class="sp-legend" aria-hidden="true"><span><i class="lv-bad"></i>Urgent or important</span><span><i class="lv-warn"></i>Soon</span><span><i class="lv-none"></i>Routine</span></div>

    ${d.suppliers.map(spCard).join("")}`;
};
