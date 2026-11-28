"""Human decisions: approvals, rejections, overrides. Lives in the company's own folder (data/store)."""
from __future__ import annotations

import json
import time

from .config import STORE

FILE = STORE / "reviews.json"


def _all() -> dict:
    return json.loads(FILE.read_text()) if FILE.exists() else {}


def get(key: str, default=None):
    return _all().get(key, default)


def put(key: str, value) -> None:
    d = _all()
    d[key] = value
    FILE.write_text(json.dumps(d, indent=1, ensure_ascii=False))


def review(item_id: str, decision: str, by: str, note: str = "") -> dict:
    """decision: approved | rejected | needs_info. Every decision keeps its history."""
    d = _all()
    rv = d.setdefault("reviews", {})
    rec = {"decision": decision, "by": by, "note": note, "at": time.strftime("%Y-%m-%d %H:%M")}
    rv.setdefault(item_id, []).append(rec)
    FILE.write_text(json.dumps(d, indent=1, ensure_ascii=False))
    return rec


def reviews() -> dict:
    return _all().get("reviews", {})


def set_origin(pn: str, origin: str, by: str, note: str = "") -> None:
    d = _all()
    d.setdefault("origin_override", {})[pn] = {"origin": origin, "by": by, "note": note,
                                               "at": time.strftime("%Y-%m-%d %H:%M")}
    FILE.write_text(json.dumps(d, indent=1, ensure_ascii=False))
