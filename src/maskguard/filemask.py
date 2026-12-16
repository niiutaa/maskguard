"""Masked copies of files, and real values back into files (standard library only; Python 3.9+).

mask_file()     reads a document's TEXT, masks it and writes a new file next to it:
                  text files (txt, md, csv, json, code...)  -> same type
                  Word, PowerPoint, Excel, PDF, RTF, ODT    -> plain text (.txt)
                Documents become plain text on purpose: pictures, author names, hidden sheets' formulas,
                comments' metadata and revision history can't leak from a file that doesn't contain them.
restore_file()  puts real values back into a file Claude made (text files, docx, xlsx, pptx; pdf -> .txt).

Both take `call`, which sends one request to the local maskguard process. Anything that can't be read
raises FileMaskError (its message never contains file content), so callers can fail closed.
PDF uses macOS's own PDFKit and RTF/DOC/ODT macOS's textutil; no packages, no network.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import zipfile
from decimal import Decimal, InvalidOperation
from pathlib import Path
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

CHAT_SESSION = "chat"  # one shared set of placeholders for Claude chat; see vault.CHAT_FIRST
FILES_SESSION = "files"  # files Claude opens itself (src/maskguard/filetools.py); Claude can restore only these
MAX_FILE = 100 << 20
MAX_TEXT = 20 << 20
OFFICE = {".docx", ".docm", ".xlsx", ".xlsm", ".pptx", ".pptm"}
TEXTUTIL = {".doc", ".rtf", ".rtfd", ".odt", ".wordml"}
DOCS = OFFICE | TEXTUTIL | {".pdf"}
IMAGES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".heic", ".tiff", ".tif", ".bmp"}
PH_RE = re.compile(r"<<[A-Z]+(?:_[A-Z]+)*_[1-9]\d*>>")


class FileMaskError(Exception):
    """Shown to the user as is; never put file content in it."""


# ---------------------------------------------------------------------------
# reading
# ---------------------------------------------------------------------------
def decode_text(data: bytes) -> tuple[str, str]:
    for bom, enc in ((b"\xef\xbb\xbf", "utf-8-sig"), (b"\xff\xfe", "utf-16"), (b"\xfe\xff", "utf-16")):
        if data.startswith(bom):
            return data.decode(enc), enc
    if b"\0" in data:
        raise FileMaskError("this type of file isn't supported")
    try:
        return data.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        pass
    try:
        return data.decode("cp1251"), "cp1251"  # older Russian text and CSV files
    except UnicodeDecodeError:
        return data.decode("latin-1"), "latin-1"


def _xml(z: zipfile.ZipFile, name: str) -> ET.Element:
    data = z.read(name)
    if b"<!DOCTYPE" in data or b"<!ENTITY" in data:
        raise FileMaskError("the document has an unusual structure and can't be read safely")
    return ET.fromstring(data)


def _local(tag) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _paragraph(p) -> str:
    out = []
    for e in p.iter():
        t = _local(e.tag)
        if t == "t":
            out.append(e.text or "")
        elif t == "tab":
            out.append("\t")
        elif t in ("br", "cr"):
            out.append("\n")
    return "".join(out)


def _word_block(node, out: list) -> None:
    """Paragraphs in order; a table row becomes one line with | between cells."""
    for e in node:
        t = _local(e.tag)
        if t == "p":
            out.append(_paragraph(e))
        elif t == "tr":
            cells = []
            for c in e:
                if _local(c.tag) in ("tc", "sdt"):
                    inner: list = []
                    _word_block(c, inner)
                    cells.append(" / ".join(x for x in inner if x.strip()))
            out.append(" | ".join(cells))
        elif t not in ("del", "moveFrom"):  # deleted text stays out
            _word_block(e, out)


def _docx(z: zipfile.ZipFile) -> str:
    names = z.namelist()
    parts = ["word/document.xml"]
    for kind in ("header", "footer", "footnotes", "endnotes", "comments"):
        parts += sorted(n for n in names if re.fullmatch(rf"word/{kind}\d*\.xml", n))
    out: list = []
    for i, n in enumerate(parts):
        lines: list = []
        _word_block(_xml(z, n), lines)
        if any(x.strip() for x in lines):
            if i:
                out += ["", f"[{Path(n).stem}]"]
            out += lines
    return "\n".join(out)


def _pptx(z: zipfile.ZipFile) -> str:
    def num(n):
        return int(re.search(r"(\d+)\.xml$", n).group(1))

    out = []
    for folder, stem, label in (("slides", "slide", "Slide"), ("notesSlides", "notesSlide", "Notes")):
        for n in sorted((n for n in z.namelist() if re.fullmatch(rf"ppt/{folder}/{stem}\d+\.xml", n)), key=num):
            lines = [_paragraph(e) for e in _xml(z, n).iter() if _local(e.tag) == "p"]
            out += [f"[{label} {num(n)}]", *[x for x in lines if x.strip()], ""]
    return "\n".join(out)


def _number(v: str) -> str:
    """Excel stores 4111111111111111 as 4.111111111111111E15: write the digits out, so they're recognised."""
    if "e" in v.lower():
        try:
            return format(Decimal(v), "f")
        except InvalidOperation:
            pass
    return v


def _column(ref: str) -> int:
    n = 0
    for c in re.match(r"[A-Z]*", ref).group():
        n = n * 26 + ord(c) - 64
    return n


def _xlsx(z: zipfile.ZipFile) -> str:
    names = set(z.namelist())
    shared = []
    if "xl/sharedStrings.xml" in names:
        for si in _xml(z, "xl/sharedStrings.xml"):
            # rPh holds phonetic hints, not the cell's text
            skip = {id(t) for r in si.iter() if _local(r.tag) == "rPh" for t in r.iter()}
            shared.append("".join(t.text or "" for t in si.iter() if _local(t.tag) == "t" and id(t) not in skip))
    rels = {}
    if "xl/_rels/workbook.xml.rels" in names:
        for r in _xml(z, "xl/_rels/workbook.xml.rels"):
            t = r.get("Target", "")
            rels[r.get("Id")] = t.lstrip("/") if t.startswith("/") else "xl/" + t
    out = []
    for s in (e for e in _xml(z, "xl/workbook.xml").iter() if _local(e.tag) == "sheet"):
        rid = next((v for k, v in s.attrib.items() if _local(k) == "id"), None)
        part = rels.get(rid, "")
        if part not in names or "worksheets" not in part:
            continue
        out.append(f"[Sheet: {s.get('name', '')}]")
        header: dict = {}
        for row in (e for e in _xml(z, part).iter() if _local(e.tag) == "row"):
            cells = {}
            for i, c in enumerate(x for x in row if _local(x.tag) == "c"):
                kind, v = c.get("t"), next((x.text or "" for x in c if _local(x.tag) == "v"), "")
                if kind == "s" and v:
                    v = shared[int(v)]
                elif kind == "inlineStr":
                    v = "".join(t.text or "" for t in c.iter() if _local(t.tag) == "t")
                elif kind in (None, "n"):
                    v = _number(v)
                if v.strip():
                    cells[_column(c.get("r", "")) or i + 1] = " ".join(v.split("\n"))
            if not cells:
                continue
            if not header and len(cells) > 1 and all(re.search(r"[^\W\d]", v) for v in cells.values()):
                header = cells
                out.append(" | ".join(cells.values()))
            else:  # "ИНН: 7707..." keeps each value next to its label, which the detectors rely on
                out.append(" | ".join(f"{header[k]}: {v}" if k in header else v for k, v in sorted(cells.items())))
        out.append("")
    return "\n".join(out)


PDF_JS = r"""
ObjC.import('PDFKit');
function run(argv) {
  const d = $.PDFDocument.alloc.initWithURL($.NSURL.fileURLWithPath(argv[0]));
  if (d.isNil()) return JSON.stringify({error: 'unreadable'});
  if (d.isLocked) return JSON.stringify({error: 'locked'});
  const pages = [];
  for (let i = 0; i < d.pageCount; i++) {
    const p = d.pageAtIndex(i);
    const s = p.isNil() ? null : p.string;
    pages.push(s === null || s.isNil() ? '' : ObjC.unwrap(s));
  }
  return JSON.stringify({pages: pages});
}
"""


def _run(argv: list, what: str) -> str:
    if not shutil.which(argv[0]):
        raise FileMaskError(f"{what} files can only be read on a Mac")
    env = {**os.environ, "LC_ALL": "en_US.UTF-8"}
    try:
        r = subprocess.run(argv, capture_output=True, timeout=90, env=env, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise FileMaskError("the file took too long to read") from None
    if r.returncode != 0:
        raise FileMaskError("the file couldn't be read")
    return r.stdout.decode("utf-8", "replace")


def _pdf(path: Path) -> tuple[str, list]:
    r = json.loads(_run(["osascript", "-l", "JavaScript", "-e", PDF_JS, str(path)], "PDF"))
    if r.get("error") == "locked":
        raise FileMaskError("the PDF is password-protected; save an unlocked copy first")
    if r.get("error"):
        raise FileMaskError("the PDF couldn't be opened")
    empty = [str(i) for i, p in enumerate(r["pages"], 1) if not p.strip()]
    if len(empty) == len(r["pages"]):
        raise FileMaskError("the PDF has no readable text (it's probably a scan), so it can't be checked")
    notes = [f"page {', '.join(empty)} had no readable text (a picture or scan) and was left out"] if empty else []
    return "\n\n".join(f"[Page {i}]\n{p}" for i, p in enumerate(r["pages"], 1) if p.strip()), notes


def read_document(path: Path) -> tuple[str, str, str, list]:
    """(text, extension for the masked copy, text encoding, notes for the user)"""
    ext = path.suffix.lower()
    if not path.exists():
        raise FileMaskError("the file wasn't found")
    if ext in IMAGES:
        raise FileMaskError("pictures can't be checked for private data")
    if not (path.is_file() or ext == ".rtfd"):
        raise FileMaskError("that's a folder; choose files instead")
    if path.stat().st_size > MAX_FILE:
        raise FileMaskError("the file is too big (over 100 MB)")
    notes: list = []
    if ext == ".pdf":
        text, notes = _pdf(path)
        out, enc = ".txt", "utf-8"
    elif ext in OFFICE:
        out, enc = ".txt", "utf-8"
        try:
            with zipfile.ZipFile(path) as z:
                if sum(i.file_size for i in z.infolist() if i.filename.endswith((".xml", ".rels"))) > 10 * MAX_TEXT:
                    raise FileMaskError("the document is too big")
                text = (_docx if ext.startswith(".doc") else _xlsx if ext.startswith(".xls") else _pptx)(z)
                pics = sum("/media/" in n for n in z.namelist())
        except FileMaskError:
            raise
        except Exception:  # damaged, or encrypted (an encrypted Office file isn't a zip)
            raise FileMaskError("the document couldn't be opened; it may be damaged or password-protected") from None
        if pics:
            notes.append(f"{pics} picture{'s were' if pics != 1 else ' was'} left out")
    elif ext in TEXTUTIL:
        text, out, enc = _run(["textutil", "-convert", "txt", "-encoding", "UTF-8", "-stdout", str(path)],
                              ext[1:].upper()), ".txt", "utf-8"
    else:
        data = path.read_bytes()
        if data[:5] == b"%PDF-" or data[:4] == b"PK\x03\x04":
            raise FileMaskError("this type of file isn't supported")
        text, enc = decode_text(data)
        out = path.suffix
    if ext in DOCS and not text.strip():
        raise FileMaskError("there's no readable text in it")
    if len(text) > MAX_TEXT:
        raise FileMaskError("there's too much text in it (over 20 million characters)")
    return text, out, enc, notes


# ---------------------------------------------------------------------------
# masking and restoring
# ---------------------------------------------------------------------------
def mask_text(text: str, call, session: str = CHAT_SESSION) -> tuple[str, int]:
    """(masked text, number of different placeholders in it)"""
    r = call({"op": "mask_obj", "session": session, "obj": [text]}, 120)
    masked = r["obj"][0]
    return masked, len(set(PH_RE.findall(masked)))


def _free(folder: Path, stem: str, tag: str, ext: str) -> Path:
    p, n = folder / f"{stem} ({tag}){ext}", 2
    while p.exists():
        p, n = folder / f"{stem} ({tag} {n}){ext}", n + 1
    return p


def _write(path: Path, data: bytes) -> None:
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
    except OSError as e:
        raise FileMaskError(f"the new file couldn't be saved ({e.strerror})") from None


def safe_stem(stem: str, call, session: str) -> str:
    """Claude sees the file's name too."""
    masked, n = mask_text(stem.replace("_", " "), call, session)
    return "document" if n else stem


def mask_file(path, call, session: str = CHAT_SESSION, folder: Path | None = None) -> dict:
    path = Path(path).expanduser()
    text, ext, enc, notes = read_document(path)
    masked, n = mask_text(text, call, session)
    out = _free(folder or path.parent, safe_stem(path.stem, call, session), "masked", ext)
    # Placeholders are plain ASCII, so the original encoding still fits.
    _write(out, masked.encode(enc))
    return {"path": out, "count": n, "notes": notes}


def _values(placeholders, call, session: str) -> dict:
    phs = sorted(set(placeholders))
    return dict(zip(phs, call({"op": "unmask_obj", "session": session, "obj": phs})["obj"])) if phs else {}


_TAGS = r"(?:<[^<>]*>)*"
_XML_PH = re.compile(rf"&lt;{_TAGS}&lt;{_TAGS}((?:[A-Z0-9_]{_TAGS})+)(?:&gt;|>){_TAGS}(?:&gt;|>)")


def _restore_office(path: Path, out: Path, call, session: str) -> tuple[int, int]:
    """Placeholders may be split over several formatting runs; the tags in between are kept."""
    def name(m):
        return "<<" + re.sub(r"<[^<>]*>", "", m.group(1)) + ">>"

    with zipfile.ZipFile(path) as z:
        texts = {i.filename: z.read(i).decode("utf-8") for i in z.infolist() if i.filename.endswith(".xml")}
        found = [name(m) for t in texts.values() for m in _XML_PH.finditer(t)]
        values = _values([p for p in found if PH_RE.fullmatch(p)], call, session)

        def repl(m):
            v = values.get(name(m))
            if v is None or v == name(m):
                return m.group(0)
            return escape(v) + "".join(re.findall(r"<[^<>]*>", m.group(0)))

        tmp = out.with_name("." + out.name + ".part")
        _write(tmp, b"")
        try:
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as w:
                for i in z.infolist():
                    w.writestr(i, _XML_PH.sub(repl, texts[i.filename]).encode("utf-8") if i.filename in texts else z.read(i))
            os.replace(tmp, out)
        finally:
            if tmp.exists():
                tmp.unlink()
    unknown = sum(v == p for p, v in values.items())
    return len(values) - unknown, unknown


def restore_file(path, call, session: str = CHAT_SESSION) -> dict:
    path = Path(path).expanduser()
    stem = re.sub(r" \(masked(?: \d+)?\)$", "", path.stem)
    if path.suffix.lower() in OFFICE and path.is_file():
        out = _free(path.parent, stem, "restored", path.suffix)
        try:
            n, unknown = _restore_office(path, out, call, session)
        except (zipfile.BadZipFile, UnicodeDecodeError, KeyError):
            raise FileMaskError("the document couldn't be opened; it may be damaged or password-protected") from None
        return {"path": out, "count": n, "unknown": unknown, "notes": []}
    text, ext, enc, notes = read_document(path)
    values = _values(PH_RE.findall(text), call, session)
    unknown = sum(v == p for p, v in values.items())
    restored = PH_RE.sub(lambda m: values[m.group()], text)
    try:
        data = restored.encode(enc)
    except UnicodeEncodeError:
        data = restored.encode("utf-8")
    out = _free(path.parent, stem, "restored", ext)
    _write(out, data)
    return {"path": out, "count": len(values) - unknown, "unknown": unknown, "notes": notes}
