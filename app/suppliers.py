"""Suppliers: who Avonbrook buys from, what is wrong with each, and how to fix it.

Built from records already checked elsewhere, regrouped by supplier and said in plain words:
  - the approved supplier list (approved or not, certificate expiry, yearly review)      via iso.living_checks
  - the register-versus-certificate check and possible double payments                  via the living red tags
  - every BOM input's origin proof, with the AI's next step                              via trade.content per part
  - AI contradictions that name the supplier                                             from the conflicts cache
Spend is the BOM cost of each input times the part's yearly volume from the 2026 costing sheet.
"""
from __future__ import annotations

import re

SEV = {"critical": 0, "high": 1, "medium": 2, "low": 3}

# The plain fix for each kind of problem the rules find. Origin and AI findings carry their own next step.
FIX = {
    "not_approved": "Check them out properly (questionnaire, certificate, an inspected first order) and add them to the "
                    "approved list, or buy from an approved supplier instead.",
    "cert_expired": "Ask for their current ISO 9001 certificate. Until it arrives, mark them conditionally approved on the list.",
    "cert_expiring": "Ask for the renewed certificate before it runs out.",
    "cert_no_expiry": "Get a copy of the certificate and write its expiry date on the approved supplier list.",
    "review_due": "Do this year's supplier review: on-time delivery, quality problems and certificate.",
    "paid_twice": "Ask accounts payable to compare the two invoices and request a credit if it was paid twice.",
}
WHAT = {
    "not_approved": "Not on the approved supplier list, but Avonbrook buys from them",
    "cert_expired": "Their quality certificate has expired, but the list still says it's valid",
    "cert_no_expiry": "No expiry date on file for their quality certificate",
    "review_due": "Yearly supplier review is due",
    "paid_twice": "May have been paid twice for one invoice",
}
# The short reason shown first, then why it got its rating.
REASON = {
    "not_approved": "Not approved",
    "cert_expired": "Certificate expired",
    "cert_expiring": "Certificate running out",
    "cert_no_expiry": "Certificate date missing",
    "review_due": "Yearly review due",
    "paid_twice": "Possible double payment",
}
WHY = {
    "not_approved": "Avonbrook's own rules say buy only from approved suppliers. Buying from an unchecked supplier is a direct "
                    "ISO 9001 failure an auditor will find.",
    "cert_expired": "Avonbrook is relying on a certificate that no longer exists, and the list still calls it valid. An auditor "
                    "would write this up on sight.",
    "cert_expiring": "Once it runs out, the supplier no longer counts as approved.",
    "cert_no_expiry": "Without a date, nobody can tell when the certificate stops being valid.",
    "review_due": "ISO 9001 asks Avonbrook to check each supplier once a year.",
    "paid_twice": "Money may have gone out twice for one delivery.",
}
ORIGIN = {
    "unproven": ("high", "No proof of where the {m} was made", "Origin not proven"),
    "unknown": ("high", "No proof of where the {m} was made", "Origin not proven"),
    "not_checked": ("high", "Nobody has checked where the {m} was made", "Origin not checked"),
    "conflicting": ("high", "Papers disagree on where the {m} was made", "Origin papers disagree"),
    "supported_needs_check": ("medium", "Proof of where the {m} was made is on file but needs checking", "Origin proof needs checking"),
}
ORIGIN_WHY = ("Without proof of where it was made, the {m} counts against duty-free status under CUSMA, so parts that use it "
              "may pay tariffs at the border.")
PLAIN = [(r"MIG wire", "MIG welding wire"), (r"TIG rod", "TIG welding rod"), (r"powder coat", "powder paint"), (r"Corni[eè]re aluminium", "aluminium angle"),
         (r"T[oô]le|plaque aluminium", "aluminium plate")]


def material(desc: str) -> str:
    """'Hex bolt M12x40 cl 8.8 zinc + nut' -> 'hex bolt'; French and welding jargon mapped to everyday words."""
    for pat, name in PLAIN:
        if re.search(pat, desc, re.I):
            return name
    words = []
    for w in re.split(r"\s+", desc.split(",")[0].split("(")[0]):
        if re.search(r"\d", w):
            break
        words.append(w)
    name = " ".join(words).strip() or desc
    return name[0].lower() + name[1:]


def key_of(name: str, keys: list[str]) -> str | None:
    n = (name or "").lower()
    return next((k for k in keys if k in n), None)


def build(contents: dict, living: list[dict], conflicts: list[dict], asl: list[dict], volumes: dict) -> dict:
    sup: dict[str, dict] = {}

    def get(short: str) -> dict:
        k = short.lower()
        if k not in sup:
            sup[k] = {"name": short, "full_name": short, "approved": False, "on_list": False, "materials": {}, "parts": set(),
                      "spend_cad": 0.0, "issues": []}
        return sup[k]

    # Who supplies what, from the BOMs (short names), and what each costs a year.
    for part, c in contents.items():
        for l in c["lines"]:
            s = get(l["supplier"])
            s["parts"].add(part)
            s["spend_cad"] += l["ext_cad"] * volumes.get(part, 0)
            m = s["materials"].setdefault(l["pn"], {"pn": l["pn"], "name": material(l["desc"]), "desc": l["desc"],
                                                    "parts": [], "status": l["status"], "line": l})
            m["parts"].append(part)
    # The approved supplier list gives the full legal name and approval.
    for r in asl:
        k = key_of(r.get("Supplier"), list(sup)) or str(r.get("Supplier", "")).split()[0].lower()
        s = sup.get(k) or get(str(r.get("Supplier")).split()[0])
        s.update(full_name=r.get("Supplier"), on_list=True, approved=str(r.get("Status", "")).lower() == "approved")
    keys = list(sup)

    def add(s, kind, sev, what, fix, source=None, parts=None, detail="", reason=None, why=None):
        if kind in FIX and any(i["kind"] == kind for i in s["issues"]):
            return                                         # one of each rule-found kind; AI findings may restate it
        s["issues"].append({"kind": kind, "severity": sev, "what": what, "fix": fix, "detail": detail,
                            "reason": reason or REASON.get(kind), "why": why or WHY.get(kind),
                            "parts": sorted(parts or []), "source": source})

    # Rule-found problems (approved list, certificate, review, double payment).
    for a in living:
        if a["area"] not in ("Suppliers", "Payables"):
            continue
        k = key_of(a["item"], keys)
        if not k:
            continue
        st = a["status"].lower()
        kind = ("paid_twice" if a["area"] == "Payables" else "not_approved" if "not on approved" in st
                else "cert_expired" if "expired" in st else "cert_no_expiry" if "no expiry" in st
                else "review_due" if "review due" in st else "cert_expiring" if "expires" in st else None)
        if not kind:
            continue
        runs_out = re.search(r"\d{4}-\d{2}-\d{2}", st)
        what = WHAT.get(kind) or (f"Their quality certificate runs out on {runs_out.group(0)}" if kind == "cert_expiring" and runs_out
                                  else a["status"])
        add(sup[k], kind, a["severity"], what, FIX[kind], a.get("source"), detail=a.get("detail", ""))

    # Two materials with the same everyday name (10 mm and 12 mm plate) keep their size so the issues stay distinct.
    for s in sup.values():
        names = [m["name"] for m in s["materials"].values()]
        for m in s["materials"].values():
            if names.count(m["name"]) > 1:
                full = m["desc"].split(",")[0].split("(")[0].strip()
                m["name"] = full[0].lower() + full[1:]

    # Origin proof for each material they sell Avonbrook.
    for s in sup.values():
        for m in s["materials"].values():
            if m["line"].get("originating") or m["status"] not in ORIGIN:
                continue
            sev, what, reason = ORIGIN[m["status"]]
            ev = (m["line"].get("evidence") or [{}])[0]
            add(s, "origin", sev, what.format(m=m["name"]),
                m["line"].get("next_step") or "Ask the supplier for a signed origin statement and the mill certificate.",
                {"doc_id": ev.get("doc_id"), "path": ev.get("path")} if ev.get("doc_id") else None, m["parts"],
                f"{m['pn']}: {m['desc']}. Without proof it counts against duty-free status under CUSMA.",
                reason=reason, why=ORIGIN_WHY.format(m=m["name"]))

    # AI contradictions that name the supplier, unless a rule already said the same thing.
    for c in conflicts:
        for k in [k for k in keys if k in c["title"].lower()]:
            t = c["title"].lower()
            same = ("not_approved" if re.search(r"approved suppliers?|unevaluated", t) else
                    "cert_expired" if "certificate expired" in t else None)
            if same and any(i["kind"] == same for i in sup[k]["issues"]):
                continue
            ev = (c.get("evidence") or [{}])[0]
            add(sup[k], "finding", c.get("severity", "medium"), c["title"], c.get("recommended_action") or "Review the finding.",
                {"doc_id": ev.get("doc_id"), "path": ev.get("path")} if ev.get("doc_id") else None,
                why=c.get("why_it_matters"))                # the short reason comes from the page's reason rules

    out = []
    for s in sup.values():
        s["issues"].sort(key=lambda i: SEV.get(i["severity"], 4))
        worst = min((SEV.get(i["severity"], 4) for i in s["issues"]), default=4)
        s["level"] = "red" if worst <= 1 else "amber" if worst == 2 else "green"
        s["parts"] = sorted(s["parts"])
        s["materials"] = [{k: v for k, v in m.items() if k != "line"} | {"proven": bool(m["line"].get("originating"))}
                          for m in s["materials"].values()]
        s["spend_cad"] = round(s["spend_cad"])
        s["counts"] = {k: sum(1 for i in s["issues"] if i["severity"] == k) for k in SEV}
        out.append(s)
    out.sort(key=lambda s: (SEV.get(min((i["severity"] for i in s["issues"]), key=lambda x: SEV.get(x, 4), default="low"), 4)
                            if s["issues"] else 5, -len(s["issues"])))
    return {"suppliers": out,
            "summary": {"suppliers": len(out), "with_problems": sum(1 for s in out if s["level"] != "green"),
                        "issues": sum(len(s["issues"]) for s in out),
                        "not_approved": sum(1 for s in out if any(i["kind"] == "not_approved" for i in s["issues"]))}}
