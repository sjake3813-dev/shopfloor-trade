"""Analyses both tracks share: what each file IS, and where documents disagree."""
from __future__ import annotations

import json

from .ai import CITES, S, N, arr, ask_json, enum, obj

DOC_TYPES = ("invoice", "purchase_order", "sales_order_or_ack", "quote", "packing_slip_or_delivery",
             "mill_test_report", "certificate_of_conformance", "supplier_iso_certificate",
             "origin_certification_or_declaration", "calibration_certificate", "bill_of_materials",
             "drawing", "spec_sheet", "costing", "procedure", "quality_manual", "policy_or_objectives",
             "quality_record", "audit_report", "ncr_or_car", "training_record", "register_or_log",
             "email", "customs_or_broker", "edi_message", "company_profile_or_marketing", "website_page",
             "photo", "insurance_or_prequal", "project_plan_or_memo", "irrelevant", "other")

CATALOG_SCHEMA = obj({"documents": arr(obj({
    "doc_id": S,
    "doc_type": enum(*DOC_TYPES),
    "title": S,
    "language": enum("en", "fr", "es", "de", "mixed", "none"),
    "doc_date": S,
    "parties": arr(S),
    "part_numbers": arr(S),
    "summary_en": S,
    "standing": enum("current", "superseded", "draft", "copy_or_duplicate", "expired", "irrelevant", "unclear"),
    "standing_note": S,
    "useful_for": arr(enum("iso9001", "cusma", "passport", "none")),
    "confidence": N,
}))})

CATALOG_TASK = """Build a catalog of EVERY document and website page above (every doc id, including photos
and withheld or duplicate stubs). For each:
- doc_type, a short English title, language, doc_date (YYYY-MM-DD or "" if none), parties (companies/people),
  part_numbers (AMB-xxx, input P/Ns, PO/invoice numbers), a one-line English summary (translate French/Spanish).
- standing: is it the current version, superseded by a newer revision, a draft, a copy/duplicate,
  expired, irrelevant to the business (lunch orders, hockey pools), or unclear. Explain in standing_note,
  naming the newer doc_id when superseded.
- useful_for: which work this evidence supports (ISO 9001 readiness, CUSMA origin, EU product passport).
- confidence 0-1 in your classification."""

CONFLICT_SCHEMA = obj({"conflicts": arr(obj({
    "title": S,
    "severity": enum("critical", "high", "medium", "low"),
    "affects": arr(enum("iso9001", "cusma", "passport", "website_claims", "customer_relationship")),
    "what_disagrees": S,
    "why_it_matters": S,
    "evidence": CITES,
    "recommended_action": S,
    "who_should_decide": S,
}))})

CONFLICT_TASK = """Act as an experienced quality and trade-compliance professional doing a first review.
Find every place where documents disagree with each other, or the website claims something the documents
do not support, or a document relies on something expired, superseded, typical-not-actual, or outside scope.
Examples of the kind of thing to catch: certificates that expired but are still listed as valid,
a marketing claim broader than a certificate's scope, numbers that differ between drawing / BOM / spec / passport,
origin claims that rest on a distributor statement, HS codes that differ between documents,
procedures that require something the records show is not happening, duplicate payments.
Each conflict must cite at least two sources (doc_id + exact quote) showing both sides.
Order from most to least severe. Be specific (numbers, dates, part numbers). Aim for 15-30 conflicts."""


ANSWER_SCHEMA = obj({
    "answer": S,
    "evidence": CITES,
    "confidence": N,
    "caveats": arr(S),
})


def ask(question: str) -> dict:
    """The front door: anyone (a person, a buyer's agent) asks, the answer comes back cited."""
    task = f"""Answer this question about Avonbrook using only the documents. Be short and specific.
Cite every fact (doc_id + exact quote). If the documents don't answer it, say so plainly.
Question: {question}"""
    import hashlib
    from . import ai
    recs = None
    if ai.provider() != "anthropic":
        # Gateway models are slow on long prompts: send only the most relevant documents.
        from . import corpus
        from .mcp_server import search_evidence
        ids = [h["doc_id"] for h in search_evidence.__wrapped__(question, 16)]
        by = corpus.by_id()
        recs = [by[i] for i in ids if i in by]
    # "v2": answers from the multilingual search replace the ones built on the older keyword search.
    return ask_json(task, ANSWER_SCHEMA, "ask", effort="medium", recs=recs,
                    cache_key="v2_" + hashlib.sha1(question.strip().lower().encode()).hexdigest()[:12])


def catalog() -> dict:
    from . import ai, corpus
    if ai.provider() == "anthropic":
        return ask_json(CATALOG_TASK, CATALOG_SCHEMA, "catalog", effort="medium")
    # Smaller models: classify in batches, each batch sees only its own documents (heads only).
    recs = corpus.load()
    jobs = []
    for i in range(0, len(recs), 16):
        batch = [{**r, "text": r["text"][:1200]} for r in recs[i:i + 16]]
        task = CATALOG_TASK.replace("EVERY document and website page above",
                                    f"EVERY one of the {len(batch)} documents above ({batch[0]['id']} to {batch[-1]['id']})")
        jobs.append(lambda task=task, batch=batch, i=i: ask_json(task, CATALOG_SCHEMA, "catalog_part", effort="low", cache_key=f"b{i:03d}", recs=batch))
    return {"documents": [d for part in ai.parallel(jobs, 4) if part for d in part["documents"]]}


# Gateway models: the cross-check runs as themed searches in parallel, each on its own small evidence pack
# (about 40k characters, so a slow model answers inside the deadline). Keys name each pack's cache file.
CONFLICT_THEMES = [
    ("t0", "website claims versus the documents (certifications, calibration, sourcing, materials, quality system)",
     ["01_Company/Prequal_Certs/WCA", "01_Company/Profile", "06_Quality/Records/Calibration/Calibration_Register",
      "04_Engineering/BOMs/AMB_Series_Engineering", "06_Quality/ISO_Project/ISO_Status", "06_Quality/Records/Training",
      "03_Purchasing/AP/Approved"]),
    ("t1a", "supplier certificates versus the approved supplier list (expiry dates, scope, approval status)",
     ["03_Purchasing/AP/Approved", "03_Purchasing/Alumarel_FR", "03_Purchasing/Valdora", "03_Purchasing/Kestwood",
      "06_Quality/Records/Supplier_Eval", "!website"]),
    ("t1b", "country-of-origin evidence versus the CUSMA paperwork and the BOMs",
     ["05_Trade/CUSMA", "05_Trade/Broker", "03_Purchasing/Ridgeharbour", "03_Purchasing/Bayline", "03_Purchasing/Jorvantek",
      "03_Purchasing/Quillmont", "04_Engineering/BOMs/AMB_Series_Engineering", "!website"]),
    ("t2", "product data: drawings, BOMs, specs, HS codes, the EU passport draft and customer requests",
     ["04_Engineering", "05_Trade/EU_DPP", "02_Sales/LindqvistHaag", "02_Sales/Brennick", "05_Trade/CUSMA/APW",
      "03_Purchasing/Alumarel_FR/Fiche"]),
    ("t3a", "calibration, inspection, receiving, welding and training records versus what the procedures require",
     ["06_Quality/Procedures/QP-06", "06_Quality/Procedures/QP-07", "06_Quality/Procedures/QP-08", "06_Quality/Procedures/QP-11",
      "06_Quality/Procedures/QP-12", "06_Quality/Procedures/Welding", "06_Quality/Records/Calibration",
      "06_Quality/Records/Inspection", "06_Quality/Records/Training", "!website"]),
    ("t3b", "nonconformities, complaints, audits, management review and document control versus the procedures",
     ["06_Quality/Procedures/QP-01", "06_Quality/Procedures/QP-02", "06_Quality/Procedures/QP-04", "06_Quality/Procedures/QP-05",
      "06_Quality/Procedures/QP-10", "06_Quality/Records/Audits", "06_Quality/Records/Mgmt_Review", "06_Quality/Records/NCR_CAR",
      "06_Quality/Manual/Quality_", "02_Sales/Harrowgate", "!website"]),
]


_STOP = set("with while that this from does their have says said claims claim contradicts contradicted versus still "
             "into only over under shows show also more than were been being".split())


def _same_finding(a: dict, b: dict) -> bool:
    """Two titles describe one finding when most of their meaningful words match (or a fair share plus the same part)."""
    import re
    wa, wb = ({w for w in re.findall(r"[a-z0-9-]+", c["title"].lower()) if len(w) > 3 and w not in _STOP} for c in (a, b))
    overlap = len(wa & wb) / max(1, min(len(wa), len(wb)))
    parts = set(re.findall(r"amb-\d{3}", a["title"].lower())) & set(re.findall(r"amb-\d{3}", b["title"].lower()))
    return overlap >= 0.45 or (overlap >= 0.4 and bool(parts))


def conflicts() -> dict:
    from . import ai
    if ai.provider() == "anthropic":
        return ask_json(CONFLICT_TASK, CONFLICT_SCHEMA, "conflicts", effort="high")
    jobs = []
    for key, theme, scope in CONFLICT_THEMES:
        task = CONFLICT_TASK.replace("Aim for 15-30 conflicts.",
                                     f"Focus on {theme}. Give the 6 most important conflicts, two short quotes each.")
        jobs.append(lambda task=task, scope=scope, key=key: ask_json(task, CONFLICT_SCHEMA, "conflict_part", effort="low",
                                                                     cache_key=key, scope=scope))
    sev = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    out = []
    # Packs overlap, so the same finding can come back twice in different words. Keep the more severe copy.
    for c in sorted((c for part in ai.parallel(jobs) if part for c in part["conflicts"]), key=lambda c: sev.get(c["severity"], 4)):
        if not any(_same_finding(c, k) for k in out):
            out.append(c)
    res = {"conflicts": out}
    from .config import CACHE
    (CACHE / "ai_conflicts_merged.json").write_text(json.dumps(res, indent=1, ensure_ascii=False))
    return res
