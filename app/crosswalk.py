"""Crosswalks: one record, many classification systems (the brief's "under the hood 2").

A record is an evidence file (a mill certificate, an invoice, a drawing) or a product. Each mapping links it to one
target in another system: an HS code, a CUSMA input or estimate, an EU passport field, an ISO 9001 clause. Every
mapping carries what the brief asks for:

  relation    exact | broader | narrower | partial
  provenance  rule-checked (computed by code) | AI-suggested | human-verified (a person approved it)
  confidence  0 to 1 (how well the quote matched the source, or the AI's own confidence)
  valid       from the file's date to its expiry, when the file has one

Nothing new is asked of an AI: this re-reads the analyses already on file and the people's decisions.
"""
from __future__ import annotations

from . import corpus, sentinel, trade

SYSTEMS = ["HS code", "CUSMA", "EU passport", "ISO 9001"]
CHECK_CONF = {"verified": 0.95, "partial": 0.6, "not_found": 0.2}
PARTS = ["AMB-210", "AMB-220", "AMB-230", "AMB-240", "AMB-250"]


def _approved(reviews: dict, key: str) -> bool:
    h = reviews.get(key) or []
    return bool(h) and h[-1].get("decision") == "approved"


def _conf(e: dict, default: float = 0.5) -> float:
    return CHECK_CONF.get(e.get("check") or "", default)


def build(*, trade_inputs: dict | None, iso_res: dict | None, passport: dict | None, catalog: dict | None,
          reviews: dict) -> dict:
    recs = {r["id"]: r for r in corpus.load()}
    cat = {d["doc_id"]: d for d in (catalog or {}).get("documents", [])}
    expiry = {e["doc_id"]: e["date"] for e in sentinel.expiries() if e.get("doc_id")}
    docs: dict[str, list[dict]] = {}
    prods: dict[str, list[dict]] = {p: [] for p in PARTS}

    def add(doc_id, m):
        if doc_id in recs:
            docs.setdefault(doc_id, []).append(m)

    # HS codes: the AI's suggestion per product, and the codes it found written in documents.
    for h in (trade_inputs or {}).get("finished_goods_hs", []):
        part = str(h["part"]).split()[0]
        prov = "human-verified" if _approved(reviews, "hs:" + part) else "AI-suggested"
        if part in prods:
            prods[part].append({"system": "HS code", "target": h["suggested_hs6"], "relation": "exact", "provenance": prov,
                                "confidence": round(float(h.get("confidence") or 0.5), 2), "link": "#trade", "part": part})
        for e in h.get("codes_seen_in_documents", []):
            add(e["doc_id"], {"system": "HS code", "target": f"{part} → {h['suggested_hs6']}", "relation": "exact",
                              "provenance": prov, "confidence": _conf(e), "quote": e.get("quote"), "link": "#trade", "part": part})

    # CUSMA: each traced input line cites the documents that prove (or fail to prove) its origin.
    for part in PARTS:
        c = trade.content(part, trade_inputs)
        prods[part].append({"system": "CUSMA", "target": f"RVC {c['rvc_transaction_value_pct']}% (transaction value)",
                            "relation": "broader", "provenance": "rule-checked",
                            "confidence": round(sum(l["ext_cad"] for l in c["lines"] if l["status"] == "proven")
                                                / (sum(l["ext_cad"] for l in c["lines"]) or 1), 2),
                            "note": "estimate from proven inputs, not a legal determination", "link": "#trade", "part": part})
        for l in c["lines"]:
            human = str(l.get("basis", "")).startswith("human")
            for e in l["evidence"]:
                add(e["doc_id"], {"system": "CUSMA", "target": f"{part} · {l['pn']} origin: {l['origin_used'].split('(')[0].strip()[:48]}",
                                  "relation": "exact" if l["status"] == "proven" else "partial",
                                  "provenance": "human-verified" if human else "AI-suggested",
                                  "confidence": _conf(e), "quote": e.get("quote"), "link": "#trade", "part": part})

    # EU passport (AMB-230): every field cites its documents.
    fields = (passport or {}).get("fields") or []
    if fields:
        ok = sum(1 for f in fields if _approved(reviews, "passport:" + f["key"]))
        prods["AMB-230"].append({"system": "EU passport", "target": f"{len(fields)} fields, {ok} approved", "relation": "exact",
                                 "provenance": "human-verified" if ok == len(fields) else "AI-suggested",
                                 "confidence": round(sum(1 for f in fields if f["status"] == "evidenced") / len(fields), 2),
                                 "link": "#passport", "part": "AMB-230"})
    for f in fields:
        prov = "human-verified" if _approved(reviews, "passport:" + f["key"]) else "AI-suggested"
        for e in f.get("evidence", []):
            add(e["doc_id"], {"system": "EU passport", "target": f["label"],
                              "relation": "exact" if f["status"] == "evidenced" else "partial",
                              "provenance": prov, "confidence": _conf(e), "quote": e.get("quote"), "link": "#passport", "part": "AMB-230"})

    # ISO 9001: evidence for each clause (a document supports a clause, which asks for more: "broader").
    for cl in (iso_res or {}).get("clauses", []):
        no = str(cl["clause"]).split(" ")[0]
        name = cl.get("title") or " ".join(str(cl["clause"]).split(" ")[1:])
        prov = "human-verified" if _approved(reviews, "iso:" + cl["clause"]) else "AI-suggested"
        for e in cl.get("evidence_for", []):
            add(e["doc_id"], {"system": "ISO 9001", "target": f"{no} {name}", "relation": "broader", "provenance": prov,
                              "confidence": _conf(e), "quote": e.get("quote"), "link": "#iso"})
            for part in PARTS:
                if part in (e.get("quote") or ""):
                    prods[part].append({"system": "ISO 9001", "target": f"{no} {name}", "relation": "partial",
                                        "provenance": prov, "confidence": _conf(e), "link": "#iso", "part": part})
    # Supplier certificates checked against the approved supplier list by rule (clause 8.4).
    for x in sentinel.register_vs_source(sentinel.expiries()):
        add(x["doc_id"], {"system": "ISO 9001", "target": "8.4 Control of externally provided processes",
                          "relation": "exact", "provenance": "rule-checked", "confidence": 1.0, "quote": x.get("quote"), "link": "#conflicts"})

    def dedupe(ms):
        seen, out = set(), []
        for m in sorted(ms, key=lambda m: -m["confidence"]):
            k = (m["system"], m["target"])
            if k not in seen:
                seen.add(k)
                out.append(m)
        return sorted(out, key=lambda m: (SYSTEMS.index(m["system"]), -m["confidence"]))

    records = []
    for part, ms in prods.items():
        ms = dedupe(ms)
        records.append({"id": part, "kind": "product", "label": part, "sub": "Product record",
                        "systems": sorted({m["system"] for m in ms}, key=SYSTEMS.index), "mappings": ms})
    for doc_id, ms in docs.items():
        ms, c, r = dedupe(ms), cat.get(doc_id, {}), recs[doc_id]
        records.append({"id": doc_id, "kind": "document", "label": c.get("title") or r["path"].split("/")[-1],
                        "sub": (c.get("doc_type") or "document").replace("_", " "), "path": r["path"],
                        "language": c.get("language"), "valid_from": c.get("doc_date"), "valid_to": expiry.get(doc_id),
                        "systems": sorted({m["system"] for m in ms}, key=SYSTEMS.index), "mappings": ms})
    prod_recs = [r for r in records if r["kind"] == "product"]
    doc_recs = sorted((r for r in records if r["kind"] == "document"), key=lambda r: (-len(r["systems"]), -len(r["mappings"])))
    reused = [r for r in doc_recs if len(r["systems"]) >= 2]
    return {"systems": SYSTEMS, "records": prod_recs + doc_recs,
            "summary": {"documents": len(doc_recs), "reused": len(reused),
                        "mappings": sum(len(r["mappings"]) for r in records),
                        "human_verified": sum(1 for r in records for m in r["mappings"] if m["provenance"] == "human-verified")}}
