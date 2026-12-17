"""Business mode: money figures are disguised, so that Claude can still analyse them.

Every amount is multiplied by one secret number per session and marked with "¤": $8.42M -> ¤$14.602M.
Sums, differences, shares and growth stay the same, and any amount marked "¤" in a reply, also one Claude
worked out itself, is divided back.  An amount that can't be converted is hidden like any other private value.

This is a disguise, not secrecy: percentages and counts stay visible, and one known figure gives away the rest.
Standard library only; Python 3.9+.
"""
from __future__ import annotations

import re
import secrets
from collections.abc import Iterator
from decimal import ROUND_HALF_EVEN, Decimal

from .detectors.tables import _cells, _head

MARK = "¤"
_SP = "[ \u00a0\u202f]"
NUM = (rf"(?:\d{{1,3}}(?:,\d{{3}})+(?!\d)(?:\.\d+)?|\d{{1,3}}(?:{_SP}\d{{3}})+(?!\d)(?:[.,]\d+)?|"
       r"\d{1,3}(?:['’]\d{3})+(?!\d)(?:\.\d+)?|\d{1,3}(?:\.\d{3})+,\d+|\d{1,3}(?:\.\d{3}){2,}(?!\d)|\d+(?:[.,]\d+)?)")
SYM = r"(?:(?:US|CA|AU|NZ|HK|[CASR])?\$|[€£¥₽₸₹₴₩₺₪])"
CODE = r"(?:USD|EUR|GBP|RUB|RUR|JPY|CNY|CHF|CAD|AUD|INR|KZT|UAH|TRY|AED|PLN|SEK|NOK|DKK|BRL|KGS|UZS|BYN|GEL)"
WORD = r"(?:dollars?|euros?|pounds sterling|roubles?|rubles?|bucks|cents|руб(?:л[а-яё]+|\.)?|р\.|долл(?:ар[а-яё]*|\.)?|евро|тенге|копе[а-яё]+)"
MAG = (r"(?:thousand|million|billion|trillion|bn|mn|mln|mm|[KkMmBbTt]|тыс(?:яч[а-яё]*|\.)?|млн\.?|миллион[а-яё]*|млрд\.?|миллиард[а-яё]*)"
       r"(?![A-Za-zА-Яа-яЁё0-9])")
NOT_PCT = rf"(?!{_SP}?(?:%|percent|per cent|pct|pts|points|percentage|bps|процент|п\.?п\.?|x(?![a-z])|×))"
END = r"(?![A-Za-zА-Яа-яЁё0-9_])"

TOKEN_RE = re.compile(rf"{MARK}({_SP}?{SYM}?{_SP}?[-−(]?)({NUM})(?:([-–—])({NUM})(?={_SP}?{MAG}))?")
SHOWN_RE = re.compile(rf"{MARK}{_SP}?{SYM}?{_SP}?[-−(]?{NUM}(?:[-–—]{NUM}(?={_SP}?{MAG}))?(?:{_SP}?{MAG})?")
BEFORE_RE = re.compile(rf"(?<![A-Za-z0-9{MARK}])(?:{SYM}{_SP}?|{CODE}{_SP})[-−]?({NUM}){NOT_PCT}")
AFTER_RE = re.compile(rf"(?<![A-Za-z0-9_.,{MARK}])({NUM})(?={_SP}?(?:{MAG})?{_SP}?(?:{SYM}|{CODE}{END}|{WORD}{END}))", re.I)
RANGE_RE = re.compile(rf"{_SP}?(?:[-–—]|to|and|до|и){_SP}?({NUM})(?={_SP}?(?:{MAG}|{CODE}{END}|{WORD}{END}))")
MAG_RE = re.compile(rf"(?<![A-Za-z0-9_.,{MARK}])({NUM})(?=\)?{_SP}?{MAG}(?!-))")
LABEL_RE = re.compile(rf"([^\n:=]{{2,60}}?)[\"']?[ \t]*[:=][ \t]*[\"']?[-−(]?({NUM})(?![\d:/-]){NOT_PCT}")
ANY_RE = re.compile(rf"(?<![A-Za-z0-9_.,:/{MARK}])({NUM})(?![A-Za-z0-9_:/]|[.,]\d){NOT_PCT}")
CELL_RE = re.compile(rf"[-−+(]?[ ]?{SYM}?[ ]?[-−]?({NUM})[ ]?{MAG}?\)?|[-−+(]?[ ]?{SYM}?[ ]?[-−]?({NUM})\)?")
WORDS_RE = re.compile(
    r"(?<![A-Za-z])(?:(?:a|an|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|[a-z]+teen|twenty|thirty|forty|fifty|"
    r"sixty|seventy|eighty|ninety|hundred|thousand|million|billion|and|half)[ -]){1,10}(?:dollars|euros|pounds sterling|rubles|roubles)"
    r"(?![A-Za-z])", re.I)

_L, _R = r"(?<![a-zа-яё])(?:", r")(?![a-zа-яё])"
MONEY = re.compile(_L + r"revenues?|sales|turnover|income|profits?|loss(?:es)?|ebitda?|earnings|costs?|cogs|expens[a-z]+|spend(?:ing)?|spent|"
                   r"budget(?:ed)?|prices?|pricing|amount|balance|cash|debt|assets|liabilit[a-z]+|equity|capital|payroll|wages|fees?|taxe?s?|"
                   r"rent|payments?|paid|receivables?|payables?|inventory|arr|mrr|acv|ltv|cac|arpu|funding|valuation|capex|opex|"
                   r"freight|dividends?|depreciation|interest expense|deal size|contract value|выручк[а-я]*|доход[а-я]*|расход[а-я]*|"
                   r"прибыл[а-я]*|убыт[а-я]*|себестоимост[а-я]*|бюджет[а-я]*|цен[аы]|стоимост[а-я]*|сумм[аы]|остат[а-я]*|баланс|долг|"
                   r"кредит[а-я]*|актив[а-я]*|пассив[а-я]*|капитал|налог[а-я]*|аренд[а-я]*|оплат[а-я]*|плат[её]ж[а-я]*|затрат[а-я]*|"
                   r"продаж[а-я]*|оборот|фот|инвестици[а-я]*" + _R, re.I)
TOTAL = re.compile(_L + r"total|subtotal|sum|итого|всего" + _R, re.I)
NEXT_RE = re.compile(rf"{MONEY.pattern}(?:{_SP}(?:was|were|is|are|of|at|to|by|about|around|approximately|reached|totall?ed|hit|stands at|"
                     rf"составил[а-я]*|составляет|около)){{0,2}}{_SP}[-−(]?({NUM})(?![\d:/-]|[.,]\d){NOT_PCT}", re.I)
ROW_RE = re.compile(r"^[ \t]*([A-Za-zА-Яа-яЁё][^\d\n|;:]{2,50}?)[ \t]+((?:[-−(]?\d{1,3}(?:,\d{3})*(?:\.\d+)?\)?[ \t]*){2,12})$", re.M)
# counts, shares and the like: never money unless a currency sign says so
NOT_MONEY = re.compile(r"%|#|№|" + _L + r"percent(?:age)?|pct|margin|rate|ratio|share|growth|change|variance pct|counts?|number|qty|quantity|"
                       r"units|headcount|employees|staff|customers|clients|users|people|contracts|jobs|sites|installations|orders|items|"
                       r"packages|projects|stores|visits|tickets|days?|hours?|weeks|months|minutes|years?|dates?|id|index|rows?|rank|age|"
                       r"score|nps|weight|phone|zip|sku|code|version|page|line|shape|size in bytes|multiple|index|процент[а-я]*|доля|рост|"
                       r"темп[а-я]*|кол-во|количеств[а-я]*|штук|шт|единиц|сотрудник[а-я]*|клиент[а-я]*|заказ(?:ов|ы)|дней|дн|часов|лет|год[а-я]*|"
                       r"дата|номер|рентабельност[а-я]*|маржинальност[а-я]*|индекс|строк[а-я]*" + _R, re.I)
# a table's own note about its unit: "in $ thousands", "(USD m)", "тыс. руб."
UNIT_RE = re.compile(rf"(?:\bin|\(|,)[ ]?(?:{SYM}|{CODE})[ ]?(?:thousands|millions|billions|'?000s?|[mk]n?|bn)?[ )\n,;]|"
                     rf"\b(?:in|figures in|amounts in)[ ](?:thousands|millions|billions)\b|{SYM}[ ]?['’]?000s?\b|"
                     rf"(?:тыс|млн|млрд)\.?,?[ ]?(?:руб|долл|евро|{SYM})|\bв[ ](?:рублях|долларах|евро|тысячах|миллионах)", re.I)
COMPANY = re.compile(_L + r"operating|net (?:income|profit|sales|revenue|loss|cash)|gross (?:profit|income|revenue|sales)|revenues?|sales|profit|"
                     r"ebitda?|total|quarter(?:ly)?|company|segment|чист[а-я]*|операцион[а-я]*|валов[а-я]*|выручк[а-я]*|прибыл[а-я]*" + _R, re.I)
PERSONAL = re.compile(_L + r"salary|pay|bonus|my|his|her|оклад|зарплат[а-я]*|премия" + _R, re.I)

CODE_EXT = re.compile(r"\.(?:py|pyi|ipynb|js|mjs|cjs|jsx|ts|tsx|java|kt|swift|c|h|cc|cpp|hpp|cs|go|rs|rb|php|pl|lua|r|sh|bash|zsh|ps1|sql|"
                      r"html?|css|scss|less|vue|svelte|toml|ini|cfg|conf|lock|gradle|cmake|make|dockerfile|xml|svg|plist)$", re.I)
CODE_LINE = re.compile(r"^\s*(?:\d+[→\t])?\s*(?:def |class |import |from \S+ import |function |const |let |var |return\b|#include|if\b.*[:{]$|for\b.*[:{]$|"
                       r"public |private |func |fn |SELECT |export |echo |elif |else[:{ ]|}|</?[a-z]+[ >]).*|.*[;{]\s*$", re.M)
CODE_SURE = re.compile(r"^\s*(?:\d+[→\t])?\s*(?:(?:async )?def \w+\(|class \w+[(:{ ]|import \w+|from \S+ import |function \w*\(|const \w+ =|return\b)", re.M)
DATA_FILE = re.compile(r"\.(?:csv|tsv|xlsx?|xlsm|json|jsonl|parquet|db|sqlite3?|docx?|pdf|pptx?|txt|md|rtf|numbers)\b", re.I)
RUNS = re.compile(r"(?:^|[\s;&|(/])(?:python[\d.]*|node|ruby|perl|awk|gawk|jq|sqlite3|duckdb|Rscript|bc|datamash|mlr|xsv|csvstat|paste)\b")
WRITES = re.compile(r">{1,2}\s*[^&\s]|\btee\b|open\([^)]*['\"][wax]b?\+?['\"]|\.save\w*\(|\.to_(?:csv|excel|json|html|markdown)\(|savefig|"
                    r"write(?:_text|_bytes|File\w*|lines)?\(|\.output\(")


def looks_like_code(text: str) -> bool:
    lines = [x for x in text.split("\n") if x.strip()]
    n = len(CODE_LINE.findall(text))
    return len(lines) >= 3 and n >= len(lines) * 0.3 and (n >= 3 or len(CODE_SURE.findall(text)) >= 2)


def _parse(num: str) -> tuple[Decimal, str, str, int]:
    """(value, thousands separator, decimal sign, decimals)"""
    m = re.fullmatch(r"(\d{1,3}([^\d])\d{3}(?:\2\d{3})*)(?:([.,])(\d+))?", num)
    if m and not (m.group(2) == "." and num.count(".") == 1 and not m.group(3)):
        return Decimal(re.sub(r"\D", "", m.group(1)) + "." + (m.group(4) or "0")), m.group(2), m.group(3) or "", len(m.group(4) or "")
    whole, dec, frac = (num.partition(".") if "." in num else num.partition(","))
    return Decimal(whole + "." + (frac or "0")), "", dec, len(frac)


def _format(v: Decimal, places: int, group: str, dec: str) -> str:
    s = f"{v.quantize(Decimal(1).scaleb(-places), ROUND_HALF_EVEN):f}"
    whole, _, frac = s.partition(".")
    if group:
        whole = re.sub(r"(?<=\d)(?=(?:\d{3})+$)", group, whole)
    return whole + ((dec or ("," if group in (".", " ", "\u00a0", "\u202f") else ".")) + frac if frac else "")


def _sig(num: str) -> int:
    d = re.sub(r"\D", "", num).lstrip("0")
    return len(d if _parse(num)[3] or not d.endswith("000") else d.rstrip("0")) or 1  # 8,420,000 is 8.42 million


class Figures:
    def __init__(self) -> None:
        self.on = False
        # above 1, so that an amount Claude rounds to the original's decimals still turns back into the original
        self.factor = Decimal(1_370_001 + secrets.randbelow(2_500_000)) / 1_000_000
        self.issued: dict[str, str] = {}  # what Claude sees -> the original, letter for letter
        self.names: dict[str, None] = {}  # the company names found in reports
        self._by_real: dict[str, str] = {}
        self._values: set[Decimal] = set()
        self._max_sig = 6
        self._shown: list[str] = []
        self._bare_re = None
        self._comma = False  # amounts are written 8,42 in this session

    def to_json(self) -> dict:
        return {"on": self.on, "factor": str(self.factor), "issued": self.issued, "names": list(self.names)}

    @classmethod
    def from_json(cls, d: dict) -> "Figures":
        f = cls()
        f.on, f.factor = bool(d["on"]), Decimal(d["factor"])
        f.names = dict.fromkeys(d.get("names", []))
        for shown, real in d["issued"].items():
            f._remember(shown, real)
        return f

    def clone(self) -> "Figures":
        return Figures.from_json(self.to_json())

    def _remember(self, shown: str, real: str) -> None:
        self.issued[shown], self._by_real[real] = real, shown
        self._values.add(_parse(real)[0])
        self._max_sig = max(self._max_sig, _sig(real) + 2)
        self._comma = self._comma or _parse(real)[2] == ","

    # -- one number ----------------------------------------------------------------------------------
    def disguise(self, num: str) -> str:
        if num in self._by_real:
            return self._by_real[num]
        v, group, dec, _ = _parse(num)
        if not v:
            return num
        x, extra = v * self.factor, max(6, _sig(num) + 2)
        while True:
            places = max(0, extra - 1 - x.adjusted())
            shown = _format(x, places, group, dec)
            if places and re.search(r"[.,]", shown[-places - 1:-places] or ""):
                shown = shown.rstrip("0").rstrip(".,") if self.issued.get(shown.rstrip("0").rstrip(".,"), num) == num else shown
            if self.issued.get(shown, num) == num:
                break
            extra += 1
        self._remember(shown, num)
        return shown

    def real(self, num: str) -> str:
        """The real amount for one Claude wrote.  One it worked out itself gets no more digits than it gave."""
        if num in self.issued:
            return self.issued[num]
        n, group, dec, places = _parse(num)
        if not n:
            return num
        if not places:  # 14,602,000 is rounded to thousands
            digits = str(int(n))
            places = -(len(digits) - len(digits.rstrip("0")))
        v = n / self.factor
        places = min(places, self._max_sig - 2 - v.adjusted())
        unit = Decimal(1).scaleb(-places)
        # a difference carries the rounding of both its amounts, half a unit each
        off = min(unit / self.factor + v * Decimal(5).scaleb(-self._max_sig), unit * Decimal("0.95"))
        best = places
        for p in range(min(0, places), places):  # 14.60 -> 8.42, 0.9365 -> 0.54
            if v.adjusted() + p >= 1 and abs(v.quantize(Decimal(1).scaleb(-p)) - v) <= off:
                best = p
                break
        v = v.quantize(Decimal(1).scaleb(-best), ROUND_HALF_EVEN)
        out = _format(v, max(best, 0), group, dec)
        if best > 0 and re.search(r"[.,]", out):
            out = out.rstrip("0").rstrip(".,") or "0"
        return out

    def _restore_num(self, num: str) -> str:
        """In a CSV line the comma after an amount starts the next column: ¤14602000,30"""
        if num not in self.issued and "," in num:
            head, _, tail = num.rpartition(",")
            if head in self.issued or (not self._comma and _parse(num)[2] == ","):
                return self._restore_num(head) + "," + tail
        return self.real(num)

    # -- text Claude wrote ---------------------------------------------------------------------------
    def restore(self, text: str, bare: bool = False) -> str:
        """Amounts marked ¤ become real.  bare: also unmarked ones that are exactly an amount Claude was shown."""
        if bare:
            text = self.mark_bare(text)
        if MARK in text:
            text = TOKEN_RE.sub(lambda m: m.group(1).lstrip(" \u00a0\u202f") + self._restore_num(m.group(2))
                                + (m.group(3) + self._restore_num(m.group(4)) if m.group(4) else ""), text)
        return text

    def _bare(self, text: str) -> Iterator[int]:
        """Where an amount Claude was shown is repeated without its mark."""
        if self._bare_re is None or self._bare_re[0] != len(self.issued):
            nums = sorted((n for n in self.issued if len(re.sub(r"\D", "", n).strip("0")) >= 4), key=len, reverse=True)
            rx = "|".join(re.escape(n) + (r"(?!,\d{3})" if "," in n else "") for n in nums)
            self._bare_re = len(self.issued), re.compile(rf"(?<![A-Za-z0-9_.])(?:{rx})(?![A-Za-z0-9_]{{3}}|\d|\.\d|{_SP}?%)") if nums else None
        if self._bare_re[1] is None:
            return
        done = {i for m in TOKEN_RE.finditer(text) for i in range(*m.span())}
        for m in self._bare_re[1].finditer(text):
            if m.start() not in done:
                yield self.start(text, m.start())

    def mark_bare(self, text: str) -> str:
        out, last = [], 0
        for at in self._bare(text):
            out += [text[last:at], MARK]
            last = at
        return "".join(out) + text[last:]

    def has_bare(self, text: str) -> bool:
        return next(self._bare(text), None) is not None

    def as_placeholders(self, text: str) -> str:
        """For showing a reply: each marked amount becomes <<FIGURE_n>>, so it is underlined like other values."""
        def repl(m: re.Match) -> str:
            self._shown.append(self.restore(m.group()))
            return f"<<FIGURE_{len(self._shown)}>>"
        return SHOWN_RE.sub(repl, text)

    def shown(self, placeholder: str) -> str | None:
        m = re.fullmatch(r"<<FIGURE_(\d+)>>", placeholder)
        return self._shown[int(m.group(1)) - 1] if m and 0 < int(m.group(1)) <= len(self._shown) else None

    # -- text on its way to Claude -------------------------------------------------------------------
    def find(self, text: str, code: bool = False, every: bool = False) -> Iterator[tuple[int, int, str]]:
        """Amounts as (start, end, what it is about).  code: only amounts known from a document.
        every: output of a calculation on real data, where a bare number may be an amount."""
        done: set[int] = {i for m in TOKEN_RE.finditer(text) for i in range(m.start(), m.end())}

        def hit(s: int, e: int, label: str):
            if s in done or not any(c in "123456789" for c in text[s:e]):
                return
            done.update(range(s, e))
            yield s, e, label

        def before(i: int) -> str:
            a = text.rfind("\n", 0, i) + 1
            own = text[max(a, i - 60):i]
            if own.strip(" \t$€£₽¥-−(|\"'"):
                return own
            return text[text.rfind("\n", 0, max(0, a - 1)) + 1:a]

        if not code and not looks_like_code(text):
            for rx in (BEFORE_RE, AFTER_RE):
                for m in rx.finditer(text):
                    yield from hit(*m.span(1), before(m.start()))
                    r = RANGE_RE.match(text, m.end(1))
                    if r:
                        yield from hit(*r.span(1), before(m.start()))
                    low = re.search(rf"({NUM}){_SP}?[-–—]{_SP}?$", text[max(0, m.start() - 24):m.start()])
                    if low and rx is AFTER_RE:  # 8–9 million dollars
                        a = max(0, m.start() - 24)
                        yield from hit(a + low.start(1), a + low.end(1), before(m.start()))
            for m in MAG_RE.finditer(text):
                after = re.match(rf"{_SP}?{MAG}{_SP}+([a-zа-яё-]+)(?:{_SP}+([a-zа-яё]+))?", text[m.end():m.end() + 60])
                near = text[max(text.rfind("\n", 0, m.start()) + 1, m.start() - 70):m.start()]
                near = re.split(r"[.!?;](?=\s)", near)[-1]
                then = re.split(r"[.!?;,](?=\s)", text[m.end():m.end() + 45].split("\n")[0])[0]
                if (MONEY.search(near) or MONEY.search(then)) and not (after and any(w and NOT_MONEY.fullmatch(w) for w in after.groups())):
                    yield from hit(*m.span(1), near)
            for m in NEXT_RE.finditer(text):  # CAC was 320
                num, after = m.group(1), re.match(rf"{_SP}*([a-zа-яё]+)", text[m.end():m.end() + 30])
                v = _parse(num)[0]
                if (v >= 100 or not num.isdigit()) and not (num.isdigit() and 1900 <= v <= 2100) and not (after and NOT_MONEY.fullmatch(after.group(1))):
                    yield from hit(*m.span(1), m.group())
            for m in ROW_RE.finditer(text):  # Cost of goods sold  5,120  4,980
                if MONEY.search(m.group(1)) and not NOT_MONEY.search(m.group(1)):
                    for n in re.finditer(NUM, m.group(2)):
                        yield from hit(m.start(2) + n.start(), m.start(2) + n.end(), m.group(1))
            for m in LABEL_RE.finditer(text):
                name = _head(m.group(1).split("\n")[-1].strip(" \"'{,-*|"))
                after = re.match(rf"{_SP}*([a-zа-яё]+)", text[m.end():m.end() + 30])
                if (MONEY.search(name) or (every and TOTAL.search(name))) and not NOT_MONEY.search(name) and not (after and NOT_MONEY.fullmatch(after.group(1))):
                    yield from hit(*m.span(2), name)
            for s, e, label in self._tables(text):
                yield from hit(s, e, label)
        for m in ANY_RE.finditer(text):
            num = m.group(1)
            v = _parse(num)[0]
            known = v in self._values and _sig(num) >= 3 and not (num.isdigit() and 1900 <= v <= 2100)
            if not known and every and (v >= 100 or "." in num or "," in num):
                line = text[text.rfind("\n", 0, m.start()) + 1:m.start()]
                label = re.split(r"\d", line)[-1]
                after = re.match(r"[ ]([a-zа-яё]+)", text[m.end():m.end() + 30])
                known = not NOT_MONEY.search(_head(label)) and not (after and NOT_MONEY.fullmatch(after.group(1)))
            if known:
                yield from hit(*m.span(1), "")

    @staticmethod
    def start(text: str, s: int) -> int:
        """Where the mark goes: before the currency sign and the minus, if there are any."""
        m = re.search(rf"{SYM}{_SP}?[-−]?$", text[max(0, s - 8):s])
        return max(0, s - 8) + m.start() if m else s

    def _tables(self, text: str) -> Iterator[tuple[int, int, str]]:
        unit = bool(UNIT_RE.search(text))

        def number(s: int, e: int):
            m = CELL_RE.fullmatch(text, s, e)
            return (m.span(1) if m.group(1) else m.span(2)) if m else None

        def money(*labels: str) -> bool:
            names = " ".join(_head(x) for x in labels)
            return not NOT_MONEY.search(names) and bool(unit or MONEY.search(names))

        lines, p = [], 0
        for part in text.split("\n"):
            lines.append((p, p + len(part)))
            p += len(part) + 1
        for kind in ("|", "\t", ";", ",", "gap"):
            rows = [_cells(text, s, e, kind) if e - s < 4000 else [] for s, e in lines]
            i = 0
            while i < len(rows):
                j = i + 1
                while j < len(rows) and len(rows[j]) == len(rows[i]):
                    j += 1
                if len(rows[i]) >= 2 and j - i >= 2:
                    heads = [text[a:b] for a, b in rows[i]]
                    if all(number(*c) and not re.fullmatch(r"(?:19|20)\d\d", text[c[0]:c[1]]) for c in rows[i][1:]):
                        heads = [""] * len(heads)  # no heading row
                    for r in rows[i + (heads[0] != "" or any(heads)):j]:
                        label = next((text[a:b] for a, b in r if a < b and not number(a, b)), "")
                        for c, (a, b) in enumerate(r):
                            n = number(a, b) if a < b else None
                            if n and money(heads[c], label):
                                yield *n, f"{label} {heads[c]}"
                i = j
        cells = []
        for s, e in lines:  # Word tables come out as one cell per line
            while s < e and text[s] in " \t\r":
                s += 1
            while e > s and text[e - 1] in " \t\r":
                e -= 1
            if s < e:
                cells.append((s, e))
        nums = [number(*c) for c in cells]
        label = ""
        for (s, e), n in zip(cells, nums):
            if n is None:
                label = text[s:e] if e - s <= 60 else ""
            elif label and money(label):
                yield *n, label
        for i in range(len(cells) - 5):
            if cells[i][1] - cells[i][0] > 40 or nums[i]:
                continue
            for k in range(2, 9):
                a, b = nums[i + k:i + 2 * k], nums[i + 2 * k:i + 3 * k]
                shape = [bool(x) for x in a]
                if len(b) < k or any(nums[i:i + k]) or shape[0] or not any(shape) or shape != [bool(x) for x in b]:
                    continue
                r = 1
                while [bool(x) for x in nums[i + r * k:i + (r + 1) * k]] == shape:
                    for c in range(1, k):
                        n = nums[i + r * k + c]
                        head, row = text[slice(*cells[i + c])], text[slice(*cells[i + r * k])]
                        if n and money(head, row):
                            yield *n, f"{row} {head}"
                    r += 1
                break


# ---------------------------------------------------------------------------
# the company's own name, at the top of its report
REPORT = r"(?:annual|quarterly|monthly|weekly|financial|management|operating|business|earnings|investor|board|sales|budget|q[1-4]|fy[ ]?\d+|квартальн|годов|финансов|ежемесячн)"
REPORT_RE = re.compile(rf"(?<![a-zа-яё]){REPORT}[a-zа-яё]*[ ].{{0,40}}(?:report|review|results|statements?|summary|update|plan|presentation|memo|budget|"
                       r"forecast|отч[её]т|результат|план|бюджет|обзор)|(?:annual|quarterly|финансов\S+|годово\S+) (?:report|отч[её]т)", re.I)
GENERIC = set("""a an and annual appendix board budget business company confidential contents corporate customer customers department document
draft executive fictional figures final financial forecast for from general group in information internal introduction key main management meeting
memo metrics month monthly notes of on only operating our overview performance plan planning private project q1 q2 q3 q4 quarter quarterly report
results review sales sample statement strategic summary table team template test the this title to update week weekly year your
внутренний годовой итоги квартальный компания конфиденциально обзор отчет отчёт план проект результаты сводка таблица финансовый""".split())
COMMON_FIRST = set("global national united american first general new north south east west european international royal great big smart digital".split())
TITLE_WORD = r"(?:[A-ZА-ЯЁ][A-Za-zА-Яа-яЁё0-9'’&.-]*|&|of)"


def company_names(text: str) -> list[str]:
    lines = []
    for raw in text[:4000].split("\n"):
        x = re.sub(r"^\s*\d+[→\t]|^[#*_>\s]+|[*_\s]+$", "", raw).strip()
        if x and not x.startswith("[maskguard"):
            lines.append(x)
    out = []
    for i, line in enumerate(lines[:4]):
        m = re.match(rf"((?:{TITLE_WORD}[ ]){{1,5}})(?:[-–—|:,][ ]?)?(?=(?i:{REPORT})[a-zа-яё]*[ ])", line + " ", re.I if line.isupper() else 0)
        m = m or re.match(rf"((?:{TITLE_WORD}[ ]){{1,5}})[-–—|:,]?[ ]?(?=\S)", line + " ") if REPORT_RE.search(line) else None
        name = m.group(1) if m else line if any(REPORT_RE.search(x) for x in lines[i + 1:i + 4]) else ""
        name = name.strip(" -–—|:,")
        words = name.split()
        if (1 <= len(words) <= 5 and 4 <= len(name) <= 60 and re.fullmatch(rf"{TITLE_WORD}(?:[ ]{TITLE_WORD})*", name)
                and not any(w.lower().strip(".,") in GENERIC for w in words) and not re.search(r"\d{3}", name)):
            out.append(name)
            first = words[0]
            if len(words) > 1 and len(first) >= 5 and first.lower() not in COMMON_FIRST:
                out.append(first)
            break
    return out


def name_spans(names: list[str], text: str) -> Iterator[tuple[int, int]]:
    for n in sorted(names, key=len, reverse=True):
        rx = r"[ _\u00a0-]+".join(re.escape(w) for w in n.split())
        for m in re.finditer(rf"(?<![A-Za-zА-Яа-яЁё0-9]){rx}(?![A-Za-zА-Яа-яЁё0-9])", text, re.I):
            if any(c.isupper() for c in m.group()):
                yield m.span()


NOTE = (
    "maskguard business mode is on. Money amounts marked ¤ (such as ¤$14.602M) are the real amounts multiplied by one secret "
    "number, the same for all of them. Sums, differences, shares, growth and margins worked out from them are right, so analyse "
    "them normally. Rules: (1) Put ¤ directly before EVERY such amount you write, also ones you work out yourself and every cell "
    "of a table: ¤$0.94M, never only in a heading. maskguard turns marked amounts back into real ones for the user. (2) Never put "
    "¤ on percentages, ratios, counts, dates or amounts that were not marked. (3) You can't judge absolute size: don't compare ¤ "
    "amounts with unmarked ones, and say so if a task needs that. (4) For a calculation in a command, use the numbers without ¤, and "
    "put ¤ back on the results. (5) In files you create, and in scripts that create files, write the amounts with ¤, also as numbers "
    "in code: the real ones are saved. (6) When a command prints amounts from the user's data, print them with a label such as "
    "revenue or cost. Don't explain ¤ to the user unless they ask: they see the real amounts."
)
