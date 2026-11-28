"""Turn a messy company folder into plain text, one record per file.

Every record keeps its source path so later answers can cite it.
Nothing here calls the network: extraction is fully local.
"""
from __future__ import annotations

import csv
import email
import email.policy
import hashlib
import io
import json
import shutil
import subprocess
from dataclasses import dataclass, asdict, field
from pathlib import Path

from pypdf import PdfReader
import docx
import openpyxl

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".tif", ".tiff"}
SKIP_PARTS = {"__MACOSX", ".DS_Store"}


@dataclass
class Doc:
    path: str                 # relative to the corpus root
    ext: str
    size: int
    sha1: str
    pages: list[str] = field(default_factory=list)   # text per page / sheet / section
    method: str = ""          # how the text was obtained
    error: str = ""

    @property
    def text(self) -> str:
        return "\n\n".join(self.pages)


def _pdf(p: Path) -> tuple[list[str], str]:
    reader = PdfReader(str(p))
    pages = [(pg.extract_text() or "").strip() for pg in reader.pages]
    if sum(len(x) for x in pages) < 40 and shutil.which("tesseract"):
        # Scanned PDF: render isn't available without poppler, so fall back to
        # OCR on any embedded images.
        ocr = []
        for pg in reader.pages:
            for img in getattr(pg, "images", []):
                ocr.append(_ocr_bytes(img.data))
        if any(ocr):
            return [x for x in ocr if x], "pdf-ocr"
    return pages, "pdf-text"


def _docx(p: Path) -> tuple[list[str], str]:
    d = docx.Document(str(p))
    parts = [para.text for para in d.paragraphs if para.text.strip()]
    for t in d.tables:
        for row in t.rows:
            cells = [c.text.strip() for c in row.cells]
            if any(cells):
                parts.append(" | ".join(cells))
    return ["\n".join(parts)], "docx"


def _xlsx(p: Path) -> tuple[list[str], str]:
    wb = openpyxl.load_workbook(str(p), data_only=True, read_only=True)
    sheets = []
    for ws in wb.worksheets:
        rows = []
        for row in ws.iter_rows(values_only=True):
            vals = ["" if v is None else str(v) for v in row]
            if any(v.strip() for v in vals):
                rows.append(" | ".join(vals).rstrip(" |"))
        sheets.append(f"[sheet: {ws.title}]\n" + "\n".join(rows))
    return sheets, "xlsx"


def _csv(p: Path) -> tuple[list[str], str]:
    raw = p.read_text(errors="replace")
    rows = [" | ".join(r) for r in csv.reader(io.StringIO(raw))]
    return ["\n".join(rows)], "csv"


def _eml(p: Path) -> tuple[list[str], str]:
    msg = email.message_from_bytes(p.read_bytes(), policy=email.policy.default)
    head = "\n".join(f"{h}: {msg[h]}" for h in ("From", "To", "Cc", "Date", "Subject") if msg[h])
    body = msg.get_body(preferencelist=("plain", "html"))
    text = body.get_content() if body else ""
    attach = [a.get_filename() for a in msg.iter_attachments() if a.get_filename()]
    if attach:
        head += "\nAttachments: " + ", ".join(attach)
    return [head + "\n\n" + text.strip()], "eml"


def _ocr_bytes(data: bytes) -> str:
    try:
        out = subprocess.run(["tesseract", "stdin", "stdout", "-l", "eng+fra"], input=data, capture_output=True, timeout=90)
        if out.returncode != 0:   # French pack not installed: English only
            out = subprocess.run(["tesseract", "stdin", "stdout"], input=data, capture_output=True, timeout=90)
        return out.stdout.decode(errors="replace").strip()
    except Exception:
        return ""


def _image(p: Path) -> tuple[list[str], str]:
    if not shutil.which("tesseract"):
        return [], "image-no-ocr"
    return [_ocr_bytes(p.read_bytes())], "image-ocr"


def _plain(p: Path) -> tuple[list[str], str]:
    return [p.read_text(errors="replace")], "text"


HANDLERS = {
    ".pdf": _pdf, ".docx": _docx, ".xlsx": _xlsx, ".csv": _csv, ".eml": _eml,
    ".txt": _plain, ".edi": _plain, ".ics": _plain, ".md": _plain,
}


def extract_file(p: Path, root: Path) -> Doc:
    data = p.read_bytes()
    d = Doc(path=str(p.relative_to(root)), ext=p.suffix.lower(), size=len(data),
            sha1=hashlib.sha1(data).hexdigest())
    fn = HANDLERS.get(d.ext) or (_image if d.ext in IMAGE_EXT else None)
    if fn is None:
        d.method, d.error = "unsupported", f"no handler for {d.ext}"
        return d
    try:
        d.pages, d.method = fn(p)
    except Exception as e:  # keep going: one bad file must not stop the run
        d.method, d.error = "failed", f"{type(e).__name__}: {e}"
    return d


def extract_folder(root: Path) -> list[Doc]:
    root = Path(root)
    files = sorted(f for f in root.rglob("*")
                   if f.is_file() and not (set(f.parts) & SKIP_PARTS))
    return [extract_file(f, root) for f in files]


def save(docs: list[Doc], out: Path) -> None:
    out.write_text(json.dumps([asdict(d) for d in docs], indent=1, ensure_ascii=False))


def load(path: Path) -> list[Doc]:
    return [Doc(**d) for d in json.loads(Path(path).read_text())]


if __name__ == "__main__":
    import sys
    src, dst = Path(sys.argv[1]), Path(sys.argv[2])
    docs = extract_folder(src)
    save(docs, dst)
    ok = sum(1 for d in docs if d.text.strip())
    print(f"{len(docs)} files, {ok} with text, {sum(1 for d in docs if d.error)} errors")
    for d in docs:
        if d.error or not d.text.strip():
            print("  !", d.path, d.method, d.error)
