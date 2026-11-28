"""Buyer-agent front door: an MCP server a customer's own AI agent connects to over HTTP.

Each customer gets its own endpoint (/buyer/<customer>/mcp) and its agent signs in with the customer's account.
It sees exactly what the customer portal shows and nothing more:
  * its own parts, and the CUSMA origin statements a named person at Avonbrook has published,
  * the product passport's approved public fields (English or French),
  * its own document requests, and a tool to send a new one (it lands in Avonbrook's Customer portal).
No evidence-room search, no internal findings, no AI calls. Every call is logged to data/store/access_log.jsonl.

Connect from Claude Code, for example:
  claude mcp add --transport http brennick-avonbrook https://shopfloor-ready.fly.dev/buyer/brennick/mcp \
      --header "Authorization: Basic <base64 of customer:password>"
"""
from __future__ import annotations

import glob
import json
import re
import time
from pathlib import Path

from mcp.server.mcpserver import MCPServer

from . import store, trade
from .config import CACHE, STORE

ACCESS_LOG = STORE / "access_log.jsonl"
PASSPORT_PARTS = {"AMB-230"}
STATEMENTS = ("Originating under CUSMA", "Not originating", "Under review")


def _log(customer: str, tool: str, args: dict) -> None:
    with ACCESS_LOG.open("a") as f:
        f.write(json.dumps({"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "tool": f"buyer:{tool}",
                            "args": {"customer": customer, **args}}) + "\n")


def parts_of(customer: str) -> list[dict]:
    pub = store.get("published_cusma", {})
    out = []
    for pn, b in trade.load_boms().items():
        if b["customer"] != customer:
            continue
        m = re.search(r"\(([A-Z0-9-]+)\)", b["header"])
        rev = re.search(r"Rev\s+([A-Z])\b", b["header"])
        out.append({"part": pn, "name": b["name"], "customer_pn": m.group(1) if m else "",
                    "drawing_rev": rev.group(1) if rev else "", "volume": b.get("volume", ""),
                    "cusma": pub.get(pn), "passport": f"/passport/{pn}" if pn in PASSPORT_PARTS else None})
    return out


def create_request(customer: str, part: str, kind: str, message: str, by: str) -> dict:
    reqs = store.get("customer_requests", [])
    rec = {"id": f"R{len(reqs) + 1:03d}", "customer": customer, "part": part, "kind": kind.strip()[:80],
           "message": message.strip()[:2000], "by": by, "at": time.strftime("%Y-%m-%d %H:%M"),
           "status": "open", "reply": "", "doc_id": None, "doc_name": None, "answered_by": None, "answered_at": None}
    reqs.append(rec)
    store.put("customer_requests", reqs)
    return rec


def approved_passport(part: str, language: str = "en") -> dict:
    """Approved public passport fields only; unapproved fields say so. French when a translation exists."""
    if part not in PASSPORT_PARTS:
        return {"part": part, "available": False, "message": "Avonbrook has not published a passport for this part."}
    files = sorted(glob.glob(str(CACHE / "ai_passport_amb230_*.json")), key=lambda f: Path(f).stat().st_mtime)
    if not files:
        return {"part": part, "available": False, "message": "Passport not built yet."}
    pp = json.loads(Path(files[-1]).read_text())
    fr = {}
    if language.lower().startswith("fr"):
        ff = sorted(glob.glob(str(CACHE / "ai_passport_fr_*.json")), key=lambda f: Path(f).stat().st_mtime)
        if ff:
            fr = {f["key"]: f for f in json.loads(Path(ff[-1]).read_text())["fields"]}
    rv = store.reviews()
    fields = []
    for f in pp["fields"]:
        if not f.get("public"):
            continue
        hist = rv.get(f"passport:{f['key']}", [])
        ok = bool(hist) and hist[-1]["decision"] == "approved"
        tr = fr.get(f["key"], {})
        fields.append({"field": tr.get("label") or f["label"],
                       "value": (tr.get("value") or f["value"]) if ok else None,
                       "status": "verified" if ok else "pending verification by Avonbrook",
                       "approved_by": hist[-1]["by"] if ok else None,
                       "sources": [e.get("path", "").split("/")[-1] for e in f.get("evidence", [])] if ok else []})
    return {"part": part, "available": True, "language": "fr" if fr else "en", "fields": fields,
            "public_page": f"/passport/{part}" + ("?lang=fr" if fr else "")}


def build(customer: str, display_name: str) -> MCPServer:
    srv = MCPServer(
        name=f"avonbrook-for-{customer.lower()}",
        instructions=(f"Avonbrook Precision Works (Example) Inc., supplier portal for {display_name}. "
                      "You only see what Avonbrook has published to this customer. An origin statement is only "
                      "valid once published by a named Avonbrook person; 'Under review' means do not rely on it yet. "
                      "Figures are estimates for a customs broker, not a legal origin determination."),
    )

    @srv.tool()
    def my_parts() -> list[dict]:
        """The parts this customer buys from Avonbrook, with their customer part numbers and whether an origin statement is published."""
        _log(customer, "my_parts", {})
        return [{k: p[k] for k in ("part", "name", "customer_pn", "drawing_rev", "volume")}
                | {"origin_statement_published": bool(p["cusma"]), "has_passport": bool(p["passport"])}
                for p in parts_of(customer)]

    @srv.tool()
    def cusma_origin(part: str) -> dict:
        """Does this part qualify under CUSMA? Returns Avonbrook's published origin statement with the regional value
        content figures, who published it and when, or says plainly that nothing has been published yet."""
        _log(customer, "cusma_origin", {"part": part})
        p = next((x for x in parts_of(customer) if x["part"].lower() == part.strip().lower()
                  or x["customer_pn"].lower() == part.strip().lower()), None)
        if not p:
            return {"part": part, "error": "Not one of your parts. Call my_parts to see them."}
        c = p["cusma"]
        if not c:
            return {"part": p["part"], "customer_pn": p["customer_pn"], "published": False,
                    "message": "Avonbrook has not published an origin statement for this part. Use request_document to ask for one."}
        out = {"part": p["part"], "customer_pn": p["customer_pn"], "published": True, "statement": c["statement"],
               "published_by": c["by"], "published_on": c["at"], "note": c.get("note", ""),
               "inputs_still_being_confirmed": c.get("unproven_inputs", 0)}
        if c["statement"] != "Under review":       # same rule as the portal: no half-checked numbers
            out |= {"rvc_transaction_value_pct": c["rvc_tv"], "rvc_net_cost_pct": c["rvc_nc"], "hs6": c.get("hs6"),
                    "canadian_content_pct": c.get("canadian_content")}
        return out

    @srv.tool()
    def product_passport(part: str, language: str = "en") -> dict:
        """The Digital Product Passport for a part: approved public fields only, each with its source documents.
        language: "en" or "fr"."""
        _log(customer, "product_passport", {"part": part, "language": language})
        return approved_passport(part.strip().upper(), language)

    @srv.tool()
    def request_document(part: str, kind: str, details: str = "") -> dict:
        """Ask Avonbrook for a document (e.g. "Certificate of origin (CUSMA)", "Mill or material certificate",
        "Certificate of conformance"). It lands in Avonbrook's queue; a person answers it."""
        _log(customer, "request_document", {"part": part, "kind": kind})
        if part and not any(x["part"] == part.strip().upper() for x in parts_of(customer)):
            return {"error": "Not one of your parts. Call my_parts to see them."}
        rec = create_request(customer, part.strip().upper(), kind or "Document", details, f"{display_name} (AI agent)")
        return {"request_id": rec["id"], "status": "sent", "message": "Avonbrook will reply in your portal."}

    @srv.tool()
    def my_requests() -> list[dict]:
        """This customer's document requests and Avonbrook's replies."""
        _log(customer, "my_requests", {})
        return [{k: r[k] for k in ("id", "part", "kind", "status", "at", "reply", "answered_by", "answered_at", "doc_name")}
                for r in store.get("customer_requests", []) if r["customer"] == customer]

    return srv
