"""Coach, audit rehearsal and reuse across standards: the Track B "coach, not just a checker" ideas.

- coach(): each person's next steps in plain language, from the readiness action plan, with the arithmetic of
  how much work is left against the days to the Stage 1 audit. No AI: it reorganizes what people already approved.
- rehearse(): an auditor asks, a staff member answers in their own words, the AI checks the answer against the
  records behind that clause and says what an auditor would do next.
- standards(): how much of the ISO 9001 evidence carries over to ISO 14001, ISO 45001, IATF 16949 and AS9100D,
  what each adds (our own plain-language summaries, not standard text), and what Avonbrook already has on file.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re

from . import corpus, iso, store
from .ai import CITES, S, arr, ask_json, enum, obj
from .config import CACHE

# Owners are written many ways in the action plan ("T. Lindgren", "Teresa Lindgren (Quality Coordinator)").
PEOPLE = {
    "Lindgren": ("Teresa Lindgren", "Quality Coordinator"),
    "Halvorsen": ("Meg Halvorsen", "President"),
    "Dhaliwal": ("Raj Dhaliwal", "VP Operations"),
    "Li": ("Wen Li", "Manufacturing Engineer"),
    "Oyelaran": ("Marcus Oyelaran", "Sales & Estimating Manager"),
    "Kowalchuk": ("Dale Kowalchuk", "Shop foreman"),
    "Tran": ("Linh Tran", "HR and payroll"),
    "Pattison": ("G. Pattison", "Maintenance"),
}
AUDIT_DATE = dt.date(2027, 3, 1)       # Ashcombe's proposed Stage 1 date (Ashcombe_Certification_Quote_2026-11.pdf)


def _readiness() -> dict | None:
    f = CACHE / "ai_iso_readiness_merged.json"
    return json.loads(f.read_text()) if f.exists() else None


def _owner(text: str) -> tuple[str, str]:
    """First named person in the owner text (the one accountable), else the text itself."""
    hits = sorted((text.find(k), k) for k in PEOPLE if re.search(rf"\b{k}\b", text))
    return PEOPLE[hits[0][1]] if hits else (text.split("(")[0].split(",")[0].strip() or "Unassigned", "")


def action_id(clause: str, action: str) -> str:
    return "action:" + hashlib.sha1(f"{clause}|{action}".encode()).hexdigest()[:10]


def coach() -> dict:
    r = _readiness()
    if not r:
        return {"people": [], "days_left": None}
    rv = store.reviews()
    days_left = (AUDIT_DATE - iso.today()).days
    people: dict[str, dict] = {}
    for c in r["clauses"]:
        for a in c.get("actions", []):
            name, role = _owner(a.get("suggested_owner", ""))
            aid = action_id(c["clause"], a["action"])
            hist = rv.get(aid, [])
            done = bool(hist) and hist[-1]["decision"] == "approved"
            p = people.setdefault(name, {"name": name, "role": role, "tasks": []})
            p["tasks"].append({"id": aid, "clause": c["clause"], "clause_status": c["status"], "action": a["action"],
                               "priority": a.get("priority", "P3"), "effort_days": a.get("effort_days") or 1,
                               "draft": a.get("draft_we_can_write") or "", "done": done,
                               "done_by": hist[-1]["by"] if done else "", "done_at": hist[-1]["at"] if done else ""})
    weeks = max(1, days_left / 7)
    out = []
    for p in people.values():
        # P1 first, then the quickest wins, so the first items are the ones that unblock the most for the least work.
        p["tasks"].sort(key=lambda t: (t["done"], t["priority"], t["effort_days"]))
        open_ = [t for t in p["tasks"] if not t["done"]]
        effort = sum(float(t["effort_days"]) for t in open_)
        p.update(open=len(open_), done=len(p["tasks"]) - len(open_), effort_days=round(effort, 1),
                 days_per_week=round(effort / weeks, 1), first=[t["id"] for t in open_[:3]])
        out.append(p)
    out.sort(key=lambda p: -p["effort_days"])
    return {"days_left": days_left, "audit_date": str(AUDIT_DATE), "people": out,
            "total_effort": round(sum(p["effort_days"] for p in out), 1),
            "blockers": [b["blocker"] for b in r.get("stage1_blockers", [])]}


# ---------- audit rehearsal ----------
REHEARSE_SCHEMA = obj({
    "verdict": enum("accepted", "needs_evidence", "finding"),
    "auditor_says": S,
    "follow_up_question": S,
    "records_to_show": CITES,
    "finding": obj({"grade": enum("none", "minor", "major"), "statement": S}),
    "coaching": S,
})


def rehearse(clause: str, question: str, answer: str) -> dict:
    r = _readiness() or {"clauses": []}
    c = next((x for x in r["clauses"] if x["clause"].split()[0] == clause.split()[0]), None)
    by = corpus.by_id()
    ids = []
    if c:
        for e in c.get("evidence_for", []) + [e for g in c.get("gaps", []) for e in g.get("evidence", [])]:
            if e.get("doc_id") in by and e["doc_id"] not in ids:
                ids.append(e["doc_id"])
    recs = [by[i] for i in ids[:8]]
    task = f"""You are an experienced ISO 9001 certification auditor holding a Stage 1 rehearsal at Avonbrook.
Clause: {clause}. You asked: {question!r}
A staff member answered, in their own words: {answer.strip() or '(no answer: they did not know)'}

Judge the answer the way a fair auditor would, using ONLY the records above:
- verdict: "accepted" if the answer is true AND the records prove it; "needs_evidence" if it may be true but you would
  ask to see a record that isn't there; "finding" if the records contradict it or the requirement is clearly not met.
- auditor_says: what you would say back, in one or two plain sentences.
- follow_up_question: the next thing you would ask.
- records_to_show: the records that support or contradict the answer (doc_id + exact quote).
- finding: grade none / minor / major and, if any, a one-sentence finding statement as an auditor would write it.
- coaching: one practical tip for answering this better on audit day (what to bring, what to say).
Be specific to Avonbrook. Do not quote the ISO standard."""
    key = hashlib.sha1(f"{clause}|{question}|{answer.strip().lower()}".encode()).hexdigest()[:12]
    scope = None
    if not recs:        # no cited records for this clause: use its evidence pack, never the whole data room
        code = clause.split()[0]
        scope = next((s for codes, s in iso.ISO_PACKS if code in codes or code.rsplit(".", 1)[0] in codes), None)
        if scope is None:
            from .mcp_server import search_evidence
            recs = [by[h["doc_id"]] for h in search_evidence.__wrapped__(question, 10) if h["doc_id"] in by]
    return ask_json(task, REHEARSE_SCHEMA, "rehearse", effort="low", cache_key=key,
                    recs=recs if recs else None, scope=scope)


# ---------- reuse across standards ----------
# Our own one-line summaries of what each standard adds on top of ISO 9001. Not standard text.
STANDARDS = {
    "ISO 14001": {
        "what": "Environmental management",
        "why": "EU buyers like Lindqvist & Haag already ask for carbon and recycled-content data.",
        "adds": ["A register of the shop's environmental aspects (powder coating, welding fume, scrap, energy) and which matter most",
                 "A list of environmental laws and permits that apply, checked on a schedule",
                 "Objectives for waste, energy or emissions, with numbers",
                 "Spill and emergency response planning"],
        "terms": ["co2", "carbon", "recycled", "powder", "scrap", "waste", "energy", "environment"],
    },
    "ISO 45001": {
        "what": "Health and safety management",
        "why": "Customer prequalification forms (Harrowgate) and the WCA already ask for safety records.",
        "adds": ["A hazard and risk register for each job and machine",
                 "Worker consultation and participation, on the record",
                 "Incident and near-miss reporting with investigations",
                 "Legal requirements for safety (inspections, certificates) tracked"],
        "terms": ["safety", "crane", "inspection", "insurance", "injury", "wsib", "hazard", "prequal"],
    },
    "IATF 16949": {
        "what": "Automotive quality",
        "why": "Avonbrook sells into automotive supply chains; IATF builds on every ISO 9001 clause.",
        "adds": ["Customer-specific requirements captured and flowed down",
                 "Production part approval (PPAP) packages and control plans for each part",
                 "Measurement system analysis on the gauges, on top of calibration",
                 "Contingency plans and a stricter approach to supplier development"],
        "terms": ["fai", "first article", "control plan", "scorecard", "ppap", "cmm", "traveller", "heat"],
    },
    "AS9100D": {
        "what": "Aerospace and defence quality",
        "why": "Same full ISO 9001 base; adds traceability and product safety rules.",
        "adds": ["Configuration management of drawings and revisions",
                 "Prevention of counterfeit parts and foreign object damage",
                 "First article inspection to a set format, and full lot traceability",
                 "Product safety and on-time delivery tracked as objectives"],
        "terms": ["first article", "traceability", "heat number", "revision", "rev", "lot", "drawing", "fai"],
    },
}


def standards() -> dict:
    r = _readiness()
    if not r:
        return {"standards": []}
    scores = {c["clause"].split()[0]: c.get("score", 0) for c in r["clauses"]}
    from .mcp_server import search_evidence
    out = []
    for std, info in STANDARDS.items():
        shared = sorted(iso.REUSE.get(std, set()), key=lambda x: [int(p) for p in x.split(".")])
        carried = [s for s in shared if s in scores]
        ready = round(sum(scores[s] for s in carried) / len(carried)) if carried else 0
        hits = search_evidence.__wrapped__(" ".join(info["terms"]), 6)
        out.append({"standard": std, "what": info["what"], "why": info["why"], "adds": info["adds"],
                    "shared_clauses": carried, "share_pct": round(100 * len(carried) / len(scores)),
                    "shared_readiness": ready,
                    "on_file": [{"doc_id": h["doc_id"], "path": h["path"]} for h in hits]})
    return {"standards": out, "iso9001_clauses": len(scores)}
