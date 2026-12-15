"""File masking: masked copies, restoring, the right-click actions, and files in Claude Code hooks."""
import json
import os
import plistlib
import shutil
import signal
import socket
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "src"))
EMAIL, CARD = "jane.doe@example.com", "4111 1111 1111 1111"
TEXT = f"Заказ для клиента\nEmail: {EMAIL}\nCard {CARD}\n"
mac = pytest.mark.skipif(sys.platform != "darwin", reason="uses macOS's own document readers")
W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
S = ('xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
     'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"')


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    home = tmp_path_factory.mktemp("mg")
    (home / "config.toml").write_text("copy_masked_prompt = false\n[vault]\nkeychain = false\n")
    e = {k: v for k, v in os.environ.items() if not k.startswith("ANTHROPIC_")}
    e.update(MASKGUARD_HOME=str(home), PYTHONPATH=str(REPO / "src"), MASKGUARD_NO_UI="1",
             MASKGUARD_SERVICES_DIR=str(home / "Services"),
             MASKGUARD_APPS_DIR=str(home / "Apps"))
    yield e
    from maskguard import inapp
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as c:
            c.settimeout(2)
            c.connect(str(inapp.socket_path(home)))
            c.sendall(b'{"op":"ping"}\n')
            os.kill(json.loads(c.recv(4096))["pid"], signal.SIGTERM)
    except (OSError, ValueError, KeyError):
        pass


def menu(env, *args, stdin=""):
    r = subprocess.run([sys.executable, "-m", "maskguard.menu", *map(str, args)], env=env, input=stdin.encode(),
                       capture_output=True, timeout=120)
    return r.returncode, r.stdout.decode()


def hook(env, **payload):
    r = subprocess.run([sys.executable, str(REPO / "hooks/guard.py")], env=env, input=json.dumps(payload),
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout) if r.stdout.strip() else None


def docx(path, body, **extra):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", f"<w:document {W}><w:body>{body}</w:body></w:document>")
        z.writestr("docProps/core.xml", "<x>Secret Author</x>")
        for k, v in extra.items():
            z.writestr(k.replace("__", "/"), v)


def para(*runs):
    return "<w:p>" + "".join(f"<w:r><w:t>{r}</w:t></w:r>" for r in runs) + "</w:p>"


# --- text -----------------------------------------------------------------------------
def test_text_round_trip_and_chat_numbering(env):
    code, masked = menu(env, "mask-text", stdin=TEXT)
    assert code == 0 and EMAIL not in masked and "4111" not in masked
    assert "<<EMAIL_1001>>" in masked and "Заказ" in masked
    assert menu(env, "mask-text", stdin=masked)[1] == masked  # masking twice changes nothing
    assert menu(env, "reveal-text", stdin=masked)[1] == TEXT


def test_clipboard_app_masks_or_reveals(env):
    masked = menu(env, "clipboard", stdin=TEXT)[1]
    assert EMAIL not in masked and "<<EMAIL_1001>>" in masked
    assert menu(env, "clipboard", stdin=masked)[1] == TEXT
    assert menu(env, "clipboard", stdin="nothing private") == (0, "")


def test_failure_returns_no_text(env, tmp_path):
    bad = {**env, "MASKGUARD_HOME": str(tmp_path / "file")}
    (tmp_path / "file").write_text("not a folder")
    assert menu(bad, "mask-text", stdin=TEXT) == (1, "")


# --- files ----------------------------------------------------------------------------
@pytest.mark.parametrize("enc", ["utf-8", "utf-16", "cp1251"])
def test_text_file_round_trip(env, tmp_path, enc):
    f = tmp_path / "order.csv"
    f.write_bytes(TEXT.encode(enc))
    assert menu(env, "mask-file", f)[0] == 0
    m = tmp_path / "order (masked).csv"
    assert EMAIL not in m.read_bytes().decode(enc) and "<<EMAIL_" in m.read_bytes().decode(enc)
    assert f.read_bytes() == TEXT.encode(enc)  # the original is untouched
    assert menu(env, "restore-file", m)[0] == 0
    assert (tmp_path / "order (restored).csv").read_bytes().decode(enc) == TEXT


def test_word_text_tables_headers_and_split_values(env, tmp_path):
    row = f"<w:tbl><w:tr><w:tc>{para('Card')}</w:tc><w:tc>{para('4111 1111', ' 1111 1111')}</w:tc></w:tr></w:tbl>"
    docx(
        tmp_path / "a.docx", para("Mail jane.", "doe@example", ".com now") + row
        + "<w:p><w:del><w:r><w:delText>old@example.com</w:delText></w:r></w:del></w:p>",
        **{"word/header1.xml": f"<w:hdr {W}>{para('boss@example.org')}</w:hdr>", "word/media/i.png": "x"})
    code, out = menu(env, "mask-file", tmp_path / "a.docx")
    text = (tmp_path / "a (masked).txt").read_text()
    assert code == 0 and "1 picture was left out" in out
    for v in (EMAIL, "4111", "boss@", "old@", "Secret Author"):
        assert v not in text
    assert "Mail <<EMAIL_" in text and "Card | <<CREDIT_CARD_" in text


def test_word_restore_handles_split_placeholders(env, tmp_path):
    _, masked = menu(env, "mask-text", stdin="write to r&d@example.com or " + EMAIL)
    ph = masked.split(" or ")[1].replace("<", "&lt;").replace(">", "&gt;")
    docx(tmp_path / "b.docx", para("To " + ph[:10], ph[10:] + " ok") + para(ph))
    assert menu(env, "restore-file", tmp_path / "b.docx")[0] == 0
    from maskguard import filemask as fm
    with zipfile.ZipFile(tmp_path / "b (restored).docx") as z:
        assert z.testzip() is None
        assert fm._docx(z) == f"To {EMAIL} ok\n{EMAIL}"


def test_excel_keeps_labels_next_to_values(env, tmp_path):
    with zipfile.ZipFile(tmp_path / "c.xlsx", "w") as z:
        z.writestr("xl/workbook.xml", f'<workbook {S}><sheets><sheet name="Клиенты" r:id="r1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<Relationships><Relationship Id="r1" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/sharedStrings.xml", f"<sst {S}><si><t>ИНН</t></si><si><t>Card</t></si></sst>")
        z.writestr("xl/worksheets/sheet1.xml", f"""<worksheet {S}><sheetData>
            <row><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>
            <row><c r="A2"><v>7707083893</v></c><c r="B2"><v>4.111111111111111E15</v></c></row>
            </sheetData></worksheet>""")
    assert menu(env, "mask-file", tmp_path / "c.xlsx")[0] == 0
    text = (tmp_path / "c (masked).txt").read_text()
    assert "Клиенты" in text and "7707083893" not in text and "4111" not in text


@pytest.mark.parametrize("name,data", [("x.docx", b"not a zip"), ("p.png", b"\x89PNG"), ("z.bin", b"\0\1\2"),
                                       ("f.pdf", b"broken")])
def test_unreadable_files_make_no_copy(env, tmp_path, name, data):
    (tmp_path / name).write_bytes(data)
    code, out = menu(env, "mask-file", tmp_path / name)
    assert code == 1 and "No copy was made" in out
    assert [p.name for p in tmp_path.iterdir()] == [name]


@pytest.fixture(scope="module")
def pdf(tmp_path_factory):
    d = tmp_path_factory.mktemp("pdf")
    (d / "s.txt").write_text(f"Invoice\nEmail: {EMAIL}\nCard {CARD}\n")
    if sys.platform == "darwin":
        (d / "s.pdf").write_bytes(subprocess.run(["cupsfilter", str(d / "s.txt")], capture_output=True).stdout)
    return d / "s.pdf"


@mac
def test_pdf_and_rtf(env, pdf, tmp_path):
    shutil.copy(pdf, tmp_path / "s.pdf")
    subprocess.run(["textutil", "-convert", "rtf", "-output", str(tmp_path / "t.rtf"), str(pdf.with_suffix(".txt"))],
                   check=True)
    assert menu(env, "mask-file", tmp_path / "s.pdf", tmp_path / "t.rtf")[0] == 0
    for n in ("s", "t"):
        text = (tmp_path / f"{n} (masked).txt").read_text()
        assert "Invoice" in text and "<<EMAIL_" in text and EMAIL not in text and "4111" not in text


# --- Claude Code hooks ------------------------------------------------------------------
def prompt(env, cwd, text):
    return hook(env, hook_event_name="UserPromptSubmit", session_id="code", cwd=str(cwd), prompt=text)


def test_attached_file_with_private_data_is_detached(env, tmp_path):
    (tmp_path / "n.txt").write_text(TEXT)
    (tmp_path / "my file.txt").write_text(TEXT)
    (tmp_path / "ok.txt").write_text("nothing here")
    out = prompt(env, tmp_path, 'Sum up @n.txt, @"my file.txt" and @ok.txt')
    assert out["decision"] == "block"
    assert 'Sum up n.txt, "my file.txt" and @ok.txt' in out["reason"] and EMAIL not in out["reason"]
    assert prompt(env, tmp_path, "Sum up n.txt") is None
    assert prompt(env, tmp_path, "Sum up @ok.txt with @someone") is None


@mac
def test_read_of_a_pdf_is_redirected_to_masked_text(env, pdf):
    out = hook(env, hook_event_name="PreToolUse", session_id="code", cwd=str(pdf.parent), tool_name="Read",
               tool_input={"file_path": str(pdf), "pages": "1"})["hookSpecificOutput"]["updatedInput"]
    text = Path(out["file_path"]).read_text()
    assert "pages" not in out and "<<EMAIL_1>>" in text and EMAIL not in text
    assert Path(out["file_path"]).stat().st_mode & 0o77 == 0
    hook(env, hook_event_name="SessionEnd", session_id="code")
    assert not Path(out["file_path"]).exists()


def test_read_of_an_unreadable_document_is_denied(env, tmp_path):
    (tmp_path / "scan.pdf").write_bytes(b"broken")
    out = hook(env, hook_event_name="PreToolUse", session_id="code", cwd=str(tmp_path), tool_name="Read",
               tool_input={"file_path": str(tmp_path / "scan.pdf")})
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_mask_file_command(env, tmp_path):
    (tmp_path / "my n.txt").write_text(TEXT)
    out = prompt(env, tmp_path, '/maskguard:mask-file "my n.txt"')
    assert out["decision"] == "block" and "(masked).txt" in out["reason"]
    assert "<<EMAIL_1001>>" in (tmp_path / "my n (masked).txt").read_text()


# --- installing --------------------------------------------------------------------------
def test_install_menu_copies_the_program_and_makes_four_actions(env):
    if sys.platform != "darwin":
        pytest.skip("macOS only")
    home = Path(env["MASKGUARD_HOME"])
    subprocess.run([sys.executable, "-m", "maskguard.helper", "install-menu"], env=env, check=True, capture_output=True)
    assert (home / "app/hooks/guard.py").exists() and (home / "app/src/maskguard/menu.py").exists()
    assert (home / "Apps/maskguard.app/Contents/Info.plist").exists()
    made = sorted((home / "Services").iterdir())
    assert len(made) == 4
    for w in made:
        doc = plistlib.loads((w / "Contents/document.wflow").read_bytes())
        cmd = doc["actions"][0]["action"]["ActionParameters"]["COMMAND_STRING"]
        assert str(home / "app") in cmd and str(REPO / "src") not in cmd


@mac
def test_the_real_quick_action_masks_text(env, tmp_path):
    home = Path(env["MASKGUARD_HOME"])
    subprocess.run([sys.executable, "-m", "maskguard.helper", "install-menu"], env=env, check=True, capture_output=True)
    r = subprocess.run(["automator", "-i", "-", str(home / "Services/Mask with maskguard.workflow")], env=env,
                       input=TEXT.encode(), capture_output=True, timeout=120)
    out = r.stdout.decode()
    assert "EMAIL_1001" in out and EMAIL not in out, (out, r.stderr.decode())
