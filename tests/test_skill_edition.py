"""skill-edition/ as it is now, before a rebuild: forgetting tools/build_skill_edition.py would ship old code."""
import json
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from test_marketplace import PLUGINS, REPO, files  # noqa: E402

OUT = REPO / "skill-edition"
SKILL, PLUGIN = files(OUT / "maskguard"), files(REPO / "plugin")
OWN = {"SKILL.md", "README.md", "scripts/install.py", "scripts/plugin.json", "hooks/hooks.json"}


def test_it_is_the_whole_plugin_and_up_to_date():
    assert set(SKILL) - OWN == {n for n in PLUGIN if not n.startswith("skills/")} - OWN
    for name in set(SKILL) - OWN:
        assert SKILL[name].read_bytes() == PLUGIN[name].read_bytes(), name
    for mine, src in (("scripts/install.py", "tools/skill/install.py"), ("README.md", "tools/README.skill.md"),
                      ("scripts/plugin.json", ".claude-plugin/plugin.json")):
        assert SKILL[mine].read_bytes() == (REPO / src).read_bytes(), mine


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


def test_the_marketplace_does_not_offer_it():
    assert not any("skill-edition" in p["source"] for p in PLUGINS)
