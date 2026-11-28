"""Paths and settings. All company data stays under DATA (a folder the company owns)."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("SFR_DATA", ROOT / "data"))
RAW = Path(os.environ.get("SFR_RAW", DATA / "avonbrook-raw"))   # the company's own folder
CACHE = DATA / "cache"        # extracted text + AI results (re-creatable)
STORE = DATA / "store"        # human decisions + egress log (the record of truth)
WEBSITE = os.environ.get("SFR_WEBSITE", "https://avonbrook.fabieworks.com/")

MODEL = os.environ.get("SFR_MODEL", "claude-opus-5-5")
TODAY = os.environ.get("SFR_TODAY")   # override "today" for demos, e.g. 2026-11-28

for d in (CACHE, STORE):
    d.mkdir(parents=True, exist_ok=True)


def load_env() -> None:
    """Read KEY=VALUE lines from .env without printing them."""
    env = ROOT / ".env"
    if not env.exists():
        return
    for line in env.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


load_env()
