"""More detectors, as one table of rules shared with the mask pad.

Each rule is (detector, TYPE, pattern, flags, check). Group 1 is the private value; the label around it
stays readable. `tools/sync_pad.py` writes the same table into pad/maskpad.html, so a pattern must mean the
same in Python and JavaScript: no inline flags, no \\b or \\w, no named groups, only the flag "i".
`check` names a function in CHECKS here and in the pad (tests/test_more_detectors.py compares the two).

A value found here is hidden everywhere in the session, so precision matters: most rules need a label.
"""
from __future__ import annotations

import re
from collections.abc import Iterator

L = "A-Za-zА-Яа-яЁёÀ-ɏ"
B = rf"(?<![{L}0-9_])"  # start / end of a word
E = rf"(?![{L}0-9_])"
_ = r"[ \t]*"
S = r"[ \t]+"
IS = rf"{_}(?:[:=#№—–-]|is(?={S}))?{_}"  # "label: value", "label is value", "label value"
COLON = rf"{_}[:=—–-]{_}"
NO = rf"(?:[ \t_-]*(?:number|num|no\.?|nr\.?|id|code|номер|№|#))"


def _w(words: str) -> str:
    """Words in either case for their first letter, for patterns that can't ignore case."""
    return re.sub(rf"(?<![{L}\\])([a-zа-яё])", lambda m: f"[{m[1].upper()}{m[1]}]", words)


# a name: Jane, O'Neil, McDonald, Anna-Maria, J. / Анна, Салтыков-Щедрин
EN = (r"[A-ZÀ-Þ](?:['’][A-Z])?[a-zß-ɏ]+(?:[A-Z][a-z]+)?"
      r"(?:-[A-ZÀ-Þ][a-zß-ɏ]+)?")
RU = r"[А-ЯЁ][а-яё]+(?:-[А-ЯЁ][а-яё]+)?"
N1 = rf"(?:{EN}(?:{S}(?:[A-Z]\.{S})?{EN}){{0,2}}|{RU}(?:{S}{RU}){{0,2}})"
N2 = rf"(?:{EN}(?:{S}(?:[A-Z]\.{S})?{EN}){{1,2}}|{RU}(?:{S}{RU}){{1,2}})"
NE = rf"(?![{L}0-9_])"
EMAILISH = r"[A-Za-z0-9][A-Za-z0-9._%+-]{0,63}@[A-Za-z0-9]"
PHONEISH = r"\+?[(\d][\d ()-]{8,17}\d"
PEOPLE = _w(r"full name|first name|last name|surname|customer|client|patient|employee|candidate|applicant|tenant|"
            r"landlord|buyer|seller|beneficiary|recipient|sender|contact(?: person)?|manager|director|ceo|cfo|"
            r"account holder|cardholder|signed by|prepared by|attn\.?|attention|"
            r"фио|имя|фамилия|клиент|пациент|сотрудник|сотрудница|кандидат|заявитель|арендатор|арендодатель|"
            r"покупатель|продавец|получатель|отправитель|контактное лицо|менеджер|директор|руководитель|"
            r"представитель|владелец|подписал|подписала").replace(" ", S)
BANKY = r"[A-Z]{4}[A-Z]{2}[A-Z0-9]{2}(?:[A-Z0-9]{3})?"
CUR = r"(?:US\$|[$€£₽¥]|(?:usd|eur|gbp|rub|chf|cad|aud)" + E + r")"
AMOUNT = (rf"((?:{CUR}{_})?\d(?:[\d]|[ ,.'’](?=\d)){{0,14}}(?:{_}(?:k|тыс\.?|млн\.?)(?![{L}0-9_]))?"
          rf"(?:{_}(?:[$€£₽¥]|(?:usd|eur|gbp|rub|руб(?:лей|ля|\.)?|р\.|dollars|euros|pounds){E}))?)")
MEDS = "prozac|zoloft|xanax|lexapro|ritalin|adderall|viagra|insulin|metformin|lipitor|atorvastatin|lisinopril|levothyroxine|amlodipine|omeprazole|losartan|gabapentin|sertraline|fluoxetine|escitalopram|citalopram|paroxetine|venlafaxine|duloxetine|bupropion|wellbutrin|cymbalta|lithium|quetiapine|seroquel|risperidone|olanzapine|aripiprazole|abilify|diazepam|valium|lorazepam|ativan|alprazolam|clonazepam|zolpidem|ambien|methadone|suboxone|buprenorphine|oxycodone|hydrocodone|morphine|tramadol|fentanyl|codeine|warfarin|eliquis|xarelto|prednisone|humira|ozempic|wegovy|mounjaro|semaglutide|methotrexate|tamoxifen|truvada|biktarvy|antidepressants?|antipsychotics?|chemotherapy|инсулин|метформин|прозак|антидепрессант[а-яё]*|ксанакс|диазепам|трамадол|варфарин"
DATE = (r"(?:\d{1,2}[./-]\d{1,2}[./-](?:\d{4}|\d{2})|\d{4}[./-]\d{1,2}[./-]\d{1,2}|"
        r"\d{1,2}(?:st|nd|rd|th)?[ \t]+(?:of[ \t]+)?[a-zа-яё]{3,9}\.?,?[ \t]+\d{4}|[a-z]{3,9}\.?[ \t]+\d{1,2}(?:st|nd|rd|th)?,?[ \t]+\d{4})")
DOC_VALUE = r"((?=[^\s]*\d[^\s]*\d[^\s]*\d)[A-ZА-ЯЁa-zа-яё0-9][A-ZА-ЯЁa-zа-яё0-9/_-]{2,30}[A-ZА-ЯЁa-zа-яё0-9])" + E

RULES: list = [
    # --- people ---------------------------------------------------------------------------------------
    ("people", "PERSON", rf"{B}(?:Mr|Mrs|Ms|Miss|Mx|Dr|Prof|Professor|Sir|Madame)\.?{S}({N1}){NE}", "", "name"),
    ("people", "PERSON", rf"{B}(?:[Гг]-(?:н|на|ну|ном|жа|жи|же|жу|жой)|[Гг]осподин[а-яё]*|[Гг]оспож[а-яё]+|[Гг]ражданин[а-яё]*|[Гг]ражданк[а-яё]+){S}({RU}(?:{S}{RU}){{0,2}}){NE}", "", "name"),
    ("people", "PERSON", rf"{B}(?:Hi|Hello|Hey|Dear|Good{S}(?:morning|afternoon|evening)),?{S}({N1}){_}(?=[,!.:\n—–]|$)", "", "name"),
    ("people", "PERSON", rf"{B}(?:Привет|Здравствуйте|Здравствуй|Добрый{S}(?:день|вечер)|Доброе{S}утро|Дорогой|Дорогая),?{S}({RU}(?:{S}{RU}){{0,2}}){_}(?=[,!.:\n—–]|$)", "", "name"),
    ("people", "PERSON", rf"{B}(?:{PEOPLE})(?:{S}(?:name|имя))?{COLON}({N2}){NE}", "", "name"),
    ("people", "PERSON", rf"{B}(?:{_w('full name|first name|last name|surname|фио|имя|фамилия').replace(' ', S)}){COLON}({N1}){NE}", "", "name"),
    ("people", "PERSON", rf"{B}(?:{_w('директор|руководитель|менеджер')}[а-яё]*){S}({RU}{S}{RU}){NE}", "", "name"),
    # next to their email or phone, as in lists, signatures and mail headers
    ("people", "PERSON", rf"{B}({N2}){_}[\"”»]?{_}[,;:|<(\t–—-]{{1,3}}{_}(?={EMAILISH}|<<EMAIL_|{PHONEISH}|<<PHONE_)", "", "name"),
    ("people", "PERSON", rf"{B}(?:(?:[Bb]est|[Kk]ind|[Ww]arm){S}[Rr]egards|[Rr]egards|[Ss]incerely|[Yy]ours{S}(?:truly|sincerely|faithfully)|[Cc]heers|[Bb]est{S}wishes|[Сс]{S}уважением),?{_}(?:\r?\n{_}){{1,2}}({N1}){_}(?=[\r\n,]|$)", "", "name"),

    # --- companies ------------------------------------------------------------------------------------
    ("companies", "ORGANIZATION", rf"{B}([A-Z][A-Za-z0-9&'’.-]{{0,40}}(?:{S}(?:&{S})?[A-Z][A-Za-z0-9&'’.-]{{0,40}}){{0,3}},?{S}(?:Inc|LLC|Ltd|Limited|Corp|Corporation|GmbH|PLC|LLP|AG|S\.A\.|B\.V\.|Pty){E}\.?)", "", "org"),
    ("companies", "ORGANIZATION", rf"{B}(?:ООО|ПАО|ОАО|ЗАО|АО|ИП){S}({RU}(?:{S}{RU}){{0,2}}){NE}", "", ""),

    # --- contacts -------------------------------------------------------------------------------------
    ("local_phone", "PHONE", r"(?<![\d+.A-Za-z_(-])(8[ -]?(?:\(\d{3,4}\)|[3489]\d{2})[ -]?\d{2,3}[ -]\d{2}[ -]?\d{2}|89\d{9}|8\([3489]\d{2}\)\d{7})(?![\d.-]\d|\d)", "", "d11"),
    ("local_phone", "PHONE", rf"{B}(?:(?:tele)?phone|tel|mobile|mob|cell|fax|whatsapp|viber|телефон[а-яё]*|тел|моб|мобильный|факс|ватсап)(?:{S}(?:number|no|номер))?\.?{_}[:=#№-]?{_}(\+?[(\d][\d ()-]{{4,18}}\d)(?![\d.]\d|\d)", "i", "d6"),
    ("social", "SOCIAL_ACCOUNT", rf"{B}(?:telegram|tg|instagram|insta|twitter|tiktok|skype|snapchat|discord|facebook|wechat|vk|телеграм[а-яё]*|инстаграм[а-яё]*|тг|вк|скайп)(?:{S}(?:id|handle|account|username|ник|аккаунт))?{_}[:=—–-]{_}(@?[A-Za-z0-9][A-Za-z0-9_.#-]{{2,40}}[A-Za-z0-9_]){E}", "i", "social"),
    ("social", "SOCIAL_ACCOUNT", rf"{B}(?:telegram|tg|instagram|insta|twitter|tiktok|discord|телеграм[а-яё]*|инстаграм[а-яё]*|тг){_}(@[A-Za-z0-9][A-Za-z0-9_.]{{2,40}}[A-Za-z0-9_]){E}", "i", ""),
    ("social", "SOCIAL_ACCOUNT", r"(?<![A-Za-z0-9-])(?:t\.me|telegram\.me|instagram\.com|facebook\.com|fb\.com|twitter\.com|x\.com|vk\.com|tiktok\.com|ok\.ru/profile|linkedin\.com/in|wa\.me)/(@?[A-Za-z0-9][A-Za-z0-9_.%-]{2,80}[A-Za-z0-9_])", "i", "social"),

    # --- places ---------------------------------------------------------------------------------------
    ("postcode", "ADDRESS", rf"{B}((?:[A-Z][a-z]+{S}){{0,2}}[A-Z][a-z]+,{_}(?:A[KLRZ]|C[AOT]|D[CE]|FL|GA|HI|I[ADLN]|K[SY]|LA|M[ADEINOST]|N[CDEHJMVY]|O[HKR]|PA|RI|S[CD]|T[NX]|UT|V[AT]|W[AIVY]){S}\d{{5}}(?:-\d{{4}})?)(?!\d)", "", ""),
    ("postcode", "ADDRESS", rf"{B}([A-Z]{{1,2}}\d[A-Z\d]?[ ]\d[ABD-HJLNP-UW-Z]{{2}}){E}", "", ""),
    ("postcode", "ADDRESS", rf"{B}(?:zip(?:{S}code)?|post(?:al)?[ ]?code|почтовый{S}индекс|индекс){_}[:=]{_}([A-Z0-9][A-Z0-9 -]{{2,8}}[A-Z0-9]){E}", "i", "d3"),
    ("postcode", "ADDRESS", rf"{B}((?:Apt|Apartment|Suite|Ste|Unit|Flat)\.?{S}#?\d{{1,5}}[A-Z]?){E}", "", ""),
    ("gps", "GPS_LOCATION", rf"{B}(?:gps|coordinates|coords|geo(?:location)?|lat(?:itude)?[ \t]*[,/][ \t]*lo?ng?(?:itude)?|координаты)(?:{S}(?:location|position|coordinates))?{_}[:=]?{_}[(\[]?(-?\d{{1,2}}\.\d{{2,}}°?[ \t]*[NS]?,?[ \t]+-?\d{{1,3}}\.\d{{2,}}°?|-?\d{{1,2}}\.\d{{2,}},-?\d{{1,3}}\.\d{{2,}})(?!\d)", "i", ""),
    ("gps", "GPS_LOCATION", r"(?:maps\.google\.[a-z.]{2,6}|google\.[a-z.]{2,6}/maps|maps\.apple\.com|yandex\.[a-z]{2,3}/maps)[^\s\"'<>]{0,200}?[@=](-?\d{1,3}\.\d{3,}(?:,|%2C)-?\d{1,3}\.\d{3,})", "i", ""),

    # --- documents, vehicles, devices -------------------------------------------------------------------
    ("documents", "PASSPORT", rf"{B}passport{NO}?{IS}(\d{{2}}[ ]?\d{{2}}[ ]?\d{{6}}){E}", "i", ""),
    ("documents", "DRIVER_LICENSE", rf"{B}(?:driver(?:['’]?s)?|driving){S}licen[cs]e{NO}?{IS}([A-Z0-9][A-Z0-9 -]{{4,18}}[A-Z0-9]){E}", "i", "d4"),
    ("documents", "DRIVER_LICENSE", rf"{B}(?:водительск[а-яё]+{S}(?:удостоверени[а-яё]+|прав[а-яё]*)|в/у){_}[:№-]*{_}(\d{{2}}[ ]?[\dА-Я]{{2}}[ ]?\d{{6}})(?!\d)", "i", ""),
    ("documents", "DOC_NUMBER", rf"{B}(?:contract|agreement|invoice|policy|claim|customer|client|member(?:ship)?|booking|reservation|order|loyalty|student|employee|patient|insurance(?:{S}policy)?){NO}{_}[:=#№-]*{_}{DOC_VALUE}", "i", "doc"),
    ("documents", "DOC_NUMBER", rf"{B}(?:договор[а-яё]*|контракт[а-яё]*|соглашени[а-яё]+|полис[а-яё]*(?:{S}(?:омс|дмс|осаго|каско))?|заказ[а-яё]*|накладн[а-яё]+|сч[её]т-фактур[а-яё]+|дел[оау]|заявк[а-яё]+|акт[а-яё]*)(?:{S}(?:номер|N)|{_}№){_}[:]?{_}{DOC_VALUE}", "i", "doc"),
    ("documents", "EMPLOYEE_ID", rf"{B}((?:[A-Z0-9]{{1,6}}[-_]){{0,2}}(?:EMP|EMPL|EMPLOYEE|STAFF)[-_]?\d{{3,10}}){E}", "", ""),
    ("documents", "EMPLOYEE_ID", rf"{B}(?:табельн[а-яё]+{S}номер[а-яё]*|таб\.{_}(?:№|номер)){_}[:=№#-]*{_}{DOC_VALUE}", "i", "doc"),
    ("documents", "MEDICAL_ID", rf"{B}(?:mrn|medical{S}record{NO}|health{S}(?:insurance|plan){NO}|medicare{NO}|nhs{NO}|полис[а-яё]*(?:{S}(?:омс|дмс))|енп|медицинск[а-яё]+{S}карт[а-яё]+){_}[:=#№-]*{_}([A-Z0-9][A-Z0-9 -]{{4,20}}[A-Z0-9]){E}", "i", "d5"),
    ("documents", "TAX_ID", rf"{B}(?:ein|vat(?:{NO})?|itin|fein){_}[:=#№-]*{_}([A-Z]{{0,3}}[ ]?\d[\d .-]{{5,14}}\d){E}", "i", "d7"),
    ("vehicles", "VIN", rf"{B}(?:vin(?:[ -]?(?:code|код|number))?|вин(?:-?код)?){IS}([A-HJ-NPR-Z0-9]{{17}}){E}", "i", ""),
    ("vehicles", "VIN", rf"{B}([A-HJ-NPR-Z0-9]{{17}}){E}", "", "vin"),
    ("vehicles", "LICENSE_PLATE", rf"{B}([АВЕКМНОРСТУХ][ ]?\d{{3}}[ ]?[АВЕКМНОРСТУХ]{{2}}[ ]?\d{{2,3}}){E}", "", ""),
    ("vehicles", "LICENSE_PLATE", rf"{B}(?:(?:licen[cs]e|number|registration|reg\.?){S}plate{NO}?|plate{NO}|гос\.?{_}номер[а-яё]*|номер{S}(?:автомобиля|машины)){_}[:=#№-]*{_}([A-ZА-ЯЁ0-9][A-ZА-ЯЁ0-9 -]{{2,9}}[A-ZА-ЯЁ0-9]){E}", "i", "d2"),
    ("devices", "MAC_ADDRESS", r"(?<![0-9A-Fa-f:-])((?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}|(?:[0-9A-Fa-f]{2}-){5}[0-9A-Fa-f]{2})(?![0-9A-Fa-f:-])", "", "mac"),
    ("devices", "DEVICE_ID", rf"{B}(?:imei|meid|iccid|imsi|udid|serial{NO}|s/n|серийный{S}номер)(?:[ \t]?\d(?=[ \t]*:))?{_}[:=#№-]*{_}((?=[A-Z0-9-]*\d[A-Z0-9-]*\d)[A-Z0-9][A-Z0-9-]{{6,40}}[A-Z0-9]){E}", "i", ""),

    # --- money ------------------------------------------------------------------------------------------
    ("bank", "BANK_CODE", rf"{B}(?:swift(?:[ /-]*bic)?|bic)(?:{S}code)?{COLON}({BANKY}){E}", "i", ""),
    ("bank", "BANK_CODE", rf"{B}(?:routing(?:{NO})?|aba(?:{NO})?){IS}(\d{{9}})(?!\d)", "i", "aba"),
    ("bank", "BANK_CODE", rf"{B}sort{S}code{IS}(\d{{2}}[ -]?\d{{2}}[ -]?\d{{2}})(?!\d)", "i", ""),
    ("salary", "SALARY", rf"{B}(?:(?:annual|monthly|base|gross|net|current|desired){S})?(?:salary|salaries|wages?|base{S}pay|compensation|зарплат[а-яё]*|заработн[а-яё]+{S}плат[а-яё]+|оклад[а-яё]*|з/п)(?:{S}(?:is|was|of|range|expectations?|в|составляет|составляла)){{0,2}}{_}[:=—–-]?{_}{AMOUNT}", "i", "d4k"),
    ("crypto", "CRYPTO_WALLET", r"(?<![0-9A-Za-z])(0x[0-9a-fA-F]{40})(?![0-9A-Za-z])", "", "eth"),
    ("crypto", "CRYPTO_WALLET", r"(?<![0-9A-Za-z])(bc1[02-9ac-hj-np-z]{11,71}|[13][1-9A-HJ-NP-Za-km-z]{25,33}|T[1-9A-HJ-NP-Za-km-z]{33})(?![0-9A-Za-z])", "", "btc"),
    ("crypto", "SEED_PHRASE", rf"{B}(?:(?:seed|recovery|mnemonic|secret|backup){S}phrase|mnemonic|seed{S}words|сид[- ]?фраз[а-яё]+){IS}[\"'“«`]?((?:[a-z]{{3,8}}[ ,]{{1,2}}){{11,23}}[a-z]{{3,8}}){E}", "i", ""),

    # --- health -----------------------------------------------------------------------------------------
    ("health", "DIAGNOSIS", rf"{B}(?:(?:medical|clinical|primary|patient(?:['’]?s)?){S}diagnosis{COLON}|diagnosis{COLON}(?=[A-TV-Z]\d\d(?:\.\d)?)|(?:was|were|been|is|am){S}diagnosed{S}with{S}|диагноз[а-яё]*{COLON})([^\s,.;:\n][^,;\n]{{1,60}}?)(?=[,;\n]|\.(?:\s|$)|$)", "i", ""),

    # --- secrets ----------------------------------------------------------------------------------------
    ("service_keys", "API_KEY", r"(?<![A-Za-z0-9_-])(SG\.[A-Za-z0-9_-]{16,32}\.[A-Za-z0-9_-]{30,64}|\d{8,10}:AA[A-Za-z0-9_-]{32,35}|AC[0-9a-f]{32}|SK[0-9a-f]{32}|key-[0-9a-f]{32}|do[opr]_v1_[0-9a-f]{64}|shp(?:at|ca|pa|ss)_[0-9a-fA-F]{32}|sq0(?:atp|csp)-[A-Za-z0-9_-]{22,43}|GOCSPX-[A-Za-z0-9_-]{20,40}|ya29\.[A-Za-z0-9_-]{20,}|pypi-[A-Za-z0-9_-]{50,}|dckr_pat_[A-Za-z0-9_-]{20,}|ATATT3[A-Za-z0-9_=-]{30,}|lin_api_[A-Za-z0-9]{30,}|ntn_[A-Za-z0-9]{30,}|secret_[A-Za-z0-9]{40,}|PMAK-[0-9a-f]{24}-[0-9a-f]{34}|dapi[0-9a-f]{32}|whsec_[A-Za-z0-9+/=]{20,}|y0_[A-Za-z0-9_-]{30,}|AQVN[A-Za-z0-9_-]{30,}|t1\.[A-Za-z0-9_=-]{20,}\.[A-Za-z0-9_=-]{40,}|(?:EAA)[A-Za-z0-9]{60,}|r8_[A-Za-z0-9]{30,}|gsk_[A-Za-z0-9]{40,}|xai-[A-Za-z0-9]{40,}|glsa_[A-Za-z0-9_]{30,}|hvs\.[A-Za-z0-9_-]{24,}|AGE-SECRET-KEY-1[0-9A-Z]{58})(?![A-Za-z0-9_-])", "", ""),
    ("service_keys", "SECRET_URL", r"https://(?:hooks\.slack\.com/(?:services|workflows)|(?:[a-z]+\.)?discord(?:app)?\.com/api/webhooks|[a-z0-9-]+\.webhook\.office\.com)/([A-Za-z0-9_/@-]{20,300})", "", ""),
    ("service_keys", "SECRET", r"[?&](?:sig|signature|x-amz-signature|x-amz-security-token|x-goog-signature|access_token|auth|api[_-]?key|key|password|pwd|code|session(?:id)?)=([A-Za-z0-9%+/=._~-]{12,2000})", "i", "d1"),
    ("service_keys", "SECRET", rf"{B}AccountKey=([A-Za-z0-9+/]{{40,}}={{0,2}})", "", ""),
    ("hostnames", "HOSTNAME", r"(?<![A-Za-z0-9.@_-])((?=[A-Za-z0-9.-]*[0-9-])(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.){1,5}(?:internal|corp|intranet|lan))(?![A-Za-z0-9_(-]|\.[A-Za-z0-9])", "", ""),

    # --- the same things said another way -------------------------------------------------------------
    ("phrases", "EMAIL", r"(?<![A-Za-z0-9._%+-])([A-Za-z0-9][A-Za-z0-9._%+-]{0,40}[ ]?(?:\[at\]|\(at\)|\{at\}|[ ]at[ ](?=[A-Za-z0-9-]+[ ]?(?:\[dot\]|\(dot\)|[ ]dot[ ])))[ ]?[A-Za-z0-9-]{1,40}(?:[ ]?(?:\.|\[dot\]|\(dot\)|\{dot\}|[ ]dot[ ])[ ]?[A-Za-z]{2,20}){1,3})(?![A-Za-z0-9-])", "i", ""),
    ("phrases", "SOCIAL_ACCOUNT", rf"{B}(?:telegram|skype|instagram|insta|discord|snapchat|tiktok|wechat|twitter|телеграм[а-яё]*|скайп[а-яё]*|инстаграм[а-яё]*)(?:{S}(?:id|handle|account|username|name))?{S}(?:is|это){S}(@?[A-Za-z0-9][A-Za-z0-9_.]{{2,40}}[A-Za-z0-9_]){E}", "i", "handle"),
    ("phrases", "PHONE", rf"{B}(?:(?:call|text|ring|reach|phone|contact|whatsapp|message)(?:{S}(?:me|us|him|her|them))?{S}(?:at|on)|(?:my|his|her|their|our){S}(?:new{S})?(?:phone{S}|cell{S}|mobile{S})?number(?:{S}is|{_}:)|(?:мой|его|её|ее|их|наш){S}(?:новый{S})?(?:номер|телефон)(?:{S}телефона)?{_}[:—–-]?|звоните(?:{S}(?:мне|нам))?(?:{S}(?:на|по))?(?:{S}номер)?){S}(\+?[(\d][\d ()-]{{5,18}}\d)(?![\d.]\d|\d)", "i", "d7"),
    ("phrases", "PHONE", r"(?<![\d.+A-Za-z_-])(00[1-9]\d{0,2}[ -]\(?\d{1,4}\)?(?:[ -]\d{2,4}){2,4})(?![\d-])", "", "d7"),
    ("phrases", "CREDIT_CARD", rf"{B}(?:(?:credit{S}|debit{S}|bank{S})?card(?:{NO})?|карт[а-яё]*(?:{S}(?:номер|№))?|номер{S}карт[а-яё]*){IS}(\d{{4}}(?:[ -]?\d{{4}}){{2}}[ -]?\d{{1,7}})(?![\d-])", "i", ""),
    ("phrases", "IBAN", rf"{B}iban{NO}?{IS}([A-Z]{{2}}\d{{2}}[ ]?[A-Z0-9]{{4}}(?:[ ]?(?=[A-Z]{{0,3}}\d)[A-Z0-9]{{4}}){{1,6}}(?:[ ]?(?=[A-Z]{{0,2}}\d)[A-Z0-9]{{1,3}})?){E}", "i", "d7"),
    ("phrases", "SSN", rf"{B}(?:ssn|social{S}security(?:{S}(?:number|no\.?|#))?){IS}(\d{{3}}[ -]?\d{{2}}[ -]?\d{{4}})(?![\d-])", "i", ""),
    ("phrases", "NATIONAL_ID", rf"{B}(?:снилс|иин|жсн){_}[:=№#—–-]*{_}(\d{{3}}[ -]?\d{{3}}[ -]?\d{{3}}[ -]?\d{{2,3}})(?!\d)", "i", ""),
    ("phrases", "PASSPORT", rf"{B}passports?{NO}?{_}(?:is|[:=#№—–-])?{_}((?=[A-Z0-9]*\d[A-Z0-9]*\d[A-Z0-9]*\d)[A-Z0-9]{{6,9}}){E}", "i", "d4"),
    ("phrases", "PASSPORT", rf"{B}загран(?:ичн[а-яё]+{S})?паспорт[а-яё]*{_}[:№—–-]*{_}(\d{{2}}[ ]?№?[ ]?\d{{7}})(?!\d)", "i", ""),
    ("phrases", "PASSPORT", rf"{B}сери[яи]{_}:?{_}(\d{{2}}[ ]?\d{{2}},?[ ]?(?:№|номер|n)?[ ]?:?[ ]?\d{{6}})(?!\d)", "i", ""),
    ("phrases", "DATE_OF_BIRTH", rf"{B}(?:born(?:{S}on)?|birth{_}date|date{S}of{S}birth|birthday|dob|день{S}рождения|дата{S}рождения){_}(?:is|was|[:=—–-])?{_}({DATE}){E}", "i", ""),
    ("phrases", "DATE_OF_BIRTH", rf"(?<![\d.])(\d{{1,2}}\.\d{{1,2}}\.\d{{4}}){_}(?:г\.?{_}р\.?|года{S}рождения)", "i", ""),
    ("people", "PERSON", rf"{B}[Mm]y{S}name{S}is{S}([a-z]{{2,}}(?:[ -][a-z]{{2,}}){{1,2}}){_}(?=[.,!\n]|$)", "", "lowname"),
    ("people", "PERSON", rf"{B}(?:[Pp]atient|customer|client|employee|tenant|applicant|candidate|colleague|coworker|neighbou?r|husband|wife|boyfriend|girlfriend|doctor|lawyer){S}({N2}){NE}(?!{S}[A-ZА-ЯЁ])", "", "person"),
    ("people", "PERSON", rf"{B}(?:ФИО|[Пп]ациент[а-яё]*|[Кк]лиент[а-яё]*|[Сс]отрудни[а-яё]+|[Кк]оллег[а-яё]+|[Вв]рач[а-яё]*){S}({RU}{S}{RU}(?:{S}{RU})?){NE}", "", "person"),
    ("postcode", "ADDRESS", rf"{B}(\d{{1,5}}[A-Za-z]?{S}(?:[A-Z][a-z]+\.?{S}){{1,4}}(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Lane|Ln|Drive|Dr|Court|Ct|Way|Place|Pl|Terrace|Parkway|Pkwy|Square|Sq){E}\.?(?:,?{S}(?:Apt|Apartment|Suite|Ste|Unit|Flat|Floor|#)\.?{_}#?[A-Za-z0-9-]{{1,6}})?)", "", ""),
    ("postcode", "ADDRESS", rf"{B}((?:[A-ZÄÖÜ][a-zäöüß]+[ -])?[A-ZÄÖÜ][a-zäöüß]*(?:straße|strasse|str\.|platz|allee|gasse){S}\d{{1,4}}[a-z]?(?:,{_}\d{{4,5}}{S}[A-ZÄÖÜ][a-zäöüß]+)?)(?![0-9])", "", ""),
    ("postcode", "ADDRESS", rf"{B}(\d{{1,4}}(?:{S}bis)?,?{S}(?:rue|avenue|boulevard|chemin|impasse|quai|allée){S}(?:(?:de|du|des|la|le|les){S}|l['’]|d['’]){{0,3}}[A-ZÀ-Þ][A-Za-zÀ-ɏ-]+(?:{S}[A-ZÀ-Þ][A-Za-zÀ-ɏ-]+){{0,2}})", "", ""),
    ("postcode", "ADDRESS", rf"{B}((?:Calle|Avenida|Via|Viale|Piazza|Corso|Rua|Plaza){S}(?:(?:de|del|della|di|da|la|las|los){S}){{0,2}}[A-ZÀ-Þ][A-Za-zÀ-ɏ]+(?:{S}[A-ZÀ-Þ][A-Za-zÀ-ɏ]+){{0,2}},?{S}\d{{1,4}})(?!\d)", "", ""),
    ("postcode", "ADDRESS", rf"{B}(?:(?:home|mailing|billing|shipping|delivery|street|postal|residential){S})?address(?:{S}is)?{COLON}([^\n;|<>{{}}\"]{{6,120}}[^\s;|<>{{}}\".,])", "i", "addr"),
    ("postcode", "ADDRESS", rf"{B}адрес(?:{S}[а-яё]+){{0,2}}{COLON}([^\n;|<>{{}}\"]{{6,120}}[^\s;|<>{{}}\".,])", "i", "addr"),
    ("phrases", "PASSWORD", rf"{B}(?:pass|pw|psw|пасс){_}[:=]{_}([^\s\"'`,;]{{4,64}})", "i", "pw"),
    ("phrases", "PASSWORD", rf"{B}(?:password|passcode|pin|пароль|пин-?код){S}(?:for|to|of|от|для|к|на){S}[^.:;\n\"]{{1,40}}?(?:{S}is{S}|{COLON})[\"'`«]?([^\s\"'`,;»]{{4,64}})", "i", "pw"),
    ("phrases", "PASSWORD", rf"{B}(?:passphrase|кодовая{S}фраза){IS}([a-zа-яё]+(?:[ -][a-zа-яё]+){{2,11}}){_}(?=[.,\n]|$)", "i", "phrase"),
    ("phrases", "URL_CREDENTIALS", r"(?<![A-Za-z0-9-])(?:-u|--user)[ =][\"']?((?!allow:|deny:)[A-Za-z][^\s:\"'<>{}]{1,60}:[^\s\"'<>{}]{3,100})", "", ""),
    ("phrases", "PASSWORD", rf"{B}(?:login|user(?:name)?|логин){_}[/&+]{_}(?:password|pass|pwd|пароль){_}[:=—–-]{_}([^\s/,;]{{2,64}}{_}[/,;]?{_}[^\s,;]{{4,64}})", "i", ""),
    ("phrases", "SECRET", rf"{B}authorization{_}[:=]{_}[\"']?basic{S}([A-Za-z0-9+/]{{8,}}={{0,2}})", "i", ""),
    ("phrases", "SECRET", rf"{B}cookie{_}:[^\n]{{0,300}}?(?:sess(?:ion)?(?:_?id)?|sid|auth|token|jwt|phpsessid|jsessionid)=([^;\s\"']{{8,}})", "i", ""),
    ("phrases", "SECRET", rf"{B}(?:api{_}[_-]?key|(?:access|auth|bot|api|secret|bearer){S}token|access{S}key|secret{S}key|токен[а-яё]*|(?:api[ -]?|секретный{S}|приватный{S})?ключ[а-яё]*){S}?(?:is{S}|[:=—–-]{_})?[\"'`]?([A-Za-z0-9][A-Za-z0-9_.+/=-]{{7,200}})", "i", "mixed"),
    ("phrases", "SECRET", rf"{B}(?:licen[cs]e|product|activation|serial|software|windows){S}key{IS}([A-Z0-9]{{4,8}}(?:-[A-Z0-9]{{4,8}}){{2,7}}){E}", "i", "d1"),
    ("phrases", "SECRET_CODE", rf"{B}(?:(?:launch|access|verification|confirmation|security|activation|door|gate|alarm|one-time|login|sms|2fa|entry|unlock|lock){S}code|(?:your|my){S}code|otp|код{S}(?:подтверждения|доступа|двери|домофона|от{S}[а-яё]+|из{S}(?:смс|sms))|(?:ваш|мой){S}код){_}(?:is|[:=—–-])?{_}[\"'`]?(\d{{4,8}})(?![\d.]\d|\d)", "i", ""),
    ("companies", "ORGANIZATION", rf"{B}(?:[Кк]омпани[а-яё]+|[Фф]ирм[а-яё]+|[Оо]рганизаци[а-яё]+){S}[«\"“]?({RU}(?:{S}{RU}){{0,2}}){NE}", "", "person"),
    ("salary", "SALARY", rf"{B}(?:earn(?:s|ing|ed)?|(?:get|gets|am|is|are){S}paid|зарабатыва[а-яё]+|получа(?:ю|ет|ем)){S}{AMOUNT}(?={_}(?:/|a{S}|an{S}|per{S}|в{S})(?:year|yr|month|mo|week|hour|hr|annum|год|месяц|час|неделю))", "i", "d3"),
    ("salary", "SALARY", rf"{B}(?:bonus|commission{S}payout|severance|pension|премия|пенсия){_}(?:is|of|[:=—–-]){_}{AMOUNT}", "i", "d3"),
    ("health", "BLOOD_TYPE", rf"{B}(?:blood{S}(?:type|group)|групп[аы]{S}крови){IS}((?:AB|A|B|O|0)[ ]?(?:[+−-]|pos(?:itive)?|neg(?:ative)?|Rh[+−-])|[IV1-4]{{1,3}}[ ]?(?:\([0ABАВO]+\))?[ ]?(?:[+−-]|Rh[+−-]))", "i", ""),
    ("health", "DIAGNOSIS", rf"{B}(?:diagnos(?:is|ed{S}with)|suffers?{S}from|suffering{S}from|treated{S}for|have|has|had|страда[а-яё]+|боле[а-яё]+){IS}((?:(?:type{S}[12]|chronic|severe|mild|acute|stage{S}[1-4IV]+|breast|lung|skin|major|clinical|bipolar|anxiety|eating){S}){{0,2}}(?:diabetes|hypertension|asthma|cancer|depression|epilepsy|hiv(?:/aids)?|aids|hepatitis(?:{S}[a-e])?|leuk(?:a)?emia|schizophrenia|arthritis|migraines?|alzheimer['’]?s(?:{S}disease)?|parkinson['’]?s(?:{S}disease)?|multiple{S}sclerosis|adhd|autism|ptsd|tuberculosis|covid(?:-19)?|disorder|lupus|диабет[а-яё]*|астм[а-яё]+|гипертони[а-яё]+|депресси[а-яё]+|эпилепси[а-яё]+|гепатит[а-яё]*|туберкул[её]з[а-яё]*|онкологи[а-яё]+|рак(?:ом)?|вич)){E}", "i", ""),
    ("people", "PERSON", rf"{B}(?=({N2}){NE})".replace(S, "[ ]"), "", "known"),
    ("people", "PERSON", rf"{B}(?=({RU}{S}{RU}(?:{S}{RU})?){NE})".replace(S, "[ ]"), "", "known"),
    ("people", "PERSON", rf"{B}(?:(?:spoke|speak|speaking|talk|talked|talking|met|meet|meeting|call|lunch|dinner|interview|chat|appointment|contract|agreement|married{S}to|engaged{S}to|lives?|living){S}(?:with{S})?|(?:[Ss]igned|[Ww]ritten|[Ss]ent|[Aa]pproved|[Pp]repared|[Ss]ubmitted|[Rr]eviewed|requested|reported|witnessed|paid|owned|managed|created){S}by{S}|on{S}behalf{S}of{S})({N2}){NE}", "", "person"),
    ("phrases", "PHONE", rf"{B}(?:my|his|her|their|our){S}(?:new{S}|work{S}|home{S})?(?:phone|cell|mobile|whatsapp)(?:{S}is|{_}:){S}?(\+?[(\d][\d ()-]{{5,18}}\d)(?![\d.]\d|\d)", "i", "d7"),
    ("bank", "ACCOUNT_NUMBER", rf"{B}(?:bank|savings|checking|current){S}account(?:{NO})?(?:{S}is|{_}:)?{S}(\d[\d -]{{5,22}}\d)(?![\d-])", "i", ""),
    ("bank", "BANK_CODE", rf"{B}(?:BIC|SWIFT)(?:{S}code)?{S}([A-Z]{{6}}[A-Z0-9]{{2}}(?:[A-Z0-9]{{3}})?){E}", "", ""),
    ("phrases", "PHONE", rf"{B}(?:call|text|ring|reach|phone|contact|whatsapp|message){S}[A-ZА-ЯЁ][a-zа-яё]+(?:{S}[A-ZА-ЯЁ][a-zа-яё]+)?{S}(?:at|on){S}(\+?[(\d][\d ()-]{{5,18}}\d)(?![\d.]\d|\d)", "", "d7"),
    ("postcode", "ADDRESS", rf"{B}(?:live[sd]?|living|stay(?:s|ing)?|moved|located|deliver(?:ed)?|ship(?:ped)?){S}(?:at|to){S}(\d{{1,5}}[A-Za-z]?{S}[A-Z][a-z]+(?:{S}[A-Z][a-z]+){{0,3}}(?:,{S}[A-Z][a-z]+(?:{S}[A-Z][a-z]+)?){{0,2}}(?:{S}[A-Z0-9]{{2,4}}(?:{S}[A-Z0-9]{{3,5}})?)?){E}", "", ""),
    ("phrases", "USERNAME", rf"{B}user{_}:{_}([A-Za-z][A-Za-z0-9._-]{{1,40}}\d){E}", "i", ""),
    ("phrases", "MEDICATION", rf"{B}(?:prescribed|allerg(?:ic{S}to|y{S}to)|allergies{_}:|аллерги[а-яё]+{S}на|прописал[а-яё]*){S}((?!the|a|an|any|some|this|that|it|for|by|to|him|her|me|them|us|and|in|on)[a-zа-яё]{{4,30}}){E}", "i", ""),
    ("phrases", "MEDICATION", rf"{B}(?:take|takes|taking|took|on|using|uses|prescribed|принима[а-яё]+|пь[юе][а-яё]*){S}(?:\d+{_}mg{S}(?:of{S})?)?({MEDS}){E}", "i", ""),
    ("phrases", "MEDICATION", rf"{B}({MEDS}){S}\d+(?:\.\d+)?{_}(?:mg|mcg|ml|мг){E}", "i", ""),
    ("salary", "SALARY", rf"{B}(?:makes?|making|made){S}{AMOUNT}(?={_}(?:/|a{S}|an{S}|per{S})(?:year|yr|month|mo|week|hour|hr|annum))", "i", "d3"),
    ("salary", "AMOUNT", rf"{B}(?:net{S}worth|(?:account{S}|bank{S}|card{S}|current{S})balance|my{S}(?:savings|debt|mortgage|loan|rent|balance)|баланс{S}(?:карты|сч[её]та)){_}(?:is|are|of|[:=—–-]){_}{AMOUNT}", "i", "d3"),
    ("phrases", "GPS_LOCATION", rf"{B}(?:at|near|location|position|coordinates?|meet|place|координаты|точка|находится){_}:?{_}(-?\d{{1,2}}\.\d{{4,}},{_}-?\d{{1,3}}\.\d{{4,}})(?!\d)", "i", ""),
    ("phrases", "MEDICAL_ID", rf"{B}(?:insurance|policy|полис[а-яё]*){S}(?:policy{S}|number{S}|no\.?{S}|№{_})?((?=[A-Z0-9-]*\d{{4}})[A-Z]{{1,5}}-?[A-Z0-9-]{{4,20}}){E}", "", ""),
]
DETECTOR_NAMES = list(dict.fromkeys(r[0] for r in RULES))

# Capitalised words that aren't names: any of them in a "name" rejects it.
NOT_NAMES = """
array bool boolean dict false float integer none null string true undefined
llc ltd limited inc corp corporation gmbh holdings plc bank university hospital
account accounts address admin administrator agent ai all and android anyone api april august automatic billing bot bug
business card center centre claude client clients colleague colleagues comma community company contact contacts
copilot customer customers data date day december default department desk developer developers director email emails
engineering error everybody everyone example february file first folks friday friend friends general github gitlab
google guest guys help history home human info information internal invoice it january july june java javascript
last line linux login macos madam mail manager march marketing may message microsoft mobile model monday name names
new news no none note notes november null number october office ok online order orders page payment people phone
please privacy product project python react reader readers recruiter reply report sales saturday security september
server service services sir staff street subject sunday support team teams tel telephone test thanks the there
thursday to today total tuesday type typescript undefined unknown us user users valued website wednesday welcome
windows world yes you your mr mrs ms miss mx dr prof professor sir madame
август автор адрес апрель банк бухгалтерия ваш вам вас все всем город данные дата декабрь друг друзья договор
заказ заказчик имя инженер исполнитель июль июнь карта клиент клиенты коллега коллеги команда компания май март
менеджер мир ноябрь номер область октябрь отдел отсутствует партнёр партнеры партнёры поддержка покупатель почта россия
сентябрь служба сотрудник ссылка суббота счёт счет тел телефон улица февраль январь
""".split()
# Well-known companies whose names appear in code, licences and docs; hiding them only hurts.
NOT_ORGS = """adobe amazon anthropic apple atlassian canonical cloudflare docker facebook free gitlab github google
hashicorp ibm intel jetbrains meta microsoft mozilla mysql netflix nvidia openai oracle redis red samsung slack sony
stripe sun the twitter vercel yandex copyright""".split()
# Common first names: followed by another capitalised word they are somebody's name, whatever the sentence.
FIRST_NAMES = """James John Robert Michael William David Richard Joseph Thomas Charles Christopher Daniel Matthew Anthony Donald Steven Paul
Andrew Joshua Kenneth Kevin Brian George Edward Ronald Timothy Jason Jeffrey Ryan Jacob Gary Nicholas Eric Jonathan Stephen
Larry Justin Scott Brandon Benjamin Samuel Gregory Frank Alexander Raymond Patrick Jack Dennis Jerry Tyler Aaron Jose Adam
Henry Nathan Douglas Zachary Peter Kyle Walter Ethan Jeremy Harold Keith Roger Noah Gerald Carl Terry Sean Arthur Lawrence
Jesse Dylan Bryan Joe Albert Willie Gabriel Bruce Logan Alan Juan Wayne Roy Ralph Randy Eugene Vincent Russell Elijah Louis
Bobby Philip Johnny Oliver Liam Mason Lucas Oscar Leo Theo Simon Martin Colin Graham Stuart Neil Ian Nigel Trevor Duncan Hugh
Derek Craig Marcus Tom Tim Jim Bob Ben Sam Dan Dave Mike Steve Chris Matt Nick Alex Tony Greg Jeff Fred Ted Ed Andy Harry
Charlie Alfie Mary Patricia Jennifer Linda Elizabeth Barbara Susan Jessica Sarah Karen Lisa Nancy Betty Sandra Margaret Ashley
Kimberly Emily Donna Michelle Carol Amanda Melissa Deborah Stephanie Rebecca Sharon Laura Cynthia Dorothy Amy Kathleen Angela
Shirley Emma Brenda Pamela Nicole Anna Samantha Katherine Christine Debra Rachel Carolyn Janet Maria Olivia Heather Helen
Catherine Diane Julie Joyce Evelyn Joan Christina Kelly Lauren Judith Megan Andrea Cheryl Hannah Jacqueline Martha Gloria
Teresa Ann Sara Kathryn Janice Jean Alice Madeleine Julia Judy Sophia Denise Amber Marilyn Danielle Theresa Diana Brittany
Natalie Isabella Charlotte Kayla Alexis Lori Jane Kate Katie Lucy Sophie Chloe Ella Mia Zoe Claire Eleanor Fiona Gemma Harriet
Imogen Isabel Jasmine Jenny Lily Molly Naomi Nina Nora Penelope Polly Rosie Sally Tina Vanessa Vera Wendy Yvonne Abigail
Beatrice Bridget Caroline Daisy Ellen Esther Eva Audrey Hans Klaus Jürgen Wolfgang Günter Dieter Uwe Stefan Andreas Matthias
Markus Sebastian Florian Lukas Felix Jonas Ingrid Ursula Monika Petra Sabine Heike Anke Birgit Katrin Greta Pierre Jacques
François Philippe Michel Laurent Nicolas Antoine Julien Olivier Camille Élodie Chantal Isabelle Sylvie Nathalie Amélie Carlos
Miguel Luis Javier Antonio Francisco Manuel Pedro Pablo Diego Alejandro Fernando Rafael Sergio Ricardo Eduardo Jorge Raúl
Andrés Carmen Lucía Sofía Elena Pilar Rosa Marta Paula Cristina Mario Giovanni Giuseppe Marco Luca Francesco Alessandro Andrea
Matteo Lorenzo Paolo Stefano Giulia Chiara Francesca Valentina Alessia João Joao Tiago Bruno Gustavo Beatriz Mariana Lars Sven
Erik Anders Nils Magnus Björn Astrid Freya Jan Piotr Krzysztof Tomasz Marek Paweł Agnieszka Katarzyna Małgorzata Mohammed
Muhammad Mohamed Ahmed Ali Omar Hassan Hussein Ibrahim Khalid Yusuf Fatima Aisha Zainab Layla Amina Priya Rahul Amit Raj
Sanjay Vijay Anil Sunita Anjali Deepak Ravi Arjun Neha Pooja Wei Hiroshi Kenji Takashi Yuki Sakura Haruto Yoko Nguyen Minh
Mehmet Mustafa Ayşe Emre Ivan Dmitry Dmitri Sergey Sergei Alexey Alexei Andrey Andrei Mikhail Nikolay Nikolai Vladimir Pavel
Oleg Igor Yuri Boris Anton Maxim Maksim Artem Denis Roman Viktor Evgeny Kirill Ilya Konstantin Ekaterina Olga Tatiana Natalia
Irina Svetlana Marina Ludmila Galina Anastasia Daria Oksana Yulia Ksenia Polina Alina Иван Дмитрий Сергей Алексей Андрей
Михаил Николай Владимир Павел Олег Игорь Юрий Борис Антон Максим Артём Артем Денис Роман Виктор Евгений Кирилл Илья Константин
Александр Василий Пётр Петр Григорий Степан Фёдор Федор Никита Егор Матвей Тимофей Руслан Тимур Вадим Виталий Станислав
Вячеслав Ярослав Анатолий Геннадий Валерий Леонид Эдуард Марат Ринат Анна Мария Екатерина Ольга Татьяна Наталья Наталия Ирина
Светлана Марина Людмила Галина Анастасия Дарья Оксана Юлия Ксения Полина Алина Елена Надежда Любовь Валентина Нина Тамара Зоя
Раиса Алла Инна Жанна Лариса Евгения Виктория Вероника Кристина Диана Софья София Алиса Елизавета Маргарита Арина Ульяна
Варвара Милана Айгуль Гульнара""".split()
# Words of a heading or a title, never part of a person's name.
NOT_PEOPLE = """account all and any anyone area bank board branch centre center client clients committee company contact corp
customer customers data department dept desk director division email employee employees engineer engineering finance general
group head human inc info internal job lead limited llc ltd manager marketing member n/a na name new no none number office
officer operations owner partner people person phone planner product project public record region regional resources role
sales senior service services software specialist staff status street support system systems tba tbd team teams technical test
title total unit unknown user users vacant vice warehouse yes
вакансия группа да департамент директор должность имя инженер итого клиент команда компания контакт менеджер нет общий отдел
поддержка руководитель служба сотрудник специалист телефон филиал
handbook side success general center resource resources list report records rights relations portal page form""".split()
# Ordinary words that show a phrase is a sentence, not a name or a passphrase.
NOT_WORDS = """a about above already also always an and are as at be been below but by can case correct currently empty entered
expired field for from has have hidden here if in incorrect invalid is it its just long longer misspelled missing must my
never not now of on only optional or please required requires should shown so stored that the their then there this to too
used using very was we were what when where which while will with wrong you your и в на не это для что как""".split()
NOT_SOCIAL = """share intent home login signup explore search hashtag privacy terms help settings about jobs reel
reels story stories watch groups events pages joinchat sharer sharer.php plugins tr policies legal feed the and are
api bot app client server sdk integration support channel group token none null true false username handle name host user""".split()


def _digits(v: str) -> int:
    return len(re.sub(r"[^0-9]", "", v))


def _name(v: str) -> bool:
    words = re.split(r"[ \t]+", v.lower())
    return not any(w in _NN for w in words)


def _vin(v: str) -> bool:
    """North American check digit; other VINs need a label."""
    if not 4 <= _digits(v) <= 14:
        return False
    table = dict(zip("ABCDEFGHJKLMNPRSTUVWXYZ", [1, 2, 3, 4, 5, 6, 7, 8, 1, 2, 3, 4, 5, 7, 9, 2, 3, 4, 5, 6, 7, 8, 9]))
    weights = [8, 7, 6, 5, 4, 3, 2, 10, 0, 9, 8, 7, 6, 5, 4, 3, 2]
    r = sum((int(c) if c.isdigit() else table[c]) * w for c, w in zip(v, weights)) % 11
    return v[8] == ("X" if r == 10 else str(r))


def _aba(v: str) -> bool:
    return sum(int(c) * w for c, w in zip(v, [3, 7, 1] * 3)) % 10 == 0


def _mac(v: str) -> bool:
    return len(set(re.sub("[:-]", "", v.lower()))) > 1


def _btc(v: str) -> bool:
    return v.startswith("bc1") and _digits(v) > 2 or bool(re.search("[a-z]", v) and re.search("[A-Z]", v) and _digits(v) > 2)


# After a first name these make a place, a brand or a thing, not a surname.
AFTER_FIRST = """Street Avenue Road Lane Square Park Bridge Airport University College School Church Hospital Museum Library
River Lake Island Bay Beach Hill Mountain Valley City County Cup Prize Award Day Hotel Cathedral Theorem Law Method
Is Was Are Has Have Had Will Would Can Could Should Did Does Do And Or But The If When Then How What Why Please Hello
Daniels Deere Vuitton Beam Bond Potter Christ Newton Einstein Shakespeare Кремль Улица Проспект Площадь""".split()
_FN, _AF = set(FIRST_NAMES), set(AFTER_FIRST)
_NN, _NO, _NS, _NP, _NW = set(NOT_NAMES), set(NOT_ORGS), set(NOT_SOCIAL), set(NOT_PEOPLE), set(NOT_WORDS)
CHECKS = {
    "": lambda v: True,
    "name": _name,
    "org": lambda v: re.split(r"[ ,]", v.lower())[0] not in _NO,
    "social": lambda v: v.lower().lstrip("@") not in _NS,
    "doc": lambda v: _digits(v) >= 3 and not re.fullmatch(r"(?:19|20)\d\d(?:[-/]\d\d?){0,2}", v),
    "vin": _vin, "aba": _aba, "mac": _mac, "btc": _btc,
    "eth": lambda v: len(set(v[2:].lower())) > 4,
    "d1": lambda v: _digits(v) >= 1, "d2": lambda v: _digits(v) >= 2, "d3": lambda v: _digits(v) >= 3,
    "d4": lambda v: _digits(v) >= 4, "d5": lambda v: _digits(v) >= 5, "d6": lambda v: 6 <= _digits(v) <= 15,
    "d7": lambda v: _digits(v) >= 7, "d11": lambda v: _digits(v) == 11,
    "person": lambda v: _name(v) and not any(w in _NP for w in v.lower().split()),
    "known": lambda v: re.split(r"\s+", v)[0] in _FN and CHECKS["person"](v) and not any(w in _AF for w in re.split(r"\s+", v)[1:]),
    "lowname": lambda v: not any(w in _NN or w in _NP or w in _NW for w in re.split("[ -]", v)),
    # an address has a number and a capitalised word, and isn't a web, IP or memory address
    "addr": lambda v: bool(re.search("(?<![A-Za-z])[0-9]", v) and re.search("[A-ZА-ЯЁÀ-Þ][a-zа-яёß-ɏ]", v)
                           and not re.search(r"//|@|^0x|^\d+[.:]\d|[=()$]|# ", v)),
    "handle": lambda v: v.startswith("@") or bool(re.search(r"[0-9_.]", v)),
    "pw": lambda v: ":" not in (v[0], v[-1]) and bool(re.search("[A-Za-zА-Яа-яЁё]", v) and re.search("[^A-Za-zА-Яа-яЁё_.-]", v)) and not re.search(r"[()\[\]{}<>$]", v),
    "phrase": lambda v: not any(w in _NW for w in v.lower().split()),
    "mixed": lambda v: _digits(v) >= 3 and bool(re.search("[A-Za-z]", v)),
    "d4k": lambda v: _digits(v) >= 4 or bool(re.search(r"(?:k|тыс|млн)", v, re.I)),
}

_COMPILED = [(d, t, re.compile(p, re.I if f else 0), CHECKS[c]) for d, t, p, f, c in RULES]


def _detector(name: str):
    rules = [(t, rx, ok) for d, t, rx, ok in _COMPILED if d == name]

    def run(text: str) -> Iterator[tuple[int, int, str]]:
        for type_, rx, ok in rules:
            for m in rx.finditer(text):
                v = m.group(1)
                if not v.startswith("<<") and ok(v):
                    yield m.start(1), m.end(1), type_

    return run


MORE_DETECTORS = {name: _detector(name) for name in DETECTOR_NAMES}
