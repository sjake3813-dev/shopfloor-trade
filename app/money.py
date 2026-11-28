"""Time and money: what is at stake, in dollars and days, read from Avonbrook's own records.

Every figure carries the file it came from, so the page can show the proof. Nothing here is estimated by an AI:
sales come from the costing sheet (price x annual volume), the rest is read from quotes, invoices and reports.
If a document is missing or changes shape, that figure is left out rather than guessed.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import re

from . import corpus, sentinel, trade
from .config import STORE
from .iso import today

# Which customer each part belongs to, and words that tie a finding to that customer.
CUSTOMER_WORDS = {
    "Harrowgate": ["Harrowgate", "HAG-", "AMB-210", "AMB-250", "CAR-26-011"],
    "Brennick": ["Brennick", "BMH-", "AMB-220", "AMB-240"],
    "Lindqvist & Haag": ["Lindqvist", "L&H", "AMB-230", "passport", "DPP"],
}
CUSTOMER_FULL = {"LindqvistHaag": "Lindqvist & Haag"}


def _volume(v) -> float | None:
    """'~6,000' -> 6000; '1,200 (2025) / ~700 (2026)' -> 700 (this year's figure wins)."""
    s = str(v or "")
    m = re.search(r"([\d,]+)\s*\(2026\)", s) or re.search(r"([\d,]+)", s)
    return float(m.group(1).replace(",", "")) if m else None


def _num(s: str) -> float:
    return float(s.replace(",", ""))


def _find(recs: list[dict], path_part: str) -> dict | None:
    return next((d for d in recs if path_part in d["path"]), None)


def _src(d: dict | None) -> dict | None:
    return {"doc_id": d["id"], "path": d["path"]} if d else None


def _first_read_minutes() -> float | None:
    """How long the AI took to read and catalogue every file: first to last call of the latest catalogue run."""
    try:
        rows = [json.loads(l) for l in (STORE / "egress_log.jsonl").read_text().splitlines() if l.strip()]
    except OSError:
        return None
    ts = sorted(dt.datetime.fromisoformat(r["ts"]) for r in rows if r["purpose"].startswith("catalog_part"))
    if not ts:
        return None
    run = [ts[-1]]                      # walk back while calls are less than 30 minutes apart
    for t in reversed(ts[:-1]):
        if (run[0] - t).total_seconds() > 1800:
            break
        run.insert(0, t)
    return max(1, math.ceil((run[-1] - run[0]).total_seconds() / 60) + 1)   # +1: the last call's own run time


def facts(trade_inputs: dict | None = None) -> dict:
    recs = corpus.load()
    now = today()
    out: dict = {"today": str(now)}

    # Sales by part and customer: price x annual volume from the 2026 costing sheet.
    boms = trade.load_boms()
    costing = _find(recs, "AMB_Series_Costing_2026")
    parts, customers = [], {}
    for p, b in sorted(boms.items()):
        vol, price = _volume(b.get("volume")), b.get("price_cad")
        if not vol or price is None:
            continue
        c = trade.content(p, trade_inputs)
        cust = CUSTOMER_FULL.get(b.get("customer"), b.get("customer"))
        row = {"part": p, "customer": cust, "price_cad": price, "volume": vol,
               "sales_cad": round(price * vol, 2), "margin_cad": round((price - b["unit_cost_cad"]) * vol, 2),
               "unproven_per_part_cad": c["unproven_value_cad"],
               "unproven_per_year_cad": round(c["unproven_value_cad"] * vol, 2)}
        parts.append(row)
        cu = customers.setdefault(cust, {"customer": cust, "sales_cad": 0.0, "parts": [], "words": CUSTOMER_WORDS.get(cust, [cust])})
        cu["sales_cad"] = round(cu["sales_cad"] + row["sales_cad"], 2)
        cu["parts"].append(p)
    out["parts"], out["customers"] = parts, customers
    out["sales_total_cad"] = round(sum(r["sales_cad"] for r in parts), 2)
    out["unproven_per_year_cad"] = round(sum(r["unproven_per_year_cad"] for r in parts), 2)
    out["sales_source"] = _src(costing)

    # Harrowgate: conditional approval until CAR-26-011 is answered.
    d = _find(recs, "Harrowgate_Supplier_Audit_Report")
    if d:
        due = re.search(r"car_due_date\s+(\d{4}-\d{2}-\d{2})", d["text"])
        result = re.search(r"audit_result\s+([A-Za-z ]+?)\s+supplier_", d["text"])
        score = re.search(r"audit_score\s+(\d+)\s*/\s*100", d["text"])
        hag = customers.get("Harrowgate", {})
        out["harrowgate"] = {"sales_cad": hag.get("sales_cad"), "status": result.group(1).strip() if result else None,
                             "score": int(score.group(1)) if score else None, "car": "CAR-26-011",
                             "car_due": due.group(1) if due else None,
                             "days_overdue": (now - dt.date.fromisoformat(due.group(1))).days if due else None,
                             "source": _src(d), "po_source": _src(_find(recs, "HAG-PO-121977"))}

    # Registrar fees.
    d = _find(recs, "Ashcombe_Certification_Quote")
    if d:
        a = re.search(r"Initial Certification Fees:\s*CAD\s*([\d,]+)", d["text"])
        b = re.search(r"Annual Surveillance Fees:\s*CAD\s*([\d,]+)", d["text"])
        if a:
            out["registrar"] = {"initial_cad": _num(a.group(1)), "annual_cad": _num(b.group(1)) if b else None, "source": _src(d)}

    # Progress since the consultant's gap assessment.
    d = _find(recs, "Meridale_Gap_Assessment")
    if d:
        pct = re.search(r"overall_readiness\s+Approximately\s+(\d+)%", d["text"])
        date = re.search(r"report_date\s+(\d{4}-\d{2}-\d{2})", d["text"])
        span = re.search(r"(\d+[–-]\d+ months)", d["text"])
        if pct and date:
            months = (now.year - int(date.group(1)[:4])) * 12 + now.month - int(date.group(1)[5:7])
            out["consultant"] = {"readiness_pct": int(pct.group(1)), "date": date.group(1), "months_ago": months,
                                 "promised": span.group(1) if span else None, "source": _src(d)}

    # Payments made twice on one invoice number.
    dup = sentinel.payables()
    if dup:
        ap = _find(recs, "AP_Invoice_Register_2026")
        # One payment is probably extra; which one is for accounting to confirm, so show the range.
        out["paid_twice"] = [{"vendor": p["vendor"], "invoices": [e["invoice"] for e in p["entries"]],
                              "low_cad": min(e["total"] for e in p["entries"]), "high_cad": max(e["total"] for e in p["entries"]),
                              "source": _src(ap)} for p in dup if all(e["cur"] == "CAD" for e in p["entries"])]

    # Canadian surtax on a U.S. import that a remission application could recover, net of the broker's fee.
    inv, mail = _find(recs, "EGB_Invoice_Duty_Summary"), _find(recs, "RE_surtax_remission")
    if inv and mail:
        paid = re.search(r"countermeasures.*?n/a\s+([\d,]+\.\d{2})", inv["text"], re.S)
        fee = re.search(r"fee estimate is CAD\s*([\d,]+)", mail["text"])
        if paid and fee:
            out["surtax"] = {"paid_cad": _num(paid.group(1)), "fee_cad": _num(fee.group(1)),
                             "net_cad": round(_num(paid.group(1)) - _num(fee.group(1)), 2),
                             "source": _src(inv), "fee_source": _src(mail)}

    # U.S. tariffs: Brennick's parts ship to the U.S.
    b = customers.get("Brennick")
    if b:
        out["us_tariffs"] = {"sales_cad": b["sales_cad"], "parts": b["parts"],
                             "source": _src(_find(recs, "EGB_Client_Bulletin_Section338"))}

    # Lindqvist & Haag's first order is waiting on the product passport.
    l = customers.get("Lindqvist & Haag")
    if l:
        out["passport_order"] = {"sales_cad": l["sales_cad"], "part": "AMB-230",
                                 "source": _src(_find(recs, "DPP_data_request_AMB-230_LH"))}

    out["first_read"] = {"files": len(recs), "minutes": _first_read_minutes()}
    return out
