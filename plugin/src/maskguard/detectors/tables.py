"""Private values recognised by the name of their field or column: {"ssn": …}, DB_PASS=…, <dob>…</dob>, CSV, tables.

In "Contact | Role | Record ID" nothing stands next to a name to give it away, only the heading does.
Reads Markdown and Word-style tables, CSV, tab- or space-aligned columns, and tables copied out with one
cell per line. The mask pad has the same logic in JavaScript (tableDetect in pad/maskpad.html) and gets the
word lists below from tools/sync_pad.py, so patterns must mean the same in both languages.
Headings are compared in lower case with "_" and camelCase turned into spaces.
"""
from __future__ import annotations

import re
from collections.abc import Iterator

from .more import CHECKS, NOT_PEOPLE, NOT_WORDS
from .patterns import NOT_LOGIN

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
# Other private fields: (TYPE, the last words of the field name, check).  First match wins.
FIELDS = [
    ("CREDIT_CARD", r"card|card (?:number|no|num|#)|cardnumber|cc|cc (?:number|num)|pan|(?:номер )?карты", "f_card"),
    ("CARD_CVV", r"cvv2?|cvc2?|csc|cvn|card code|security code", "f_cvv"),
    ("CARD_EXPIRY", r"exp|expiry|expiration|(?:expiry|expiration|exp) date|valid (?:thru|until)|срок действия", "f_expiry"),
    ("DATE_OF_BIRTH", r"dob|birth ?date|birthday|date of birth|born|дата рождения|д\. ?р\.", "f_date"),
    ("SSN", r"ssn|social security(?: (?:number|no))?", "f_id9"),
    ("NATIONAL_ID", r"national id(?: (?:number|no))?|nino|national insurance(?: number)?|aadhaar|cpf|снилс|snils|иин|personal (?:id|code)|id card(?: number)?|identity (?:number|card)", "f_id"),
    ("PASSPORT", r"passport|passport (?:number|no|num|id|#)|паспорт|(?:номер|серия) паспорта|паспортные данные", "f_id"),
    ("DRIVER_LICENSE", r"driver'?s? licen[cs]e(?: (?:number|no))?|driving licen[cs]e(?: (?:number|no))?|dl number|водительское удостоверение", "f_id"),
    ("TAX_ID", r"inn|инн|kpp|кпп|ein|tin|itin|tax id|taxpayer id|tax (?:number|no)|vat|vat (?:number|id|no)", "f_id"),
    ("REG_NUMBER", r"ogrn|огрн|огрнип|ogrnip|окпо", "f_id"),
    ("IBAN", r"iban", "f_id"),
    ("BANK_CODE", r"swift|swift code|bic|swift bic|routing|routing (?:number|no)|aba|sort code|bik|бик", "f_id"),
    ("ACCOUNT_NUMBER", r"account|account (?:number|no|num|#)|acct|acct (?:number|no|num)|bank account|(?:номер )?сч[её]та?|расч[её]тный сч[её]т|р/с|к/с", "f_acct"),
    ("PHONE", r"phone|phone (?:number|no|num)|telephone|tel|mobile|mobile (?:number|phone)|cell|cell phone|fax|whatsapp|contact number|телефон|номер телефона|тел|моб", "f_phone"),
    ("PASSWORD", r"password|passwd|pwd|pass|passphrase|passcode|пароль|pin|pin code|пин|пин код", "f_secret"),
    ("SECRET", r"secret|secret key|client secret|api key|apikey|access key|private key|token|access token|auth token|refresh token|session id|session token|секрет|токен|ключ|licen[cs]e key|encryption key", "f_token"),
    ("USERNAME", r"username|user name|user login|login|login name|логин|имя пользователя", "f_user"),
    ("MEDICAL_ID", r"mrn|medical record(?: (?:number|no|id))?|insurance (?:number|id|no)|health insurance(?: (?:number|id))?|номер полиса|полис", "f_id"),
    ("DIAGNOSIS", r"diagnosis|diagnoses|(?:medical|health) condition|allergies|medications?|medical history|диагноз|аллергии|лекарства", "f_text"),
    ("BLOOD_TYPE", r"blood (?:type|group)|группа крови", "f_blood"),
    ("SALARY", r"salary|wages?|base pay|annual income|income|bonus|compensation|net pay|gross pay|hourly rate|зарплата|оклад|доход|премия", "f_money"),
    ("ADDRESS", r"address|address line ?\d?|street|street address|home address|адрес|улица|адрес (?:регистрации|проживания|доставки)", "f_addr"),
    ("ADDRESS", r"zip|zip ?code|postcode|post code|postal code|индекс", "f_zip"),
    ("GPS_LOCATION", r"lat|latitude|lng|lon|long|longitude|широта|долгота|coordinates|координаты", "f_geo"),
    ("LICENSE_PLATE", r"licen[cs]e plate|plate|plate number|number plate|госномер|гос номер", "f_plate"),
    ("VIN", r"vin|vin (?:number|code)", "f_vin"),
    ("ORGANIZATION", r"company|company name|employer|employer name|organi[sz]ation name|компания|работодатель|название компании", "f_org"),
]
WEAK = {"f_secret", "f_token", "f_user", "f_text", "f_org"}  # checks that almost any word passes
COMPANION = r"#|id|no|name|user|e-?mail|site|website|url|service|host|server|account|date|имя|сайт|сервис|№"
NEAR = r"e-?mail|phone|birth|dob|address|salary|surname|gender|ssn|passport|position|job_?title|department|почта|телефон|рожден|адрес|должност"
HINT = (r"name|employee|staff|member|colleague|worker|contract|contact|manager|supervisor|customer|client|patient|candidate|"
        r"applicant|student|teacher|attendee|participant|assignee|owner|author|reviewer|tenant|beneficiary|recipient|holder|"
        r"signatory|doctor|physician|nurse|person|payroll|badge|"
        r"фамил|отчеств|фио|ф\. ?и\.|имя|сотрудник|работник|клиент|пациент|кандидат|студент|контакт|менеджер|руководител|"
        r"ответственн|исполнител|получател|владел|представител|врач|табел|таб\.|"
        r"card|cc|pan|cv[vcn]|csc|code|exp|valid|dob|birth|born|ssn|social|national|nino|aadhaar|cpf|snils|id|passport|licen|"
        r"inn|kpp|ein|tin|tax|vat|ogrn|iban|swift|bic|routing|aba|bik|acc|phone|tel|mobile|cell|fax|whatsapp|pass|pwd|pin|"
        r"secret|key|token|session|login|mrn|medic|insur|diagnos|condition|allerg|blood|salary|wage|pay|income|bonus|"
        r"compens|rate|address|street|zip|post|lat|lng|lon|coord|plate|vin|company|employer|organi|"
        r"карт|срок|рожд|р\.|снилс|иин|паспорт|удостов|инн|кпп|огрн|окпо|бик|сч[её]т|/с|тел|моб|парол|пин|секрет|токен|ключ|"
        r"логин|полис|диагноз|лекарств|кров|зарплат|оклад|доход|преми|адрес|улиц|индекс|широт|долгот|координат|номер|компани|работодат")
WORD = r"[A-ZА-ЯЁÀ-Þ][A-Za-zА-Яа-яЁёÀ-ɏ'’.-]*"
PARTICLE = r"(?:de|da|do|dos|del|della|di|la|le|van|von|der|den|ter|bin|ibn|al|el|оглы|кызы)"
NAME = rf"{WORD},?(?: (?:{PARTICLE} ){{0,2}}{WORD}){{0,3}}"
ID_VALUE = r"(?=.*(?:[A-Za-zА-Яа-яЁё]|\d{5}))(?=(?:.*\d){3})[A-Za-zА-Яа-яЁё0-9][A-Za-zА-Яа-яЁё0-9/_-]{2,39}"
DATE = r"(?:\d{4}[/_-]\d{1,2}|\d{1,2}[/_-]\d{1,2}[/_-]\d{2,4}|\d{1,2}[/_-][A-Za-z]{3}).*"
RULER = r"[-=+:| \t]*"  # |---|---|

_FIELDS = [(ty, re.compile(p), check) for ty, p, check in FIELDS]
_ANY_FIELD = re.compile("(?:^| )(?:" + "|".join(p for _ty, p, _c in FIELDS) + ")$")
_NEAR, _COMPANION = re.compile(NEAR), re.compile(COMPANION)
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


_F_DATE = re.compile(r"\d{1,2}[./-]\d{1,2}[./-]\d{2,4}|\d{4}[./-]\d{1,2}[./-]\d{1,2}(?:T.*)?|\d{1,2}(?:st|nd|rd|th)? [a-zа-я]{3,9}\.?,? \d{4}(?: г\.)?|[a-z]{3,9}\.? \d{1,2}(?:st|nd|rd|th)?,? \d{4}", re.I)
_F_LETTER, _F_WORD = "[A-Za-zА-Яа-яЁёÀ-ɏ]", re.compile("[A-Za-zА-Яа-яЁё_][A-Za-zА-Яа-яЁё0-9_]*(?:\\.[A-Za-z_]+)*")
NOT_VALUES = """admin administrator root user users username login test guest postgres ubuntu git bool boolean string str int integer
float number text varchar char any object bytes array list dict map undefined null none nil true false yes no n/a na tbd unknown
optional required redacted hidden secret password token key changeme example default empty self this new id uuid date email
name field value input output type""".split()
_F_NOT = set(NOT_VALUES)


def _n(v: str) -> int:
    return len(re.sub("[^0-9]", "", v))


def _plain(v: str, kind: str) -> bool:
    """A value, not a word about it ("string", "Enter your password") or code."""
    if v.lower() in _F_NOT or re.search(r"^[$%{<&*.]|^(?:self|this)\.|[{}<>]|\$\(|\(\)|^[^A-Za-zА-Яа-яЁё0-9]+$", v):
        return False
    if kind == "quoted":
        return not any(w in CRED_WORDS for w in re.split(r"[^a-zа-яё]+", v.lower()))
    if " " in v or re.search(r"[()\[\]]", v):
        return False
    return (kind != "code" or not _F_WORD.fullmatch(v)) and (kind != "flag" or bool(re.search("[^A-Za-z]", v)))


CRED_WORDS = """password passwords passwort enter your must required invalid incorrect wrong forgot reset confirm change
characters пароль пароля введите неверный username login token secret""".split()
FIELD_CHECKS = {  # v: the value, kind: "quoted", "cell" (in a table), "text" (key: value) or "code" (key = value)
    "f_card": lambda v, k: bool(re.fullmatch(r"\d[\d -]{11,22}\d", v)) and 13 <= _n(v) <= 19,
    "f_cvv": lambda v, k: bool(re.fullmatch(r"\d{3,4}", v)),
    "f_expiry": lambda v, k: bool(re.fullmatch(r"\d{1,2} ?[/-] ?(?:\d{4}|\d{2})", v)),
    "f_date": lambda v, k: bool(_F_DATE.fullmatch(v)),
    "f_id9": lambda v, k: bool(re.fullmatch(r"\d{3}[ -]?\d{2}[ -]?\d{4}", v)),
    "f_id": lambda v, k: bool(re.fullmatch(r"[A-Za-zА-Яа-я0-9][A-Za-zА-Яа-я0-9 №/-]{3,38}[A-Za-z0-9]", v)) and (_n(v) >= 4 or bool(re.fullmatch("[A-Z]{6}[A-Z0-9]{2,5}", v)))
    and not _F_DATE.fullmatch(v) and len(v.split(" ")) <= 8 and not re.search("[a-zа-я]{4}", v),
    "f_acct": lambda v, k: bool(re.fullmatch(r"[A-Z]{0,4}[\d -]{5,34}\d", v)) and _n(v) >= 6 and not _F_DATE.fullmatch(v),
    "f_phone": lambda v, k: bool(re.fullmatch(r"\+?[\d(][\d ().-]{5,20}\d(?: ?(?:x|ext\.?|доб\.?) ?\d{1,5})?", v)) and 7 <= _n(v) <= 20 and not _F_DATE.fullmatch(v),
    "f_secret": lambda v, k: 4 <= len(v) <= 200 and _plain(v, k) and (k in ("quoted", "cell") or not v.isdigit() or len(v) <= 8),
    "f_token": lambda v, k: 8 <= len(v) <= 4000 and " " not in v and _plain(v, k) and _n(v) >= 2 and bool(re.search(_F_LETTER, v)),
    "f_user": lambda v, k: 3 <= len(v) <= 64 and " " not in v and _plain(v, k) and not re.search(r"^[\d.:/-]+$|/|^[0-9a-f]{8}-[0-9a-f]{4}-", v),
    "f_text": lambda v, k: k in ("quoted", "cell") and 3 <= len(v) <= 120 and _plain(v, "quoted") and bool(re.match(_F_LETTER, v)) and not re.search(r"[=;&|()]", v),
    "f_blood": lambda v, k: bool(re.fullmatch(r"(?:AB|A|B|O|0|[IV1-4]{1,3}) ?(?:\([0ABO]+\) ?)?(?:Rh)?[+−-]", v)),
    "f_money": lambda v, k: bool(re.fullmatch(r"[$€£₽¥]? ?\d[\d ,.'’]{1,14}\d ?(?:k|тыс\.?|млн\.?)?(?: ?(?:[$€£₽¥]|[A-Za-z]{3}|руб\.?|р\.))?", v)) and _n(v) >= 3 and not _F_DATE.fullmatch(v),
    "f_addr": lambda v, k: 5 <= len(v) <= 160 and CHECKS["addr"](v) and " " in v and len(re.findall(r"\d", v)) <= 14 and not re.search("[{}<>;]", v),
    "f_zip": lambda v, k: bool(re.fullmatch(r"[A-Z]{0,2}\d[A-Z0-9 -]{1,8}", v)) and _n(v) >= (5 if v.isdigit() else 2),
    "f_geo": lambda v, k: bool(re.fullmatch(r"-?\d{1,3}\.\d{4,}(?:, ?-?\d{1,3}\.\d{4,})?", v)),
    "f_plate": lambda v, k: bool(re.fullmatch(r"[A-ZА-Я0-9][A-ZА-Я0-9 -]{3,9}[A-ZА-Я0-9]", v)) and _n(v) >= 2 and bool(re.search(_F_LETTER, v)),
    "f_vin": lambda v, k: bool(re.fullmatch("[A-HJ-NPR-Z0-9]{17}", v)),
    "f_org": lambda v, k: 2 <= len(v) <= 80 and bool(re.fullmatch(r"[«\"“]?[A-ZА-ЯЁÀ-Þ0-9][A-Za-zА-Яа-яЁёÀ-ɏ0-9&.,'’ -]*[»\"”]?", v)) and len(v.split(" ")) <= (6 if k != "text" else 4)
    and k != "code" and CHECKS["org"](v) and v.lower() not in _F_NOT and (k != "text" or " " in v) and not any(w in _NOT or w in NOT_WORDS for w in v.lower().split()[:1]),
}


def _field(name: str) -> tuple[str, str] | None:
    """What a field name such as "customer phone" or "db password" promises: (TYPE, check)."""
    words = name.split(" ")
    if len(words) > 5 or not _ANY_FIELD.search(name):
        return None
    tails = [" ".join(words[-n:]) for n in range(min(4, len(words)), 0, -1)]
    return next(((ty, check) for tail in tails for ty, rx, check in _FIELDS if rx.fullmatch(tail)), None)


def _columns(heads: list[str]) -> dict[int, str]:
    """Column number → "single" or "name" (people), an ID type, or "TYPE/check" of a private field."""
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
    fields = {i: f for i, h in enumerate(heads) if i not in cols and h != "pass" and (f := _field(h))}
    if len(fields) + len(cols) < 2 and not any(_COMPANION.fullmatch(h) or _OTHER.fullmatch(h) for h in heads):
        fields = {i: f for i, f in fields.items() if f[1] not in WEAK}  # "pass" may be a word of a list
    return {**cols, **{i: "/".join(f) for i, f in fields.items()}}


def _hit(v: str, col: str) -> str | None:
    if col in ("single", "name"):
        return "PERSON" if _is_name(v, col == "single") else None
    if "/" in col:
        type_, check = col.split("/")
        return type_ if v and FIELD_CHECKS[check](v, "cell") else None
    return col if _is_id(v) else None


def find(t: str) -> Iterator[tuple[int, int, str]]:
    if not _HINT.search(t.lower()):
        return
    for s, e, type_ in _find(t):
        if not t.startswith("<<", s):
            yield s, e, type_


def _find(t: str) -> Iterator[tuple[int, int, str]]:
    yield from _named_values(t)
    lines, p = [], 0
    for part in t.split("\n"):
        lines.append((p, p + len(part)))
        p += len(part) + 1
    yield from _rows(t, lines)
    yield from _one_cell_per_line(t, [c for c in (_trim(t, s, e, " \t\r") for s, e in lines) if c[0] < c[1]])


SEP = re.compile(r"([\"'`]?)[ \t]{0,8}(?:=>|[:=])[ \t]{0,8}|>(?=[^<>\n]{2,200}</)")
FLAG = re.compile(r"(?<![A-Za-z0-9-])--[A-Za-z][A-Za-z-]{2,30}([ ])(?=[^\s-])")  # --password hunter2
KEY_CHARS = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-. /'#"
                "АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯабвгдеёжзийклмнопрстуфхцчшщъыьэюя")
VALUE = re.compile(r"""\"((?:[^\"\\\n]|\\.){1,400})\"|'((?:[^'\\\n]|\\.){1,400})'|`([^`\n]{1,400})`|([^\s\"'`,;{}\[\]<>][^\n,;{}\[\]<>\"'`]{0,120})""")
LINE_VALUE = re.compile(r"[^\n;{}\[\]<>\"`]{1,160}")
TAG_VALUE = re.compile(r"[^<>\n]{2,200}")


_ENDS = re.compile(r"(?:" + HINT + r")[a-zа-яё0-9_]{0,12}[ #.\"'`]{0,3}$")


def _named_values(t: str) -> Iterator[tuple[int, int, str]]:
    """key: value in JSON, YAML, .env files, code, command lines and plain text, and <tag>value</tag>."""
    for m in [*SEP.finditer(t), *FLAG.finditer(t)]:
        flag = m.re is FLAG
        s, tag = m.start(1) if flag else m.start(), m.group() == ">"
        quote = "" if flag else m.group(1) or ""
        if not _ENDS.search(t[max(0, s - 24):s].lower()):
            continue
        k = s
        while k > 0 and s - k < 42 and t[k - 1] in KEY_CHARS and not ((flag or tag) and t[k - 1] == " "):
            k -= 1
        raw = t[k:s]
        if flag:  # --password hunter2
            pass
        elif tag:
            if k == 0 or t[k - 1] != "<":
                continue
        if not raw.strip():
            continue
        name = _head(re.sub(r"[.-]+", " ", raw) if "." not in raw.strip(" .") or not re.search("[а-яё]\\.", raw) else raw).strip()
        name = re.sub(" +", " ", name)
        if not _HINT.search(name):
            continue
        # in plain text the name may follow other words: keep the last few
        short = " ".join(name.split(" ")[-4:])
        person = None
        field = _field(short)
        if not field:
            tails = [" ".join(short.split(" ")[-n:]) for n in (3, 2, 1)]
            if any(_SINGLE.fullmatch(x) for x in tails):
                person = "single"
            elif any(_PERSON.fullmatch(x) for x in tails[:1] + [tails[-1]]) and (quote or tag):
                person = "name"
            elif _BARE.fullmatch(name) and (quote or tag or "=" not in m.group()):
                person = "near"
            else:
                emp = _PERSON_ID.fullmatch(short)
                if not emp:
                    continue
                field = ("DOC_NUMBER" if _CUSTOMER.search(short) else "EMPLOYEE_ID", "")
        rx = TAG_VALUE if tag else VALUE
        v = rx.match(t, m.end())
        if not v:
            continue
        g = next((i for i in (1, 2, 3) if not tag and v.group(i) is not None), 0)
        # KEY=value as in .env files is data; key = value and key=value are usually code
        kind = ("quoted" if g or tag else "flag" if flag else
                "text" if "=" not in m.group() or (m.group() == "=" and raw == raw.upper()) else "code")
        a, b = v.span(g)
        if not g and not tag and field and field[1] == "f_addr":
            b = LINE_VALUE.match(t, a).end()
        a, b = _trim(t, a, b, " \t\r")
        if not g:
            while b > a and t[b - 1] in ".!?)":
                b -= 1
        tries = [b]
        if kind != "quoted":
            first = re.search("[ \t&]", t[a:b])
            if first:
                tries.append(a + first.start())
        for end in tries:
            value = t[a:end]
            if not value or value.startswith("<<"):
                continue
            if person:
                if person == "near" and not _NEAR.search(t[max(0, k - 300):end + 300].lower()):
                    break
                if _is_name(value, person == "single"):
                    yield a, end, "PERSON"
                    break
            elif not quote and value.isalpha() and (short == "pass" or (end < b and re.fullmatch("[a-z]+ pass", short))):
                break  # "First pass: …"
            elif field[1] == "f_user" and kind == "text" and value.isalpha() and NOT_LOGIN.match(t, end):
                break  # "Login: Acme account"
            elif (_is_id(value) if not field[1] else FIELD_CHECKS[field[1]](value, kind)):
                yield a, end, field[0]
                break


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
            elif len(head) == 2 and kind != "," and heads[0] and (f := _field(heads[0])) and f[1] not in WEAK and FIELD_CHECKS[f[1]](t[head[1][0]:head[1][1]], "cell"):
                yield *head[1], f[0]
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
            ids = {first + c: ty for c, ty in cols.items() if ty not in ("single", "name") and _hit(val(first + c + n), ty)}
            if k < 2 and not ids:
                continue
            for r in range(1, k + 1):
                yield *cells[i + r * n], "PERSON"
                for c, type_ in ids.items():
                    if c + r * n < len(cells) and (found := _hit(val(c + r * n), type_)):
                        yield *cells[c + r * n], found
            break
