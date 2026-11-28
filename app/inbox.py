"""Inbox: new paperwork arriving from a phone scan or upload.

1. The file is saved into the company's own folder (00_Inbox/), never anywhere else.
2. It is read locally (OCR for photos, text for PDFs and Office files) and added to the evidence room.
3. Rules re-run at once, so any new expiry or date problem shows immediately.
4. The AI triages it against today's open alerts: what is it, which red tags it resolves or raises.
5. A person approves before any alert is cleared.
"""
from __future__ import annotations

import io
import json
import re
import threading
import time
from pathlib import Path

from PIL import Image, ImageOps

from . import corpus, privacy
from .ai import CITES, S, N, arr, ask_json, enum, obj
from .config import RAW, STORE
from .extract import extract_file

INBOX_DIR = RAW / "00_Inbox"
LOG = STORE / "inbox.json"
_lock = threading.Lock()


def _load() -> list[dict]:
    return json.loads(LOG.read_text()) if LOG.exists() else []


def _save(items: list[dict]) -> None:
    LOG.write_text(json.dumps(items, indent=1, ensure_ascii=False))


def items() -> list[dict]:
    return list(reversed(_load()))


def _update(item_id: str, **kw) -> None:
    with _lock:
        all_ = _load()
        for it in all_:
            if it["id"] == item_id:
                it.update(kw)
        _save(all_)


def _prep_image(data: bytes) -> bytes:
    """Upright, greyscale, high-contrast JPEG: what tesseract reads best."""
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(data)))
    im.thumbnail((2400, 2400))
    im = ImageOps.autocontrast(ImageOps.grayscale(im))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=90)
    return buf.getvalue()


def receive(filename: str, data: bytes, by: str, note: str = "") -> dict:
    """Store, read and file a new document. Returns the inbox item (AI triage follows in the background)."""
    INBOX_DIR.mkdir(parents=True, exist_ok=True)
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(filename or "scan.jpg").stem)[:60] or "scan"
    ext = (Path(filename or "").suffix or ".jpg").lower()
    if ext in (".jpeg", ".jpg", ".png", ".heic", ".webp"):
        data, ext = _prep_image(data), ".jpg"
    stamp = time.strftime("%Y%m%d-%H%M%S")
    path = INBOX_DIR / f"{stamp}_{stem}{ext}"
    path.write_bytes(data)

    from .iso import living_checks
    from . import sentinel
    before = {a["item"] + "|" + a["status"] for a in living_checks()}

    with _lock:
        d = extract_file(path, RAW)
        recs = corpus.load()
        n = max(int(r["id"][1:]) for r in recs if r["kind"] == "file") + 1
        text = corpus.FOOTER.sub("", d.text).strip()
        blocked, why = privacy.classify(d.path, text)
        rec = {"id": f"D{n:03d}", "kind": "file", "path": d.path, "ext": d.ext, "size": d.size, "method": d.method,
               "text": text, "pages": len(d.pages), "blocked": blocked, "block_reason": why, "exact_duplicate_of": None}
        dup = next((r["id"] for r in recs if r["kind"] == "file" and r.get("sha1") == d.sha1), None)
        rec["exact_duplicate_of"] = dup
        rec["sha1"] = d.sha1
        # keep website pages last so file IDs stay grouped
        files = [r for r in recs if r["kind"] == "file"] + [rec]
        corpus.CORPUS_FILE.write_text(json.dumps(files + [r for r in recs if r["kind"] != "file"], indent=1, ensure_ascii=False))

    exp = [e for e in sentinel.expiries([rec]) if e["days"] < 60]
    after = {a["item"] + "|" + a["status"] for a in living_checks()}
    item = {"id": rec["id"], "path": rec["path"], "received": time.strftime("%Y-%m-%d %H:%M:%S"), "by": by, "note": note,
            "chars": len(text), "method": d.method, "text_preview": text[:600], "blocked": blocked, "block_reason": why,
            "rule_hits": exp, "alerts_new": sorted(after - before), "triage": None, "triage_state": "queued"}
    with _lock:
        all_ = _load()
        all_.append(item)
        _save(all_)
    if dup:
        _update(rec["id"], triage_state=f"duplicate: already on file as {dup}", duplicate_of=dup)
        item.update(triage_state=f"duplicate: already on file as {dup}", duplicate_of=dup)
    elif not blocked:
        threading.Thread(target=_triage, args=(rec,), daemon=True).start()
    else:
        _update(rec["id"], triage_state="skipped: withheld by data policy")
    return item


def resume() -> int:
    """After a restart, pick up triages that were queued or mid-flight (their threads died with the old process)."""
    from . import ai
    if not ai.available():
        return 0
    by = corpus.by_id()
    n = 0
    for it in _load():
        if (it.get("triage_state") in ("queued", "running") and it["id"] in by and not it.get("blocked")
                and not by[it["id"]].get("exact_duplicate_of")):
            threading.Thread(target=_triage, args=(by[it["id"]],), daemon=True).start()
            n += 1
    return n


def retry(item_id: str) -> bool:
    by = corpus.by_id()
    if item_id not in by:
        return False
    threading.Thread(target=_triage, args=(by[item_id],), daemon=True).start()
    return True


TRIAGE_SCHEMA = obj({
    "doc_type": S,
    "title": S,
    "language": S,
    "summary_en": S,
    "parties": arr(S),
    "part_numbers": arr(S),
    "key_dates": arr(obj({"what": S, "date": S})),
    "resolves": arr(obj({"alert": S, "why": S, "confidence": N})),
    "raises": arr(obj({"issue": S, "severity": enum("critical", "high", "medium", "low"), "why": S})),
    "affects": arr(enum("iso9001", "cusma", "passport", "finance", "none")),
    "next_step": S,
    "evidence": CITES,
})


def _triage(rec: dict) -> None:
    from . import ai
    from .iso import living_checks
    _update(rec["id"], triage_state="running")
    alerts = "\n".join(f"- {a['item']}: {a['status']} ({a['area']}, clause {a['clause']})" for a in living_checks())
    task = f"""A new document has just arrived at Avonbrook: {rec['id']} (path {rec['path']}). It is the only document above.
Read it (it may be a phone photo read by OCR, so expect noise; it may be in French or Spanish) and triage it.
Today's open alerts are:
{alerts}

Say what the document is, summarise it in English, list parties, part numbers and key dates (expiry, due, issue).
`resolves`: open alerts above that this document could close, quoting the alert text exactly as listed, with why and
confidence 0-1. A person will verify; be conservative.
`raises`: new problems it reveals (expired or soon-expiring dates, wrong part or revision, origin doubts, prices, duplicates).
Cite exact quotes from {rec['id']} in `evidence`. Suggest the next step for Avonbrook's staff."""
    try:
        res = ask_json(task, TRIAGE_SCHEMA, "triage", effort="low", cache_key=rec["id"] + "_" + rec.get("sha1", "")[:8], recs=[rec])
        _update(rec["id"], triage=res, triage_state="done")
    except Exception as e:
        _update(rec["id"], triage_state=f"failed: {e}")
