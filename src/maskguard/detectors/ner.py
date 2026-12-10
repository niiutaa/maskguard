"""Optional offline NER via spaCy (enable with detectors.ner = true).

Setup (one time; fully offline afterwards):
    pip install 'maskguard[ner]'
    python -m spacy download en_core_web_sm

Only tok2vec + ner are loaded.  To keep noise down:
  * by default only conversation text is scanned (see [ner].scope), not tool
    results or the system prompt, where code produces many false entities;
  * fenced and inline code is blanked out (offsets preserved) before parsing;
  * code-shaped entities, all-caps "people", camelCase and a stoplist are dropped.
A wrong hit is costly: the value enters the vault and is then masked
everywhere, so this errs toward precision.  Use the dictionary for client
names spaCy misses.
"""
from __future__ import annotations

import re

LABELS = {"PERSON": "PERSON", "ORG": "ORG", "GPE": "LOCATION", "LOC": "LOCATION", "FAC": "LOCATION"}
CHUNK = 100_000

_FENCE = re.compile(r"```.*?(?:```|\Z)|~~~.*?(?:~~~|\Z)", re.S)
_INLINE = re.compile(r"`[^`\n]+`")
_CODE_CHARS = set("_=()[]{}<>/\\:;\"`|#@$%^*+~")
_CAMEL = re.compile(r"[a-z][A-Z]")
STOPLIST = {
    "claude", "claude code", "anthropic", "bash", "git", "github", "gitlab", "python", "json", "yaml", "toml",
    "api", "url", "http", "https", "html", "css", "sql", "cli", "ui", "true", "false", "none", "null", "todo",
    "readme", "macos", "linux", "windows", "ios", "android", "npm", "pip", "docker", "kubernetes", "node",
    "react", "typescript", "javascript", "rust", "go", "java", "aws", "gcp", "azure", "openai", "mcp",
    "fastapi", "starlette", "spacy", "pytest", "sse", "jwt", "iban", "ssn", "pii",
}


def load(model: str):
    try:
        import spacy
    except ImportError as e:  # fail closed: the engine error blocks the request
        raise RuntimeError("detectors.ner is enabled but spaCy is not installed") from e
    try:
        nlp = spacy.load(model, exclude=["tagger", "parser", "attribute_ruler", "lemmatizer", "senter"])
    except OSError as e:
        raise RuntimeError(f"spaCy model {model!r} is not installed (python -m spacy download {model})") from e
    nlp.max_length = CHUNK + 1000
    return nlp


def blank_code(text: str) -> str:
    """Replace code spans with spaces (newlines kept) so offsets don't move."""
    def blank(m: re.Match) -> str:
        return re.sub(r"[^\n]", " ", m.group())

    return _INLINE.sub(blank, _FENCE.sub(blank, text))


def chunks(text: str, size: int = CHUNK):
    """Yield (offset, chunk) pieces of at most `size` chars, split at newlines where possible."""
    pos = 0
    while pos < len(text):
        end = min(len(text), pos + size)
        if end < len(text):
            nl = text.rfind("\n", pos + size // 2, end)
            if nl != -1:
                end = nl + 1
        yield pos, text[pos:end]
        pos = end


def keep(ent_text: str, label: str) -> bool:
    t = ent_text.strip()
    if len(t) < 2 or not any(c.isalpha() for c in t):
        return False
    if t.lower() in STOPLIST or (t.lower()[4:] if t.lower().startswith("the ") else t.lower()) in STOPLIST:
        return False
    if any(c in _CODE_CHARS for c in t) or "\n" in t:
        return False
    if not (t[0].isupper() or t[0].isdigit()):
        return False
    if _CAMEL.search(t):
        return False
    if label == "PERSON" and (t.isupper() or any(ch.isdigit() for ch in t)):
        return False
    return True


def detect(nlp, text: str, size: int = CHUNK):
    clean = blank_code(text)
    pieces = list(chunks(clean, size))
    for (off, _), doc in zip(pieces, nlp.pipe(p for _, p in pieces)):
        for ent in doc.ents:
            t = LABELS.get(ent.label_)
            if not t:
                continue
            s, e = off + ent.start_char, off + ent.end_char
            raw = text[s:e]
            # trim whitespace the model included so the masked span is exact
            ls = len(raw) - len(raw.lstrip())
            rs = len(raw) - len(raw.rstrip())
            s, e = s + ls, e - rs
            if e > s and keep(text[s:e], ent.label_):
                yield s, e, t
