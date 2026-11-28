"""MCP front door: a buyer's or auditor's AI agent can ask Avonbrook questions, under Avonbrook's rules.

  * Agents never see the raw folder, only these tools.
  * Withheld files stay withheld; the public passport only exposes approved, public fields.
  * Every tool call is written to data/store/access_log.jsonl.

Run (stdio):  .venv/bin/python -m app.mcp_server
Add to Claude Code:  claude mcp add avonbrook -- /path/to/.venv/bin/python -m app.mcp_server
"""
from __future__ import annotations

import functools
import glob
import json
import re
import time
from pathlib import Path

from mcp.server.mcpserver import MCPServer

from . import corpus, iso, sentinel, store, trade
from .config import CACHE, STORE

ACCESS_LOG = STORE / "access_log.jsonl"

mcp = MCPServer(
    name="avonbrook-evidence",
    instructions="Avonbrook Precision Works (Example) evidence room. Every answer cites document IDs. "
                 "Values marked pending are not yet approved by Avonbrook and must not be relied on.",
)


def logged(fn):
    @functools.wraps(fn)
    def wrap(*a, **kw):
        with ACCESS_LOG.open("a") as f:
            f.write(json.dumps({"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "tool": fn.__name__, "args": kw or list(a)}) + "\n")
        return fn(*a, **kw)
    return wrap


def _cached(purpose: str):
    files = sorted(glob.glob(str(CACHE / f"ai_{purpose}_*.json")), key=lambda f: Path(f).stat().st_mtime)
    return json.loads(Path(files[-1]).read_text()) if files else None


# The data room is in English, French and Spanish, and questions use plain words ("cast", "expired").
# Each stem pulls in the words the documents actually use, at a lower weight than the question's own words.
_GLOSSARY = {
    "cast": ["coul", "fonder", "smelt", "melt", "billet", "origin"], "smelt": ["coul", "fonder", "cast", "melt"],
    "origin": ["origine", "origen", "made in", "country", "cusma"], "certificat": ["cert", "iso 9001", "valid"],
    "cert": ["certificat"], "expir": ["échéance", "valid", "vencimiento"], "supplier": ["fournisseur", "proveedor", "vendor", "asl"],
    "alumin": ["6061", "alumarel"], "invoice": ["facture", "factura", "inv-"], "weld": ["soud", "wps", "w47"],
    "calibrat": ["étalonn", "cal-", "gauge"], "recycl": ["recyclé", "recycled content"], "carbon": ["co2"],
    "audit": ["auditor", "stage 1"], "approv": ["asl", "approved_supplier"],
}


def _stem(w: str) -> str:
    for suf in ("ations", "ation", "ing", "ies", "es", "ed", "s", "e"):
        if w.endswith(suf) and len(w) - len(suf) >= 4:
            return w[: -len(suf)]
    return w


def _expand(query: str) -> dict[str, float]:
    """Question words (stemmed) at weight 1, glossary words at 0.5, and for a named AMB part its suppliers and inputs."""
    out: dict[str, float] = {}
    for w in re.findall(r"[\w-]+", query.lower()):
        if len(w) <= 2:
            continue
        s = _stem(w)
        out[s] = 1.0
        for k, extra in _GLOSSARY.items():
            if s.startswith(k) or k.startswith(s):
                for e in extra:
                    out.setdefault(e, 0.5)
    for part in re.findall(r"amb-\d{3}", query.lower()):
        try:
            from . import trade
            b = trade.load_boms().get(part.upper())
        except Exception:
            b = None
        for ln in (b or {}).get("lines", []):
            out.setdefault(ln["supplier"].lower(), 0.4)
            out.setdefault(ln["pn"].lower(), 0.4)
    return out


@mcp.tool()
@logged
def search_evidence(query: str, limit: int = 10) -> list[dict]:
    """Keyword search over Avonbrook's documents and website. Returns doc IDs, paths and a snippet."""
    import math
    words = _expand(query)
    recs = [r for r in corpus.load() if not r["blocked"]]
    hays = {r["id"]: (r["text"] + " " + r["path"]).lower() for r in recs}
    idf = {w: math.log((len(recs) + 1) / (1 + sum(w in h for h in hays.values()))) for w in words}
    hits = []
    for r in recs:
        t, hay, p = r["text"].lower(), hays[r["id"]], r["path"].lower()
        score = round(sum(wt * idf[w] * (10 * (w in hay) + 15 * (w in p) + min(t.count(w), 5)) for w, wt in words.items()), 1)
        if score:
            i = min((t.find(w) for w in words if w in t), default=0)
            hits.append({"doc_id": r["id"], "path": r["path"], "score": score,
                         "snippet": r["text"][max(0, i - 120): i + 240].replace("\n", " ")})
    return sorted(hits, key=lambda h: -h["score"])[:limit]


@mcp.tool()
@logged
def get_document(doc_id: str) -> dict:
    """Full extracted text of one document by ID (e.g. D052). Withheld documents are refused."""
    r = corpus.by_id().get(doc_id)
    if not r:
        return {"error": "no such document"}
    if r["blocked"]:
        return {"doc_id": doc_id, "error": f"withheld by Avonbrook data policy: {r['block_reason']}"}
    return {"doc_id": doc_id, "path": r["path"], "text": r["text"]}


@mcp.tool()
@logged
def live_alerts() -> dict:
    """Today's rule-based alerts: overdue calibration, expired certificates, lapsed tickets, duplicate payments."""
    return {"registers": iso.living_checks(), "sentinels": sentinel.all_checks()}


@mcp.tool()
@logged
def cusma_content(part: str) -> dict:
    """Regional value content estimate for an AMB part (AMB-210..AMB-250), line by line, with origin evidence."""
    inp = _cached("trade_inputs")
    hs = next((h["suggested_hs6"] for h in (inp or {}).get("finished_goods_hs", []) if h["part"] == part), None)
    return trade.content(part, inp, hs)


@mcp.tool()
@logged
def product_passport(part: str = "AMB-230") -> dict:
    """The EU product passport as a buyer may see it: only public fields, values only where Avonbrook approved them."""
    pp = _cached("passport_amb230")
    if part != "AMB-230" or not pp:
        return {"error": "no passport published for this part"}
    rv = store.reviews()
    out = []
    for f in pp["fields"]:
        if not f.get("public"):
            continue
        h = rv.get(f"passport:{f['key']}", [])
        ok = bool(h) and h[-1]["decision"] == "approved"
        out.append({"field": f["label"], "value": f["value"] if ok else None, "status": "verified" if ok else "pending",
                    "sources": [e.get("doc_id") for e in f.get("evidence", [])] if ok else []})
    return {"part": part, "fields": out}


@mcp.tool()
@logged
def iso_readiness_summary() -> dict:
    """ISO 9001 readiness by clause (status and score) plus Stage 1 blockers, if the assessment has been run."""
    res = _cached("iso_readiness")
    if not res:
        return {"error": "readiness assessment not run yet"}
    return {"headline": res["headline"], "blockers": [b["blocker"] for b in res["stage1_blockers"]],
            "clauses": [{"clause": c["clause"], "status": c["status"], "score": c["score"]} for c in res["clauses"]]}


@mcp.tool()
@logged
def ask_avonbrook(question: str) -> dict:
    """Ask a question in plain language; the answer cites Avonbrook's documents (uses the AI model)."""
    from . import shared
    try:
        return shared.ask(question)
    except RuntimeError as e:
        return {"error": str(e)}


if __name__ == "__main__":
    mcp.run("stdio")
