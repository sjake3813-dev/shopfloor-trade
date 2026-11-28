"""Local data-control rules. These run BEFORE anything is sent to an AI model.

The company decides what may leave the building. Default rules:
  * files whose name says they are private (DO_NOT_SHARE, HR, payroll...)
  * files that look like personal data (home phones next to birth dates)
  * files the reviewer has blocked by hand in the control panel
Every AI call is written to an egress log: when, why, which files, how many tokens.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from .config import STORE

NAME_RULES = [
    (re.compile(r"do[_ -]?not[_ -]?share", re.I), "file name says do not share"),
    (re.compile(r"(^|[_/ -])(hr|payroll|salary|sin)[_ .-]", re.I), "HR / payroll file"),
]
PII_RULES = [
    (re.compile(r"home phone", re.I), "contains home phone numbers"),
    (re.compile(r"\bbirth\b", re.I), "contains birth dates"),
    (re.compile(r"\bSIN\b|social insurance", re.I), "contains SIN numbers"),
]

POLICY_FILE = STORE / "privacy_policy.json"
EGRESS_FILE = STORE / "egress_log.jsonl"


def _manual() -> dict:
    if POLICY_FILE.exists():
        return json.loads(POLICY_FILE.read_text())
    return {"blocked": {}, "allowed": {}}


def set_manual(path: str, blocked: bool, reason: str = "blocked by reviewer") -> None:
    pol = _manual()
    pol["blocked"].pop(path, None)
    pol["allowed"].pop(path, None)
    (pol["blocked"] if blocked else pol["allowed"])[path] = reason
    POLICY_FILE.write_text(json.dumps(pol, indent=1))


def classify(path: str, text: str) -> tuple[bool, str]:
    """Return (blocked, reason). Manual decisions win over automatic rules."""
    pol = _manual()
    if path in pol["allowed"]:
        return False, "allowed by reviewer"
    if path in pol["blocked"]:
        return True, pol["blocked"][path]
    for rx, why in NAME_RULES:
        if rx.search(path):
            return True, why
    hits = [why for rx, why in PII_RULES if rx.search(text[:4000])]
    if len(hits) >= 2:
        return True, " + ".join(hits)
    return False, ""


def log_egress(purpose: str, files: list[str], usage: dict, model: str) -> None:
    rec = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "purpose": purpose, "model": model,
           "files_sent": len(files), "files": files, **usage}
    with EGRESS_FILE.open("a") as f:
        f.write(json.dumps(rec) + "\n")


def egress_log() -> list[dict]:
    if not EGRESS_FILE.exists():
        return []
    return [json.loads(l) for l in EGRESS_FILE.read_text().splitlines() if l.strip()]
