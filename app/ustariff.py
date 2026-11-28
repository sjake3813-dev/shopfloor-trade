"""U.S. tariff check for parts shipped to a U.S. customer (Brennick's AMB-220 and AMB-240).

Follows the broker's checklist (Ellice Gate bulletin, Aug 2026): which U.S. measure applies depends on the HTS code the
importer files; a CUSMA certificate does not remove the Section 338 duty; Section 232 needs metal weight per part and
the melt/pour (steel) or smelt/cast (aluminium) country, backed by mill certificates.

Weights come from the drawing and the BOM, countries from the traced inputs, and Avonbrook's April reply to Brennick is
checked line by line against them. Whether a code is on the Section 338 list or under Section 232 is not in Avonbrook's
files, so that stays a question for the broker, with the answer recorded by a person.
"""
from __future__ import annotations

import json
import re

from . import corpus, trade
from .config import STORE
from .iso import today

US_PARTS = {"AMB-220": "BMH-PM-4410", "AMB-240": "BMH-IM-5120"}
ANSWERS = STORE / "us_tariff.json"
QUESTIONS = {"s338": "On the Section 338 list?", "s232": "Under Section 232?"}

# How each input counts for Section 232. Rubber-metal pads are not steel articles (HS 4016.99 per the BOM).
KIND = [(r"^RM-AL", "aluminium"), (r"^RM-STL|^CN-WIRE", "steel"), (r"^CN-PWD", "coating"),
        (r"^PC-ISO", "rubber-metal"), (r"^PC-|^HW-", "steel")]


def _kind(pn: str) -> str:
    return next((k for p, k in KIND if re.search(p, pn)), "other")


def _find(recs, path_part):
    return next((d for d in recs if path_part in d["path"]), None)


def _src(d):
    return {"doc_id": d["id"], "path": d["path"]} if d else None


def _drawing(recs, part):
    """Mass from the current (not superseded) drawing revision."""
    best = None
    for d in recs:
        if f"{part}-D01" not in d["path"] or "SUPERSEDED" in d["text"]:
            continue
        m = re.search(r"REV:\s*([A-Z]).*?MASS:\s*([\d.]+)\s*kg", d["text"], re.S)
        if m and (not best or m.group(1) > best[0]):
            best = (m.group(1), float(m.group(2)), d)
    return {"rev": best[0], "kg": best[1], "source": _src(best[2])} if best else None


def _april_reply(recs, part):
    """Avonbrook's 28 April 2026 Section 232 reply to Brennick, summary row for this part."""
    d = _find(recs, "Section232_Response_Brennick")
    if not d:
        return None
    for line in d["text"].splitlines():
        cells = [c.strip() for c in line.split("|")]
        if cells and cells[0] == part and len(cells) >= 10:
            try:
                return {"net_kg": float(cells[3]), "steel_kg": float(cells[4]), "alu_kg": float(cells[5]),
                        "steel_country": cells[7], "alu_country": cells[8], "hs": cells[9], "source": _src(d)}
            except ValueError:
                return None
    return None


def answers() -> dict:
    try:
        return json.loads(ANSWERS.read_text())
    except (OSError, ValueError):
        return {}


def record(part: str, question: str, answer: str, by: str) -> dict:
    a = answers()
    if answer == "not checked":                 # back to unanswered: forget who answered
        a.setdefault(part, {}).pop(question, None)
    else:
        a.setdefault(part, {})[question] = {"answer": answer, "by": by, "at": str(today())}
    ANSWERS.write_text(json.dumps(a, indent=1))
    return a[part]


def check(part: str, trade_inputs: dict | None, conflicts: list[dict], sales_cad: float | None) -> dict:
    if part not in US_PARTS:
        return {"applies": False}
    recs = corpus.load()
    c = trade.content(part, trade_inputs)
    ai = {i["pn"]: i for i in (trade_inputs or {}).get("inputs", [])}
    draw, reply = _drawing(recs, part), _april_reply(recs, part)

    # 1. Which U.S. measure: depends on the importer's HTS code.
    hs_conf = next((x for x in conflicts if "8431" in json.dumps(x) and "HS" in x["title"]), None)
    codes = [{"who": "Brennick files", "hs": "8431.39", "source": _src(_find(recs, "Brennick_CUSMA_cert_request"))},
             {"who": "Avonbrook invoices", "hs": reply["hs"] if reply else "7326.90", "source": reply["source"] if reply else None}]
    bulletin = _find(recs, "EGB_Client_Bulletin_Section338")
    myth = _find(recs, "Internal_FW_Brennick_tariffs")

    # 2. Metal content, from the BOM; inputs counted by the piece have no weight on file.
    lines = []
    for l in c["lines"]:
        kind, i = _kind(l["pn"]), ai.get(l["pn"], {})
        kg = float(l["qty"]) if str(l["uom"]).lower() == "kg" else None
        melt = i.get("melted_cast_or_made_in") or "Not stated"
        named = bool(re.search(r"\b(melted|cast)\b", melt, re.I))            # a mill certificate names the melt/cast country
        on_mtr = named and not re.search(r"not stated|unknown", melt, re.I)
        proven = on_mtr and l["status"] == "proven"
        lines.append({"pn": l["pn"], "desc": l["desc"], "kind": kind, "kg": kg, "qty": f'{l["qty"]} {l["uom"]}', "status": l["status"],
                      "supplier": l["supplier"], "melt": melt, "melt_proven": proven,
                      "partly": named and not proven, "evidence": l["evidence"][:2]})
    steel_kg = round(sum(x["kg"] for x in lines if x["kind"] == "steel" and x["kg"]), 2)
    alu_kg = round(sum(x["kg"] for x in lines if x["kind"] == "aluminium" and x["kg"]), 2)
    coat_kg = round(sum(x["kg"] for x in lines if x["kind"] == "coating" and x["kg"]), 2)
    unweighed = [x for x in lines if x["kg"] is None]
    rest_kg = round(draw["kg"] - steel_kg - alu_kg - coat_kg, 2) if draw else None

    # 3. Check the April reply against the evidence.
    flags = []
    if reply and any(x["kind"] == "rubber-metal" for x in lines) and reply["steel_kg"] > steel_kg:
        flags.append({"what": f"Counts the rubber-metal isolator pads as steel ({reply['steel_kg']} kg steel). They are not steel articles; weigh them and take them out.",
                      "source": reply["source"]})
    if reply:
        for x in lines:
            if x["kind"] == "steel" and x["status"] == "conflicting":     # e.g. a distributor that declines to certify
                name = x["desc"].split("(")[0].strip()
                flags.append({"what": f"Gives a melt country for the {name[0].lower() + name[1:]}; {x['supplier']}'s own papers contradict it and there is no mill certificate.",
                              "source": x["evidence"][0] if x["evidence"] else None})
        alu = next((x for x in lines if x["kind"] == "aluminium"), None)
        if alu and reply["alu_country"].lower().startswith("canada") and not alu["melt_proven"]:
            flags.append({"what": f"Says the aluminium was cast in Canada; the traced lots say: {alu['melt']}.",
                          "source": alu["evidence"][0] if alu["evidence"] else None})
    no_mtr = [x for x in lines if x["kind"] in ("steel", "rubber-metal") and not x["melt_proven"]]
    if no_mtr:
        flags.append({"what": f"No mill certificate for the melt country of {len(no_mtr)} input{'s' if len(no_mtr) != 1 else ''}: "
                              + ", ".join(x["pn"] for x in no_mtr) + ". A supplier's country is not where the metal was poured.", "source": None})

    a = answers().get(part, {})
    return {
        "applies": True, "part": part, "customer_pn": US_PARTS[part],
        "measure": {"codes": codes, "conflict": hs_conf["title"] if hs_conf else None,
                    "questions": [{"key": k, "label": v, **a.get(k, {"answer": "not checked"})} for k, v in QUESTIONS.items()],
                    "bulletin": _src(bulletin), "myth": _src(myth)},
        "metal": {"net_kg": draw["kg"] if draw else None, "drawing": draw, "steel_kg": steel_kg, "alu_kg": alu_kg,
                  "coating_kg": coat_kg, "unweighed_kg": rest_kg, "unweighed": [x["pn"] for x in unweighed],
                  "lines": lines},
        "reply": reply, "flags": flags,
        "if_halved_cad": round(sales_cad / 2, 2) if sales_cad else None,
        "meg": _src(_find(recs, "Meg_tariff_worries")),
    }
