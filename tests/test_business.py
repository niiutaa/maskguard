"""Business mode: money amounts are disguised on their way to Claude and turned back for the user."""
import random
import re
import sys
from decimal import Decimal
from pathlib import Path

import pytest

from maskguard.figures import MARK, Figures, _parse, company_names

from .test_inapp import SYSTEM_PY39, _kill_daemon, home, prompt, run  # noqa: F401

REPORT = """Harbor Lane Robotics
Quarterly operating report
Net revenue reached $8.42 million, $0.54 million or 6.9% above the $7.88 million plan.
Metric
Actual
Net revenue
$8.42M
Harbor Lane Robotics served 1,284 customers; HARBOR costs were €1,250,000 and 120 000 ₽.
"""


def event(home, name, **kw):
    sid = kw.pop("sid", "s1")
    _, out, _ = run(home, {"hook_event_name": name, "session_id": sid, "cwd": str(home), **kw})
    return (out or {}).get("hookSpecificOutput", {})


def seen(home, text, tool="Bash", given=None, call="c1"):
    return event(home, "PostToolUse", tool_name=tool, tool_input=given or {"command": "cat r.txt"}, tool_use_id=call,
                 tool_response={"stdout": text}).get("updatedToolOutput", {"stdout": text})["stdout"]


def before(home, tool, given, call="c1"):
    return event(home, "PreToolUse", tool_name=tool, tool_input=given, tool_use_id=call)


def shown(home, text):
    return event(home, "MessageDisplay", message_id="m", turn_id="t", index=0, final=True, delta=text).get("displayContent", text)


@pytest.fixture
def biz(home):  # noqa: F811
    _, out, _ = prompt(home, "/maskguard:business on")
    assert out["decision"] == "block" and "is on" in out["reason"]
    return home


def amounts(masked):
    return [_parse(x)[0] for x in re.findall(MARK + r"\$([\d.,]*\d)", masked)]


def leaks(real, text):
    """A number counts as a whole: a random amount such as 20.5414 may hold the digits 0.54."""
    return re.search(rf"(?<![\d.,]){re.escape(real)}(?![\d]|[.,]\d)" if real[0].isdigit() else re.escape(real), text)


def test_off_unless_turned_on(home):  # noqa: F811
    assert "$8.42 million" in seen(home, REPORT)
    _, out, _ = prompt(home, "/maskguard:business maybe")
    assert "usage" in out["reason"]


def test_a_report_keeps_its_relations_but_not_its_amounts(biz):
    m = seen(biz, REPORT)
    for real in ("8.42", "7.88", "0.54", "1,250,000", "120 000", "arbor", "HARBOR"):
        assert not leaks(real, m)
    assert "6.9%" in m and "1,284 customers" in m
    a, gap, plan, again = amounts(m)
    assert a == again and abs((a - plan) - gap) < Decimal("0.0001") and abs((a - plan) / plan - Decimal("0.0685")) < Decimal("0.0001")
    assert re.sub(r"</?u>", "", shown(biz, m)) == REPORT


def test_amounts_claude_works_out_become_real(biz):
    a, _, plan, _ = amounts(seen(biz, REPORT))
    assert shown(biz, f"{MARK}${a:.2f}M is {MARK}${a - plan:.3f}M over, **{MARK}$-{plan:.2f} million**") == (
        "<u>$8.42M</u> is <u>$0.54M</u> over, **<u>$-7.88 million</u>**")
    table = f"| Item | Amount ({MARK}$M) | Share |\n|---|---|---|\n| Revenue | {a:.2f} | 100% |\n"
    assert "| Amount ($M) |" in shown(biz, table) and "| <u>8.42</u> | 100% |" in shown(biz, table)
    assert shown(biz, f"Revenue was ${a}M.") == "Revenue was <u>$8.42M</u>."  # its mark forgotten
    assert "⚠️" in shown(biz, f"Figures in {MARK}M: 14.1 and 15.2")  # nothing to convert: say so
    assert "⚠️" not in shown(biz, "Nothing about money here: 14.1")


def test_tables_and_data_without_a_currency_sign(biz):
    for text, hidden, kept in (
        ("region,revenue,units\nN,8420000,3000\nS,7880000,2000\n", ("8420000", "7880000"), ("3000", "2000")),
        ("Income statement ($ thousands)\nItem | 2025 | 2024\nRevenue | 8,420 | 7,880\nHeadcount | 300 | 280\nOther | (120) | 95\n",
         ("8,420", "7,880", "120", "95"), ("300", "280", "2025")),
        ('{"revenue": 8420000, "users": 1200, "netIncome": 860000}', ("8420000", "860000"), ("1200",)),
        ("Region\nRevenue\nJobs\nNorth\n3.14\n500\nSouth\n2.86\n400\n", ("3.14", "2.86"), ("500", "400")),
        ("выручка 8,42 млн руб., прибыль 120 тыс. рублей, рост 12%", ("8,42 ", "120 "), ("12%",)),
        ("between $8–9 million, about five hundred thousand dollars", ("$8", "–9", "five hundred"), ()),
        ("at a 50 million valuation, CAC was 320. Loss of (1,204) thousand", ("50 ", "320", "1,204"), ()),
        ("Cost of goods sold 5,120 4,980\nUnits 300 280\nSales in 2025 of 300 units", ("5,120", "4,980"), ("300 280", "2025 of 300 units")),
        ("operating_income: 860000\nusers: 1200", ("860000",), ("1200",)),
    ):
        m = seen(biz, text)
        for x in hidden:
            assert not leaks(x, m), (text, m)
        for x in kept:
            assert x in m, (text, m)
        assert re.sub(r"</?u>|\\", "", shown(biz, m)) == text


def test_people_stay_hidden_and_salaries_too(biz):
    m = seen(biz, "Salary: $84,500. Wire $5,200 to " + "pat" + "@corp.example")
    assert not leaks("84,500", m) and "<<" + "SALARY_1" in m and "<<" + "EMAIL_1" in m and MARK + "$" in m


def test_code_is_left_alone(biz):
    code = "price = 4.99  # $4.99\ndef f(x):\n    return x * 1000\n"
    assert seen(biz, code, "Read", {"file_path": "shop.py"}) == code
    assert seen(biz, code) == code
    assert seen(biz, "A $3 billion market", "WebSearch", {"query": "market"}) == "A $3 billion market"


def test_files_get_real_amounts_or_nothing(biz):
    a, _, plan, _ = amounts(seen(biz, REPORT))
    r = before(biz, "Write", {"file_path": "r.csv", "content": f"revenue,{MARK}{a}\nplan,{plan},5\ngap,{MARK}{a - plan}\n"})
    assert r["updatedInput"]["content"] == "revenue,8.42\nplan,7.88,5\ngap,0.54\n"
    assert before(biz, "Bash", {"command": f"python3 -c 'print({a} - {plan})' 2>/dev/null"}) == {}  # only a calculation
    assert before(biz, "Bash", {"command": f"echo {a} > r.csv"})["permissionDecision"] == "deny"
    assert before(biz, "Bash", {"command": f"echo {MARK}{a} > r.csv"}, "c9")["updatedInput"]["command"] == "echo 8.42 > r.csv"
    # what such a command prints was worked out from real amounts
    assert seen(biz, "8420.5\nrows 1284\nmargin 0.412\n", call="c9").split("\n", 1)[1] == "rows 1284\nmargin 0.412\n"
    assert MARK in seen(biz, "8420000\n", given={"command": "python3 sum.py data.csv"}, call="c10")


def test_the_prompt_is_stopped_then_explained_to_claude(biz):
    _, out, _ = prompt(biz, "Is $0.86 million profit good?")
    sent = out["reason"].split("Enter):\n\n    ", 1)[1].split("\n", 1)[0]
    assert not leaks("0.86", sent) and sent.startswith(f"Is {MARK}$")
    _, out, _ = prompt(biz, sent)
    assert "decision" not in out and MARK in out["hookSpecificOutput"]["additionalContext"]


def test_a_lost_secret_number_blocks(biz):
    seen(biz, REPORT)
    _kill_daemon(biz)
    _, out, _ = prompt(biz, "hello")
    assert out["decision"] == "block" and "start a new session" in out["reason"]
    assert not leaks("8.42", seen(biz, REPORT))
    assert "off" in prompt(biz, "/maskguard:business off", sid="other")[1]["reason"]  # other sessions aren't affected


def test_turned_off_it_still_turns_amounts_back(biz):
    a = amounts(seen(biz, REPORT))[0]
    prompt(biz, "/maskguard:business off")
    assert "$8.42 million" in seen(biz, REPORT) and shown(biz, f"{MARK}${a}M") == "<u>$8.42M</u>"


def test_helper_agents_get_placeholders_not_values(home):  # noqa: F811
    m = seen(home, "mail pat" + "@corp.example")
    for tool, given in (("Agent", {"prompt": m}), ("SendMessage", {"to": "helper", "message": m})):
        assert before(home, tool, given) == {}
    assert "pat" + "@corp.example" in before(home, "Write", {"file_path": "x", "content": m})["updatedInput"]["content"]


def test_conversion_is_exact():
    rnd = random.Random(1)
    for _ in range(3000):
        f, d = Figures(), rnd.choice([0, 1, 2, 2])
        a, b = (Decimal(rnd.randint(1, 10 ** rnd.randint(2, 8))).scaleb(-d) for _ in "ab")
        s = f"{a:,}" if rnd.random() < .5 else str(a)
        x, y = f.disguise(s), f.disguise(str(b))
        assert f.real(x) == s and f.restore(MARK + x + " " + MARK + y) == f"{s} {b}"
        total = _parse(f.real(str(_parse(x)[0] + _parse(y)[0])))[0]
        assert abs(total - a - b) <= (a + b) * Decimal("0.00001")
        back = Figures.from_json(f.to_json())
        assert back.real(x) == s and back.disguise(s) == x


def test_company_names_at_the_top_of_a_report():
    for text, want in (("NORTHSTAR FIELDWORKS\nQuarterly operating report", "NORTHSTAR FIELDWORKS"),
                       ("# Acme Annual Report 2025\n", "Acme"), ("Harbor Lane — Q3 results", "Harbor Lane")):
        assert want in company_names(text), text
    for text in ("Quarterly operating report\nSummary", "Monthly sales report\nAll regions", "Meeting notes\nWe talked", "Company Confidential Report"):
        assert company_names(text) == [], text


@pytest.mark.skipif(not Path(SYSTEM_PY39).exists(), reason="no system Python")
def test_works_on_the_systems_python(home):  # noqa: F811
    _, out, _ = run(home, {"hook_event_name": "UserPromptSubmit", "session_id": "s1", "prompt": "/maskguard:business on"}, python=SYSTEM_PY39)
    assert "is on" in out["reason"] and MARK in seen(home, REPORT)


def test_differences_and_sums_come_back_exactly():
    for factor in range(1_370_001, 3_870_000, 9_973):
        f = Figures()
        f.factor = Decimal(factor) / 1_000_000
        a, b = (Decimal(f.disguise(x)) for x in ("8.42", "7.88"))
        assert (f.real(str(a - b)), f.real(str(a + b))) == ("0.54", "16.3"), factor
