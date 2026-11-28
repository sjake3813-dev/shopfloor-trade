"""The evidence corpus: every file + every website page, each with a stable ID.

Also holds the citation checker: any quote the AI gives back is matched against
the real source text locally, so a made-up quote is caught before a human sees it.
"""
from __future__ import annotations

import html
import json
import re
import urllib.parse
import urllib.request
from dataclasses import asdict
from html.parser import HTMLParser
from pathlib import Path

from . import privacy
from .config import CACHE, RAW, WEBSITE
from .extract import Doc, extract_folder

CORPUS_FILE = CACHE / "corpus.json"
SITE_FILE = CACHE / "website.json"
FOOTER = re.compile(r"(Fictitious company created for the K-Dub Hacks 2026 FABIE challenge tracks\. "
                    r"Not a real business\.( Sample document, not for payment\.)?|"
                    r"Entreprise fictive créée pour les défis FABIE de K-Dub Hacks 2026\. "
                    r"Document d'exemple, non payable\.)")
IGNORE = {"KDubHacks2026_Manufacturing_AI_Participant_FAQ.pdf",
          "KDub_ShivaTiwari_Intro_Presentation.pdf"}   # event material, not company evidence


# ---------- website crawl (same-site links only) ----------
class _Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links, self.text, self._skip = [], [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip += 1
        if tag == "a":
            href = dict(attrs).get("href")
            if href:
                self.links.append(href)
        if tag in ("p", "li", "h1", "h2", "h3", "tr", "br", "div"):
            self.text.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self._skip:
            self._skip -= 1
        if tag in ("td", "th"):
            self.text.append(" | ")

    def handle_data(self, data):
        if not self._skip:
            self.text.append(data)


def crawl_site(start: str = WEBSITE, limit: int = 30) -> list[dict]:
    host = urllib.parse.urlparse(start).netloc
    seen, queue, pages = set(), [start], []
    while queue and len(pages) < limit:
        url = queue.pop(0).split("#")[0]
        if url in seen:
            continue
        seen.add(url)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "ShopFloorReady/0.1"})
            body = urllib.request.urlopen(req, timeout=20).read().decode("utf-8", "replace")
        except Exception as e:
            pages.append({"url": url, "text": "", "error": str(e)})
            continue
        p = _Page()
        p.feed(body)
        text = re.sub(r"\n\s*\n+", "\n", html.unescape("".join(p.text))).strip()
        pages.append({"url": url, "text": text, "error": ""})
        for href in p.links:
            nxt = urllib.parse.urljoin(url, href)
            u = urllib.parse.urlparse(nxt)
            if u.netloc == host and u.scheme in ("http", "https") and not re.search(r"\.(jpg|png|pdf|css|js)$", u.path):
                queue.append(nxt)
    return pages


# ---------- build / load ----------
def build(refresh_site: bool = False) -> list[dict]:
    """Extract every file, add website pages, assign IDs, apply privacy + dedup."""
    docs: list[Doc] = extract_folder(RAW)
    # Scanned arrivals go last so the original documents keep stable IDs (D001...).
    docs = [d for d in docs if not d.path.startswith("00_Inbox/")] + [d for d in docs if d.path.startswith("00_Inbox/")]
    if refresh_site or not SITE_FILE.exists():
        SITE_FILE.write_text(json.dumps(crawl_site(), indent=1))
    site = json.loads(SITE_FILE.read_text())

    records, by_hash = [], {}
    n = 0
    for d in docs:
        if Path(d.path).name in IGNORE:
            continue
        n += 1
        text = FOOTER.sub("", d.text).strip()
        blocked, why = privacy.classify(d.path, text)
        dup_of = by_hash.get(d.sha1)
        by_hash.setdefault(d.sha1, f"D{n:03d}")
        records.append({
            "id": f"D{n:03d}", "kind": "file", "path": d.path, "ext": d.ext, "size": d.size,
            "method": d.method, "text": text, "pages": len(d.pages),
            "blocked": blocked, "block_reason": why, "exact_duplicate_of": dup_of, "sha1": d.sha1,
        })
    for i, pg in enumerate(site, 1):
        records.append({
            "id": f"W{i:02d}", "kind": "website", "path": pg["url"], "ext": ".html", "size": len(pg["text"]),
            "method": "crawl", "text": pg["text"], "pages": 1, "blocked": False, "block_reason": "",
            "exact_duplicate_of": None,
        })
    CORPUS_FILE.write_text(json.dumps(records, indent=1, ensure_ascii=False))
    return records


def load() -> list[dict]:
    if not CORPUS_FILE.exists() or "kind" not in (json.loads(CORPUS_FILE.read_text()) or [{}])[0]:
        return build()
    recs = json.loads(CORPUS_FILE.read_text())
    # re-apply privacy so control-panel changes take effect without a rebuild
    for r in recs:
        if r["kind"] == "file":
            r["blocked"], r["block_reason"] = privacy.classify(r["path"], r["text"])
    return recs


def by_id(recs: list[dict] | None = None) -> dict[str, dict]:
    return {r["id"]: r for r in (recs or load())}


# ---------- token diet: same facts, fewer tokens ----------
# Lines that repeat on almost every Avonbrook document and carry no evidence.
_BOILER = [re.compile(p, re.I) for p in (
    r"^avonbrook precision works \(example\) inc\.?$",
    r"^77 millrace industrial road.*$",
    r"^(tel\.? )?519-555-0142.*$",
    r"^business number 100000001.*$",
    r"^page \d+( of \d+)?$",
    r"^authorized signature$",
    r"^_{5,}$",
    r"^-{5,}$",
)]


def compress(text: str) -> str:
    """Shrink a document for the model without changing what it says. Quotes are still checked against the
    full original text, so anything the model copies must exist there."""
    out, seen_lines = [], set()
    for line in text.splitlines():
        s = line.strip()
        if not s or any(rx.match(s) for rx in _BOILER):
            continue
        s = re.sub(r"(\d{4}-\d{2}-\d{2}) 00:00:00", r"\1", s)          # spreadsheet dates
        s = re.sub(r"(\s*\|\s*){2,}", " | ", s).strip(" |")             # empty table cells
        s = re.sub(r"[ \t]{2,}", " ", s)
        if len(s) > 40 and s in seen_lines:                              # repeated long lines (headers on every page)
            continue
        seen_lines.add(s)
        out.append(s)
    return "\n".join(out)


def render_for_ai(recs: list[dict]) -> tuple[str, list[str]]:
    """One big text block. Blocked files are replaced by a stub that says why."""
    parts, sent = [], []
    for r in recs:
        if r["blocked"]:
            parts.append(f'<doc id="{r["id"]}" path="{r["path"]}" withheld="true">'
                         f'Withheld by company data policy: {r["block_reason"]}</doc>')
            continue
        if r["exact_duplicate_of"]:
            parts.append(f'<doc id="{r["id"]}" path="{r["path"]}" duplicate_of="{r["exact_duplicate_of"]}"/>')
            continue
        body = compress(r["text"]) if r["text"].strip() else "[no machine-readable text: photo or blank scan]"
        parts.append(f'<doc id="{r["id"]}" kind="{r["kind"]}" path="{r["path"]}">\n{body}\n</doc>')
        sent.append(r["path"])
    return "\n\n".join(parts), sent


# ---------- citation check ----------
def _norm(s: str) -> str:
    s = s.lower().replace("’", "'").replace("–", "-").replace("—", "-")
    return re.sub(r"[^0-9a-zà-ÿ%.,'-]+", " ", s).strip()


def verify_quote(doc_id: str, quote: str, recs: dict[str, dict]) -> str:
    """'verified' if the quote is in the source, 'partial' if most words are, else 'not_found'."""
    r = recs.get(doc_id)
    if not r or not quote.strip():
        return "not_found"
    src, q = _norm(r["text"]), _norm(quote)
    if q and q in src:
        return "verified"
    words = [w for w in q.split() if len(w) > 2]
    if words and sum(1 for w in words if w in src) / len(words) >= 0.8:
        return "partial"
    return "not_found"


def check_citations(obj, recs: dict[str, dict]):
    """Walk any AI result and stamp every {doc_id, quote} with a check result."""
    if isinstance(obj, dict):
        if "doc_id" in obj and "quote" in obj:
            obj["check"] = verify_quote(obj["doc_id"], obj.get("quote", ""), recs)
            r = recs.get(obj["doc_id"])
            obj["path"] = r["path"] if r else "?"
        for v in obj.values():
            check_citations(v, recs)
    elif isinstance(obj, list):
        for v in obj:
            check_citations(v, recs)
    return obj


if __name__ == "__main__":
    recs = build(refresh_site=True)
    print(len(recs), "records;", sum(r["blocked"] for r in recs), "withheld;",
          sum(1 for r in recs if r["exact_duplicate_of"]), "exact duplicates;",
          sum(1 for r in recs if r["kind"] == "website"), "web pages")
    for r in recs:
        if r["blocked"] or r["exact_duplicate_of"]:
            print(" ", r["id"], r["path"], r["block_reason"] or f"dup of {r['exact_duplicate_of']}")
    text, sent = render_for_ai(recs)
    print("chars to AI:", len(text), "files sent:", len(sent))
