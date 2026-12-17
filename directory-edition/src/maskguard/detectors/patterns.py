"""Regex + validator detectors.  Each returns (start, end, TYPE) tuples."""
from __future__ import annotations

import ipaddress
import math
import re
from collections import Counter
from collections.abc import Iterator

from ..vault import ORDINARY

Hit = tuple[int, int, str]

# --------------------------------------------------------------------------
# validators

def luhn_ok(digits: str) -> bool:
    total, alt = 0, False
    for ch in reversed(digits):
        d = ord(ch) - 48
        if alt:
            d *= 2
            if d > 9:
                d -= 9
        total += d
        alt = not alt
    return total % 10 == 0


def iban_ok(s: str) -> bool:
    s = s.replace(" ", "").upper()
    if not 15 <= len(s) <= 34 or not s[:2].isalpha() or not s[2:4].isdigit():
        return False
    r = s[4:] + s[:4]
    num = "".join(str(int(c, 36)) for c in r)
    return int(num) % 97 == 1


def shannon(s: str) -> float:
    n = len(s)
    return -sum(c / n * math.log2(c / n) for c in Counter(s).values())


# --------------------------------------------------------------------------
# patterns

EMAIL_RE = re.compile(
    r"(?<![\w.+%-])[A-Za-z0-9](?:[A-Za-z0-9._%+-]{0,62}[A-Za-z0-9_%+-])?"
    r"@(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,24}(?![\w-])"
)

PHONE_INTL_RE = re.compile(r"(?<![\w+])\+[1-9]\d{0,3}(?:[ .-]?\(?\d{1,4}\)?){2,6}(?![\w])")
PHONE_NAT_RE = re.compile(r"(?<![\w.(-])(?:\(\d{3}\)\s?|\d{3}[ .-])\d{3}[ .-]\d{4}(?![\w-])(?!\.\d)")

CARD_RE = re.compile(r"(?<![\d.-])(?:\d[ -]?){12,18}\d(?![\d-])")

IBAN_RE = re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){2,7}(?: ?[A-Z0-9]{1,3})?\b")

SSN_RE = re.compile(r"(?<![\d-])(?!000|666|9\d\d)\d{3}-(?!00)\d{2}-(?!0000)\d{4}(?![\d-])")

NINO_RE = re.compile(
    r"\b(?!BG|GB|NK|KN|TN|NT|ZZ)[A-CEGHJ-PR-TW-Z][A-CEGHJ-NPR-TW-Z] ?\d{2} ?\d{2} ?\d{2} ?[A-D]\b"
)
# A labelled ID number: "national id: …", "ID number (…)", "my ID is …", "tax id #…".
# The generic label "ID" alone needs 5+ digits in the value (fewer would hit code like "id 42").
NATIONAL_CTX_RE = re.compile(
    r"(?i:\b(?P<label>national[ _-]?id|id(?:entity)?[ _-]?(?:card[ _-]?)?(?:no|number)|identity[ _-]?card|"
    r"tax[ _-]?id|tin|sin|nino|aadhaar|cpf|personnummer|bsn|personal[ _-]?(?:id|number|code)|"
    r"document[ _-]?(?:no|number)|id)\b)"
    r"(?:[ \t]*(?:[#:=(\[.-]|(?i:is|no|number)\b)){0,4}[ \t]*([A-Z0-9][A-Z0-9 .-]{4,18}[A-Z0-9])\b"
)

PASSPORT_RE = re.compile(
    r"(?i:passport)(?:[ \t]*(?i:no\.?|number|nr\.?|#))?[ \t]*[:#]?[ \t]*([A-Z0-9]{6,9})\b"
)

IPV4_RE = re.compile(
    r"(?<![\w.])(?:(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\.){3}(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)(?!\w)(?!\.\d)"
)
IPV6_CAND_RE = re.compile(r"(?<![\w:.])[0-9A-Fa-f]{0,4}(?::[0-9A-Fa-f]{0,4}){2,7}(?![\w:])")

URL_CRED_RE = re.compile(r"\b[a-zA-Z][a-zA-Z0-9+.-]{1,15}://([^\s/:@]+:[^\s/@]+@[^\s/:?#]+)")

PRIVATE_KEY_RE = re.compile(
    r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----[\s\S]+?-----END (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----"
)

JWT_RE = re.compile(r"(?<![\w-])eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}")

API_KEY_RE = re.compile(
    r"(?<![\w-])(?:"
    r"sk-ant-[A-Za-z0-9_-]{20,}"
    r"|sk-(?:proj-)?[A-Za-z0-9_-]{20,}"
    r"|(?:AKIA|ASIA)[0-9A-Z]{16}"
    r"|gh[pousr]_[A-Za-z0-9]{36,}"
    r"|github_pat_[A-Za-z0-9_]{22,}"
    r"|xox[abprs]-[A-Za-z0-9-]{10,}"
    r"|AIza[0-9A-Za-z_-]{35}"
    r"|(?:sk|rk|pk)_(?:live|test)_[A-Za-z0-9]{16,}"
    r"|glpat-[A-Za-z0-9_-]{20,}"
    r"|npm_[A-Za-z0-9]{36}"
    r"|hf_[A-Za-z0-9]{30,}"
    r")(?![\w-])"
)

SECRET_ASSIGN_RE = re.compile(
    # optional NAME_ prefix so env-var style keys (DB_PASSWORD, GITHUB_TOKEN, AWS_SECRET_ACCESS_KEY) match
    r"(?i:\b(?:[a-z0-9]+[_-])*(?:api[_-]?key|apikey|secret(?:[_-]?key)?|access[_-]?token|auth[_-]?token|token|"
    r"access[_-]?key|password|passwd|pwd|client[_-]?secret)\b)[\"']?[ \t]*[:=][ \t]*[\"']?([^\s\"'`,;]{6,})"
)
BEARER_RE = re.compile(r"(?i:\bbearer)[ \t]+([A-Za-z0-9._~+/-]{16,}=*)")
_CODEY = re.compile(r"[A-Za-z_][A-Za-z_.]*")
_NOT_SECRETS = {"null", "none", "true", "false", "undefined", "required", "string", "optional", "changeme"}

ADDRESS_RE = re.compile(
    r"\b\d{1,5}[ \t]+(?:[A-Z][a-z]+\.?[ \t]+){1,4}"
    r"(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Lane|Ln|Drive|Dr|Court|Ct|Way|Place|Pl|Terrace|Parkway|Pkwy|Square|Sq)\b\.?"
    r"|\b(?i:p\.?\s?o\.?\s+box)[ \t]+\d{1,6}\b"
)

ENTROPY_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9+/_=-])[A-Za-z0-9+/_-]{16,}={0,2}(?![A-Za-z0-9+/_=-])")
UUID_RE = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
UUID_PART_RE = re.compile(r"(?<![0-9a-fA-F])[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}(?![0-9a-fA-F])")
HEX_RE = re.compile(r"[0-9a-fA-F]+")


# --------------------------------------------------------------------------
# detector functions

def email(t: str) -> Iterator[Hit]:
    for m in EMAIL_RE.finditer(t):
        yield m.start(), m.end(), "EMAIL"


def phone(t: str) -> Iterator[Hit]:
    for m in PHONE_INTL_RE.finditer(t):
        n = sum(c.isdigit() for c in m.group())
        if 8 <= n <= 15:
            yield m.start(), m.end(), "PHONE"
    for m in PHONE_NAT_RE.finditer(t):
        yield m.start(), m.end(), "PHONE"


def credit_card(t: str) -> Iterator[Hit]:
    for m in CARD_RE.finditer(t):
        raw = m.group()
        d = re.sub(r"\D", "", raw)
        seps = set(re.findall(r"[ -]", raw))
        if 13 <= len(d) <= 19 and d[0] in "3456" and len(seps) <= 1 and len(set(d)) > 1 and luhn_ok(d):
            yield m.start(), m.end(), "CREDIT_CARD"


def iban(t: str) -> Iterator[Hit]:
    for m in IBAN_RE.finditer(t):
        if iban_ok(m.group()):
            yield m.start(), m.end(), "IBAN"


def ssn(t: str) -> Iterator[Hit]:
    for m in SSN_RE.finditer(t):
        yield m.start(), m.end(), "SSN"


def national_id(t: str) -> Iterator[Hit]:
    for m in NINO_RE.finditer(t):
        yield m.start(), m.end(), "NATIONAL_ID"
    for m in NATIONAL_CTX_RE.finditer(t):
        digits = sum(c.isdigit() for c in m.group(2))
        if digits >= (5 if m.group("label").lower() == "id" else 1):
            yield m.start(2), m.end(2), "NATIONAL_ID"


# Self-introductions: "I am Maksim", "my name is Anna Smith", "call me Bob".
NAME_INTRO_RE = re.compile(
    r"(?:\b(?:[Mm]y|[Oo]ur) name(?:'s| is)|\bI am|\bI['’]m|\b[Cc]all me|\b[Nn]ame:)[ \t]+"
    r"([A-Z\u00c0-\u00de][a-z\u00df-\u024f]+(?:[- ][A-Z\u00c0-\u00de][a-z\u00df-\u024f]+){0,2})(?![\w])"
)


def name_intro(t: str) -> Iterator[Hit]:
    from .ner import STOPLIST

    for m in NAME_INTRO_RE.finditer(t):
        if m.group(1).lower() not in STOPLIST:
            yield m.start(1), m.end(1), "PERSON"


def passport(t: str) -> Iterator[Hit]:
    for m in PASSPORT_RE.finditer(t):
        if any(c.isdigit() for c in m.group(1)):
            yield m.start(1), m.end(1), "PASSPORT"


def ip(t: str) -> Iterator[Hit]:
    for m in IPV4_RE.finditer(t):
        a = ipaddress.IPv4Address(m.group())
        if not (a.is_loopback or a.is_unspecified):
            yield m.start(), m.end(), "IP"
    for m in IPV6_CAND_RE.finditer(t):
        s = m.group()
        if sum(1 for g in s.split(":") if g) < 2:
            continue
        try:
            a = ipaddress.IPv6Address(s)
        except ValueError:
            continue
        if not (a.is_loopback or a.is_unspecified):
            yield m.start(), m.end(), "IP"


def url_credentials(t: str) -> Iterator[Hit]:
    for m in URL_CRED_RE.finditer(t):
        yield m.start(1), m.end(1), "URL_CREDENTIALS"


def private_key(t: str) -> Iterator[Hit]:
    for m in PRIVATE_KEY_RE.finditer(t):
        yield m.start(), m.end(), "PRIVATE_KEY"


def jwt(t: str) -> Iterator[Hit]:
    for m in JWT_RE.finditer(t):
        yield m.start(), m.end(), "JWT"


def api_key(t: str) -> Iterator[Hit]:
    for m in API_KEY_RE.finditer(t):
        yield m.start(), m.end(), "API_KEY"


def secret_assignment(t: str) -> Iterator[Hit]:
    for m in SECRET_ASSIGN_RE.finditer(t):
        v = m.group(1)
        if v.lower() in _NOT_SECRETS or _CODEY.fullmatch(v) or any(c in v for c in "()[]{}<>$"):
            continue
        if v.startswith("<<"):
            continue
        yield m.start(1), m.end(1), "SECRET"
    for m in BEARER_RE.finditer(t):
        yield m.start(1), m.end(1), "SECRET"


def address(t: str) -> Iterator[Hit]:
    for m in ADDRESS_RE.finditer(t):
        yield m.start(), m.end(), "ADDRESS"


def _class(c: str) -> int:
    return 0 if c.islower() else 1 if c.isupper() else 2 if c.isdigit() else 3


def entropy(t: str, min_length: int = 24, threshold: float = 4.0) -> Iterator[Hit]:
    for m in ENTROPY_TOKEN_RE.finditer(t):
        s = m.group().rstrip("=")
        if len(s) < min_length or UUID_RE.fullmatch(s) or HEX_RE.fullmatch(s):
            continue
        if "//" in s or s.count("/") > 3 or s.count("-") > len(s) // 6 or s.count("_") > len(s) // 6:
            continue  # paths, kebab/snake identifiers
        words, ids = UUID_PART_RE.subn("", s)
        if ids and not any(c.isdigit() for c in words):
            continue  # an ID inside a path or name, such as notes/local_<uuid>
        if not (any(c.islower() for c in s) and any(c.isupper() for c in s) and any(c.isdigit() for c in s)):
            continue
        digits = s.rstrip("0123456789")
        if sum(c.isdigit() for c in digits) < 2:
            continue  # identifiers like fooBarBaz2 (trailing counters don't count)
        switches = sum(_class(a) != _class(b) for a, b in zip(s, s[1:])) / (len(s) - 1)
        if switches < 0.45 or shannon(s) < threshold:
            continue
        yield m.start(), m.start() + len(s), "SECRET"



# --------------------------------------------------------------------------
# Russian company and personal identifiers (labelled, checksummed where possible)

def inn_ok(d: str) -> bool:
    def cs(w):
        return sum(int(a) * b for a, b in zip(d, w)) % 11 % 10
    if len(d) == 10:
        return cs([2, 4, 10, 3, 5, 9, 4, 6, 8]) == int(d[9])
    if len(d) == 12:
        return (cs([7, 2, 4, 10, 3, 5, 9, 4, 6, 8]) == int(d[10])
                and cs([3, 7, 2, 4, 10, 3, 5, 9, 4, 6, 8]) == int(d[11]))
    return False


def ogrn_ok(d: str) -> bool:
    if len(d) == 13:
        return int(d[:12]) % 11 % 10 == int(d[12])
    if len(d) == 15:
        return int(d[:14]) % 13 % 10 == int(d[14])
    return False


def snils_ok(d: str) -> bool:
    if len(d) != 11 or len(set(d[:9])) == 1:
        return False
    total = sum(int(c) * (9 - i) for i, c in enumerate(d[:9]))
    cs = total if total < 100 else (0 if total in (100, 101) else total % 101 % 100)
    return cs == int(d[9:])


# Written so the same patterns work in the mask pad's JavaScript: no inline (?i:...),
# no \w or \b (ASCII-only in JS); letters are spelled out.
_L = "А-Яа-яЁёA-Za-z"
_LW = "а-яёa-z"  # with the I flag
_RU_SEP = r"[ \t]*(?:[:№#=-]|N(?![" + _L + r"]))?[ \t]*"
RU_INN_RE = re.compile(r"(?<![" + _L + r"])инн(?:[ \t]*/[ \t]*кпп)?" + _RU_SEP + r"(\d{10}|\d{12})(?:[ \t]*/[ \t]*(\d{9}))?(?!\d)", re.I)
RU_KPP_RE = re.compile(r"(?<![" + _L + r"/])кпп" + _RU_SEP + r"(\d{9})(?!\d)", re.I)
RU_OGRN_RE = re.compile(r"(?<![" + _L + r"])огрн(?:ип)?" + _RU_SEP + r"(\d{13}|\d{15})(?!\d)", re.I)
RU_SNILS_RE = re.compile(r"(?<!\d)(\d{3}-\d{3}-\d{3}[ -]\d{2})(?!\d)")
RU_LABELLED_RE = re.compile(
    r"(?<![" + _L + r"])(?P<label>бик|окпо|октмо|р/с|к/с|л/с|(?:расч[её]тн|корреспондентск|лицев)[" + _LW + r"]*[ \t]+сч[её]т[" + _LW + r"]*|"
    r"корр?\.[ \t]*сч[её]т[" + _LW + r"]*|сч[её]т[ \t]*№|регистрационн[" + _LW + r"]*(?:[ \t]+номер[" + _LW + r"]*)?|рег\.[ \t]*(?:номер|№)|"
    r"свидетельств[" + _LW + r"]*(?:[ \t]+[" + _LW + r"]+){0,3}?[ \t]+№)"
    r"[ \t]*(?:[:№#=-]|N(?![" + _L + r"]))?[ \t]*(\d[\d -]{2,30}\d|\d{3,})(?!\d)", re.I)
RU_PASSPORT_RE = re.compile(
    r"паспорт[" + _LW + r"]*(?:[ \t]+гражданина[ \t]+(?:рф|россии|российской[ \t]+федерации))?[:,]?[ \t]*"
    r"(?:(?:серия|серии|сер\.)[ \t]*)?(\d{2}[ \t]?\d{2})[ \t,]*(?:(?:№|N|номер)[ \t]*)?(\d{6})(?!\d)", re.I)
RU_ORG_RE = re.compile(
    r"(?<![" + _L + r"])(?:(?:(?:публичное|непубличное|закрытое|открытое)[ \t]+)?акционерное[ \t]+общество|"
    r"общество[ \t]+с[ \t]+ограниченной[ \t]+ответственностью|"
    r"(?:федеральное|государственное|муниципальное)[ \t]+[а-яё \t]{0,60}?предприятие|"
    r"некоммерческая[ \t]+организация|индивидуальный[ \t]+предприниматель|"
    r"ооо|ао|пао|зао|оао|нао|нко|фгуп|гуп|муп|ип|llc|jsc|ltd\.?|inc\.?|gmbh)"
    r"[ \t]*[\"“«„]([^\"”»“«\n]{2,80})[\"”»“]", re.I)
_CYR_W = r"[А-ЯЁ][а-яё]+(?:-[А-ЯЁ][а-яё]+)?"
RU_FIO_RE = re.compile(r"(?<![А-Яа-яЁё])(" + _CYR_W + r"[ \t]+" + _CYR_W + r"[ \t]+[А-ЯЁ][а-яё]+(?:ович|евич|ич|овна|евна|ична|инична)[ауеыо]?(?:м|й|ой)?)(?![а-яё])")
RU_INITIALS_RE = re.compile(
    r"(?<![А-Яа-яЁё])(" + _CYR_W + r"[ \t]+[А-ЯЁ]\.[ \t]?[А-ЯЁ]\.|[А-ЯЁ]\.[ \t]?[А-ЯЁ]\.[ \t]?" + _CYR_W + r")(?![а-яё])")
RU_NAME_INTRO_RE = re.compile(r"(?:[Мм]еня[ \t]+зовут|(?<![А-Яа-яЁё])[Яя][ \t]*[—–-]|[Мм]о[её][ \t]+(?:имя|ФИО|фио)[ \t]*[:—–-]?)[ \t]*("
                              + _CYR_W + r"(?:[ \t]+" + _CYR_W + r"){0,2})(?![а-яё])")

# Russian postal addresses: anchored on a street and a house number, then widened
# left over index / country / region / city and right over building, flat, office.
# Keywords take either case; names must start with a capital (no global I flag, so
# "и Невский пр." doesn't swallow the "и").
def _kw(s: str) -> str:
    return re.sub(r"(?<![А-Яа-яЁё\\])([а-яё])", lambda m: f"[{m.group(1).upper()}{m.group(1)}]", s)


_RA_W = r"[А-ЯЁA-Z0-9][А-Яа-яЁё0-9.-]*"
_RA_PREFIX = (r"(?:\d{6}|" + _kw(r"российская[ \t]+федерация|россия") + r"|РФ|"
              r"[А-ЯЁ][А-Яа-яЁё-]+[ \t]+(?:" + _kw(r"обл\.|область|край|р-н|район|автономный[ \t]+округ") + r"|АО)|"
              r"(?:" + _kw(r"респ\.|республика|г\.[ \t]*о\.|городской[ \t]+округ|р-н|район|обл\.|область") + r")[ \t]*"
              + _RA_W + r"(?:[ \t]+" + _RA_W + r")?|"
              r"(?:" + _kw(r"г\.|гор\.|город|пгт\.?|пос\.|п\.|посёлок|поселок|с\.|село|дер\.|деревня|ст-ца|станица") + r")[ \t]*"
              + _RA_W + r"(?:[ \t]+" + _RA_W + r")?)")
_RA_TYPE = r"(?:" + _kw(r"ул\.|улица|пр-т|пр-кт|просп\.|пр\.|проспект|пер\.|переулок|наб\.|набережная|ш\.|шоссе|б-р|бул\.|бульвар|"
                        r"пл\.|площадь|проезд|пр-д|туп\.|тупик|аллея|линия|мкр\.?|мкрн\.?|микрорайон|кв-л|квартал") + r")"
_RA_STREET = (r"(?:" + _RA_TYPE + r"[ \t]*" + _RA_W + r"(?:[ \t]+" + _RA_W + r"){0,3}?|"
              + _RA_W + r"(?:[ \t]+" + _RA_W + r"){0,2}?[ \t]+" + _RA_TYPE + r")")
_RA_NO = r"(?:" + _kw(r"д\.|дом|вл\.|владение") + r")"
_RA_SEP = r"(?:[ \t]*,[ \t]*(?:" + _RA_NO + r"[ \t]*)?|[ \t]+" + _RA_NO + r"[ \t]*)"   # ", 7" / ", д. 7" / " д. 7"
_RA_NUM = r"\d{1,4}[А-Яа-яЁё]?(?:[/-]\d{1,4}[А-Яа-яЁё]?)?(?!\d|\.\d)"
_RA_NUM3 = r"\d{1,3}[А-Яа-яЁё]?(?:/\d{1,3})?(?!\d|\.\d)"
_RA_EXTRA_KW = _kw(r"корп\.|корпус|к\.|стр\.|строение|лит\.|литера|литер|кв\.|квартира|оф\.|офис|"
                   r"пом\.|помещение|ком\.|комн\.|комната|эт\.|этаж")
_RA_EXTRA = (r"(?:[ \t]*,?[ \t]*(?:" + _RA_EXTRA_KW + r")(?![а-яё])"
             r"[ \t]*(?:№[ \t]*)?[0-9А-Яа-яЁёA-Za-z][0-9А-Яа-яЁёA-Za-z-]*(?:/\d+)?)*")
# A weakly marked house number must end the phrase: punctuation, end of text, or a flat/building part.
_RA_END = (r"(?=[ \t]*(?:[,.;:)\n]|$)|[ \t]*,?[ \t]*(?:"
           + _kw(r"корп\.|корпус|к\.|стр\.|строение|лит\.|литера|кв\.|квартира|оф\.|офис|пом\.|помещение")
           + r")(?![а-яё]))")
_RA_LOC = (r"(?:" + _kw(r"г\.|гор\.|город|пгт\.?|пос\.|п\.|посёлок|поселок|с\.|село|дер\.|деревня|ст-ца|станица") + r")[ \t]*"
           + _RA_W + r"(?:[ \t]+" + _RA_W + r")?")
_RA_NAME = r"[А-ЯЁ][А-Яа-яЁё-]+"
_RA_CORE = (r"(?:" + _RA_STREET + r"(?:" + _RA_SEP + _RA_NUM + r"|[ \t]+" + _RA_NUM + _RA_END + r")"   # ул. Тверская, 7 / ул. Тверская 7
            r"|" + _RA_LOC + r"[ \t]*,[ \t]*" + _RA_NAME + r"(?:[ \t]+" + _RA_NAME + r"){0,2}?" + _RA_SEP + _RA_NUM3 + _RA_END + r")")  # г. Москва, Тверская, 7
RU_ADDRESS_RE = re.compile(
    r"(?<![" + _L + r"0-9])((?:" + _RA_PREFIX + r"[ \t]*,[ \t]*)*" + _RA_CORE + _RA_EXTRA + r")")


def ru_address(t: str) -> Iterator[Hit]:
    for m in RU_ADDRESS_RE.finditer(t):
        yield m.start(1), m.end(1), "ADDRESS"


def ru_ids(t: str) -> Iterator[Hit]:
    for m in RU_INN_RE.finditer(t):
        yield m.start(1), m.end(1), "TAX_ID"  # labelled: hidden even if the checksum is wrong (a typo is still private)
        if m.group(2):
            yield m.start(2), m.end(2), "TAX_ID"
    for m in RU_KPP_RE.finditer(t):
        yield m.start(1), m.end(1), "TAX_ID"
    for m in RU_OGRN_RE.finditer(t):
        yield m.start(1), m.end(1), "REG_NUMBER"
    for m in RU_SNILS_RE.finditer(t):
        if snils_ok(re.sub(r"\D", "", m.group(1))):
            yield m.start(1), m.end(1), "NATIONAL_ID"
    for m in RU_LABELLED_RE.finditer(t):
        label = m.group("label").lower()
        kind = ("BANK_ACCOUNT" if ("сч" in label or "/с" in label)
                else "BANK_CODE" if label == "бик" else "REG_NUMBER")
        yield m.start(2), m.end(2), kind
    for m in RU_PASSPORT_RE.finditer(t):
        yield m.start(1), m.end(2), "PASSPORT"


def ru_org(t: str) -> Iterator[Hit]:
    for m in RU_ORG_RE.finditer(t):
        name = m.group(1).strip()
        if name:
            start = m.start(1) + (len(m.group(1)) - len(m.group(1).lstrip()))
            yield start, start + len(name), "ORGANIZATION"


def ru_name(t: str) -> Iterator[Hit]:
    for rx in (RU_FIO_RE, RU_INITIALS_RE, RU_NAME_INTRO_RE):
        for m in rx.finditer(t):
            yield m.start(1), m.end(1), "PERSON"


# --------------------------------------------------------------------------
# Values announced by a label: "born 14 March 1990", "expiry 12/30", "security code 123",
# "username `demo_user`", "password is hunter2", "account 12345678", "launch code is X-1".
# JS-compatible like the Russian rules (used by the mask pad too).
_NB = r"(?<![" + _L + r"0-9_])"            # start of a word, the same in Python and JS
_NE = r"(?![" + _L + r"0-9_])"
_MONTHS = (r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|"
           r"oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|января|февраля|марта|апреля|мая|июня|июля|августа|"
           r"сентября|октября|ноября|декабря)\.?")
_DATE = (r"(?:\d{1,2}[./-]\d{1,2}[./-](?:\d{4}|\d{2})|\d{4}-\d{2}-\d{2}|"
         r"\d{1,2}(?:st|nd|rd|th)?[ \t]+" + _MONTHS + r",?[ \t]+\d{4}(?:[ \t]*(?:г\.|года))?|"
         r"" + _MONTHS + r"[ \t]+\d{1,2}(?:st|nd|rd|th)?,?[ \t]+\d{4})" + _NE)
LB_DOB_RE = re.compile(
    _NB + r"(?:born(?:[ \t]+on)?|date[ \t]+of[ \t]+birth|d\.?o\.?b\.?|birth[ \t]*date|birthday|"
    r"дата[ \t]+рождения|родил(?:ся|ась)|д\.[ \t]*р\.)[ \t]*[:-]?[ \t]*(" + _DATE + r")", re.I)
LB_EXPIRY_RE = re.compile(
    _NB + r"(?:exp(?:iry|iration|ires)?(?:[ \t]+date)?|valid[ \t]+(?:thru|through|until)|срок[ \t]+действия)\.?"
    r"[ \t]*[:-]?[ \t]*(\d{1,2}[ \t]*/[ \t]*(?:\d{4}|\d{2}))(?![\d/])", re.I)
LB_CVV_RE = re.compile(
    _NB + r"(?:cvv2?|cvc2?|cvn|csc|cid|security[ \t]+code|card[ \t]+code|cvv[ \t]+code)" + _NE
    + r"[ \t]*(?:is|[:=#-])?[ \t]*(\d{3,4})(?!\d)", re.I)
_Q = "[`\"'“”‘’]"
LB_CRED_RE = re.compile(
    _NB + r"(?P<label>user[ \t_-]?name|user[ \t_-]?id|login|логин|имя[ \t]+пользователя|"
    r"password|passwd|pwd|passphrase|passcode|pin(?:[ \t]+code)?|пароль|пин-?код)" + _NE
    + r"(?P<sep>[ \t]*(?:[:=]|is|-|—)?[ \t]*)(?P<q>" + _Q + r"?)([^\s`\"'“”‘’,;]{3,64})(?P<q2>" + _Q + r"?)", re.I)
LB_ACCOUNT_RE = re.compile(
    _NB + r"(?:(?:bank[ \t]+)?account|acct|a/c|счёт|счет)(?:[ \t]+(?:number|no\.?|nr\.?|#|номер))?"
    r"[ \t]*[:#№-]?[ \t]*(\d[\d -]{4,32}\d)(?!\d)", re.I)
LB_CODE_RE = re.compile(
    _NB + r"(?:(?:launch|access|secret|verification|confirmation|security|activation|promo|door|alarm|one-time|otp)"
    r"[ \t]+code|otp|код(?:[ \t]+(?:доступа|подтверждения))?)" + _NE
    + r"[ \t]*(?:is|[:=-]|—)[ \t]*" + _Q + r"?([A-Za-z0-9][A-Za-z0-9-]{3,40})" + _Q + r"?", re.I)
CRED_STOP = {"required", "optional", "field", "fields", "page", "screen", "form", "reset", "manager", "managers",
             "policy", "change", "changed", "expired", "expires", "incorrect", "invalid", "wrong", "here", "there",
             "below", "above", "same", "from", "with", "without", "for", "and", "the", "your", "my", "our", "this",
             "that", "button", "link", "attempt", "attempts", "failed", "fails", "details", "credentials", "hash",
             "hashes", "length", "strength", "protected", "token", "tokens", "null", "none", "true", "false",
             "undefined", "string", "changeme", "completely", "only", "and/or", "via", "using", "into", "flow",
             "str", "int", "integer", "bool", "boolean", "bytes", "float", "number", "object", "any", "unknown", "never",
             "void", "char", "varchar", "text"}  # types in code


GENERIC = {"admin", "administrator", "demo", "guest", "root", "test", "tester", "password", "user", "support", "secret"}  # "password is admin": a real one
# "Login: Acme account", "username field": a service or a part of a page, not somebody's login
NOT_LOGIN = re.compile(r"[ \t]+(?:accounts?|page|screen|form|button|field|required)\b", re.I)
# maskguard's own list of hidden values: the Claude app quotes a stopped prompt in its note to the session that started it
QUOTED_ROW = re.compile(r"•[ \t]{1,4}([^\s(][^\n⏎]{0,200}?)[ \t]{1,4}→[ \t]{1,4}🔒[ \t]?[<'‘«]{0,2}([A-Z]+(?:_[A-Z]+)*)_\d{1,9}")


def labelled(t: str) -> Iterator[Hit]:
    for m in QUOTED_ROW.finditer(t):
        yield m.start(1), m.end(1), m.group(2)
    for m in LB_DOB_RE.finditer(t):
        yield m.start(1), m.end(1), "DATE_OF_BIRTH"
    for m in LB_EXPIRY_RE.finditer(t):
        yield m.start(1), m.end(1), "CARD_EXPIRY"
    for m in LB_CVV_RE.finditer(t):
        yield m.start(1), m.end(1), "CARD_CVV"
    for m in LB_CRED_RE.finditer(t):
        v = m.group(4)
        quoted = bool(m.group("q")) and m.group("q2") != ""
        if not quoted:
            v = re.sub(r"[.:!?)\]]+$", "", v)  # sentence punctuation, not part of the value
        marked = bool(m.group("sep").strip())
        if len(v) < 3 or v.lower() in CRED_STOP or v.startswith("<<"):
            continue
        if not quoted and (re.search(r"[()\[\]{}<>$]", v)
                           or ("=" in m.group("sep") and re.fullmatch(r"[A-Za-z_][A-Za-z_.]*", v))):
            continue  # code: password = get_password(), pwd = user_input
        if not (quoted or marked or re.search(r"[^A-Za-zА-Яа-яЁё]", v)):
            continue  # "login page", "password manager": an ordinary word right after the label
        if not quoted and m.group("sep").strip() != ":" and "=" not in m.group("sep") and v.lower() in ORDINARY and v.lower() not in GENERIC:
            continue  # "the password is written back", "no login is needed"
        user = m.group("label").lower().replace(" ", "")[:4] in ("user", "logi", "логи", "имяп")
        if user and not quoted and v.isalpha() and NOT_LOGIN.match(t, m.start(4) + len(v)):
            continue
        yield m.start(4), m.start(4) + len(v), "USERNAME" if user else "PASSWORD"
    for m in LB_ACCOUNT_RE.finditer(t):
        if sum(c.isdigit() for c in m.group(1)) >= 6:
            yield m.start(1), m.end(1), "ACCOUNT_NUMBER"
    for m in LB_CODE_RE.finditer(t):
        if re.search(r"\d", m.group(1)) or m.group(1).isupper():
            yield m.start(1), m.end(1), "SECRET_CODE"


REGEX_DETECTORS = {
    "private_key": private_key,
    "jwt": jwt,
    "api_key": api_key,
    "secret_assignment": secret_assignment,
    "url_credentials": url_credentials,
    "email": email,
    "credit_card": credit_card,
    "iban": iban,
    "ssn": ssn,
    "national_id": national_id,
    "passport": passport,
    "phone": phone,
    "ip": ip,
    "address": address,
    "name_intro": name_intro,
    "ru_ids": ru_ids,
    "ru_org": ru_org,
    "ru_name": ru_name,
    "ru_address": ru_address,
    "labelled": labelled,
}
