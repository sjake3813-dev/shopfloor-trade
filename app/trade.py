"""Track A: one set of product data that powers both a CUSMA content tracker and an EU passport.

Prove it once (each purchased input: supplier, origin, evidence), reuse it twice.
The money math is deterministic and shown line by line; the AI only gathers and grades evidence.
Nothing here is a legal or customs determination; a person confirms every input.
"""
from __future__ import annotations

import re

import openpyxl

from . import store
from .ai import CITES, S, N, B, arr, ask_json, enum, obj
from .config import RAW

BOM_FILE = "04_Engineering/BOMs/AMB_Series_Engineering_BOMs_2026.xlsx"
COST_FILE = "04_Engineering/BOMs/AMB_Series_Costing_2026.xlsx"
CUSMA_COUNTRIES = {"canada", "usa", "united states", "mexico", "méxico", "canada (québec)", "canada (qc)"}


def load_boms() -> dict:
    wb = openpyxl.load_workbook(RAW / BOM_FILE, data_only=True)
    boms = {}
    for ws in wb.worksheets:
        if not ws.title.startswith("AMB-"):
            continue
        rows = [list(r) for r in ws.iter_rows(values_only=True)]
        hdr_i = next(i for i, r in enumerate(rows) if r and r[0] == "Line")
        hdr = rows[hdr_i]
        lines = []
        for r in rows[hdr_i + 1:]:
            if r and isinstance(r[0], (int, float)):
                d = dict(zip(hdr, r))
                lines.append({"line": int(d["Line"]), "pn": d["Input P/N"], "desc": d["Description"],
                              "qty": d["Qty"], "uom": d["UoM"], "unit_cad": d["Unit cost CAD"],
                              "ext_cad": d["Ext cost CAD"], "supplier": d["Supplier"],
                              "bom_origin": d["Origin"], "hs": str(d["HS (suggested)"])})
        boms[ws.title] = {"part": ws.title, "header": rows[1][0] if len(rows) > 1 else "", "lines": lines}

    cw = openpyxl.load_workbook(RAW / COST_FILE, data_only=True).worksheets[0]
    crow = [list(r) for r in cw.iter_rows(values_only=True)]
    hi = next(i for i, r in enumerate(crow) if r and r[0] == "Part no.")
    for r in crow[hi + 1:]:
        if r and str(r[0]).startswith("AMB-") and r[0] in boms:
            d = dict(zip(crow[hi], r))
            boms[r[0]].update({"name": d["Name"], "customer": d["Customer"], "price_cad": d["Price CAD"],
                               "price_native": f'{d["Price (native)"]} {d["Price currency"]}',
                               "material_cad": d["Material CAD"], "conversion_cad": d["Conversion CAD"],
                               "unit_cost_cad": d["Unit cost CAD"], "volume": d["Annual volume"]})
    return boms


# ---------- AI: evidence for every purchased input (shared by CUSMA + passport) ----------
INPUT_SCHEMA = obj({"inputs": arr(obj({
    "pn": S,
    "supplier": S,
    "claimed_origin": S,
    "evidenced_origin": S,
    "melted_cast_or_made_in": S,
    "origin_status": enum("proven", "supported_needs_check", "conflicting", "unproven", "unknown"),
    "cusma_originating_likely": enum("yes", "no", "unknown"),
    "evidence": CITES,
    "issues": arr(S),
    "next_step": S,
    "confidence": N,
})), "finished_goods_hs": arr(obj({
    "part": S,
    "suggested_hs6": S,
    "alternatives": arr(S),
    "reasoning": S,
    "codes_seen_in_documents": CITES,
    "confidence": N,
}))})

INPUT_TASK = """For the AMB series (AMB-210, AMB-220, AMB-230, AMB-240, AMB-250), trace EVERY purchased input P/N on the
engineering BOMs to its supplier and country of origin, using ALL evidence: BOM, origin tracker draft, supplier invoices,
packing slips, mill test reports, supplier CUSMA certifications and declarations, photos of cartons/labels, emails.
For each input P/N (one entry per P/N):
- claimed_origin (what our records say) vs evidenced_origin (what the strongest supplier document actually proves).
- melted_cast_or_made_in: where the metal was melted/cast or the part produced, if stated.
- origin_status: proven (supplier certification/MTR naming origin), supported_needs_check, conflicting (documents disagree),
  unproven (only our own spreadsheet or a distributor), unknown.
- cusma_originating_likely: yes/no/unknown. Distributor statements and "Made in Canada" slips without a certification are not proof.
- evidence (doc_id + exact quote), issues (expired certs, blanket periods, wrong P/N on cert, distributor stock), next_step, confidence 0-1.
Also suggest a 6-digit HS code for each finished part with reasoning and alternatives, citing every code that appears in the
documents (BOM notes, invoices, customer POs, certification). These are suggestions for a customs broker to confirm."""


TRADE_SCOPE = ["02_Sales/Brennick", "02_Sales/LindqvistHaag", "03_Purchasing", "04_Engineering", "05_Trade"]
PASSPORT_SCOPE = ["01_Company/Prequal_Certs/WCA", "02_Sales/LindqvistHaag", "03_Purchasing/Alumarel_FR", "03_Purchasing/Jorvantek",
                  "03_Purchasing/AP/Approved", "04_Engineering", "05_Trade/EU_DPP", "06_Quality/Records/Training",
                  "06_Quality/Records/Inspection/FAI", "06_Quality/ISO_Project/ISO_Status"]


def inputs() -> dict:
    from . import ai
    if ai.provider() == "anthropic":
        return ask_json(INPUT_TASK, INPUT_SCHEMA, "trade_inputs", effort="high")
    # Gateway models: origin evidence and HS classification run as two smaller requests in parallel.
    origin_scope = ["03_Purchasing/Alumarel_FR", "03_Purchasing/Bayline", "03_Purchasing/Jorvantek", "03_Purchasing/Kestwood",
                    "03_Purchasing/Ridgeharbour", "03_Purchasing/Valdora", "03_Purchasing/Quillmont",
                    "05_Trade/CUSMA/Origin", "04_Engineering/BOMs/AMB_Series_Engineering"]
    hs_scope = ["04_Engineering/Specs", "04_Engineering/BOMs/AMB_Series_Engineering", "05_Trade", "02_Sales/Brennick",
                "02_Sales/LindqvistHaag", "02_Sales/Harrowgate/INV", "02_Sales/Harrowgate/HAG-PO-121977"]
    # Origins in three supplier groups so no single answer runs past the model's output limit.
    groups = [("Ridgeharbour",), ("Kestwood",), ("Alumarel",), ("Quillmont", "Bayline"), ("Valdora", "Jorvantek")]
    pns: dict[str, set] = {}
    for b in load_boms().values():
        for ln in b["lines"]:
            pns.setdefault(ln["supplier"], set()).add(ln["pn"])
    common = ["05_Trade/CUSMA/Origin", "04_Engineering/BOMs/AMB_Series_Engineering"]
    jobs = []
    for i, g in enumerate(groups):
        mine = sorted(p for s in g for p in pns.get(s, ()))
        scope = common + [p for p in origin_scope if any(s in p for s in g)] + ["!website"]
        jobs.append(lambda mine=mine, scope=scope, g=g: ask_json(
            INPUT_TASK + f"\nThis request: fill `inputs` ONLY for these input P/Ns: {', '.join(mine)}. "
            "Return `finished_goods_hs` as an empty list. Keep it compact: at most 2 evidence quotes and 2 issues per input.",
            INPUT_SCHEMA, "trade_part", effort="low", cache_key="origin_" + "-".join(g).lower(), scope=scope))
    jobs.append(lambda: ask_json(INPUT_TASK + "\nThis request: fill `finished_goods_hs` for all five parts; return `inputs` as an empty list.",
                                 INPUT_SCHEMA, "trade_part", cache_key="hs", scope=hs_scope))
    parts = ai.parallel(jobs, 4)
    res = {"inputs": [x for p in parts[:-1] if p for x in p["inputs"]],
           "finished_goods_hs": parts[-1]["finished_goods_hs"] if parts[-1] else []}
    from .config import CACHE
    import json
    (CACHE / "ai_trade_inputs_merged.json").write_text(json.dumps(res, indent=1, ensure_ascii=False))
    return res


# ---------- deterministic CUSMA content estimate ----------
def _is_cusma(origin: str) -> bool:
    o = (origin or "").strip().lower()
    return o in CUSMA_COUNTRIES or o.startswith(("canada", "usa", "united states", "mexico", "méxico"))


def content(part: str, ai_inputs: dict | None = None, hs6: str | None = None) -> dict:
    """RVC estimate. Origin per line = human override > AI evidence > BOM. Unknown counts as non-originating."""
    b = load_boms()[part]
    ev = {i["pn"]: i for i in (ai_inputs or {}).get("inputs", [])}
    overrides = store.get("origin_override", {})
    rows, vnm, unproven = [], 0.0, 0.0
    for ln in b["lines"]:
        e = ev.get(ln["pn"], {})
        ov = overrides.get(ln["pn"])
        if ov:
            origin, basis = ov["origin"], f'human: {ov.get("by", "reviewer")}'
            originating = _is_cusma(origin)
        elif e:
            origin = e.get("evidenced_origin") or e.get("claimed_origin") or ln["bom_origin"]
            basis = f'AI evidence ({e.get("origin_status")})'
            originating = e.get("cusma_originating_likely") == "yes"
        else:
            origin, basis = ln["bom_origin"], "BOM only (no evidence check yet)"
            originating = _is_cusma(origin)
        if not originating:
            vnm += float(ln["ext_cad"])
        if e and e.get("origin_status") in ("unproven", "unknown", "conflicting") and not ov:
            unproven += float(ln["ext_cad"])
        rows.append({**ln, "origin_used": origin, "basis": basis, "originating": originating,
                     "status": e.get("origin_status", "not_checked"), "issues": e.get("issues", []),
                     "evidence": e.get("evidence", []), "next_step": e.get("next_step", "")})
    tv, nc = float(b["price_cad"]), float(b["unit_cost_cad"])
    rvc_tv = (tv - vnm) / tv * 100
    rvc_nc = (nc - vnm) / nc * 100
    heading = (hs6 or "").replace(".", "")[:4]
    shift_flags = [r for r in rows if not r["originating"] and heading and r["hs"].replace(".", "")[:4] == heading]
    # Canadian content: work done in Stratford (price less purchased material) plus inputs proven Canadian.
    ca_inputs = sum(float(r["ext_cad"]) for r in rows
                    if r["originating"] and re.search(r"\bcanada\b", str(r["origin_used"]), re.I))
    made_here = tv - float(b.get("material_cad") or 0)
    return {
        "part": part, "name": b.get("name"), "customer": b.get("customer"), "price_cad": tv,
        "unit_cost_cad": nc, "material_cad": b.get("material_cad"), "vnm_cad": round(vnm, 2),
        "unproven_value_cad": round(unproven, 2),
        "rvc_transaction_value_pct": round(rvc_tv, 1), "rvc_net_cost_pct_approx": round(rvc_nc, 1),
        "canadian_inputs_cad": round(ca_inputs, 2), "made_in_canada_cad": round(made_here, 2),
        "canadian_content_pct": round((made_here + ca_inputs) / tv * 100, 1),
        "hs6": hs6, "tariff_shift_flags": [{"pn": r["pn"], "hs": r["hs"], "why":
            f'Non-originating input {r["pn"]} ({r["hs"]}) is in the same heading as the product ({hs6}); '
            "a 'change of heading' rule would not be met by this input."} for r in shift_flags],
        "lines": rows,
        "formula": "RVC(TV) = (TV - VNM) / TV x 100;  RVC(NC) = (NC - VNM) / NC x 100. "
                   "VNM = value of inputs not proven CUSMA-originating. Net cost approximated by standard unit cost.",
        "disclaimer": "Estimate for discussion with a customs broker. Not a legal origin determination.",
    }


# ---------- French passport (bilingual output for Québec and EU readers) ----------
FR_SCHEMA = obj({"fields": arr(obj({"key": S, "label": S, "value": S, "note": S})), "summary": S})


def passport_fr(pp: dict) -> dict:
    """Translate the passport's public fields into Canadian French once; cached by content, so any change re-translates.
    Only the passport text is sent: no documents."""
    import hashlib
    import json as _json
    fields = [{"key": f["key"], "label": f["label"], "value": f["value"], "note": f.get("note", "")}
              for f in pp["fields"] if f.get("public")]
    payload = _json.dumps({"fields": fields, "summary": pp.get("summary", "")}, ensure_ascii=False)
    task = ("Translate this Digital Product Passport into Canadian French for a buyer. Keep every `key` unchanged. "
            "Keep numbers, units, part numbers, certificate numbers, company names and dates exactly as they are. "
            "Use metric units and French typographic conventions (e.g. 1,24 kg). Translate label, value, note and summary.\n\n"
            + payload)
    return ask_json(task, FR_SCHEMA, "passport_fr", effort="low", recs=[],
                    cache_key=hashlib.sha1(payload.encode()).hexdigest()[:12])


# ---------- passport (EU buyer view) ----------
PASSPORT_SCHEMA = obj({"fields": arr(obj({
    "key": S,
    "label": S,
    "value": S,
    "status": enum("evidenced", "typical_value_only", "conflict", "missing", "to_confirm"),
    "evidence": CITES,
    "note": S,
    "public": B,
})), "summary": S})

PASSPORT_TASK = """Build the Digital Product Passport data for AMB-230 (Lindqvist & Haag P/N LH-SB-0230) that the EU buyer
asked for in their data request email, one field per item they asked for (identifier + drawing rev, manufacturer + site,
material composition, net mass, recycled content pre/post consumer, carbon footprint with method, origin and where the
metal was cast, management-system certifications, substances of concern, repair/disassembly, end-of-life recyclability,
supporting evidence), plus welding certification and lot/batch reference.
For each field give the best value from the documents with doc_id + exact quote, and a status:
evidenced (a current document proves it), typical_value_only (only a supplier typical/average figure), conflict
(documents disagree; say which), missing, to_confirm. Check our draft passport spreadsheet against the source documents and
flag every value in it that is wrong, outdated, or not lot-specific. public = whether this field is safe to show on a public
QR page (prices, supplier contacts and internal notes are not)."""


def passport() -> dict:
    from . import ai
    scope = None if ai.provider() == "anthropic" else PASSPORT_SCOPE
    return ask_json(PASSPORT_TASK, PASSPORT_SCHEMA, "passport_amb230", effort="high", scope=scope)


if __name__ == "__main__":
    for p, b in load_boms().items():
        c = content(p)
        print(p, b.get("name"), "price", c["price_cad"], "VNM", c["vnm_cad"],
              "RVC(TV)", c["rvc_transaction_value_pct"], "RVC(NC)", c["rvc_net_cost_pct_approx"])
