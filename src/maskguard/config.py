"""Configuration: ~/.maskguard/config.toml (hand-edited) plus
~/.maskguard/dictionary.toml (machine-written by add-term / allow / the web UI).
MASKGUARD_HOME overrides the directory."""
from __future__ import annotations

import os
try:
    import tomllib
except ImportError:  # Python < 3.11
    from . import _toml as tomllib
from dataclasses import dataclass, field
from pathlib import Path

DETECTORS = [
    "literal", "private_key", "jwt", "api_key", "secret_assignment",
    "url_credentials", "email", "devices", "credit_card", "iban", "ssn", "national_id",
    "passport", "phone", "ip", "address", "name_intro", "ru_ids", "ru_org", "ru_name", "ru_address", "labelled",
    # detectors/more.py ("devices" is above: an IMEI also looks like a card number)
    "companies", "people", "local_phone", "social", "postcode", "gps", "documents", "vehicles", "bank", "salary",
    "crypto", "health", "service_keys", "hostnames", "phrases", "fields",
    "entropy", "dictionary", "ner", "known",
]
DEFAULT_ON = {d: d != "ner" for d in DETECTORS}
REVIEW_MODES = ("all", "typed", "off")


def home() -> Path:
    return Path(os.environ.get("MASKGUARD_HOME", "~/.maskguard")).expanduser()


@dataclass
class Config:
    upstream: str = "https://api.anthropic.com"
    openai_upstream: str = "https://api.openai.com"
    listen_host: str = "127.0.0.1"
    listen_port: int = 8787
    review_mode: str = "typed"
    review_timeout: float = 180.0
    open_browser: bool = False  # open the review page when a request is held and no page is open
    detectors: dict[str, bool] = field(default_factory=lambda: dict(DEFAULT_ON))
    strictness: dict[str, str] = field(default_factory=dict)  # TYPE -> "mask"|"block"
    strict_default: str = "mask"
    terms: dict[str, str] = field(default_factory=dict)  # term -> TYPE
    allow: set[str] = field(default_factory=set)  # lowercased
    attachments: str = "strip"  # strip | block | allow
    entropy_min_length: int = 24
    entropy_threshold: float = 4.0
    ner_model: str = "en_core_web_sm"
    # segment kinds NER scans: user_text, assistant_text, system, tool_result, tool_input, document, other, or "all"
    ner_scope: list[str] = field(default_factory=lambda: ["user_text", "assistant_text"])
    vault_persist: bool = False
    vault_path: str = "~/.maskguard/vault.enc"
    vault_keychain: bool = True  # in-app mode: keep session values in the macOS Keychain
    vault_keep_days: float = 30  # ...and delete them this many days after last use (0: when the session ends)
    hook_mode: str = "mask"  # mask | block | warn | off
    version: int = 0  # bumped on every change; used for detection caches

    def action_for(self, type_: str) -> str:
        return self.strictness.get(type_, self.strict_default)

    def bump(self) -> None:
        self.version += 1


def _parse_terms(items) -> dict[str, str]:
    from .placeholder import sanitize_type

    out = {}
    for it in items or []:
        if isinstance(it, dict):
            out[str(it["term"])] = sanitize_type(it.get("type", "CUSTOM"))
        else:
            s = str(it)
            if "=" in s:
                t, ty = s.rsplit("=", 1)
                out[t] = sanitize_type(ty)
            else:
                out[s] = "CUSTOM"
    return {k: v for k, v in out.items() if k.strip()}


def load(path: Path | None = None) -> Config:
    cfg = Config()
    p = path or home() / "config.toml"
    data = tomllib.loads(p.read_text()) if p.exists() else {}
    for k in ("upstream", "openai_upstream", "listen_host", "listen_port", "attachments", "hook_mode"):
        if k in data:
            setattr(cfg, k, data[k])
    rv = data.get("review", {})
    cfg.review_mode = rv.get("mode", cfg.review_mode)
    if cfg.review_mode not in REVIEW_MODES:
        raise ValueError(f"review.mode must be one of {REVIEW_MODES}")
    cfg.review_timeout = float(rv.get("timeout_seconds", cfg.review_timeout))
    cfg.open_browser = bool(rv.get("open_browser", cfg.open_browser))
    for k, v in data.get("detectors", {}).items():
        if k not in DEFAULT_ON:
            raise ValueError(f"unknown detector {k!r}")
        cfg.detectors[k] = bool(v)
    st = dict(data.get("strictness", {}))
    cfg.strict_default = st.pop("default", cfg.strict_default)
    cfg.strictness = {k.upper(): v for k, v in st.items()}
    for v in [cfg.strict_default, *cfg.strictness.values()]:
        if v not in ("mask", "block"):
            raise ValueError("strictness values must be 'mask' or 'block'")
    d = data.get("dictionary", {})
    cfg.terms = _parse_terms(d.get("terms"))
    cfg.allow = {a.lower() for a in d.get("allow", [])}
    en = data.get("entropy", {})
    cfg.entropy_min_length = int(en.get("min_length", cfg.entropy_min_length))
    cfg.entropy_threshold = float(en.get("threshold", cfg.entropy_threshold))
    cfg.ner_model = data.get("ner", {}).get("model", cfg.ner_model)
    cfg.ner_scope = list(data.get("ner", {}).get("scope", cfg.ner_scope))
    va = data.get("vault", {})
    cfg.vault_persist = bool(va.get("persist", False))
    cfg.vault_path = va.get("path", cfg.vault_path)
    cfg.vault_keychain = bool(va.get("keychain", cfg.vault_keychain))
    cfg.vault_keep_days = float(va.get("keep_days", cfg.vault_keep_days))
    # machine-written user dictionary
    dp = (p.parent if path else home()) / "dictionary.toml"
    if dp.exists():
        dd = tomllib.loads(dp.read_text())
        cfg.terms.update(_parse_terms(dd.get("terms")))
        cfg.allow |= {a.lower() for a in dd.get("allow", [])}
    return cfg


def _toml_str(s: str) -> str:
    out = ['"']
    for ch in s:
        if ch in '"\\':
            out.append("\\" + ch)
        elif ord(ch) < 0x20 or ord(ch) == 0x7F:
            out.append(f"\\u{ord(ch):04x}")
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)


def persist_dictionary(add_term: tuple[str, str] | None = None, allow: str | None = None,
                       directory: Path | None = None) -> None:
    """Append to ~/.maskguard/dictionary.toml (written entirely by us)."""
    from .placeholder import sanitize_type

    d = directory or home()
    d.mkdir(parents=True, exist_ok=True)
    p = d / "dictionary.toml"
    data = tomllib.loads(p.read_text()) if p.exists() else {}
    terms = _parse_terms(data.get("terms"))
    allows = list(dict.fromkeys(data.get("allow", [])))
    if add_term:
        terms[add_term[0]] = sanitize_type(add_term[1])
        allows = [a for a in allows if a.lower() != add_term[0].lower()]
    if allow:
        terms = {k: v for k, v in terms.items() if k.lower() != allow.lower()}
        if allow.lower() not in {a.lower() for a in allows}:
            allows.append(allow)
    lines = ["# Written by maskguard. Edit config.toml for hand-maintained terms.", "terms = ["]
    lines += [f"  {{ term = {_toml_str(t)}, type = {_toml_str(ty)} }}," for t, ty in terms.items()]
    lines += ["]", "allow = ["] + [f"  {_toml_str(a)}," for a in allows] + ["]", ""]
    tmp = p.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write("\n".join(lines))
    os.replace(tmp, p)
