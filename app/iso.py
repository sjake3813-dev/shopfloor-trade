"""Track B: ISO 9001:2015 readiness, with a human quality professional in charge.

Clause numbers and titles only; the "auditor looks for" lines are our own plain-language
summaries, not the standard's text.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

import openpyxl

from .ai import CITES, S, N, arr, ask_json, enum, obj
from .config import RAW, TODAY

CLAUSES = [
    ("4.1", "Understanding the organization and its context", "A list of the internal and external issues that affect the business, reviewed now and then."),
    ("4.2", "Needs and expectations of interested parties", "Who cares about your quality (customers, regulators, owners) and what they need from you."),
    ("4.3", "Scope of the quality management system", "A written scope: what sites, products and processes are covered, and any exclusion with a reason."),
    ("4.4", "QMS and its processes", "A map of your main processes, how they connect, who owns them and how you know they work."),
    ("5.1", "Leadership and commitment", "Top management visibly runs the system: sets direction, gives resources, reviews results."),
    ("5.2", "Quality policy", "A signed policy that fits the business, is posted and understood by staff."),
    ("5.3", "Roles, responsibilities and authorities", "Clear owners for the system and for each process, with an up-to-date org chart."),
    ("6.1", "Actions to address risks and opportunities", "A worked list of risks and opportunities with actions, not just a note."),
    ("6.2", "Quality objectives and planning", "Current measurable objectives with targets, owners, and tracked results."),
    ("6.3", "Planning of changes", "Changes to the system are planned, not improvised."),
    ("7.1", "Resources (people, infrastructure, environment)", "Enough people and working equipment; maintenance of machines that affect quality."),
    ("7.1.5", "Monitoring and measuring resources", "Every gauge used for acceptance is calibrated on time, traceable, and labelled; out-of-cal impact is checked."),
    ("7.2", "Competence", "Each person doing quality-affecting work is qualified, with current records (welding tickets, training)."),
    ("7.3", "Awareness", "Staff know the policy, their objectives and what happens if they don't follow the system."),
    ("7.4", "Communication", "What is communicated about quality, to whom, when and how."),
    ("7.5", "Documented information", "Documents are approved, current revisions are at the point of use, records are kept and protected."),
    ("8.1", "Operational planning and control", "Jobs are planned with the criteria, resources and records they need."),
    ("8.2", "Requirements for products and services", "Customer requirements are reviewed before you accept an order; changes are controlled."),
    ("8.3", "Design and development", "If you design, you plan, review, verify and validate it. If you exclude it, the exclusion must be true."),
    ("8.4", "Control of externally provided processes, products and services", "Suppliers are evaluated and approved before use; their certificates are current; you monitor them."),
    ("8.5", "Production and service provision", "Controlled conditions, traceability, care of customer property, preservation, change control."),
    ("8.6", "Release of products and services", "Inspection proves conformance before shipping, with a record of who released it."),
    ("8.7", "Control of nonconforming outputs", "Bad parts are identified, segregated and dispositioned, with records."),
    ("9.1", "Monitoring, measurement, analysis and evaluation", "You measure customer satisfaction and process performance and actually analyse the data."),
    ("9.2", "Internal audit", "A planned programme, trained auditors who don't audit their own work, reports and follow-up."),
    ("9.3", "Management review", "Top management reviews the system with set inputs, and records decisions and actions."),
    ("10.2", "Nonconformity and corrective action", "Problems get a root cause, a fix, and a check that the fix worked, on time."),
    ("10.3", "Continual improvement", "Evidence the system gets better over time."),
]

# Annex SL: clauses 4-10 share one structure across ISO management-system standards.
REUSE = {
    "ISO 14001": {"4.1", "4.2", "4.3", "4.4", "5.1", "5.2", "5.3", "6.1", "6.2", "7.2", "7.3", "7.4", "7.5", "9.1", "9.2", "9.3", "10.2", "10.3"},
    "ISO 45001": {"4.1", "4.2", "4.3", "4.4", "5.1", "5.2", "5.3", "6.1", "6.2", "7.2", "7.3", "7.4", "7.5", "9.1", "9.2", "9.3", "10.2", "10.3"},
    "IATF 16949": {c[0] for c in CLAUSES},   # builds on the full ISO 9001 text
    "AS9100D": {c[0] for c in CLAUSES},
}

READINESS_SCHEMA = obj({
    "headline": S,
    "stage1_blockers": arr(obj({"blocker": S, "evidence": CITES})),
    "clauses": arr(obj({
        "clause": S,
        "status": enum("met", "partly", "missing", "exclusion_questionable"),
        "score": N,
        "plain_summary": S,
        "evidence_for": CITES,
        "gaps": arr(obj({"gap": S, "evidence": CITES})),
        "auditor_questions": arr(S),
        "actions": arr(obj({
            "action": S,
            "priority": enum("P1", "P2", "P3"),
            "effort_days": N,
            "suggested_owner": S,
            "draft_we_can_write": S,
        })),
    })),
})


def _clause_list() -> str:
    return "\n".join(f"- {c} {t}: {why}" for c, t, why in CLAUSES)


READINESS_TASK = f"""You are helping Avonbrook's quality coordinator prepare for ISO 9001:2015 certification.
Assess readiness clause by clause, for EXACTLY these clauses, in this order (titles and our plain-language
summaries of what an auditor looks for; do not quote the standard):
{_clause_list()}

For each clause:
- status: met / partly / missing / exclusion_questionable (use the last only for claimed exclusions that may not hold).
- score 0-100 for readiness.
- plain_summary: two sentences a busy owner understands.
- evidence_for: documents that DO show conformity (doc_id + exact quote).
- gaps: each gap with evidence (doc_id + exact quote). Treat drafts as not approved, website claims as unproven,
  and an agenda or calendar invite as not a record of a meeting held.
- auditor_questions: 2-3 questions a real certification auditor would ask on this clause at Avonbrook, specific to their records.
- actions: concrete steps, P1 = blocks Stage 1 or a customer escalation, with effort in person-days, a suggested owner
  by name/role from the documents, and draft_we_can_write = the document this tool could draft (or "" if none).
Also give a headline (one sentence) and the stage1_blockers with evidence. Note what the registrar quote actually
requires before which stage."""


ISO_SCOPE = ["06_Quality", "01_Company", "02_Sales/Harrowgate", "03_Purchasing/AP", "03_Purchasing/Alumarel_FR/Certificat",
             "03_Purchasing/Alumarel_FR/Lettre", "03_Purchasing/Valdora", "03_Purchasing/Kestwood/Kestwood_ISO",
             "04_Engineering/Drawings", "04_Engineering/Specs/ECN", "99_Misc/Crane"]


_MEMO = "06_Quality/ISO_Project/ISO_Status_Memo"
_QM = "06_Quality/Manual/QM-001_Quality_Manual_v0-3"
# Clause group -> the folders/files an auditor would pull for it ("evidence packs").
ISO_PACKS = [
    (["4.1", "4.2", "4.3", "4.4", "5.1", "5.2", "5.3"],
     [_QM, "06_Quality/Manual/Quality_Policy", "06_Quality/ISO_Project", "01_Company/Profile", "06_Quality/Records/Mgmt_Review"]),
    (["6.1", "6.2", "6.3", "7.1"],
     [_QM, "06_Quality/ISO_Project/ISO_Project_Plan", _MEMO, "06_Quality/Manual/Quality_Objectives", "01_Company/Equipment",
      "06_Quality/Records/Inspection/Shift_Notes", "99_Misc/Crane"]),
    (["7.1.5", "7.2", "7.3", "7.4"],
     ["06_Quality/Records/Calibration", "06_Quality/Procedures/QP-07", "06_Quality/Procedures/QP-08", "06_Quality/Records/Training",
      _MEMO, "01_Company/Prequal_Certs/WCA", "01_Company/Prequal_Certs/Morales", "06_Quality/Records/Audits/Harrowgate"]),
    (["7.5", "8.1", "8.2", "8.3"],
     ["06_Quality/Procedures/QP-01", "06_Quality/Manual/QM-001_v0-2", _QM, "04_Engineering/Drawings/Drawing_Register",
      "04_Engineering/BOMs/ERP", "04_Engineering/Specs/ECN", "04_Engineering/Routings", "02_Sales/Brennick/FW_Bracket",
      "02_Sales/Brennick/Q-25", "02_Sales/Quotes", _MEMO]),
    (["8.4"],
     ["03_Purchasing/AP/Approved", "03_Purchasing/AP/vendor", "06_Quality/Procedures/QP-05", "06_Quality/Records/Supplier_Eval",
      "03_Purchasing/Alumarel_FR/Certificat_ISO", "03_Purchasing/Alumarel_FR/Lettre", "03_Purchasing/Kestwood/Kestwood_ISO",
      "03_Purchasing/Valdora/Valdora_ISO", "03_Purchasing/Valdora/Valdora_Supplier", "03_Purchasing/Bayline/Bayline_Supplier",
      "03_Purchasing/Jorvantek/RE_Quote", "06_Quality/Records/NCR_CAR/NCR-26-006", _MEMO]),
    (["8.5", "8.6", "8.7"],
     ["06_Quality/Procedures/QP-06", "06_Quality/Procedures/QP-10", "06_Quality/Procedures/QP-11", "06_Quality/Procedures/QP-12",
      "06_Quality/Procedures/Welding/WPDS-07_Rev2.pdf", "06_Quality/Records/Inspection", "06_Quality/Records/NCR_CAR/NCR_Log"]),
    (["9.1", "9.2", "9.3", "10.2", "10.3"],
     ["06_Quality/Records/Audits", "06_Quality/Records/Mgmt_Review", "06_Quality/Records/NCR_CAR", "06_Quality/Procedures/QP-02",
      "06_Quality/Procedures/QP-04", "02_Sales/Harrowgate", "06_Quality/Manual/Quality_Objectives", _MEMO,
      "06_Quality/ISO_Project/Ashcombe"]),
]


def _readiness_task(clauses) -> str:
    lst = "\n".join(f"- {c} {t}: {why}" for c, t, why in clauses)
    return READINESS_TASK.replace(_clause_list(), lst)


def readiness() -> dict:
    from . import ai
    if ai.provider() == "anthropic":
        res = ask_json(READINESS_TASK, READINESS_SCHEMA, "iso_readiness", effort="high")
    else:
        # Gateway models: each clause group gets its own small evidence pack, all groups run in parallel.
        from .ai import parallel
        by = {c[0]: c for c in CLAUSES}
        jobs = []
        for i, (codes, scope) in enumerate(ISO_PACKS):
            g = [by[c] for c in codes]
            jobs.append(lambda g=g, scope=scope, i=i: ask_json(
                _readiness_task(g) + "\nKeep each field short: at most 3 evidence quotes, 3 gaps and 3 actions per clause.",
                READINESS_SCHEMA, "iso_part", cache_key=f"p{i}", scope=scope))
        res = {"headline": "", "stage1_blockers": [], "clauses": []}
        for part in parallel(jobs):
            if not part:
                continue
            res["headline"] = res["headline"] or part["headline"]
            seen = {b["blocker"].lower()[:40] for b in res["stage1_blockers"]}
            res["stage1_blockers"] += [b for b in part["stage1_blockers"] if b["blocker"].lower()[:40] not in seen]
            res["clauses"] += part["clauses"]
        res["stage1_blockers"] = res["stage1_blockers"][:6]
        (Path(__file__).parent.parent / "data" / "cache" / "ai_iso_readiness_merged.json").write_text(json.dumps(res, indent=1, ensure_ascii=False))
    titles = {c: t for c, t, _ in CLAUSES}
    for c in res.get("clauses", []):
        c["title"] = titles.get(c["clause"], "")
        c["reuse"] = [std for std, s in REUSE.items() if c["clause"] in s]
    return res


DRAFT_SCHEMA = obj({
    "title": S,
    "doc_number_suggestion": S,
    "purpose": S,
    "body_markdown": S,
    "filled_from": CITES,
    "open_questions_for_human": arr(S),
})


def draft(kind: str, clause: str = "") -> dict:
    task = f"""Draft this document for Avonbrook in their own style and terms: {kind!r} (ISO 9001 clause {clause or 'as relevant'}).
Pre-fill everything you can from their real records (names, instruments, suppliers, dates, open CARs, objectives)
and cite what you used in filled_from. Leave clearly marked [TO CONFIRM] blanks where a human must decide.
Use markdown headings, numbered steps and tables. Keep it practical for a 45-person shop (1-3 pages).
List open questions the quality coordinator must answer before approving it. Do not copy ISO standard text."""
    from . import ai
    scope = None
    if ai.provider() != "anthropic":
        # Use the clause's evidence pack when there is one, else a search for the document kind.
        scope = next((s for codes, s in ISO_PACKS if clause in codes), None)
    recs = None
    if scope is None and ai.provider() != "anthropic":
        from . import corpus
        from .mcp_server import search_evidence
        by = corpus.by_id()
        recs = [by[h["doc_id"]] for h in search_evidence.__wrapped__(kind + " " + clause, 14) if h["doc_id"] in by]
    return ask_json(task, DRAFT_SCHEMA, "draft", effort="high", scope=scope, recs=recs,
                    cache_key=re.sub(r"\W+", "_", kind.lower())[:40])


# ---------- living evidence: deterministic checks that run without AI ----------
def today() -> dt.date:
    return dt.date.fromisoformat(TODAY) if TODAY else dt.date.today()


def _as_date(v):
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    if isinstance(v, str) and re.match(r"\d{4}-\d{2}-\d{2}", v):
        return dt.date.fromisoformat(v[:10])
    return None


def _rows(path: str):
    ws = openpyxl.load_workbook(RAW / path, data_only=True).worksheets[0]
    rows = [list(r) for r in ws.iter_rows(values_only=True)]
    for i, r in enumerate(rows):
        if r and str(r[0]).strip() in ("ID", "Code"):
            hdr = [str(x).strip() if x is not None else "" for x in r]
            return [dict(zip(hdr, x)) for x in rows[i + 1:] if x and x[0] and str(x[0]).startswith(("AV-", "RHS", "ALU", "KFC", "VAL", "QIS"))]
    return []


def living_checks() -> list[dict]:
    """Recompute status from the registers against today's date, independent of what the sheet says."""
    t = today()
    out = []
    cal_path = "06_Quality/Records/Calibration/Calibration_Register_2026.xlsx"
    for r in _rows(cal_path):
        due = _as_date(r.get("Due"))
        last = r.get("Last cal")
        if str(last).lower() == "never":
            out.append({"area": "Calibration", "item": f'{r["ID"]} {r["Instrument"]}', "severity": "critical",
                        "status": "never calibrated", "detail": f'Used for {r.get("Used for")}. {r.get("Notes") or ""}'.strip(),
                        "clause": "7.1.5", "source": cal_path})
        elif due:
            days = (t - due).days
            if days > 0:
                out.append({"area": "Calibration", "item": f'{r["ID"]} {r["Instrument"]}',
                            "severity": "critical" if days > 180 else "high", "status": f"overdue {days} days",
                            "detail": f'Due {due}. Used for {r.get("Used for")}.', "clause": "7.1.5", "source": cal_path})
            elif days > -45:
                out.append({"area": "Calibration", "item": f'{r["ID"]} {r["Instrument"]}', "severity": "medium",
                            "status": f"due in {-days} days", "detail": f"Due {due}. Book Calvero now.",
                            "clause": "7.1.5", "source": cal_path})
    asl_path = "03_Purchasing/AP/Approved_Supplier_List_2025-11.xlsx"
    for r in _rows(asl_path):
        exp = _as_date(r.get("Cert expiry"))
        nxt = r.get("Next review")
        name = r.get("Supplier")
        if exp and exp < t:
            out.append({"area": "Suppliers", "item": name, "severity": "high", "status": "ISO certificate expired",
                        "detail": f"Expired {exp}; list still says '{r.get('ISO 9001 status')}'.", "clause": "8.4", "source": asl_path})
        elif exp and (exp - t).days < 60:
            out.append({"area": "Suppliers", "item": name, "severity": "medium", "status": f"certificate expires {exp}",
                        "detail": "Request the renewed certificate.", "clause": "8.4", "source": asl_path})
        if "ISO" in str(r.get("Basis of approval")) and not exp:
            out.append({"area": "Suppliers", "item": name, "severity": "medium", "status": "no expiry date on file",
                        "detail": f"Approved on an ISO certificate ({r.get('Cert no.')}) but expiry is blank. Check it is still valid.",
                        "clause": "8.4", "source": asl_path})
        if nxt and str(nxt) <= t.strftime("%Y-%m"):
            out.append({"area": "Suppliers", "item": name, "severity": "low", "status": f"annual review due {nxt}",
                        "detail": "Re-evaluate under QP-05.", "clause": "8.4", "source": asl_path})
    # suppliers on a released BOM but missing from the approved supplier list
    from .trade import load_boms
    approved = " ".join(str(r.get("Supplier", "")).lower() for r in _rows(asl_path))
    used: dict[str, set] = {}
    for part, b in load_boms().items():
        for line in b["lines"]:
            used.setdefault(line["supplier"], set()).add(part)
    for sup, parts in sorted(used.items()):
        if sup and sup.lower() not in approved:
            out.append({"area": "Suppliers", "item": sup, "severity": "critical", "status": "not on approved supplier list",
                        "detail": f"Supplies released BOM lines for {', '.join(sorted(parts))}, but QP-05 says only listed suppliers may be used.",
                        "clause": "8.4", "source": "04_Engineering/BOMs/AMB_Series_Engineering_BOMs_2026.xlsx"})
    sev = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    return sorted(out, key=lambda x: (sev[x["severity"]], x["area"]))


if __name__ == "__main__":
    for c in living_checks():
        print(c["severity"], "|", c["item"], "|", c["status"], "|", c["detail"])
