"""ShopFloor Ready: the company's front door. A plain JSON API over its own folder, plus a web UI."""
from __future__ import annotations

import glob
import io
import json
import threading
import time
import traceback
from pathlib import Path

import qrcode
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import ai, corpus, iso, privacy, shared, store, trade
from .config import CACHE, RAW, ROOT

app = FastAPI(title="ShopFloor Ready", version="0.2")
WEB = ROOT / "web"


# ---------- password gate (set SFR_PASSWORD to turn it on; the public passport page stays open) ----------
import base64
import os
import secrets
from starlette.middleware.base import BaseHTTPMiddleware

import hashlib
import hmac
from urllib.parse import quote

from fastapi import Request
from fastapi.responses import RedirectResponse

OPEN_PATHS = ("/passport/", "/api/qr", "/favicon", "/login", "/logout", "/style.css")
# What a customer account may reach: its own portal, the public passport, nothing from the evidence room.
CUSTOMER_PATHS = ("/portal.html", "/portal.js", "/api/portal", "/api/me")
COOKIE = "sfr_session"

# Demo accounts. Passwords come from Fly secrets / .env, never from the code.
#   admin    -> SFR_ADMIN_PASSWORD (falls back to SFR_PASSWORD): Avonbrook staff, everything
#   customer -> SFR_CUSTOMER_PASSWORD: a buyer at Brennick Material Handling, their own portal only
CUSTOMERS = {"Brennick": {"name": "Brennick Material Handling Inc.", "contact": "Brennick purchasing (demo)",
                          "country": "USA"}}


# Which app this server is. The judges asked for the two tracks as separate applications:
#   SFR_TRACK=audit -> ShopFloor Audit (Track B: ISO 9001 readiness)
#   SFR_TRACK=trade -> ShopFloor Trade (Track A: CUSMA content, product passport, customer portal)
#   unset           -> everything, for local development
TRACK = os.environ.get("SFR_TRACK", "trade").strip().lower()
PRODUCT = {"audit": "ShopFloor Audit", "trade": "ShopFloor Trade"}.get(TRACK, "ShopFloor Ready")
TAGLINE = {"audit": "ISO 9001 readiness for Avonbrook", "trade": "Trade-ready product data for Avonbrook"}.get(
    TRACK, "Avonbrook Precision Works")


def _users() -> dict:
    u = {}
    admin_pw = os.environ.get("SFR_ADMIN_PASSWORD") or os.environ.get("SFR_PASSWORD")
    if admin_pw:
        u["admin"] = {"password": admin_pw, "role": "admin", "name": "Avonbrook admin (demo)"}
    if os.environ.get("SFR_CUSTOMER_PASSWORD") and TRACK != "audit":     # customers only exist in the trade app
        u["customer"] = {"password": os.environ["SFR_CUSTOMER_PASSWORD"], "role": "customer",
                         "name": CUSTOMERS["Brennick"]["contact"], "customer": "Brennick"}
    return u


def _token(user: str, pw: str, demo: bool = False) -> str:
    """Signed session. Sessions from the one-click demo buttons carry `~demo` and can't change locked settings."""
    tag = f"{user}~demo" if demo else user
    sig = hmac.new(pw.encode(), f"shopfloor-ready-session:{tag}".encode(), hashlib.sha256).hexdigest()
    return f"{tag}.{sig}"


# Settings a one-click demo session may not change: the AI key (and the provider it points at) and the privacy rules.
DEMO_LOCKED = ("/api/key", "/api/privacy")


def _who(request) -> dict | None:
    """The signed-in account, from the session cookie or Basic auth (for scripts and agents)."""
    users = _users()
    if not users:                                   # no passwords set: local development, full access
        return {"user": "local", "role": "admin", "name": "Local"}
    tok = request.cookies.get(COOKIE, "")
    tag = tok.split(".", 1)[0]
    name, demo = (tag[:-5], True) if tag.endswith("~demo") else (tag, False)
    if demo and not _demo_buttons():
        return None                                 # turning the buttons off also ends their sessions
    if name in users and secrets.compare_digest(tok, _token(name, users[name]["password"], demo)):
        return {"user": name, "demo": demo, **{k: v for k, v in users[name].items() if k != "password"}}
    auth = request.headers.get("authorization", "")
    if auth.startswith("Basic "):
        try:
            name, given = base64.b64decode(auth[6:]).decode().split(":", 1)
            if name not in users:                   # old single-password style: any username, admin password
                name = "admin"
            if name in users and secrets.compare_digest(given, users[name]["password"]):
                return {"user": name, **{k: v for k, v in users[name].items() if k != "password"}}
        except Exception:
            pass
    return None


class PasswordGate(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        resp = await self._gate(request, call_next)
        # Pages, scripts and styles are re-checked on every load (cheap with ETags), so a redeploy reaches judges at once.
        p = request.url.path
        if p == "/" or p.endswith((".html", ".js", ".css")):
            resp.headers["Cache-Control"] = "no-cache"
        return resp

    async def _gate(self, request, call_next):
        path = request.url.path
        if path.startswith(OPEN_PATHS):
            return await call_next(request)
        who = _who(request)
        if not who:
            if path.startswith("/buyer/"):       # agents: a plain 401 with a Basic challenge, never a login page
                return JSONResponse({"detail": "Sign in with the customer account (HTTP Basic)."}, status_code=401,
                                    headers={"WWW-Authenticate": 'Basic realm="Avonbrook buyer agent"'})
            if path.startswith("/api/"):
                return JSONResponse({"detail": "Sign in first."}, status_code=401)
            return RedirectResponse(f"/login?next={quote(path)}", status_code=303)
        if who.get("demo") and request.method != "GET" and path.startswith(DEMO_LOCKED):
            return JSONResponse({"detail": "The demo sign-in can't change the AI key or the privacy rules. "
                                           "Sign in with the admin password to do that."}, status_code=403)
        if path.startswith("/buyer/") and who["role"] == "customer" and \
                not path.startswith(f"/buyer/{who['customer'].lower()}/"):
            return JSONResponse({"detail": "This agent endpoint belongs to another customer."}, status_code=403)
        if who["role"] == "customer" and not path.startswith(CUSTOMER_PATHS) and not path.startswith("/buyer/"):
            if path.startswith("/api/"):
                return JSONResponse({"detail": "Customer accounts can only see their own portal."}, status_code=403)
            return RedirectResponse("/portal.html", status_code=303)
        request.state.who = who
        return await call_next(request)


app.add_middleware(PasswordGate)


@app.get("/api/me")
def me(request: Request):
    return request.state.who


@app.get("/logout")
def logout():
    resp = RedirectResponse("/login", status_code=303)
    resp.delete_cookie(COOKIE)
    return resp

LOGIN_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Sign in · __PRODUCT__</title><link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@500&family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet"><link rel="stylesheet" href="/style.css">
<style>.box{max-width:400px;margin:12vh auto;padding:0 16px}.box h1{font-size:24px;font-weight:600;letter-spacing:-.01em;margin:18px 0 6px}.box input{width:100%;margin:14px 0 10px;padding:11px 12px;font-size:16px}
.box .btn{width:100%;justify-content:center;padding:11px}.err{color:var(--bad);font-size:13.5px;min-height:18px}</style></head>
<body><div class="box"><svg viewBox="0 0 32 32" width="40" height="40" aria-hidden="true"><rect x="3" y="3" width="26" height="26" rx="6" fill="var(--dye)"/><path d="M9 21h14M9 16h9M9 11h14" stroke="#fff" stroke-width="2.4" stroke-linecap="round"/><circle cx="22" cy="16" r="2" fill="var(--tag-yellow)"/></svg>
<h1>__PRODUCT__</h1><p class="lede" style="font-size:15px">__TAGLINE__ (Example) · K-Dub Hacks 2026.</p>
<form method="post" action="/login"><input type="hidden" name="next" value="__NEXT__"><label for="un" class="small muted">Username</label>
<input id="un" name="username" autocomplete="username" autocapitalize="none" value="__USER__" required>
<label for="pw" class="small muted">Password</label>
<input id="pw" name="password" type="password" autocomplete="current-password" required><div class="err">__ERR__</div><button class="btn">Sign in</button></form>
__DEMO__</div>
<script>document.getElementById(document.getElementById("un").value ? "pw" : "un").focus()</script></body></html>"""


def _login_html(nxt: str, err: str = "", user: str = "") -> HTMLResponse:
    from html import escape
    safe = nxt if nxt.startswith("/") and not nxt.startswith("//") else "/"
    demo = ""
    if _demo_buttons():
        demo = ("<div style='margin-top:26px;padding-top:18px;border-top:1px solid var(--rule)'>"
                "<p class='small muted' style='margin:0 0 10px'>Judges: one click, no password.</p>"
                "<form method='post' action='/login/demo' style='display:flex;gap:8px;flex-wrap:wrap'>"
                "<button class='btn line' name='as' value='admin' style='flex:1;justify-content:center'>Demo admin (Avonbrook)</button>"
                + ("<button class='btn line' name='as' value='customer' style='flex:1;justify-content:center'>Demo customer (Brennick)</button>"
                   if "customer" in _users() else "")
                + "</form></div>")
    return HTMLResponse(LOGIN_PAGE.replace("__NEXT__", escape(safe)).replace("__ERR__", escape(err))
                        .replace("__USER__", escape(user)).replace("__DEMO__", demo)
                        .replace("__PRODUCT__", PRODUCT).replace("__TAGLINE__", TAGLINE))


def _demo_buttons() -> bool:
    """The event asks for one-click demo logins. Set SFR_DEMO_BUTTONS=0 to turn them off after judging."""
    return os.environ.get("SFR_DEMO_BUTTONS", "1") != "0"


def _session(resp, request, name: str, users: dict, demo: bool = False):
    resp.set_cookie(COOKIE, _token(name, users[name]["password"], demo), max_age=60 * 60 * 24 * 14, httponly=True,
                    secure=request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https",
                    samesite="lax")
    return resp


@app.post("/login/demo")
async def login_demo(request: Request):
    form = await request.form()
    users = _users()
    name = str(form.get("as", ""))
    if not _demo_buttons() or name not in users:
        return _login_html("/", "Demo sign-in is turned off. Use a username and password.")
    return _session(RedirectResponse("/portal.html" if users[name]["role"] == "customer" else "/", status_code=303),
                    request, name, users, demo=True)


@app.get("/login", response_class=HTMLResponse)
def login_page(next: str = "/", user: str = ""):
    return _login_html(next, user=user)


@app.post("/login")
async def login(request: Request):
    form = await request.form()
    users = _users()
    name = str(form.get("username", "")).strip().lower()
    nxt = str(form.get("next") or "/")
    nxt = nxt if nxt.startswith("/") and not nxt.startswith("//") else "/"
    if name not in users or not secrets.compare_digest(str(form.get("password", "")), users[name]["password"]):
        return _login_html(nxt, "That username or password isn't right.", name)
    if users[name]["role"] == "customer" and not nxt.startswith(CUSTOMER_PATHS):
        nxt = "/portal.html"
    return _session(RedirectResponse(nxt, status_code=303), request, name, users)

ANALYSES = {
    "catalog": shared.catalog,
    "conflicts": shared.conflicts,
    "iso_readiness": iso.readiness,
    "trade_inputs": trade.inputs,
    "passport_amb230": trade.passport,
}
JOBS: dict[str, dict] = {}


def _cached(purpose: str):
    files = sorted((f for f in glob.glob(str(CACHE / f"ai_{purpose}_*.json")) if "_part_" not in f),
                   key=lambda f: Path(f).stat().st_mtime)
    if purpose == "catalog" and not files:      # batched catalog from a gateway model: merge every batch
        parts = sorted(glob.glob(str(CACHE / "ai_catalog_part_*.json")))
        if parts:
            return {"documents": [d for f in parts for d in json.loads(Path(f).read_text())["documents"]]}
    return json.loads(Path(files[-1]).read_text()) if files else None


def _run(name: str):
    JOBS[name] = {"state": "running", "started": time.time()}
    try:
        res = ANALYSES[name]()
        JOBS[name] = {"state": "done", "seconds": round(time.time() - JOBS[name]["started"])}
        return res
    except Exception as e:
        traceback.print_exc()
        JOBS[name] = {"state": "error", "error": str(e)}


# ---------- status + evidence ----------
@app.get("/api/status")
def status():
    recs = corpus.load()
    return {"ai_available": ai.available(), "model": ai.model(), "provider": ai.provider(),
            "files": sum(r["kind"] == "file" for r in recs), "web_pages": sum(r["kind"] == "website" for r in recs),
            "withheld": sum(r["blocked"] for r in recs), "duplicates": sum(bool(r["exact_duplicate_of"]) for r in recs),
            "analyses": {k: (JOBS.get(k) or ({"state": "done"} if _cached(k) else {"state": "not_run"})) for k in ANALYSES},
            "today": str(iso.today()), "track": TRACK, "product": PRODUCT, "tagline": TAGLINE}


@app.get("/api/corpus")
def corpus_list():
    cat = {d["doc_id"]: d for d in (_cached("catalog") or {}).get("documents", [])}
    # Scanned documents get their description from their own triage: IDs past the data room differ per server.
    from . import inbox
    tri = {it["id"]: it["triage"] for it in inbox.items() if it.get("triage")}
    out = []
    for r in corpus.load():
        if r["path"].startswith("00_Inbox/"):
            t = tri.get(r["id"], {})
            c = {k: t[k] for k in ("doc_type", "title", "language", "summary_en", "parties", "part_numbers") if k in t}
        else:
            c = cat.get(r["id"], {})
        out.append({k: r[k] for k in ("id", "kind", "path", "ext", "size", "method", "blocked", "block_reason", "exact_duplicate_of")}
                   | {"chars": len(r["text"]), "catalog": c})
    return out


@app.get("/api/doc/{doc_id}")
def doc(doc_id: str):
    r = corpus.by_id().get(doc_id)
    if not r:
        raise HTTPException(404)
    return r


@app.get("/api/raw/{path:path}")
def raw(path: str):
    p = (RAW / path).resolve()
    if not str(p).startswith(str(RAW.resolve())) or not p.is_file():
        raise HTTPException(404)
    return FileResponse(p)


# ---------- AI analyses ----------
@app.post("/api/run/{name}")
def run(name: str):
    if name not in ANALYSES:
        raise HTTPException(404)
    if JOBS.get(name, {}).get("state") == "running":
        return JOBS[name]
    if _cached(name):          # never re-spend on an analysis that already has results
        return {"state": "done"}
    if not ai.available() and not _cached(name):
        raise HTTPException(400, "No ANTHROPIC_API_KEY in .env")
    threading.Thread(target=_run, args=(name,), daemon=True).start()
    return {"state": "running"}


@app.get("/api/results/{name}")
def results(name: str):
    res = _cached(name)
    if name == "iso_readiness" and res:
        titles = {c: t for c, t, _ in iso.CLAUSES}
        for c in res.get("clauses", []):
            c["title"] = titles.get(c["clause"], "")
            c["reuse"] = [std for std, s in iso.REUSE.items() if c["clause"] in s]
    return {"job": JOBS.get(name), "result": res}


@app.get("/api/living")
def living():
    """Registers + sentinels, merged into one alert list for the dashboard."""
    from . import sentinel
    out = iso.living_checks()
    s = sentinel.all_checks()
    for x in s["register_vs_source"]:
        out.append({"area": "Suppliers", "item": x["supplier"], "severity": "critical",
                    "status": f'register says "{x["register_says"]}", certificate {x["source_says"]}',
                    "detail": x["detail"], "clause": "8.4", "source": x["path"]})
    for t in s["training"]:
        out.append({"area": "Competence", "item": f'{t["person"]} · {t["item"]}', "severity": t["severity"],
                    "status": t["status"], "detail": t["detail"], "clause": "7.2", "source": t["source"]})
    for p in s["payables"]:
        out.append({"area": "Payables", "item": p["vendor"], "severity": p["severity"],
                    "status": f'possible duplicate payment ({p["why"]})',
                    "detail": "; ".join(f'{e["invoice"]} {e["total"]} {e["cur"]} paid {e["paid"]}' for e in p["entries"]),
                    "clause": "-", "source": p["source"]})
    for e in s["expiries"]:
        if e["days"] < 0 and not any(e["path"] == o["source"] for o in out):
            out.append({"area": "Certificates", "item": e["path"].split("/")[-1], "severity": "high",
                        "status": f'expired {e["date"]} ({-e["days"]} days ago)', "detail": e["context"][:160],
                        "clause": "-", "source": e["path"]})
    # A red tag clears only when a person approved a document that resolves it (from the inbox).
    resolved = {k[len("resolve:"):]: h[-1] for k, h in store.reviews().items()
                if k.startswith("resolve:") and h and h[-1]["decision"] == "approved"}
    for a in out:
        hit = next((v for k, v in resolved.items() if a["item"].lower() in k.lower() or k.lower() in a["item"].lower()), None)
        if hit:
            a["resolved"] = {"by": hit["by"], "at": hit["at"], "note": hit["note"]}
    sev = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    return sorted(out, key=lambda x: (bool(x.get("resolved")), sev.get(x["severity"], 4), x["area"]))


@app.get("/api/search")
def search(q: str, limit: int = 8):
    from .mcp_server import search_evidence
    return search_evidence.__wrapped__(q, limit) if hasattr(search_evidence, "__wrapped__") else search_evidence(q, limit)


@app.get("/api/company")
def company():
    """Facts the header and hero need, each with its source document."""
    return {"name": "Avonbrook Precision Works (Example) Inc.", "site": "Stratford, Ontario", "people": 45,
            "audit_target": "2027-03-01", "audit_label": "Stage 1 audit proposed for March 2027",
            "audit_source": "06_Quality/ISO_Project/Ashcombe_Certification_Quote_2026-11.pdf",
            "registrar": "Ashcombe Registrar (Example) Inc.", "today": str(iso.today())}


@app.get("/api/money")
def money_view():
    """Time and money at stake, each figure with its source document."""
    from . import money
    return money.facts(_cached("trade_inputs"))


@app.get("/api/suppliers")
def suppliers_view():
    """Every supplier with its problems and the fix for each, from the approved list, BOM origin proof and findings."""
    from . import money, suppliers
    parts = ["AMB-210", "AMB-220", "AMB-230", "AMB-240", "AMB-250"]
    vols = {p["part"]: p.get("volume", 0) for p in money.facts(_cached("trade_inputs")).get("parts", [])}
    return suppliers.build({p: cusma(p) for p in parts}, living(), (_cached("conflicts") or {}).get("conflicts", []),
                           iso._rows("03_Purchasing/AP/Approved_Supplier_List_2025-11.xlsx"), vols)


@app.get("/api/sentinel")
def sentinel_checks():
    from . import sentinel
    return sentinel.all_checks()


# ---------- trade ----------
@app.get("/api/boms")
def boms():
    return trade.load_boms()


@app.get("/api/shopfloor")
def shopfloor_view():
    """Welding & forming: stations from the equipment list with the quality issues the records attach to each."""
    from . import shopfloor
    return shopfloor.floor((_cached("conflicts") or {}).get("conflicts", []))


@app.get("/api/crosswalk")
def crosswalk_view():
    """One record, many systems: HS code, CUSMA, EU passport, ISO 9001, with relation, provenance and confidence."""
    from . import crosswalk
    return crosswalk.build(trade_inputs=_cached("trade_inputs"), iso_res=_cached("iso_readiness"),
                           passport=_cached("passport_amb230"), catalog=_cached("catalog"), reviews=store.reviews())


@app.get("/api/ready")
def ready():
    """Ready-to-ship meter for every part: origin proven, open findings, customer paperwork."""
    from . import money, readiness, ustariff
    inp, conf = _cached("trade_inputs"), (_cached("conflicts") or {}).get("conflicts", [])
    live, m = living(), money.facts(inp)
    pub = store.get("published_cusma", {})
    rv = store.reviews()
    pp = [f for f in ((_cached("passport_amb230") or {}).get("fields") or []) if f.get("public")]
    hag = m.get("harrowgate") or {}
    prequal_open = any("Prequal" in a["item"] and not a.get("resolved") for a in live)
    out = []
    for p in m["parts"]:
        part, cust = p["part"], p["customer"]
        if cust == "Harrowgate":
            paper = [{"label": f"Corrective action {hag.get('car', 'CAR')} answered", "ok": not (hag.get("days_overdue") or 0) > 0},
                     {"label": "Contractor prequal form current", "ok": not prequal_open}]
        elif cust == "Brennick":
            us = ustariff.check(part, inp, conf, p["sales_cad"])
            paper = [{"label": "Section 232 data matches the evidence", "ok": not us["flags"]},
                     {"label": "HTS code agreed with Brennick", "ok": not us["measure"]["conflict"]},
                     {"label": "Origin statement published to Brennick", "ok": part in pub}]
        elif part == "AMB-230":
            ok = sum(1 for f in pp if (rv.get("passport:" + f["key"]) or [{}])[-1].get("decision") == "approved")
            paper = [{"label": f"Passport fields approved ({ok} of {len(pp)})", "ok": bool(pp) and ok == len(pp),
                      "progress": ok / len(pp) if pp else 0}]
        else:
            paper = []
        out.append({**readiness.score(part, trade_inputs=inp, living=live, conflicts=conf, paperwork=paper),
                    "sales_cad": p["sales_cad"]})
    return {"parts": out, "weights": readiness.WEIGHTS}


@app.get("/api/us-tariff/{part}")
def us_tariff(part: str):
    """Which U.S. measure, Section 232 metal content, and the April reply checked against the evidence."""
    from . import money, ustariff
    conf = (_cached("conflicts") or {}).get("conflicts", [])
    sales = next((p["sales_cad"] for p in money.facts(_cached("trade_inputs"))["parts"] if p["part"] == part), None)
    return ustariff.check(part, _cached("trade_inputs"), conf, sales)


class TariffAnswer(BaseModel):
    question: str
    answer: str
    by: str = "Avonbrook"


@app.post("/api/us-tariff/{part}")
def us_tariff_answer(part: str, a: TariffAnswer):
    from . import ustariff
    if part not in ustariff.US_PARTS or a.question not in ustariff.QUESTIONS or a.answer not in ("yes", "no", "not checked"):
        raise HTTPException(400, "Unknown part, question or answer")
    return ustariff.record(part, a.question, a.answer, a.by)


@app.get("/api/cusma/{part}")
def cusma(part: str, hs: str = ""):
    inp = _cached("trade_inputs")
    if not hs and inp:
        hs = next((h["suggested_hs6"] for h in inp.get("finished_goods_hs", []) if h["part"] == part), "")
    return trade.content(part, inp, hs or None)


class Origin(BaseModel):
    pn: str
    origin: str
    by: str = "reviewer"
    note: str = ""


@app.post("/api/origin")
def set_origin(o: Origin):
    store.set_origin(o.pn, o.origin, o.by, o.note)
    return {"ok": True}


@app.delete("/api/origin/{pn}")
def clear_origin(pn: str):
    ov = store.get("origin_override", {})
    ov.pop(pn, None)
    store.put("origin_override", ov)
    return {"ok": True}


# ---------- human review ----------
class Review(BaseModel):
    item_id: str
    decision: str
    by: str = "Teresa Lindgren"
    note: str = ""


@app.post("/api/review")
def review(r: Review):
    return store.review(r.item_id, r.decision, r.by, r.note)


@app.get("/api/reviews")
def reviews():
    return store.reviews()


# ---------- drafts ----------
class DraftReq(BaseModel):
    kind: str
    clause: str = ""


TASKS: dict[str, dict] = {}


def _background(fn, *args, wait: float = 20.0):
    """Run slow AI work off the request. Answer at once if it finishes within `wait`, else hand back a job id."""
    import uuid
    tid = uuid.uuid4().hex[:10]
    TASKS[tid] = {"state": "running", "started": time.time()}

    def go():
        try:
            TASKS[tid] = {"state": "done", "result": fn(*args)}
        except Exception as e:
            TASKS[tid] = {"state": "error", "error": str(e)}
    th = threading.Thread(target=go, daemon=True)
    th.start()
    th.join(wait)
    t = TASKS[tid]
    if t["state"] == "done":
        return t["result"]
    if t["state"] == "error":
        raise HTTPException(400, t["error"])
    return {"job": tid}


@app.get("/api/job/{tid}")
def job(tid: str):
    t = TASKS.get(tid)
    if not t:
        raise HTTPException(404, "Unknown job")
    return {"state": t["state"], "seconds": round(time.time() - t.get("started", time.time())),
            "result": t.get("result"), "error": t.get("error")}


@app.post("/api/draft")
def make_draft(d: DraftReq):
    return _background(iso.draft, d.kind, d.clause)


@app.post("/api/draft/docx")
def draft_docx(d: dict):
    import docx
    doc = docx.Document()
    doc.add_heading(d.get("title", "Draft"), 0)
    doc.add_paragraph(f'DRAFT for review. Suggested no.: {d.get("doc_number_suggestion", "")}. '
                      "Prepared by ShopFloor Ready; must be reviewed and approved by the Quality Coordinator.")
    for line in d.get("body_markdown", "").splitlines():
        s = line.rstrip()
        if s.startswith("#"):
            doc.add_heading(s.lstrip("#").strip(), min(s.count("#"), 3))
        elif s.startswith(("- ", "* ")):
            doc.add_paragraph(s[2:], style="List Bullet")
        elif s.strip():
            doc.add_paragraph(s)
    if d.get("open_questions_for_human"):
        doc.add_heading("Open questions before approval", 2)
        for q in d["open_questions_for_human"]:
            doc.add_paragraph(q, style="List Number")
    buf = io.BytesIO()
    doc.save(buf)
    name = (d.get("doc_number_suggestion") or "draft").replace(" ", "_") + ".docx"
    return Response(buf.getvalue(), media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


class Key(BaseModel):
    key: str
    base_url: str = ""
    model: str = ""


# Spur Compute (OpenAI-compatible). GLM-5.3 is Spur-hosted in Canada, 1M context, and covered by event credits.
GATEWAYS = {"sk-spur-": ("https://ai.spuric.com/v1", "spur-glm-5-3")}


@app.post("/api/key")
def save_key(k: Key):
    """Local setup only: writes the key to .env on this machine (never returned or logged)."""
    import os
    key = k.key.strip()
    if not key or any(c.isspace() for c in key) or len(key) < 20:
        raise HTTPException(400, "That doesn't look like an API key.")
    if key.startswith("sk-ant-"):
        vals = {"SFR_PROVIDER": "anthropic", "ANTHROPIC_API_KEY": key}
    else:
        base, mdl = next((v for p, v in GATEWAYS.items() if key.startswith(p)), ("", ""))
        base, mdl = k.base_url.strip() or base, k.model.strip() or mdl
        if not base.startswith("https://"):
            raise HTTPException(400, "For this key, also give the provider's https base URL (OpenAI-compatible).")
        vals = {"SFR_PROVIDER": "openai", "SFR_API_KEY": key, "SFR_BASE_URL": base, "SFR_MODEL": mdl or "deepseek-chat"}
    env = ROOT / ".env"
    keep = [l for l in (env.read_text().splitlines() if env.exists() else [])
            if l.split("=", 1)[0] not in {"SFR_PROVIDER", "ANTHROPIC_API_KEY", "SFR_API_KEY", "SFR_BASE_URL", "SFR_MODEL"}]
    env.write_text("\n".join([f"{a}={b}" for a, b in vals.items()] + keep) + "\n")
    env.chmod(0o600)
    for name in ("ANTHROPIC_API_KEY", "SFR_API_KEY", "SFR_BASE_URL", "SFR_MODEL"):
        os.environ.pop(name, None)
    os.environ.update(vals)
    return {"ok": True, "provider": vals["SFR_PROVIDER"], "model": vals.get("SFR_MODEL", "claude-opus-5-5")}


@app.post("/api/ai-test")
def ai_test():
    """One tiny request to prove the key and endpoint work, before spending on full analyses."""
    if not ai.available():
        raise HTTPException(400, "No AI key set.")
    import os
    try:
        if ai.provider() == "openai":
            from openai import OpenAI
            c = OpenAI(api_key=os.environ["SFR_API_KEY"], base_url=os.environ["SFR_BASE_URL"], timeout=60)
            r = c.chat.completions.create(model=ai.model(), max_tokens=20,
                                          messages=[{"role": "user", "content": "Reply with the word ready."}])
            return {"ok": True, "provider": "openai", "model": r.model, "reply": (r.choices[0].message.content or "").strip()[:40]}
        import anthropic
        r = anthropic.Anthropic().messages.create(model=ai.model(), max_tokens=20,
                                                  messages=[{"role": "user", "content": "Reply with the word ready."}])
        return {"ok": True, "provider": "anthropic", "model": r.model, "reply": "".join(b.text for b in r.content if b.type == "text")[:40]}
    except Exception as e:
        raise HTTPException(400, f"{type(e).__name__}: {str(e)[:300]}")


# ---------- inbox: paperwork scanned on a phone ----------
from fastapi import File, Form, UploadFile


@app.post("/api/scan")
async def scan(file: UploadFile = File(...), by: str = Form("Scanner"), note: str = Form("")):
    from . import inbox
    data = await file.read()
    if not data:
        raise HTTPException(400, "The file was empty.")
    if len(data) > 25 * 1024 * 1024:
        raise HTTPException(400, "That file is over 25 MB. Take the photo again at a lower resolution.")
    ext = Path(file.filename or "").suffix.lower()
    if ext and ext not in {".jpg", ".jpeg", ".png", ".heic", ".webp", ".pdf", ".docx", ".xlsx", ".csv", ".txt", ".eml"}:
        raise HTTPException(400, f"{ext} files aren't supported. Send a photo, PDF or Office file.")
    return inbox.receive(file.filename or "scan.jpg", data, by.strip() or "Scanner", note)


@app.get("/api/inbox")
def inbox_list():
    from . import inbox
    return inbox.items()


@app.post("/api/inbox/{item_id}/retry")
def inbox_retry(item_id: str):
    from . import inbox
    if not inbox.retry(item_id):
        raise HTTPException(404, "No such document")
    return {"ok": True}


@app.on_event("startup")
def _resume_inbox():
    from . import inbox
    try:
        inbox.resume()
    except Exception:
        traceback.print_exc()


class Question(BaseModel):
    question: str


@app.post("/api/ask")
def ask(q: Question):
    """Front door for people and agents: a question in, a cited answer out."""
    if not q.question.strip():
        raise HTTPException(400, "Type a question first.")
    return _background(shared.ask, q.question.strip()[:500])


# ---------- coach, audit rehearsal, reuse across standards ----------
@app.get("/api/coach")
def coach_view():
    from . import coach
    return coach.coach()


class TaskDone(BaseModel):
    id: str
    done: bool = True
    by: str = "Avonbrook"


@app.post("/api/coach/done")
def coach_done(t: TaskDone):
    if not t.id.startswith("action:"):
        raise HTTPException(400)
    return store.review(t.id, "approved" if t.done else "reopened", t.by, "marked done in Coach" if t.done else "reopened")


class Rehearsal(BaseModel):
    clause: str
    question: str
    answer: str = ""


@app.post("/api/rehearse")
def rehearse(r: Rehearsal):
    from . import coach
    if not r.question.strip():
        raise HTTPException(400, "No question to answer.")
    return _background(coach.rehearse, r.clause[:80], r.question[:600], r.answer[:2000])


@app.get("/api/standards")
def standards_view():
    from . import coach
    return coach.standards()


# ---------- data control ----------
class Privacy(BaseModel):
    path: str
    blocked: bool
    reason: str = "blocked by reviewer"


@app.post("/api/privacy")
def set_privacy(p: Privacy):
    privacy.set_manual(p.path, p.blocked, p.reason)
    return {"ok": True}


@app.get("/api/egress")
def egress():
    return privacy.egress_log()


@app.get("/api/access")
def access():
    """Calls made by outside agents through the MCP front door."""
    f = privacy.STORE / "access_log.jsonl"
    return [json.loads(l) for l in f.read_text().splitlines() if l.strip()] if f.exists() else []


# ---------- customer portal: only what Avonbrook has chosen to publish to that customer ----------
PASSPORT_PARTS = {"AMB-230"}
STATEMENTS = ("Originating under CUSMA", "Not originating", "Under review")


def _customer_of(request: Request) -> str:
    who = request.state.who
    if who["role"] == "customer":
        return who["customer"]
    c = request.query_params.get("c", "Brennick")          # admins can preview any customer's portal
    if c not in CUSTOMERS:
        raise HTTPException(404, "No such customer.")
    return c


def _requests() -> list[dict]:
    return store.get("customer_requests", [])


@app.get("/api/portal")
def portal(request: Request):
    cust = _customer_of(request)
    pub = store.get("published_cusma", {})
    parts = []
    for pn, b in trade.load_boms().items():
        if b["customer"] != cust:
            continue
        import re as _re
        m = _re.search(r"\(([A-Z0-9-]+)\)", b["header"])
        rev = _re.search(r"Rev\s+([A-Z])\b", b["header"])
        parts.append({"part": pn, "name": b["name"], "customer_pn": m.group(1) if m else "",
                      "drawing_rev": rev.group(1) if rev else "", "volume": b.get("volume", ""),
                      "cusma": pub.get(pn), "passport": f"/passport/{pn}" if pn in PASSPORT_PARTS else None})
    reqs = [r for r in _requests() if r["customer"] == cust]
    return {"customer": cust, **CUSTOMERS[cust], "parts": parts, "requests": list(reversed(reqs)),
            "viewer": request.state.who}


class CustomerRequest(BaseModel):
    part: str = ""
    kind: str
    message: str = ""


@app.post("/api/portal/request")
def portal_request(r: CustomerRequest, request: Request):
    cust = _customer_of(request)
    if not r.kind.strip():
        raise HTTPException(400, "Say what you need.")
    from . import buyer_mcp
    return buyer_mcp.create_request(cust, r.part, r.kind, r.message, request.state.who["name"])


@app.get("/api/portal/file/{rid}")
def portal_file(rid: str, request: Request):
    cust = _customer_of(request)
    r = next((x for x in _requests() if x["id"] == rid and x["customer"] == cust), None)
    d = corpus.by_id().get(r["doc_id"]) if r and r.get("doc_id") else None
    if not d or d.get("blocked"):
        raise HTTPException(404, "Nothing attached to this request.")
    return FileResponse(RAW / d["path"], filename=Path(d["path"]).name)


@app.get("/api/requests")
def requests_list():
    return list(reversed(_requests()))


class Answer(BaseModel):
    reply: str
    doc_id: str = ""
    by: str = "Avonbrook"


@app.post("/api/requests/{rid}/answer")
def answer_request(rid: str, a: Answer):
    reqs = _requests()
    r = next((x for x in reqs if x["id"] == rid), None)
    if not r:
        raise HTTPException(404)
    doc_id = a.doc_id.strip().upper()
    if doc_id:
        d = corpus.by_id().get(doc_id)
        if not d or d["kind"] != "file":
            raise HTTPException(400, f"No file {doc_id} in the evidence room.")
        if d.get("blocked"):
            raise HTTPException(400, f"{doc_id} is withheld by the data policy and can't be shared.")
        r["doc_id"], r["doc_name"] = doc_id, Path(d["path"]).name
    r.update(reply=a.reply.strip(), status="answered", answered_by=a.by, answered_at=time.strftime("%Y-%m-%d %H:%M"))
    store.put("customer_requests", reqs)
    return r


class Publish(BaseModel):
    statement: str
    note: str = ""
    by: str = "Avonbrook"


@app.post("/api/publish/cusma/{part}")
def publish_cusma(part: str, p: Publish):
    """Snapshot today's CUSMA figures for this part into the customer's portal, with a person's statement."""
    if p.statement not in STATEMENTS:
        raise HTTPException(400, "Pick one of: " + ", ".join(STATEMENTS))
    c = cusma(part)
    pub = store.get("published_cusma", {})
    pub[part] = {"statement": p.statement, "note": p.note.strip(), "by": p.by, "at": time.strftime("%Y-%m-%d"),
                 "rvc_tv": c["rvc_transaction_value_pct"], "rvc_nc": c["rvc_net_cost_pct_approx"], "hs6": c.get("hs6"),
                 "canadian_content": c.get("canadian_content_pct"),
                 "unproven_inputs": sum(1 for l in c["lines"] if l["status"] in ("unproven", "unknown", "not_checked", "conflicting"))}
    store.put("published_cusma", pub)
    store.review("cusma:" + part, "approved", p.by, f"Published to customer: {p.statement}")
    return pub[part]


@app.delete("/api/publish/cusma/{part}")
def unpublish_cusma(part: str):
    pub = store.get("published_cusma", {})
    pub.pop(part, None)
    store.put("published_cusma", pub)
    return {"ok": True}


@app.get("/api/published")
def published():
    return {"cusma": store.get("published_cusma", {}), "customers": CUSTOMERS}


# ---------- public passport page (only approved, public fields) ----------
@app.get("/api/qr")
def qr(url: str):
    img = qrcode.make(url)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return Response(buf.getvalue(), media_type="image/png")


PASSPORT_TEXT = {
    "en": {"title": "Digital Product Passport", "what": "TIG-welded aluminium sensor bracket",
           "how": "Values show only after a named Avonbrook person approves them. Every value names the source document held by Avonbrook.",
           "pending_value": "Pending verification by Avonbrook", "verified": "verified", "pending": "pending",
           "source": "Source", "demo": "Demo for K-Dub Hacks 2026. Fictitious company."},
    "fr": {"title": "Passeport numérique de produit", "what": "Support de capteur en aluminium soudé TIG",
           "how": "Les valeurs n’apparaissent qu’après l’approbation d’une personne nommée chez Avonbrook. Chaque valeur indique le document source conservé par Avonbrook.",
           "pending_value": "En attente de vérification par Avonbrook", "verified": "vérifié", "pending": "en attente",
           "source": "Source", "demo": "Démonstration pour K-Dub Hacks 2026. Entreprise fictive."},
}


def _passport_fr(pp: dict) -> dict:
    """The cached French translation, if it has been made. A public page never triggers an AI call."""
    files = sorted(glob.glob(str(CACHE / "ai_passport_fr_*.json")), key=lambda f: Path(f).stat().st_mtime)
    if not files:
        return {}
    return {f["key"]: f for f in json.loads(Path(files[-1]).read_text())["fields"]}


@app.get("/passport/{part}", response_class=HTMLResponse)
def public_passport(part: str, lang: str = "en"):
    from html import escape
    pp = _cached("passport_amb230")
    if part != "AMB-230" or not pp:
        raise HTTPException(404, "No published passport for this part.")
    fr = _passport_fr(pp) if lang == "fr" else {}
    lang = "fr" if fr else "en"
    T = PASSPORT_TEXT[lang]
    rv = store.reviews()
    rows = []
    for f in pp["fields"]:
        hist = rv.get(f"passport:{f['key']}", [])
        approved = hist and hist[-1]["decision"] == "approved"
        if not f.get("public"):
            continue
        tr = fr.get(f["key"], {})
        label, value = tr.get("label") or f["label"], tr.get("value") or f["value"]
        val = escape(value) if approved else T["pending_value"]
        src = escape("; ".join(e.get("path", "").split("/")[-1] for e in f.get("evidence", []))) if approved else ""
        badge = "verified" if approved else "pending"
        src_html = f"<div class=src>{T['source']}: {src}</div>" if src else ""
        rows.append(f"<tr><th>{escape(label)}</th><td>{val}{src_html}</td><td class={badge}>{T[badge]}</td></tr>")
    switch = (f"<a href='?lang=en' {'aria-current=page' if lang == 'en' else ''}>English</a> · "
              f"<a href='?lang=fr' {'aria-current=page' if lang == 'fr' else ''}>Français</a>")
    return f"""<!doctype html><html lang={lang}><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>{T['title']} AMB-230</title>
<style>body{{font:15px/1.45 system-ui,sans-serif;max-width:760px;margin:24px auto;padding:0 16px;color:#16202a;background:#fff}}
h1{{font-size:22px;margin:0}}table{{width:100%;border-collapse:collapse;margin-top:16px}}th,td{{text-align:left;vertical-align:top;padding:8px;border-bottom:1px solid #e3e7ec}}
th{{width:34%;font-weight:600}}.src{{color:#66727f;font-size:12px;margin-top:2px}}.verified{{color:#11734b;font-weight:600}}.pending{{color:#9a6200}}
.note{{color:#66727f;font-size:13px}}.lang{{float:right;font-size:13px}}.lang a{{color:#2346A8}}.lang a[aria-current]{{font-weight:700;color:#16202a;text-decoration:none}}</style>
<div class=lang>{switch}</div>
<h1>{T['title']}: AMB-230 / LH-SB-0230</h1>
<p class=note>{T['what']} · Avonbrook Precision Works (Example) Inc., Stratford ON, Canada.<br>{T['how']}</p>
<table>{''.join(rows)}</table>
<p class=note>{T['demo']}</p></html>"""


# ---------- buyer-agent MCP endpoints: /buyer/<customer>/mcp, one per customer, published data only ----------
from mcp.server.transport_security import TransportSecuritySettings  # noqa: E402

from . import buyer_mcp  # noqa: E402

# Sign-in (the PasswordGate above) is the access control here; the Host check is for local servers and would
# refuse the public hostname, so it is turned off for these mounted endpoints.
BUYER_MCP = {c.lower(): buyer_mcp.build(c, info["name"]) for c, info in CUSTOMERS.items()} if TRACK != "audit" else {}
for _slug, _srv in BUYER_MCP.items():
    app.mount(f"/buyer/{_slug}", _srv.streamable_http_app(
        streamable_http_path="/mcp", stateless_http=True, json_response=True,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False)))


@app.on_event("startup")
async def _start_buyer_mcp():
    """Mounted sub-apps don't get their own lifespan, so start each MCP session manager here for the app's life."""
    import contextlib
    stack = contextlib.AsyncExitStack()
    for srv in BUYER_MCP.values():
        await stack.enter_async_context(srv.session_manager.run())
    app.state.buyer_mcp_stack = stack


app.mount("/", StaticFiles(directory=WEB, html=True), name="web")
