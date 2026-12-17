"""skill-edition/ as it is now, before a rebuild: forgetting tools/build_skill_edition.py would ship old code."""
import json
import re
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from test_marketplace import PLUGINS, REPO, files  # noqa: E402

OUT = REPO / "skill-edition"
SKILL, PLUGIN = files(OUT / "maskguard"), files(REPO / "plugin")
OWN = {"SKILL.md", "README.md", "AI-SETUP.md", "scripts/install.py", "scripts/plugin.json", "hooks/hooks.json"}


def test_it_is_the_whole_plugin_and_up_to_date():
    assert set(SKILL) - OWN == {n for n in PLUGIN if not n.startswith("skills/")} - OWN
    for name in set(SKILL) - OWN:
        assert SKILL[name].read_bytes() == PLUGIN[name].read_bytes(), name
    for mine, src in (("scripts/install.py", "tools/skill/install.py"),
                      ("scripts/plugin.json", ".claude-plugin/plugin.json")):
        assert SKILL[mine].read_bytes() == (REPO / src).read_bytes(), mine
    pad = re.search(r'^PAD_URL = .*"(https://[^"]+)"', (REPO / "hooks/guard.py").read_text("utf-8"), re.M).group(1)
    for mine, src in (("README.md", "tools/README.skill.md"), ("AI-SETUP.md", "tools/skill/AI-SETUP.md")):
        text = SKILL[mine].read_text("utf-8")
        assert text == (REPO / src).read_text("utf-8").replace("PAD_URL", pad) and pad in text, mine
        assert (OUT / mine).read_text("utf-8") == text, mine


def test_the_plugins_hooks_are_all_there():
    mine, theirs = (json.loads(f["hooks/hooks.json"].read_text("utf-8"))["hooks"] for f in (SKILL, PLUGIN))
    assert "install.py" in mine["SessionStart"][0]["hooks"].pop()["command"]
    assert mine == theirs


def test_the_zip_is_the_folder():
    with zipfile.ZipFile(OUT / "maskguard-skill.zip") as z:
        assert {n: z.read(n) for n in z.namelist()} == {f"maskguard/{n}": p.read_bytes() for n, p in SKILL.items()}


def test_one_skill_with_fields_an_upload_accepts():
    assert [n for n in SKILL if n.endswith("SKILL.md")] == ["SKILL.md"]
    _, front, _ = SKILL["SKILL.md"].read_text("utf-8").split("---\n", 2)
    name, desc = front.strip().split("\n")
    assert name == "name: maskguard" and len(desc) < 1024 and not set("<>") & set(desc)


def test_the_guide_for_ais_names_things_that_exist():
    guide = SKILL["AI-SETUP.md"].read_text("utf-8")
    window, pad = (SKILL[n].read_text("utf-8") for n in ("src/maskguard/window.swift", "pad/maskpad.html"))
    for button in ("Turn it on", "Not now", "Always hide selected"):
        assert button in guide and f'"{button}"' in window, button
    for button in ("Copy masked text", "2 · Read reply"):
        assert button in guide and f">{button}</button>" in pad, button
    assert "Read Claude's reply" in guide and "Read Claude's reply" in pad.replace("&#39;", "'").replace("’", "'")
    for what in ("window", "status", "remove"):
        assert f"install.py {what}" in guide and f'"{what}"' in SKILL["scripts/install.py"].read_text("utf-8"), what


def test_the_marketplace_does_not_offer_it():
    assert not any("skill-edition" in p["source"] for p in PLUGINS)
