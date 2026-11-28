"""Rule-based sentinels that run on every document, no AI, no network.

They keep evidence "living": re-run them tomorrow and the answers change with the date.
  * expiry sentinel  - any certificate / letter / record that states an expiry, in EN / FR / ES
  * training sentinel - lapsed tickets, expiring qualifications, staff with no orientation record
  * revision sentinel - several versions of one document; which one is current, which are stale
  * payables sentinel - the same invoice entered or paid twice
  * cross-checks     - a register says "valid" while a source document says expired
"""
from __future__ import annotations

import datetime as dt
import re
from collections import defaultdict

import openpyxl

from . import corpus
from .config import RAW
from .iso import today

MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
MONTHS |= {"janvier": 1, "février": 2, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7,
           "août": 8, "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11, "décembre": 12, "decembre": 12}

DATE = r"(\d{4}-\d{2}-\d{2}|\d{1,2} [A-Za-zéû]+ \d{4}|[A-Z][a-z]+ \d{1,2}, \d{4})"
# Labels in a form layout may wrap onto the next line; inline phrases may not (a status cell
# saying "Expired" must not grab the date from the next row).
EXPIRY = re.compile(
    r"(?i)(?:(valid to|valid until|next due date|expiration date|date d'expiration)\s*[:\-]?\s*"
    r"|(expir\w*|expires? on|échéance|échu depuis le|est échu depuis le|vigencia hasta|válido hasta|vence|lapsed)"
    r"[ \t]*[:\-]?[ \t]*(?:on[ \t]+)?)" + DATE)


def parse_date(s: str):
    s = s.strip().rstrip(".,")
    try:
        if re.match(r"\d{4}-\d{2}-\d{2}$", s):
            return dt.date.fromisoformat(s)
        m = re.match(r"(\d{1,2}) ([A-Za-zéû]+) (\d{4})$", s)
        if m and m.group(2).lower()[:9] in MONTHS or (m and m.group(2).lower()[:3] in MONTHS):
            mon = MONTHS.get(m.group(2).lower(), MONTHS.get(m.group(2).lower()[:3]))
            return dt.date(int(m.group(3)), mon, int(m.group(1)))
        m = re.match(r"([A-Z][a-z]+) (\d{1,2}), (\d{4})$", s)
        if m and m.group(1).lower()[:3] in MONTHS:
            return dt.date(int(m.group(3)), MONTHS[m.group(1).lower()[:3]], int(m.group(2)))
    except ValueError:
        return None
    return None


# Documents whose stated "valid until" is an offer deadline, not a certificate.
NOT_A_CERT = re.compile(r"(?i)quote|price.?list|devis|cotizaci")


def expiries(recs=None) -> list[dict]:
    t, out, seen = today(), [], set()
    for r in recs or corpus.load():
        if r["kind"] != "file" or r["blocked"] or r["exact_duplicate_of"]:
            continue
        for m in EXPIRY.finditer(r["text"]):
            d = parse_date(m.group(3))
            if not d:
                continue
            key = (r["id"], d)
            if key in seen:
                continue
            seen.add(key)
            days = (d - t).days
            ctx = r["text"][max(0, m.start() - 80): m.end() + 20].replace("\n", " ")
            kind = "offer" if NOT_A_CERT.search(r["path"]) else "expiry"
            if kind == "offer":
                continue
            sev = "high" if days < 0 else "medium" if days <= 60 else "info"
            out.append({"doc_id": r["id"], "path": r["path"], "date": str(d), "days": days, "severity": sev,
                        "phrase": m.group(0), "quote": m.group(0), "context": ctx.strip()})
    return sorted(out, key=lambda x: x["days"])


def training() -> list[dict]:
    path = "06_Quality/Records/Training/Training_Matrix_2026.xlsx"
    ws = openpyxl.load_workbook(RAW / path, data_only=True).worksheets[0]
    rows = [list(r) for r in ws.iter_rows(values_only=True)]
    hi = next(i for i, r in enumerate(rows) if r and r[0] == "Name")
    hdr = [str(h or "") for h in rows[hi]]
    t, out, staff = today(), [], []
    for r in rows[hi + 1:]:
        if not r or not r[0] or str(r[0]).startswith(("Fictitious", "Legend", "✓")):
            continue
        d = dict(zip(hdr, r))
        name, role = d["Name"], d.get("Role") or ""
        notes = str(d.get("Notes") or "")
        for col, val in d.items():
            v = str(val or "")
            if "LAPSED" in v.upper():
                crit = bool(re.search(r"AMB-\d{3}", notes))
                out.append({"person": name, "role": role, "item": col, "status": v, "severity": "critical" if crit else "high",
                            "detail": f"Notes: {notes}" if notes else "", "source": path})
            m = re.search(r"exp\w*\s+(\d{4}-\d{2}-\d{2})", v, re.I)
            if m:
                days = (dt.date.fromisoformat(m.group(1)) - t).days
                if days <= 60:
                    out.append({"person": name, "role": role, "item": col, "status": f"{'expired' if days < 0 else 'expires in ' + str(days) + ' days'} ({m.group(1)})",
                                "severity": "high" if days < 30 else "medium", "detail": v, "source": path})
        if not d.get("Orientation"):
            out.append({"person": name, "role": role, "item": "Orientation", "status": "no orientation record",
                        "severity": "medium", "detail": f"Started {d.get('Start date')}", "source": path})
        staff.append((name, bool(d.get("ISO 9001 awareness"))))
    untrained = [n for n, ok in staff if not ok]
    if untrained:
        out.append({"person": f"{len(untrained)} of {len(staff)} staff", "role": "", "item": "ISO 9001 awareness",
                    "status": f"{len(staff) - len(untrained)} of {len(staff)} trained ({round(100 * (len(staff) - len(untrained)) / len(staff))}%)",
                    "severity": "medium", "detail": "Not trained: " + ", ".join(untrained), "source": path})
    sev = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    return sorted(out, key=lambda x: sev[x["severity"]])


REV = re.compile(r"(?i)[ _-]*(rev\d{4}(-\d{2})?|rev[_ -]?[a-z0-9]{1,2}(?=[^a-z0-9]|$)|v\d+-\d+|v\d+(?=[^a-z0-9]|$)|final|draft|shopcopy|copy_of_|R\d(?=[^a-z0-9]|$)|\(\d\))")


def _stem(path: str) -> str:
    name = path.split("/")[-1].rsplit(".", 1)[0]
    name = re.sub(r"(?i)^copy_of_", "", name)
    s = REV.sub("", name)
    s = re.sub(r"(?i)(_?(dated|scan)$)", "", s)
    return re.sub(r"[^a-z0-9]", "", s.lower())


def revisions(recs=None) -> list[dict]:
    groups = defaultdict(list)
    for r in recs or corpus.load():
        if r["kind"] == "file":
            groups[(r["path"].split("/")[0], _stem(r["path"]))].append(r)
    # merge stems in the same top folder where one name contains the other (QM-001 v0-2 / QM-001 Quality Manual v0-3)
    keys = sorted(groups, key=lambda k: len(k[1]))
    for i, a in enumerate(keys):
        for b in keys[i + 1:]:
            if a in groups and b in groups and a[0] == b[0] and len(a[1]) >= 5 and a[1] in b[1] and len(b[1]) - len(a[1]) <= 14:
                groups[a].extend(groups.pop(b))
    out = []
    for (_, stem), rs in groups.items():
        if len(rs) < 2 or len(stem) < 4:
            continue
        names = sorted(r["path"].split("/")[-1] for r in rs)
        out.append({"stem": stem, "files": [{"doc_id": r["id"], "path": r["path"]} for r in sorted(rs, key=lambda r: r["path"])],
                    "note": f"{len(rs)} versions of one document: {', '.join(names)}. Confirm which is current; "
                            "mark the others superseded so nobody works from them."})
    # ERP / export files that name an older revision than the drawing register's current one
    reg = next((r for r in recs or corpus.load() if r["path"].endswith("Drawing_Register.xlsx")), None)
    if reg:
        current = dict(re.findall(r"(AMB-\d{3})-D01 \| ([A-Z]) \|[^\n]*\| Current", reg["text"]))
        for r in recs or corpus.load():
            m = re.search(r"(AMB-\d{3})_Rev([A-Z])", r["path"])
            if m and m.group(1) in current and m.group(2) < current[m.group(1)] and "Drawings/" not in r["path"]:
                out.append({"stem": r["path"].split("/")[-1], "files": [{"doc_id": r["id"], "path": r["path"]}, {"doc_id": reg["id"], "path": reg["path"]}],
                            "note": f"{r['path'].split('/')[-1]} is built on Rev {m.group(2)}, but the drawing register says "
                                    f"{m.group(1)} is at Rev {current[m.group(1)]}. Production may be using an outdated BOM."})
    return out


def payables() -> list[dict]:
    path = "03_Purchasing/AP/AP_Invoice_Register_2026.xlsx"
    ws = openpyxl.load_workbook(RAW / path, data_only=True).worksheets[0]
    rows = [list(r) for r in ws.iter_rows(values_only=True)]
    hi = next(i for i, r in enumerate(rows) if r and r[0] == "Entry")
    hdr = [str(h or "") for h in rows[hi]]
    recs = [dict(zip(hdr, r)) for r in rows[hi + 1:] if r and isinstance(r[0], (int, float))]
    out, by_no, by_amt = [], defaultdict(list), defaultdict(list)
    for e in recs:
        no = re.sub(r"(?i)[^a-z0-9]|r\d$", "", re.sub(r"(?i)[-_ ]?R\d+$", "", str(e["Invoice no."])))
        by_no[(e["Vendor"], no)].append(e)
        by_amt[(e["Vendor"], e["Total"], e["PO ref"])].append(e)
    flagged = set()
    for groups, why in ((by_no, "same invoice number"), (by_amt, "same vendor, PO and total")):
        for k, es in groups.items():
            ids = tuple(sorted(e["Entry"] for e in es))
            if len(es) > 1 and ids not in flagged:
                flagged.add(ids)
                paid = [e for e in es if str(e.get("Status")).lower() == "paid"]
                out.append({"vendor": es[0]["Vendor name"], "why": why, "severity": "high" if len(paid) > 1 else "medium",
                            "entries": [{"entry": e["Entry"], "invoice": e["Invoice no."], "total": e["Total"], "cur": e["Cur"],
                                         "status": e["Status"], "paid": str(e.get("Paid date") or "")[:10], "notes": e.get("PB notes") or ""} for e in es],
                            "detail": f"{len(paid)} of {len(es)} entries marked paid", "source": path})
    return out


def register_vs_source(exp: list[dict]) -> list[dict]:
    """The approved supplier list says a certificate is valid, but the supplier's own paper says expired."""
    from .iso import _rows
    out = []
    for row in _rows("03_Purchasing/AP/Approved_Supplier_List_2025-11.xlsx"):
        name = str(row.get("Supplier") or "")
        first = name.split()[0].lower()
        if "valid" not in str(row.get("ISO 9001 status") or "").lower():
            continue
        for e in exp:
            if e["days"] < 0 and first in e["path"].lower() and ("iso" in e["context"].lower() or "certif" in e["context"].lower()):
                out.append({"supplier": name, "register_says": row.get("ISO 9001 status"), "source_says": f"expired {e['date']}",
                            "doc_id": e["doc_id"], "path": e["path"], "quote": e["phrase"], "severity": "critical",
                            "detail": "QP-05: a supplier whose certificate has expired must be re-evaluated. "
                                      "Any passport or CUSMA document quoting this certificate as valid is wrong."})
                break
    return out


def all_checks() -> dict:
    recs = corpus.load()
    exp = expiries(recs)
    return {"today": str(today()), "expiries": exp, "training": training(), "revisions": revisions(recs),
            "payables": payables(), "register_vs_source": register_vs_source(exp)}


if __name__ == "__main__":
    res = all_checks()
    for k, v in res.items():
        if k == "today":
            continue
        print(f"== {k} ({len(v)})")
        for x in v[:40]:
            print("  ", {kk: vv for kk, vv in x.items() if kk not in ("context", "files", "entries")} | ({"files": [f["path"].split('/')[-1] for f in x["files"]]} if "files" in x else {}) | ({"entries": x["entries"]} if "entries" in x else {}))
