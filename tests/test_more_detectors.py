"""detectors/more.py: what must be hidden, what must stay, and that the mask pad does the same."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from maskguard.config import DEFAULT_ON, Config
from maskguard.detectors import Engine, more
from maskguard.vault import Vault

ROOT = Path(__file__).resolve().parents[1]
# invented keys are put together here so that secret scanners don't report this file
SENDGRID = "SG." + "abcdefghijklmnopqrstuv." + "abcdefghijklmnopqrstuvwxyz0123456789ABCDEFG"
TELEGRAM = "123456789:" + "AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw1"
SLACK = "T00000000/B00000000/" + "abcdefghijklmnopqrstuvwx"

REPORT = ("Fictional contact\nRole\nMock record ID\nNote\nMira Solen\nRegional Lead\nNW-XX-0472\nOwns the review.\nTavin Orrel\nFinance partner\nNW-XX-0618\nPrepared it.\n")
HIDE = [  # (text, value, type)
    ("Jane Doe, jane@example.com", "Jane Doe", "PERSON"),
    ("- Robert O'Neil (+1 415 555 0134)", "Robert O'Neil", "PERSON"),
    ("From: \"Alice Cooper\" <alice@example.com>", "Alice Cooper", "PERSON"),
    ("Анна Петрова — anna@example.com", "Анна Петрова", "PERSON"),
    ("Dear Mr. John Smith,", "John Smith", "PERSON"),
    ("Hi Jane,", "Jane", "PERSON"),
    ("Привет, Анна!", "Анна", "PERSON"),
    ("передайте г-ну Петрову", "Петрову", "PERSON"),
    ("Customer: Jane Doe", "Jane Doe", "PERSON"),
    ("Client name - Robert Brown", "Robert Brown", "PERSON"),
    ("Клиент: Иванова Анна", "Иванова Анна", "PERSON"),
    ("Best regards,\nJane Doe\n", "Jane Doe", "PERSON"),
    ("С уважением,\nАнна Петрова", "Анна Петрова", "PERSON"),
    ("signed by Acme Solutions Inc.", "Acme Solutions Inc.", "ORGANIZATION"),
    ("ООО Ромашка поставляет", "Ромашка", "ORGANIZATION"),
    ("звоните 8 916 123-45-67", "8 916 123-45-67", "PHONE"),
    ("8 (495) 123-45-67", "8 (495) 123-45-67", "PHONE"),
    ("89161234567", "89161234567", "PHONE"),
    ("Phone: 020 7946 0958", "020 7946 0958", "PHONE"),
    ("Telegram: @janedoe_real", "@janedoe_real", "SOCIAL_ACCOUNT"),
    ("see linkedin.com/in/jane-doe-123", "jane-doe-123", "SOCIAL_ACCOUNT"),
    ("New York, NY 10118", "New York, NY 10118", "ADDRESS"),
    ("London SW1A 2AA", "SW1A 2AA", "ADDRESS"),
    ("GPS: 55.7558, 37.6173", "55.7558, 37.6173", "GPS_LOCATION"),
    ("Passport No: 4509 123456", "4509 123456", "PASSPORT"),
    ("Driver's license: D1234567", "D1234567", "DRIVER_LICENSE"),
    ("водительское удостоверение 77 12 345678", "77 12 345678", "DRIVER_LICENSE"),
    ("Contract No. 2024/118-A", "2024/118-A", "DOC_NUMBER"),
    ("Договор № 45-К/2024 от марта", "45-К/2024", "DOC_NUMBER"),
    ("MRN: 00482913", "00482913", "MEDICAL_ID"),
    ("полис ОМС 7700001234567890", "7700001234567890", "MEDICAL_ID"),
    ("EIN 12-3456789", "12-3456789", "TAX_ID"),
    ("VAT: DE123456789", "DE123456789", "TAX_ID"),
    ("car 1HGCM82633A004352", "1HGCM82633A004352", "VIN"),
    ("машина А123ВС777", "А123ВС777", "LICENSE_PLATE"),
    ("License plate: ABC 1234", "ABC 1234", "LICENSE_PLATE"),
    ("MAC 00:1B:44:11:3A:B7", "00:1B:44:11:3A:B7", "MAC_ADDRESS"),
    ("IMEI 490154203237518", "490154203237518", "DEVICE_ID"),
    ("IMEI 1: 490154203237518", "490154203237518", "DEVICE_ID"),
    ("SWIFT: DEUTDEFF500", "DEUTDEFF500", "BANK_CODE"),
    ("routing number 021000021", "021000021", "BANK_CODE"),
    ("Salary: $120,000 per year", "$120,000", "SALARY"),
    ("зарплата 150 000 руб. в месяц", "150 000 руб.", "SALARY"),
    ("оклад 80 тыс. руб.", "80 тыс. руб.", "SALARY"),
    ("0x742d35Cc6634C0532925a3b844Bc454e4438f44e", "0x742d35Cc6634C0532925a3b844Bc454e4438f44e", "CRYPTO_WALLET"),
    ("1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa", "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa", "CRYPTO_WALLET"),
    ("seed phrase: apple river stone cloud table green house light water paper mouse chair",
     "apple river stone cloud table green house light water paper mouse chair", "SEED_PHRASE"),
    ("Диагноз: гипертония.", "гипертония", "DIAGNOSIS"),
    ("She was diagnosed with type 2 diabetes, in May", "type 2 diabetes", "DIAGNOSIS"),
    (SENDGRID, SENDGRID, "API_KEY"),
    (f"bot {TELEGRAM}", TELEGRAM, "API_KEY"),
    (f"https://hooks.slack.com/services/{SLACK}", SLACK, "SECRET_URL"),
    ("https://x.test/file?sig=aB3dE5fG7hI9jK1l", "aB3dE5fG7hI9jK1l", "SECRET"),
    ("ssh db-01.corp.internal", "db-01.corp.internal", "HOSTNAME"),
    ("badge NW-EMP-0472 today", "NW-EMP-0472", "EMPLOYEE_ID"),
    ("табельный номер 004512", "004512", "EMPLOYEE_ID"),
    # tables: the column heading tells
    (REPORT, "Mira Solen", "PERSON"),
    (REPORT, "Tavin Orrel", "PERSON"),
    (REPORT, "NW-XX-0618", "DOC_NUMBER"),
    ("| Name | Role | Staff ID |\n|---|---|---|\n| **Mira Solen** | Regional Lead | A1042 |", "Mira Solen", "PERSON"),
    ("| Name | Role | Staff ID |\n|---|---|---|\n| **Mira Solen** | Regional Lead | A1042 |", "A1042", "EMPLOYEE_ID"),
    ("Name,Email\r\n\"Orrel, Tavin\",x\r\n", "Orrel, Tavin", "PERSON"),
    ("id;first_name;lastName\n1;Mira;van Solen-Roe\n2;Tavin;Orrel", "Tavin", "PERSON"),
    ("          Name  Department\n0  Mira Solen  Sales\n1  TAVIN ORREL  IT", "TAVIN ORREL", "PERSON"),
    ("('Employee', 'Grade')\n('Mira Solen', 4)", "Mira Solen", "PERSON"),
    ("Сотрудник\tДолжность\nИванова Анна\tБухгалтер", "Иванова Анна", "PERSON"),
    ("| Project manager | Mira Solen |", "Mira Solen", "PERSON"),
]

KEEP = [  # nothing private here
    "Hi Claude, please fix the bug", "Hi Team,", "Dear Customer,", "Здравствуйте, коллеги!", "Best regards,\nSupport",
    "Customer: string", "client = Client(timeout=30)", "Manager: Database Server",
    "v8 100 200 300", "timestamp 1700000000", "8 100 tests", "range 80 to 8080", "sha 89161234567890abcdef",
    "from t.me import bot", "https://x.com/search", "https://t.me/share", "np.array([55.7558, 37.6173])",
    "order by id", "invoice number is required", "contract 2024", "policy version 2", "Issue #12345", "PR #448",
    "1HGCM82633A004353 is not a valid VIN", "00:00:00:00:00:00", "12:30:45 and 2024-01-02", "salary field is required",
    "0x0000000000000000000000000000000000000000", "git commit 9fceb02d0ae598e95dc970b74767f19372d61af8",
    "Google LLC", "Copyright Microsoft Corporation", "diagnosis: the cache is stale", "import com.example.internal.Foo",
    "self.internal", "PA 12345", "swift build", "plate tectonics", "IP header", "phone: string", "seed phrase is missing",
    "| Name | Price |\n|---|---|\n| Blue Widget | 500 |", "Name,Price,Stock\nBlue Widget,5,12",
    "| Owner | Service |\n|---|---|\n| Platform Team | Billing |", "NAME   READY   AGE\nweb-12345   1/1   5d",
    "| Contact | Role |\n|---|---|\n| TBD | Sales Lead |", "| user_id | total |\n|---|---|\n| 100234 | 5 |",
    "Contact\nPrivacy Policy\nBlog\nGetting Started\nNews\nOpen Source", "def f(name, email):\n    Foo Bar, x",
    "Employee ID,Hired\n2024-01-02,x", "Name | Email\nNew Feature | x | y",
    'forms = ["ООО", "ПАО", "АО"]', "The quick brown Fox jumps", "Python 3.12.1 released", "Запусти тесты и исправь ошибку", "закон № 152-ФЗ",
]


def found(text: str) -> list[tuple[str, str]]:
    return [(text[s.start:s.end], s.type) for s in Engine(Config(), Vault()).detect(text)]


@pytest.mark.parametrize("text,value,kind", HIDE, ids=[f"{k}-{i}" for i, (_, _, k) in enumerate(HIDE)])
def test_hidden(text, value, kind):
    assert (value, kind) in found(text)


@pytest.mark.parametrize("text", KEEP)
def test_kept(text):
    assert found(text) == []


def test_every_detector_can_be_turned_off():
    assert set(more.DETECTOR_NAMES) <= set(DEFAULT_ON)
    text = "Customer: Jane Doe"
    cfg = Config()
    cfg.detectors["people"] = False
    assert Engine(cfg, Vault()).detect(text) == []


def test_types_are_valid_placeholder_names():
    assert all(re.fullmatch(r"[A-Z]+(?:_[A-Z]+)*", t) for _, t, *_ in more.RULES)


def test_odd_input_is_not_slow():
    seeds = [" ", "Anna ", "A", "1", "1 ", "a1.", "ab:", "Anna-", "Name,Role\nAnna Roe,x\n", "Contact\n", "Name\nAnna Roe\n", "name | ", "Regards\n", "Dear Anna ", "salary 1 ", "Acme & ",
             "seed phrase apple ", "Client" + " " * 200, "google.com/maps", "8 (916) ", "Ab Ab, "]
    for seed in seeds:
        text = (seed * 20000)[:20000]
        t = time.time()
        for fn in more.MORE_DETECTORS.values():
            list(fn(text))
        assert time.time() - t < 3, seed


def test_pad_has_the_same_rules():
    p = subprocess.run([sys.executable, str(ROOT / "tools" / "sync_pad.py"), "--check"], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr


@pytest.mark.skipif(not shutil.which("osascript"), reason="runs the pad's JavaScript with macOS osascript")
def test_pad_finds_the_same_values(tmp_path):
    html = (ROOT / "pad" / "maskpad.html").read_text("utf-8")
    code = html[html.index("// ---------- validators"):html.index("// ---------- render")]
    texts = [t for t, *_ in HIDE] + KEEP
    f = tmp_path / "pad.js"
    f.write_text(code + f"\nJSON.stringify({json.dumps(texts)}.map(t => detect(t).map(x => [t.slice(x.s, x.e), x.type])));", "utf-8")
    p = subprocess.run(["osascript", "-l", "JavaScript", str(f)], capture_output=True, text=True, encoding="utf-8")
    assert p.returncode == 0, p.stderr
    for text, pad in zip(texts, json.loads(p.stdout)):
        assert [tuple(x) for x in pad] == found(text), text


def test_background_process_restarts_after_an_update_but_never_loses_values(tmp_path):
    import os
    from maskguard import inapp

    app, home = tmp_path / "app", tmp_path / "mg"
    shutil.copytree(ROOT / "src", app, ignore=shutil.ignore_patterns("__pycache__"))
    home.mkdir()
    (home / "config.toml").write_text("[vault]\nkeychain = false\n")
    p = subprocess.Popen([sys.executable, "-m", "maskguard.inapp"], cwd=home, stderr=subprocess.DEVNULL,
                         env={**os.environ, "MASKGUARD_HOME": str(home), "PYTHONPATH": str(app)})
    try:
        time.sleep(1.5)
        os.utime(app / "maskguard" / "detectors" / "more.py", (1, 1))
        assert p.wait(timeout=40) == 0  # nothing stored: free to go
    finally:
        p.kill()

    state = inapp.State.__new__(inapp.State)
    import threading
    state.lock, state.store, s = threading.RLock(), None, inapp.Session(Config())
    state.sessions = {"a": s}
    assert state.all_saved()
    s.vault.placeholder_for("jane@example.com", "EMAIL")
    assert not state.all_saved()  # only in memory: must keep running
    state.store = object()
    assert not state.all_saved()  # not written yet
    s.saved_version = s.vault.version
    assert state.all_saved()
