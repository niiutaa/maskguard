"""Names and personal IDs in tables, recognised by their column heading.

In "Contact | Role | Record ID" nothing stands next to a name to give it away, only the heading does.
Reads Markdown and Word-style tables, CSV, tab- or space-aligned columns, and tables copied out with one
cell per line. The mask pad has the same logic in JavaScript (tableDetect in pad/maskpad.html) and gets the
word lists below from tools/sync_pad.py, so patterns must mean the same in both languages.
Headings are compared in lower case with "_" and camelCase turned into spaces.
"""
from __future__ import annotations

import re
from collections.abc import Iterator

PRE = r"(?:[^ ]+ ){0,2}"
# Headings over people's names.  SINGLE: one word is enough.  BARE: too general without another personal column.
SINGLE = (PRE + r"(?:(?:first|last|middle|given|family|full|legal|maiden) name|surname|(?:employee|customer|client|patient|"
          r"student|contact|manager) name|фамилия|отчество|фио|ф\. ?и\. ?о\.)")
PERSON = (PRE + r"(?:employees?|staff member|team member|colleague|worker|contractor|contact|contact person|manager|supervisor|"
          r"customer|client|patient|candidate|applicant|student|teacher|attendee|participant|assignee|owner|author|reviewer|"
          r"tenant|beneficiary|recipient|cardholder|account holder|signatory|doctor|physician|nurse|"
          r"сотрудник|работник|клиент|пациент|кандидат|студент|контакт|контактное лицо|менеджер|руководитель|"
          r"ответственный|исполнитель|получатель|владелец|представитель|врач)(?: name| full name)?")
BARE = r"(?:name|person|имя|имя и фамилия)"
OTHER = (PRE + r"(?:role|job title|position|department|dept|e-?mail|email address|phone|phone number|mobile|birth ?date|"
         r"date of birth|dob|birthday|gender|salary|hire date|start date|office|"
         r"должность|отдел|роль|телефон|почта|e-mail|дата рождения|пол|зарплата|оклад)")
# Headings over ID numbers.  ANY_ID only counts in a table that also has a column of people.
PERSON_ID = (PRE + r"(?:(?:employee|staff|worker|personnel|payroll|badge|patient|member|student|contractor|customer|client)"
             r" (?:id|no\.?|number|num|#|code|identifier)|табельный номер|таб\. ?(?:№|номер)|"
             r"(?:номер|код|id) (?:сотрудника|работника|клиента|пациента|студента))")
ANY_ID = r"(?:[^ ]+ ){0,3}(?:id|identifier|code|код|идентификатор)"
CUSTOMER = r"(?:customer|client|клиента)"
HINT = (r"name|employee|staff|member|colleague|worker|contract|contact|manager|supervisor|customer|client|patient|candidate|"
        r"applicant|student|teacher|attendee|participant|assignee|owner|author|reviewer|tenant|beneficiary|recipient|holder|"
        r"signatory|doctor|physician|nurse|person|payroll|badge|"
        r"фамил|отчеств|фио|ф\. ?и\.|имя|сотрудник|работник|клиент|пациент|кандидат|студент|контакт|менеджер|руководител|"
        r"ответственн|исполнител|получател|владел|представител|врач|табел|таб\.")
WORD = r"[A-ZА-ЯЁÀ-Þ][A-Za-zА-Яа-яЁёÀ-ɏ'’.-]*"
PARTICLE = r"(?:de|da|do|dos|del|della|di|la|le|van|von|der|den|ter|bin|ibn|al|el|оглы|кызы)"
NAME = rf"{WORD},?(?: (?:{PARTICLE} ){{0,2}}{WORD}){{0,3}}"
ID_VALUE = r"(?=.*(?:[A-Za-zА-Яа-яЁё]|\d{5}))(?=(?:.*\d){3})[A-Za-zА-Яа-яЁё0-9][A-Za-zА-Яа-яЁё0-9/_-]{2,39}"
DATE = r"(?:\d{4}[/_-]\d{1,2}|\d{1,2}[/_-]\d{1,2}[/_-]\d{2,4}|\d{1,2}[/_-][A-Za-z]{3}).*"
RULER = r"[-=+:| \t]*"  # |---|---|
NOT_PEOPLE = """account all and any anyone area bank board branch centre center client clients committee company contact corp
customer customers data department dept desk director division email employee employees engineer engineering finance general
group head human inc info internal job lead limited llc ltd manager marketing member n/a na name new no none number office
officer operations owner partner people person phone planner product project public record region regional resources role
sales senior service services software specialist staff status street support system systems tba tbd team teams technical test
title total unit unknown user users vacant vice warehouse yes
вакансия группа да департамент директор должность имя инженер итого клиент команда компания контакт менеджер нет общий отдел
поддержка руководитель служба сотрудник специалист телефон филиал""".split()

_SINGLE, _PERSON, _BARE, _OTHER = (re.compile(p) for p in (SINGLE, PERSON, BARE, OTHER))
_PERSON_ID, _ANY_ID, _CUSTOMER, _HINT = (re.compile(p) for p in (PERSON_ID, ANY_ID, CUSTOMER, HINT))
_NAME, _ID, _DATE, _RULER = (re.compile(p) for p in (NAME, ID_VALUE, DATE, RULER))
_NOT = set(NOT_PEOPLE)
KINDS = ["|", "\t", ";", ",", "gap"]
TRIM = " \t\r\"'*`"
MAX_LINE, MAX_HEAD, MAX_COLS = 2000, 40, 12

Cell = tuple[int, int]


def _trim(t: str, s: int, e: int, chars: str = TRIM) -> Cell:
    while s < e and t[s] in chars:
        s += 1
    while e > s and t[e - 1] in chars:
        e -= 1
    return s, e


def _cells(t: str, s: int, e: int, kind: str) -> list[Cell]:
    """The cells of the line t[s:e], as positions."""
    if kind == "gap":
        s, e = _trim(t, s, e, " \t\r")
        cuts = [(m.start() + s, m.end() + s) for m in re.finditer(r" {2,}|\t+", t[s:e])]
    else:
        if kind == ",":  # rows printed by Python: ('Jane Doe', 'Lead')
            s, e = _trim(t, s, e, " \t\r()[]")
        elif kind == "|":
            s, e = _trim(t, s, e, " \t\r")
            s, e = s + (s < e and t[s] == "|"), e - (e - s > 1 and t[e - 1] == "|")
        cuts, quoted = [], False
        for i in range(s, e):
            if t[i] == '"' and kind in ",;":
                quoted = not quoted
            elif t[i] == kind and not quoted:
                cuts.append((i, i + 1))
    out = []
    for a, b in [*cuts, (e, e)]:
        out.append(_trim(t, s, a))
        s = b
    return out


def _head(v: str) -> str:
    v = re.sub(r"([a-zа-яё])([A-ZА-ЯЁ])", r"\1 \2", v)
    return re.sub(r"[ _\t ]+", " ", v).strip(" :").lower()


def _is_name(v: str, single: bool) -> bool:
    v = re.sub(r"[ \t ]+", " ", v)
    words = v.lower().replace(",", "").split(" ")
    return (len(v) <= 60 and len(words) >= (1 if single else 2) and bool(_NAME.fullmatch(v))
            and not any(w.strip(".") in _NOT for w in words) and bool(re.search("[A-Za-zА-Яа-яЁёÀ-ɏ]{2}", v)))


def _is_id(v: str) -> bool:
    return bool(_ID.fullmatch(v)) and not _DATE.fullmatch(v)


def _columns(heads: list[str]) -> dict[int, str]:
    """Column number → "single" or "name" (people), or the type of an ID column."""
    cols = {}
    for i, h in enumerate(heads):
        if _PERSON_ID.fullmatch(h):
            cols[i] = "DOC_NUMBER" if _CUSTOMER.search(h) else "EMPLOYEE_ID"
        elif _SINGLE.fullmatch(h):
            cols[i] = "single"
        elif _PERSON.fullmatch(h) or (_BARE.fullmatch(h) and any(_OTHER.fullmatch(x) or _PERSON_ID.fullmatch(x) for x in heads)):
            cols[i] = "name"
    if any(c in ("single", "name") for c in cols.values()):
        for i, h in enumerate(heads):
            if i not in cols and _ANY_ID.fullmatch(h):
                cols[i] = "DOC_NUMBER"
    return cols


def _hit(v: str, col: str) -> str | None:
    if col in ("single", "name"):
        return "PERSON" if _is_name(v, col == "single") else None
    return col if _is_id(v) else None


def find(t: str) -> Iterator[tuple[int, int, str]]:
    if not _HINT.search(t.lower()):
        return
    lines, p = [], 0
    for part in t.split("\n"):
        lines.append((p, p + len(part)))
        p += len(part) + 1
    yield from _rows(t, lines)
    yield from _one_cell_per_line(t, [c for c in (_trim(t, s, e, " \t\r") for s, e in lines) if c[0] < c[1]])


def _rows(t: str, lines: list[Cell]) -> Iterator[tuple[int, int, str]]:
    i = 0
    while i < len(lines):
        s, e = lines[i]
        i += 1
        if e - s > MAX_LINE or not _HINT.search(t[s:e].lower()):
            continue
        for kind in KINDS:
            head = _cells(t, s, e, kind)
            if len(head) < 2:
                continue
            heads = [_head(t[a:b]) for a, b in head]
            # a row of its own: | Manager | Jane Doe |
            if len(head) == 2 and kind != "," and (_SINGLE.fullmatch(heads[0]) or _PERSON.fullmatch(heads[0])):
                a, b = head[1]
                if _is_name(t[a:b], False):
                    yield a, b, "PERSON"
                    break
            cols = _columns(heads) if all(b - a <= MAX_HEAD for a, b in head) else {}
            if not cols:
                continue
            j, blank = i, 0
            while j < len(lines):
                a, b = lines[j]
                if b - a > MAX_LINE:
                    break
                if _RULER.fullmatch(t[a:b].strip("\r")):
                    blank = 0 if t[a:b].strip() else blank + 1
                    if blank > 1:
                        break
                    j += 1
                    continue
                blank, row = 0, _cells(t, a, b, kind)
                shift = int(len(row) == len(head) + 1 and t[row[0][0]:row[0][1]].isdigit())  # pandas numbers its rows
                if len(row) - shift != len(head):
                    break
                for c, col in cols.items():
                    a, b = row[c + shift]
                    type_ = _hit(t[a:b], col)
                    if type_:
                        yield a, b, type_
                j += 1
            i = j
            break


def _one_cell_per_line(t: str, cells: list[Cell]) -> Iterator[tuple[int, int, str]]:
    """Word tables saved as text: the headings, then every cell, each on its own line."""
    val = lambda k: t[cells[k][0]:cells[k][1]]  # noqa: E731
    for i, (s, e) in enumerate(cells):
        if e - s > MAX_HEAD or not _HINT.search(t[s:e].lower()):
            continue
        for n in range(2, MAX_COLS + 1):
            if i + n >= len(cells):
                break
            # the headings may start before this one; what stands before the table doesn't match a heading
            first = i
            while first > 0 and i - first < n - 1 and cells[first - 1][1] - cells[first - 1][0] <= MAX_HEAD:
                first -= 1
            around = [_head(val(k)) if cells[k][1] - cells[k][0] <= MAX_HEAD else "" for k in range(first, i + n)]
            cols = _columns(around)
            col = cols.get(i - first)
            if col not in ("single", "name") or not _is_name(val(i + n), col == "single"):
                continue
            if not any(_OTHER.fullmatch(h) or _PERSON_ID.fullmatch(h) or _ANY_ID.fullmatch(h) for h in around):
                continue
            k = 1
            while i + (k + 1) * n < len(cells) and _is_name(val(i + (k + 1) * n), col == "single"):
                k += 1
            ids = {first + c: ty for c, ty in cols.items() if ty not in ("single", "name") and _is_id(val(first + c + n))}
            if k < 2 and not ids:
                continue
            for r in range(1, k + 1):
                yield *cells[i + r * n], "PERSON"
                for c, type_ in ids.items():
                    if c + r * n < len(cells) and _is_id(val(c + r * n)):
                        yield *cells[c + r * n], type_
            break
