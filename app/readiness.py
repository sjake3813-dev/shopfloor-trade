"""Ready to ship: one 0-100 meter per part, built from three checks a person can read.

  Origin proven      40%  share of the part's input value whose origin is proven by documents
  Open findings      30%  red tags and contradictions that name the part, its customer P/N or a supplier on its BOM
  Customer paperwork 30%  what this part's customer is waiting on (CAR answer, Section 232 data and origin
                          statement, or approved passport fields)

Every number comes from data the app already holds; nothing here asks an AI.
"""
from __future__ import annotations

from . import trade

WEIGHTS = {"origin": 40, "findings": 30, "paperwork": 30}
CUSTOMER_PN = {"AMB-210": "HAG-77104", "AMB-220": "BMH-PM-4410", "AMB-230": "LH-SB-0230",
               "AMB-240": "BMH-IM-5120", "AMB-250": "HAG-77260"}
PENALTY = {"critical": 20, "high": 10}          # points off the findings check per open finding


def _names(part: str, suppliers: set[str]) -> list[str]:
    return [part.lower(), CUSTOMER_PN.get(part, "").lower()] + sorted(s for s in suppliers if len(s) > 3)


def _touches(text: str, part: str, suppliers: set[str]) -> bool:
    t = (text or "").lower()
    return any(n and n in t for n in _names(part, suppliers))


def score(part: str, *, trade_inputs: dict | None, living: list[dict], conflicts: list[dict],
          paperwork: list[dict]) -> dict:
    c = trade.content(part, trade_inputs)
    suppliers = {str(l["supplier"]).split()[0].lower() for l in c["lines"] if l.get("supplier")}

    # 1. Origin: value-weighted share of inputs proven by documents; proof that still needs a check counts half.
    credit = {"proven": 1.0, "supported_needs_check": 0.5}
    total = sum(l["ext_cad"] for l in c["lines"]) or 1
    proven = sum(l["ext_cad"] * credit.get(l["status"], 0) for l in c["lines"])
    origin = round(100 * proven / total)
    n_proven = sum(1 for l in c["lines"] if l["status"] == "proven")
    n_partly = sum(1 for l in c["lines"] if l["status"] == "supported_needs_check")

    # 2. Findings: unresolved critical/high red tags and contradictions that touch this part.
    hits = []
    for a in living:
        if a.get("resolved") or a["severity"] not in PENALTY:
            continue
        blob = " ".join(str(a.get(k, "")) for k in ("item", "status", "detail"))
        if part.lower() in blob.lower() or (a["area"] == "Suppliers" and _touches(a["item"], part, suppliers)):
            hits.append({"severity": a["severity"], "what": f'{a["item"]}: {a["status"]}', "kind": "red tag"})
    customer = {"LindqvistHaag": "lindqvist"}.get(c["customer"], str(c["customer"]).lower())
    for x in conflicts:
        if x.get("severity") in PENALTY and _touches(x["title"] + " " + x.get("what_disagrees", ""), part, {customer}):
            hits.append({"severity": x["severity"], "what": x["title"], "kind": "contradiction"})
    findings = max(0, 100 - sum(PENALTY[h["severity"]] for h in hits))

    # 3. Paperwork: share of this customer's checks that pass (built by the caller from live data);
    #    a check with a "progress" fraction (e.g. passport fields approved) earns partial credit.
    done = sum(1 for p in paperwork if p["ok"])
    earned = sum(1.0 if p["ok"] else float(p.get("progress") or 0) for p in paperwork)
    paper = round(100 * earned / len(paperwork)) if paperwork else 100

    total_score = round((WEIGHTS["origin"] * origin + WEIGHTS["findings"] * findings + WEIGHTS["paperwork"] * paper) / 100)
    sev = {"critical": 0, "high": 1}
    return {
        "part": part, "customer": c["customer"], "score": total_score,
        "checks": [
            {"key": "origin", "label": "Origin proven", "weight": WEIGHTS["origin"], "score": origin,
             "detail": f"{n_proven} of {len(c['lines'])} inputs proven" + (f", {n_partly} need{'s' if n_partly == 1 else ''} a check" if n_partly else "")},
            {"key": "findings", "label": "Open findings", "weight": WEIGHTS["findings"], "score": findings,
             "detail": f"{sum(h['severity'] == 'critical' for h in hits)} critical, {sum(h['severity'] == 'high' for h in hits)} high",
             "items": sorted(hits, key=lambda h: sev[h["severity"]])},
            {"key": "paperwork", "label": "Customer paperwork", "weight": WEIGHTS["paperwork"], "score": paper,
             "detail": f"{done} of {len(paperwork)} done", "items": paperwork},
        ],
    }
