"""Welding & forming: Avonbrook's shop floor as stations, each carrying the quality issues the records point at.

Stations come from the equipment list (tag, bay, status, preventive maintenance). Issues are attached from:
  - the equipment list itself (down, not calibrated, frequently down, PM date passed)
  - the calibration register ("Used for" says which station each instrument serves)
  - the training matrix (lapsed or expiring welder tickets)
  - AI contradictions already on file, matched to a station by what they are about
  - two versions of one welding procedure data sheet posted on the floor
  - the customer audit report's observation about robot cell R2
Every issue carries its source file. The floor layout in the 3D view is schematic: the records give each machine's bay,
not its coordinates.
"""
from __future__ import annotations

import datetime as dt
import re

from . import corpus, sentinel
from .iso import today

EQUIP = "01_Company/Equipment/Equipment_List_2026"
CAL = "Calibration_Register_2026"
SEV = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}

# What each machine is, for the 3D shape, and the station a calibration "Used for" or a finding belongs to.
KIND = [(r"laser", "laser"), (r"press brake", "brake"), (r"robotic", "robot"), (r"manual mig", "mig"), (r"tig", "tig"),
        (r"vertical machining|horizontal machining", "mill"), (r"lathe", "lathe"), (r"powder", "powder"),
        (r"band saw", "saw"), (r"bead-blast", "blast"), (r"coordinate measuring|cmm", "cmm"), (r"forklift|crane", "crane")]
CAL_TO = [(r"cure oven|powder", "EQ-12"), (r"first article|cmm", "EQ-15"), (r"machining|bushing", "EQ-03"),
          (r"weld", "EQ-10"), (r"inspection|torque|thread", "EQ-15")]
# Matched on a finding's title, first rule wins (inspection before powder: "gauges calibrated" is a QC-corner issue).
FIND_TO = [(r"WPDS|welding parameter|welding procedure", ["EQ-10"]), (r"W47\.2|aluminium welding|TIG-welded", ["EQ-11"]),
           (r"welder|WCA qualification|welding performed by", ["EQ-10"]), (r"CMM|first-article|first article", ["EQ-15"]),
           (r"gauges calibrated|overdue instruments|final inspection", ["EQ-15"]),
           (r"thermocouple|cure oven|powder|flaking|coating", ["EQ-12"]), (r"\bR2\b|robot", ["EQ-09"])]


def _find(recs, part):
    return next((r for r in recs if part in r["path"]), None)


def _src(r):
    return {"doc_id": r["id"], "path": r["path"]} if r else None


def _date(s):
    m = re.search(r"(\d{4}-\d{2}-\d{2})", str(s or ""))
    return dt.date.fromisoformat(m.group(1)) if m else None


def _rows(text: str, first: str) -> list[dict]:
    """Rows of a pipe-separated sheet, keyed by the header row that starts with `first`."""
    lines = [l for l in text.splitlines() if "|" in l]
    hi = next((i for i, l in enumerate(lines) if l.split("|")[0].strip() == first), None)
    if hi is None:
        return []
    hdr = [c.strip() for c in lines[hi].split("|")]
    return [dict(zip(hdr, [c.strip() for c in l.split("|")])) for l in lines[hi + 1:]]


def floor(conflicts: list[dict] | None = None) -> dict:
    recs = corpus.load()
    now = today()
    eq_doc, cal_doc = _find(recs, EQUIP), _find(recs, CAL)
    if not eq_doc:
        return {"stations": [], "note": "Equipment list not found."}
    list_date = re.search(r"(\d{4}-\d{2}-\d{2})", eq_doc["text"][:300])
    stations = {}
    for r in _rows(eq_doc["text"], "Tag"):
        tag = r.get("Tag", "")
        if not tag.startswith("EQ-"):
            continue
        name = r.get("Equipment", "")
        kind = next((k for p, k in KIND if re.search(p, name, re.I)), "other")
        if kind == "crane":
            continue                                   # moves between bays; not a fixed station
        st = {"tag": tag, "name": name, "kind": kind, "bay": r.get("Location", ""), "status": r.get("Status", ""),
              "year": r.get("Year", ""), "next_pm": (_date(r.get("Next PM")) or "") and str(_date(r.get("Next PM"))),
              "notes": r.get("Notes", ""), "issues": []}
        def add(sev, what, src, detail=""):
            st["issues"].append({"severity": sev, "what": what, "detail": detail, "source": src})
        status = st["status"].lower()
        if "down" in status:
            add("critical", f"Out of service: {st['status']}", _src(eq_doc), st["notes"])
        if "not calibrated" in status and not (cal_doc and re.search(rf"{tag}[^\n]*NEVER", cal_doc["text"])):
            add("critical", f"In use but never calibrated ({st['status']})", _src(eq_doc))   # the register says it too, when it lists it
        if re.search(r"frequently down", st["notes"], re.I):
            add("medium", "Frequently down (equipment list note)", _src(eq_doc))
        pm = _date(r.get("Next PM"))
        if pm and pm < now and "down" not in status:
            add("medium", f"Preventive maintenance was due {pm}", _src(eq_doc),
                f"Equipment list last updated {list_date.group(1) if list_date else 'unknown'}; check whether PM was done and not recorded.")
        stations[tag] = st

    def to(tag, sev, what, src, detail=""):
        if tag in stations:
            stations[tag]["issues"].append({"severity": sev, "what": what, "detail": detail, "source": src})

    # Calibration register: instruments past due, on the station they serve.
    if cal_doc:
        for r in _rows(cal_doc["text"], "ID"):
            stat = r.get("Status", "")
            if not re.search(r"OVERDUE|NEVER", stat, re.I):
                continue
            used = r.get("Used for", "")
            tag = next((t for p, t in CAL_TO if re.search(p, used, re.I)), "EQ-15")
            days = r.get("Days overdue", "")
            to(tag, "critical", f"{r.get('ID')} {r.get('Instrument')}: {stat.lower()}{f', {days} days' if days else ''}",
               _src(cal_doc), f"Used for {used}.")

    # Welder tickets from the training matrix.
    for t in sentinel.training():
        if "weld" not in t["item"].lower():
            continue
        tag = "EQ-11" if re.search(r"TIG", t.get("detail", ""), re.I) else "EQ-10"
        src = _find(recs, t["source"]) if t.get("source") else None
        to(tag, t["severity"], f"{t['person']} · {t['item']}: {t['status']}", _src(src), t.get("detail", ""))

    # Two versions of a welding procedure data sheet on the floor.
    for v in sentinel.revisions():
        if any("WPDS" in f["path"] for f in v["files"]):
            to("EQ-10", "high", f"{len(v['files'])} versions of {v['files'][0]['path'].split('/')[-1].split('_')[0]} in use",
               v["files"][0], "Confirm which revision is current and remove the other from the floor.")

    # AI contradictions already on file, by what they are about.
    seen = set()
    for c in conflicts or []:
        text = c["title"]
        for pat, tags in FIND_TO:
            if re.search(pat, text, re.I):
                for tag in tags:
                    if (tag, c["title"]) not in seen:
                        seen.add((tag, c["title"]))
                        ev = (c.get("evidence") or [{}])[0]
                        to(tag, c.get("severity", "medium"), c["title"], {"doc_id": ev.get("doc_id"), "path": ev.get("path")} if ev.get("doc_id") else None,
                           c.get("recommended_action", ""))
                break

    # Customer audit observation about the robot cell.
    rep = _find(recs, "Harrowgate_Supplier_Audit_Report")
    if rep and re.search(r"R2[^.]{0,80}out of service", rep["text"]):
        to("EQ-09", "high", "Harrowgate's auditor saw R2 tagged out; HAG-77104 work moved to manual stations", _src(rep))

    # Company welding certification: good news, with its limit.
    w47 = _find(recs, "W47-1_Company_Certificate")
    if w47:
        valid = re.search(r"Valid To\s+(\d{4}-\d{2}-\d{2})", w47["text"])
        steel_only = "steel only" in w47["text"].lower()
        for tag in ("EQ-08", "EQ-09", "EQ-10", "EQ-11"):
            to(tag, "info", f"CSA W47.1 company certificate valid to {valid.group(1) if valid else '?'}"
                            + (" (steel only, no aluminium)" if steel_only else ""), _src(w47))

    out = []
    for st in stations.values():
        st["issues"].sort(key=lambda i: SEV.get(i["severity"], 5))
        worst = min((SEV.get(i["severity"], 5) for i in st["issues"]), default=5)
        st["level"] = "red" if worst <= SEV["high"] else "amber" if worst == SEV["medium"] else "green"
        st["open"] = sum(1 for i in st["issues"] if i["severity"] != "info")
        out.append(st)
    return {"stations": out, "today": str(now), "list_date": list_date.group(1) if list_date else None,
            "sources": {"equipment": _src(eq_doc), "calibration": _src(cal_doc), "w47": _src(w47)},
            "summary": {k: sum(1 for s in out if s["level"] == k) for k in ("red", "amber", "green")}}
