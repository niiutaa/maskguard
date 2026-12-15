"""File tools for Claude, added to Claude Code by `maskguard-helper connect` (used by lite-edition/).

Unlike the hook tools at /mcp, Claude itself calls these, so none of them may ever return a real value:

  read_masked    the text of a file with private values replaced by placeholders
  mask_file      a masked copy next to the original; returns its path
  restore_file   a copy with the real values put back; returns only its path and counts

They have their own set of values (filemask.FILES_SESSION). Claude can write a file full
of placeholders and have it restored, so this set must hold nothing but values from files it was given:
never what the user hid in chat or in a Code session.

Files in hidden folders, hidden files (.env, .ssh) and ~/Library are refused: a read through the helper
doesn't pass Claude Code's own file permission rules.
"""
from __future__ import annotations

from pathlib import Path

from . import filemask as fm
from .menu import guard

PART = 40_000  # characters per answer, about 10,000 tokens
_PATH = {"type": "string", "description": "Absolute path of the file on the user's computer"}

TOOLS = {
    "read_masked": ("Read a file with private data hidden", True,
                    "Reads a file on the user's computer (text, code, CSV, PDF, Word, Excel, PowerPoint, RTF, ODT) and "
                    "returns its text with the personal data and secrets it detects replaced by placeholders such as <<EMAIL_50001>>. "
                    "Use it instead of Read, cat or any other tool for every file that may hold private data. Long "
                    "files come in parts.",
                    {"path": _PATH, "part": {"type": "integer", "minimum": 1, "description": "Which part, from 1"}}),
    "mask_file": ("Make a masked copy of a file", False,
                  "Saves a copy of a file next to it with the personal data and secrets it detects replaced by placeholders, and "
                  "returns the copy's path. The original is not changed.", {"path": _PATH}),
    "restore_file": ("Put real values back into a file", False,
                     "Saves a copy of a file next to it with placeholders replaced by the real values, for the user. "
                     "Returns only the copy's path. Never open the restored copy: it holds private data.",
                     {"path": _PATH}),
}


def tool_list() -> list:
    return [{"name": n, "title": title, "description": desc,
             "inputSchema": {"type": "object", "properties": props, "required": ["path"], "additionalProperties": False},
             "annotations": {"title": title, "readOnlyHint": ro, "destructiveHint": False, "openWorldHint": False}}
            for n, (title, ro, desc, props) in TOOLS.items()]


def _allowed(raw) -> Path:
    if not isinstance(raw, str) or not raw.strip():
        raise fm.FileMaskError("give the file's path")
    p = Path(raw).expanduser()
    if not p.is_absolute():
        raise fm.FileMaskError("give the file's full path")
    home = Path.home()
    for q in {p, p.resolve()}:  # also where a link leads
        if any(x.startswith(".") for x in q.parts) or (home / "Library") in q.parents or (home.resolve() / "Library") in q.parents:
            raise fm.FileMaskError("hidden files and app settings can't be opened this way")
    return p.resolve()


def _split(text: str) -> list:
    """Parts of about PART characters that end at a line end, or at least never inside a placeholder."""
    parts, i = [], 0
    while len(text) - i > PART:
        cut = text.rfind("\n", i + PART // 2, i + PART) + 1
        if not cut:
            cut = i + PART
            for m in fm.PH_RE.finditer(text, cut - 100, cut + 100):
                if m.start() < cut < m.end():
                    cut = m.start()
        parts.append(text[i:cut])
        i = cut
    return parts + [text[i:]]


def run(name: str, args: dict) -> str:
    """Text for Claude. Raises FileMaskError with a message that is safe to show to Claude."""
    path, call = _allowed(args.get("path")), guard().call
    if name == "read_masked":
        text, _, _, notes = fm.read_document(path)
        masked, n = fm.mask_text(text, call, fm.FILES_SESSION)  # all of it at once, so no value is cut in two
        parts = _split(masked)
        k = args.get("part") or 1
        if not isinstance(k, int) or not 1 <= k <= len(parts):
            raise fm.FileMaskError(f"this file has {len(parts)} part(s)")
        head = [f"maskguard: {n} private value(s) in this file are hidden behind placeholders."] + [f"Note: {x}." for x in notes]
        if len(parts) > 1:
            head.append(f"Part {k} of {len(parts)}." + (f" Ask for part {k + 1} to go on." if k < len(parts) else ""))
        return " ".join(head) + "\n\n" + parts[k - 1]
    if name == "mask_file":
        r = fm.mask_file(path, call, fm.FILES_SESSION)
        return f"Masked copy saved: {r['path']} ({r['count']} private value(s) hidden)." + "".join(f" Note: {x}." for x in r["notes"])
    r = fm.restore_file(path, call, fm.FILES_SESSION)
    return (f"Copy with real values saved for the user: {r['path']} ({r['count']} value(s) put back"
            + (f", {r['unknown']} unknown placeholder(s) left as they were" if r["unknown"] else "")
            + "). Don't open it: it holds private data. Tell the user where it is.")
