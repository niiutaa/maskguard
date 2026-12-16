import pytest

from maskguard import config as config_mod
from maskguard.vault import Vault, load_encrypted, save_encrypted


def test_template_parses(tmp_path):
    from pathlib import Path

    tpl = Path(__file__).resolve().parent.parent / "config.template.toml"
    (tmp_path / "config.toml").write_text(tpl.read_text())
    cfg = config_mod.load(tmp_path / "config.toml")
    assert cfg.review_mode == "typed" and cfg.detectors["ner"] is False


def test_dictionary_persistence_roundtrip(tmp_path):
    config_mod.persist_dictionary(add_term=('Acme "Corp"', "client"), directory=tmp_path)
    config_mod.persist_dictionary(allow="noreply@example.com", directory=tmp_path)
    (tmp_path / "config.toml").write_text("")
    cfg = config_mod.load(tmp_path / "config.toml")
    assert cfg.terms['Acme "Corp"'] == "CLIENT"
    assert "noreply@example.com" in cfg.allow
    config_mod.persist_dictionary(allow='Acme "Corp"', directory=tmp_path)  # allow removes the term
    assert 'Acme "Corp"' not in config_mod.load(tmp_path / "config.toml").terms


def test_bad_config_rejected(tmp_path):
    (tmp_path / "config.toml").write_text('[review]\nmode = "sometimes"\n')
    with pytest.raises(ValueError):
        config_mod.load(tmp_path / "config.toml")


def test_encrypted_vault_roundtrip(tmp_path):
    fernet = pytest.importorskip("cryptography.fernet")
    key = fernet.Fernet.generate_key()
    v = Vault()
    v.placeholder_for("jane@example.com", "EMAIL")
    p = tmp_path / "vault.enc"
    save_encrypted(v, p, key)
    assert b"jane@example.com" not in p.read_bytes()
    assert oct(p.stat().st_mode & 0o777) == "0o600"
    v2 = Vault()
    load_encrypted(v2, p, key)
    assert v2.lookup("<<EMAIL_1>>") == "jane@example.com"
    assert v2.placeholder_for("x@y.com", "EMAIL") == "<<EMAIL_2>>"


def test_stored_punctuation_is_never_masked():
    from maskguard.config import Config
    from maskguard.detectors import Engine
    v = Vault()
    v.placeholder_for(",", "ORGANIZATION")  # saved by an older version
    assert Engine(Config(), v).detect("a, b, c") == []
