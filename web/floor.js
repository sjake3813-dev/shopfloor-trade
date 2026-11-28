/* Welding & forming: Avonbrook's shop floor in 3D, built from the equipment list. Each station is lit by the quality
   issues the records attach to it (/api/shopfloor). The 3D view is drawn with three.js, loaded only when this page opens.
   The station list beside it carries the same information as text, for keyboards and screen readers. */
TABS.audit.push("welding");

const WF = { sel: store.get("sfr_wf", "EQ-10"), data: null, three: null, loading: null };
const WF_LEVEL = { red: "#C4321F", amber: "#C7860E", green: "#2E9B62" };
const WF_WORD = { red: "QC issue", amber: "Watch", green: "Clear" };
// Schematic positions (x, z): the records give each machine's bay, not its coordinates. Bay 1 west, Bay 2 east,
// with the QC corner in Bay 2's south-east corner, where the equipment list puts the CMM.
const WF_SPOT = { "EQ-13": [-26, -10], "EQ-01": [-17.5, -10], "EQ-02": [-6.5, -10], "EQ-08": [-23, 1.5], "EQ-09": [-13.5, 1.5],
  "EQ-10": [-21, 12], "EQ-11": [-8.5, 12], "EQ-03": [5.5, -10], "EQ-04": [11.5, -10], "EQ-05": [17.5, -10], "EQ-06": [6, 1.5],
  "EQ-07": [12.5, 1.5], "EQ-14": [20, 1.5], "EQ-12": [9, 12], "EQ-15": [25.5, 12.5] };
const WF_ZONES = [{ x: -15, z: -16.6, t: "Bay 1 · forming and welding" }, { x: 15, z: -16.6, t: "Bay 2 · machining and finishing" }, { x: 25.5, z: 7.6, t: "QC corner" }];
const WF_CAM = { pos: [0, 62, 42], target: [0, 0, 1.5] };
const wfReduced = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

function wfLoadThree() {
  const load = src => new Promise((ok, bad) => { const s = document.createElement("script"); s.src = src; s.onload = ok; s.onerror = bad; document.head.append(s); });
  WF.loading = WF.loading || (async () => {
    if (!window.THREE) await load("https://cdnjs.cloudflare.com/ajax/libs/three.js/r128/three.min.js");
    if (!THREE.OrbitControls) await load("https://cdn.jsdelivr.net/npm/three@0.128.0/examples/js/controls/OrbitControls.js");
  })().catch(e => { WF.loading = null; throw e; });
  return WF.loading;
}

// ---------- the page ----------
V.welding = async () => {
  const d = WF.data = await api("/api/shopfloor");
  const st = d.stations, sev = { red: 0, amber: 1, green: 2 };
  if (!st.find(s => s.tag === WF.sel)) WF.sel = (st.find(s => s.level === "red") || st[0])?.tag;
  const sorted = [...st].sort((a, b) => sev[a.level] - sev[b.level] || b.open - a.open);
  setTimeout(() => wfInit(d), 0);          // after render() has put the page in the DOM
  return `<section class="wf" aria-labelledby="wf-title">
    <div class="wf-head">
      <div>
        <p class="cc-eyebrow">Production quality · ISO 9001 clauses 7.1.5, 7.2, 8.5</p>
        <h1 id="wf-title" class="wf-title">Welding and forming</h1>
        <p class="wf-sub">${st.length} stations from Avonbrook's equipment list${d.list_date ? ` (updated ${esc(d.list_date)})` : ""}, each lit by the quality issues on file. Drag to rotate, scroll or pinch to zoom, click a station.</p>
      </div>
      <div class="wf-sum" role="list" aria-label="Stations by status">
        ${["red", "amber", "green"].map(k => `<div role="listitem" class="wf-sum-i" style="--lv:${WF_LEVEL[k]}"><b>${d.summary[k]}</b><span>${WF_WORD[k]}</span></div>`).join("")}
      </div>
    </div>
    <div class="wf-main">
      <div class="wf-view">
        <div id="wf-canvas" aria-hidden="true"><p class="wf-loading">Loading the 3D floor…</p></div>
        <div id="wf-labels" aria-hidden="true"></div>
        <div class="wf-legend" aria-hidden="true">${["red", "amber", "green"].map(k => `<span><i style="background:${WF_LEVEL[k]}"></i>${WF_WORD[k]}</span>`).join("")}</div>
        <button class="cc-btn wf-reset" onclick="wfReset()">Reset view</button>
        <p class="wf-note">Layout is schematic: the equipment list gives each machine's bay, not its exact position.</p>
      </div>
      <aside class="wf-side" aria-label="Stations">
        <div id="wf-detail" aria-live="polite">${wfDetail(st.find(s => s.tag === WF.sel))}</div>
        <h2 class="wf-h">All stations</h2>
        <ul class="wf-list">${sorted.map(s => `<li><button class="wf-item" data-tag="${esc(s.tag)}" aria-pressed="${s.tag === WF.sel}" onclick='wfPick(${J(s.tag)})' style="--lv:${WF_LEVEL[s.level]}">
          <span class="wf-dot" aria-hidden="true"></span><span class="wf-item-t"><b>${esc(s.tag)}</b> ${esc(s.name)}</span>
          <span class="wf-item-n">${s.open ? `${s.open} open` : "clear"}<span class="sr-only">, ${WF_WORD[s.level]}</span></span></button></li>`).join("")}</ul>
      </aside>
    </div>
  </section>`;
};

function wfDetail(s) {
  if (!s) return "";
  const issue = i => `<li class="wf-iss ${i.severity === "info" ? "info" : ""}">
      ${i.severity === "info" ? `<span class="wf-ok">✓</span>` : st(i.severity, i.severity)}
      <div><div class="wf-iss-w">${esc(i.what)}</div>${i.detail ? `<div class="wf-iss-d">${esc(i.detail)}</div>` : ""}
      ${i.source?.doc_id ? `<button class="cite" onclick='openDoc(${J(i.source.doc_id)})' title="${esc(i.source.path || "")}"><b>${esc(i.source.doc_id)}</b><span>${esc((i.source.path || "").split("/").pop())}</span></button>` : ""}</div></li>`;
  return `<div class="wf-card" style="--lv:${WF_LEVEL[s.level]}">
    <div class="wf-card-k"><span class="wf-dot" aria-hidden="true"></span>${esc(WF_WORD[s.level])} · ${esc(s.bay)}</div>
    <h2 class="wf-card-t">${esc(s.tag)} · ${esc(s.name)}</h2>
    <dl class="wf-facts"><div><dt>Status</dt><dd>${esc(s.status || "—")}</dd></div><div><dt>Year</dt><dd>${esc(s.year || "—")}</dd></div><div><dt>Next PM</dt><dd>${esc(s.next_pm || "—")}</dd></div></dl>
    ${s.issues.length ? `<ul class="wf-issues">${s.issues.map(issue).join("")}</ul>` : `<p class="wf-iss-d">No issues on file for this station.</p>`}
  </div>`;
}

function wfPick(tag, fromScene) {
  WF.sel = tag; store.set("sfr_wf", tag);
  const s = WF.data?.stations.find(x => x.tag === tag);
  const det = document.getElementById("wf-detail"); if (det) det.innerHTML = wfDetail(s);
  document.querySelectorAll(".wf-item").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.tag === tag)));
  WF.three?.select(tag);
  if (fromScene) document.querySelector(`.wf-item[data-tag="${CSS.escape(tag)}"]`)?.scrollIntoView({ block: "nearest", behavior: wfReduced() ? "auto" : "smooth" });
}
function wfReset() { WF.three?.reset(); }

// ---------- the 3D floor ----------
async function wfInit(d) {
  const host = document.getElementById("wf-canvas"); if (!host) return;
  WF.three?.dispose(); WF.three = null;
  try { await wfLoadThree(); } catch { host.innerHTML = `<p class="wf-loading">The 3D view could not load (the 3D library is unreachable). Every station and issue is in the list.</p>`; return; }
  if (!document.body.contains(host)) return;
  host.innerHTML = "";
  let renderer;
  try { renderer = new THREE.WebGLRenderer({ antialias: true }); } catch { host.innerHTML = `<p class="wf-loading">This browser can't draw 3D (WebGL is off). Every station and issue is in the list.</p>`; return; }
  const W = () => Math.max(1, host.clientWidth), H = () => Math.max(1, host.clientHeight);
  // Neutral palette that follows the app's light or dark theme (read from the surface colour).
  const surf = getComputedStyle(document.documentElement).getPropertyValue("--surface").trim();
  const isDark = /^#/.test(surf) && parseInt(surf.slice(1, 3), 16) < 0x60;
  const P = isDark
    ? { bg: 0x1A1E25, slab: 0x20252D, grid1: 0x343A45, grid2: 0x272C35, wall: 0x3A414D, qc: 0x1B2333, qcEdge: 0x86A6E6, body: 0x5A6375, dark: 0x434B59, steel: 0x8C939F, light: 0x9AA2AE, sky: 0x9aa4b5, ground: 0x15181e }
    : { bg: 0xF3F4F6, slab: 0xE9ECF0, grid1: 0xD0D5DD, grid2: 0xE4E7EC, wall: 0x98A2B3, qc: 0xEEF2FA, qcEdge: 0x2D55A6, body: 0xA7B0BE, dark: 0x7A8494, steel: 0xC9CFD8, light: 0xE6E9EE, sky: 0xffffff, ground: 0xd0d5dd };
  renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1)); renderer.setSize(W(), H()); renderer.setClearColor(P.bg);
  host.append(renderer.domElement);
  const scene = new THREE.Scene(); scene.fog = new THREE.Fog(P.bg, 90, 160);
  const cam = new THREE.PerspectiveCamera(40, W() / H(), 0.1, 400);
  // On a tall, narrow viewport (a phone) pull the camera back so the whole floor fits across.
  const back = () => Math.min(2.4, Math.max(1, 1.55 / (W() / H())));
  const camHome = () => WF_CAM.pos.map(v => v * back());
  cam.position.set(...camHome());
  const ctl = new THREE.OrbitControls(cam, renderer.domElement);
  ctl.target.set(...WF_CAM.target); ctl.enableDamping = true; ctl.maxPolarAngle = Math.PI * 0.46; ctl.minDistance = 16; ctl.maxDistance = 115; ctl.update();
  scene.add(new THREE.HemisphereLight(P.sky, P.ground, isDark ? 0.75 : 0.95));
  const sun = new THREE.DirectionalLight(0xffffff, isDark ? 0.55 : 0.6); sun.position.set(-25, 45, 30); scene.add(sun);

  const mat = (c, o = {}) => new THREE.MeshStandardMaterial({ color: c, roughness: 0.7, metalness: 0.1, ...o });
  const M = { body: mat(P.body), dark: mat(P.dark), steel: mat(P.steel, { metalness: 0.35, roughness: 0.45 }), light: mat(P.light),
    orange: mat(0xB8733A), glass: mat(0x9DB5D9, { transparent: true, opacity: 0.35 }), curtain: mat(0xC9894F, { transparent: true, opacity: 0.45 }) };
  const box = (w, h, dd, m, x = 0, y = 0, z = 0) => { const b = new THREE.Mesh(new THREE.BoxGeometry(w, h, dd), m); b.position.set(x, y + h / 2, z); return b; };
  const cyl = (r, h, m, x = 0, y = 0, z = 0) => { const c = new THREE.Mesh(new THREE.CylinderGeometry(r, r, h, 20), m); c.position.set(x, y + h / 2, z); return c; };

  // floor slab, grid, bay divider (with a doorway) and the QC corner
  scene.add(box(64, 0.6, 37, mat(P.slab, { roughness: 0.95, metalness: 0 }), 0, -0.6, 0.5));
  const grid = new THREE.GridHelper(62, 31, P.grid1, P.grid2); grid.position.set(0, 0.01, 0.5); scene.add(grid);
  const wall = mat(P.wall); scene.add(box(0.3, 1.4, 14, wall, 0, 0, -9), box(0.3, 1.4, 14, wall, 0, 0, 12));
  const qc = new THREE.Mesh(new THREE.PlaneGeometry(9, 9.5), new THREE.MeshBasicMaterial({ color: P.qc })); qc.rotation.x = -Math.PI / 2; qc.position.set(25.5, 0.02, 12.6); scene.add(qc);
  const qcEdge = new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.BoxGeometry(9, 0.01, 9.5)), new THREE.LineBasicMaterial({ color: P.qcEdge })); qcEdge.position.set(25.5, 0.03, 12.6); scene.add(qcEdge);

  function station(kind) {
    const g = new THREE.Group(); let h = 2, r = 3;
    switch (kind) {
      case "laser": g.add(box(9, 1.2, 4, M.body), box(9.2, 0.3, 4.2, M.dark, 0, 1.2), box(0.6, 1.3, 4.4, M.light, -1, 1.5), box(1.4, 0.9, 1, M.orange, -1, 2.8)); h = 3.7; r = 5.6; break;
      case "brake": g.add(box(6, 1, 1.6, M.dark), box(5.4, 2.6, 0.7, M.body, 0, 1), box(6.2, 0.5, 0.9, M.light, 0, 3.4), box(0.9, 3.9, 1.6, M.body, -2.6), box(0.9, 3.9, 1.6, M.body, 2.6)); h = 3.9; r = 3.9; break;
      case "robot": {
        const fence = new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.BoxGeometry(6, 2.6, 6)), new THREE.LineBasicMaterial({ color: 0xB8733A }));
        fence.position.y = 1.3; g.add(fence, box(2.2, 0.8, 1.4, M.steel, 1.2), cyl(0.5, 0.6, M.orange, -1.4), cyl(0.25, 1.7, M.orange, -1.4, 0.6));
        const arm = box(2, 0.35, 0.35, M.orange, -0.5, 2, 0); arm.rotation.z = -0.45; g.add(arm); h = 2.9; r = 4.4; break;
      }
      case "mig": case "tig": {
        const n = kind === "mig" ? 6 : 2;
        for (let i = 0; i < n; i++) {
          const x = kind === "mig" ? ((i % 3) - 1) * 2.7 : (i - 0.5) * 2.7, z = kind === "mig" ? (i < 3 ? -1.4 : 1.4) : 0;
          g.add(box(1.3, 0.9, 0.8, M.steel, x, 0, z), box(2.3, 2.1, 0.1, M.curtain, x, 0, z + (z < 0 || kind === "tig" ? -0.8 : 0.8)));
        }
        h = 2.4; r = kind === "mig" ? 4.8 : 3.4; break;
      }
      case "mill": g.add(box(3.4, 2.8, 3, M.body), box(3.6, 0.4, 3.2, M.light, 0, 2.8), box(2, 1.2, 0.1, M.glass, 0, 1.1, 1.55)); h = 3.2; r = 2.7; break;
      case "lathe": g.add(box(4.6, 1.8, 1.8, M.body), box(0.9, 1.95, 1.95, M.light, -1.9), box(2, 0.8, 0.1, M.glass, 0.6, 0.8, 0.95)); h = 2; r = 2.9; break;
      case "powder": g.add(box(5, 3, 3.6, M.body, -2.8), box(4.6, 3.4, 3.8, M.dark, 2.6), box(4.7, 0.3, 3.9, M.orange, 2.6, 2.3)); h = 3.4; r = 5.6; break;
      case "saw": g.add(box(4, 1, 1.2, M.body), box(1, 1.6, 1.4, M.light, 1.2)); h = 1.6; r = 2.6; break;
      case "blast": g.add(box(2.6, 2.2, 2.2, M.body), box(1.4, 0.9, 0.1, M.glass, 0, 1.1, 1.12)); h = 2.3; r = 2.1; break;
      case "cmm": g.add(box(3.2, 0.9, 2.4, M.dark), box(0.3, 1.7, 0.3, M.steel, -1.3, 0.9), box(0.3, 1.7, 0.3, M.steel, 1.3, 0.9), box(3, 0.35, 0.45, M.steel, 0, 2.6), cyl(0.08, 0.8, M.light, 0, 1.8)); h = 3; r = 2.7; break;
      default: g.add(box(3, 2, 3, M.body)); h = 2; r = 2.4;
    }
    g.userData = { h, r }; return g;
  }

  const items = {}, labels = document.getElementById("wf-labels"), clickables = [];
  labels.innerHTML = "";
  const label = (html, cls, lv) => { const el = document.createElement("div"); el.className = cls; el.innerHTML = html; if (lv) el.style.setProperty("--lv", lv); labels.append(el); return el; };
  for (const s of d.stations) {
    const [x, z] = WF_SPOT[s.tag] || [0, 0], col = new THREE.Color(WF_LEVEL[s.level]);
    const g = station(s.kind); g.position.set(x, 0, z); g.traverse(o => { o.userData.tag = s.tag; if (o.isMesh) clickables.push(o); });
    const { h, r } = g.userData;
    const pad = new THREE.Mesh(new THREE.CircleGeometry(r, 48), new THREE.MeshBasicMaterial({ color: col, transparent: true, opacity: 0.14 }));
    pad.rotation.x = -Math.PI / 2; pad.position.set(x, 0.04, z);
    const ring = new THREE.Mesh(new THREE.RingGeometry(r - 0.16, r, 64), new THREE.MeshBasicMaterial({ color: col, side: THREE.DoubleSide }));
    ring.rotation.x = -Math.PI / 2; ring.position.set(x, 0.06, z);
    scene.add(g, pad, ring);
    let pin = null;
    if (s.open) {
      pin = new THREE.Group();
      pin.add(cyl(0.06, 2.2, new THREE.MeshBasicMaterial({ color: col }), 0, 0, 0));
      const ball = new THREE.Mesh(new THREE.SphereGeometry(0.5, 20, 16), new THREE.MeshBasicMaterial({ color: col })); ball.position.y = 2.4; pin.add(ball);
      pin.position.set(x, h + 0.2, z); pin.userData.ball = ball; scene.add(pin);
    }
    const el = label(`<b>${esc(s.tag)}</b><span>${esc(s.name.replace(/\s*\(.*?\)/g, "").slice(0, 26))}</span>${s.open ? `<em>${s.open}</em>` : ""}`, "wf-lbl", WF_LEVEL[s.level]);
    items[s.tag] = { s, g, pad, ring, pin, el, at: new THREE.Vector3(x, h + (s.open ? 3.4 : 1), z), center: new THREE.Vector3(x, 0, z), r };
  }
  const zones = WF_ZONES.map(zn => ({ el: label(esc(zn.t), "wf-zone"), at: new THREE.Vector3(zn.x, 0.2, zn.z) }));

  // selection: a white ring around the chosen station, and the camera eases toward it
  const selRing = new THREE.Mesh(new THREE.RingGeometry(1, 1.08, 64), new THREE.MeshBasicMaterial({ color: isDark ? 0xE7E9EC : 0x101828, side: THREE.DoubleSide, transparent: true, opacity: 0.85 }));
  selRing.rotation.x = -Math.PI / 2; selRing.position.y = 0.08; scene.add(selRing);
  let goal = null;
  function select(tag, ease = true) {
    const it = items[tag]; if (!it) return;
    selRing.position.x = it.center.x; selRing.position.z = it.center.z; selRing.scale.setScalar(it.r + 0.5);
    Object.values(items).forEach(o => { o.pad.material.opacity = o === it ? 0.3 : 0.14; o.el.classList.toggle("on", o === it); });
    if (ease) goal = it.center.clone();
  }
  function reset() { goal = null; cam.position.set(...camHome()); ctl.target.set(...WF_CAM.target); ctl.update(); }

  // click (not drag) picks a station
  const ray = new THREE.Raycaster(), ptr = new THREE.Vector2(); let down = null;
  const hit = e => { const b = renderer.domElement.getBoundingClientRect(); ptr.set(((e.clientX - b.left) / b.width) * 2 - 1, -((e.clientY - b.top) / b.height) * 2 + 1); ray.setFromCamera(ptr, cam); return ray.intersectObjects(clickables, false)[0]?.object.userData.tag; };
  const onDown = e => { down = [e.clientX, e.clientY]; };
  const onUp = e => { if (down && Math.hypot(e.clientX - down[0], e.clientY - down[1]) < 6) { const t = hit(e); if (t) wfPick(t, true); } down = null; };
  const onMove = e => { if (!down) renderer.domElement.style.cursor = hit(e) ? "pointer" : "grab"; };
  renderer.domElement.addEventListener("pointerdown", onDown); renderer.domElement.addEventListener("pointerup", onUp); renderer.domElement.addEventListener("pointermove", onMove);

  const ro = new ResizeObserver(() => { renderer.setSize(W(), H()); cam.aspect = W() / H(); cam.updateProjectionMatrix(); }); ro.observe(host);
  const v = new THREE.Vector3(); let raf = 0, alive = true;
  const place = (el, at) => {
    v.copy(at).project(cam);
    const show = v.z < 1 && Math.abs(v.x) < 1.1 && Math.abs(v.y) < 1.1;
    el.style.display = show ? "" : "none";
    if (show) el.style.transform = `translate(${((v.x + 1) / 2 * W()).toFixed(1)}px, ${((1 - v.y) / 2 * H()).toFixed(1)}px) translate(-50%, -100%)`;
  };
  function frame(t) {
    if (!alive) return;
    if (!document.body.contains(host)) return dispose();
    if (goal) {
      const step = wfReduced() ? 1 : 0.08, delta = goal.clone().sub(ctl.target).multiplyScalar(step);
      ctl.target.add(delta); cam.position.add(delta);
      if (delta.length() < 0.01) goal = null;
    }
    ctl.update();
    renderer.render(scene, cam);
    Object.values(items).forEach(o => place(o.el, o.at)); zones.forEach(zn => place(zn.el, zn.at));
    raf = requestAnimationFrame(frame);
  }
  function dispose() {
    alive = false; cancelAnimationFrame(raf); ro.disconnect(); ctl.dispose();
    scene.traverse(o => { o.geometry?.dispose(); (Array.isArray(o.material) ? o.material : [o.material]).forEach(m => m?.dispose?.()); });
    renderer.dispose(); renderer.domElement.remove(); labels.innerHTML = "";
    if (WF.three === api3) WF.three = null;
  }
  const api3 = { select, reset, dispose };
  WF.three = api3;
  select(WF.sel, false);
  raf = requestAnimationFrame(frame);
}
