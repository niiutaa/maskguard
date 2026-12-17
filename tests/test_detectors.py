import pytest

from maskguard.detectors import patterns

from maskguard.config import Config
from maskguard.masker import Masker
from maskguard.vault import Vault

# Fake but format-valid test data only.
POSITIVE = [
    ("mail jane.doe+x@example.co.uk now", "jane.doe+x@example.co.uk", "EMAIL"),
    ("call +44 20 7946 0958 today", "+44 20 7946 0958", "PHONE"),
    ("call (415) 555-0132.", "(415) 555-0132", "PHONE"),
    ("call 415-555-0132", "415-555-0132", "PHONE"),
    ("card 4111 1111 1111 1111 exp", "4111 1111 1111 1111", "CREDIT_CARD"),
    ("card 5500-0000-0000-0004", "5500-0000-0000-0004", "CREDIT_CARD"),
    ("iban GB82 WEST 1234 5698 7654 32 ok", "GB82 WEST 1234 5698 7654 32", "IBAN"),
    ("iban DE89370400440532013000", "DE89370400440532013000", "IBAN"),
    ("ssn 123-45-6789", "123-45-6789", "SSN"),
    ("nino QQ 12 34 56 C", "QQ 12 34 56 C", "NATIONAL_ID"),
    ("Passport No: X1234567", "X1234567", "PASSPORT"),
    ("host 192.168.10.42 up", "192.168.10.42", "IP"),
    ("v6 2001:db8:85a3::8a2e:370:7334 up", "2001:db8:85a3::8a2e:370:7334", "IP"),
    ("db postgres://admin:hunter22@db.internal/x", "admin:hunter22@db.internal", "URL_CREDENTIALS"),
    ("key AKIAIOSFODNN7EXAMPLE here", "AKIAIOSFODNN7EXAMPLE", "API_KEY"),
    ("tok ghp_abcdefghijklmnopqrstuvwxyz0123456789", "ghp_abcdefghijklmnopqrstuvwxyz0123456789", "API_KEY"),
    ("k sk-ant-api03-AbCdEfGhIjKlMnOpQrStUv", "sk-ant-api03-AbCdEfGhIjKlMnOpQrStUv", "API_KEY"),
    ('password = "s3cr3t!pass"', "s3cr3t!pass", "SECRET"),
    ("Authorization: Bearer abcDEF123456ghiJKL789", "abcDEF123456ghiJKL789", "SECRET"),
    ("lives at 221 Baker Street, London", "221 Baker Street, London", "ADDRESS"),
    ("blob aZ3kQ9xP2mR7tW1vB8nL4cY6hJ0sD5fG end", "aZ3kQ9xP2mR7tW1vB8nL4cY6hJ0sD5fG", "SECRET"),
]


@pytest.mark.parametrize("text,value,type_", POSITIVE)
def test_positive(det, text, value, type_):
    assert (value, type_) in det(text)


def test_jwt(det):
    j = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U"
    assert det(f"jwt {j} x") == [(j, "JWT")]


def test_private_key(det):
    pem = "-----BEGIN RSA PRIVATE KEY-----\nMIIBOgIBAAJBAKj34GkxFhD90vcNLYLInFEX6Ppy1tPf9Cnzj4p4WGeKLs1Pt8Qu\n-----END RSA PRIVATE KEY-----"
    assert det(f"key:\n{pem}\n") == [(pem, "PRIVATE_KEY")]


NEGATIVE = [
    "import os\nfor i in range(10):\n    print(i)",
    "uuid 123e4567-e89b-12d3-a456-426614174000",
    "sha256 e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    "commit 9fceb02d0ae598e95dc970b74767f19372d61af8",
    "version 1.2.3 and 10.0.19045",
    "localhost 127.0.0.1 and 0.0.0.0",
    "date 2024-01-15 time 12:30:45",
    "total 4111 1111 1111 1112",  # Luhn fails
    "part 000-12-3456 and 666-12-3456",
    "std::vector<int> v; a::b::c",
    "password = get_password()",
    "token: process.env.TOKEN",
    "path /usr/local/lib/python3.11/site-packages/foo",
    "ident getUserByIdAsyncFactoryProviderImpl2",
    "const SOME_LONG_CONSTANT_NAME_FOR_CONFIG = 1",
    "timestamp 1700000000000 and port 8080",
    "base64 of nothing: AAAAAAAAAAAAAAAAAAAAAAAAAAAA",
    "a << b >> c; x <<= 2",
]


@pytest.mark.parametrize("text", NEGATIVE)
def test_negative(det, text):
    assert det(text) == []


def test_overlap_longest_wins(det):
    # the email is inside a URL-credential; the longer/higher span wins, no partial overlap
    spans = det("postgres://bob:pw12345@db.example.com/x")
    assert spans == [("bob:pw12345@db.example.com", "URL_CREDENTIALS")]


def test_dictionary_and_allowlist():
    cfg = Config(terms={"Project Falcon": "CODENAME", "Acme": "CLIENT"}, allow={"jane@example.com"})
    m = Masker(cfg, Vault())
    text = "acme's project falcon; mail jane@example.com or bob@example.com; Acmeish"
    got = [(text[s.start:s.end], s.type) for s in m.engine.detect(text)]
    assert ("acme", "CLIENT") in got
    assert ("project falcon", "CODENAME") in got
    assert ("bob@example.com", "EMAIL") in got
    assert all(v != "jane@example.com" for v, _ in got)
    assert all(not v.startswith("Acmeish") for v, _ in got)


def test_known_values_mask_later_occurrences(masker):
    masker.vault.placeholder_for("Zorblax", "PERSON")
    out, _ = masker.mask_text("ask Zorblax, not Zorblaxian")
    assert out == "ask <<PERSON_1>>, not Zorblaxian"


def test_literal_placeholders_escaped(masker):
    out, spans = masker.mask_text("fake <<EMAIL_1>> and << email _ 1 >>")
    assert "<<EMAIL_1>>" not in out.replace("<<LITERAL", "")
    assert [s.type for s in spans] == ["LITERAL", "LITERAL"]
    assert masker.vault.unmask(out) == "fake <<EMAIL_1>> and << email _ 1 >>"


@pytest.mark.parametrize("text,value", [
    ("DB_PASSWORD=hunter2-Prod-9931", "hunter2-Prod-9931"),
    ("export GITHUB_TOKEN=ghx_9f8e7d6c5b4a", "ghx_9f8e7d6c5b4a"),
    ("AWS_SECRET_ACCESS_KEY: 'wJalrXUtnFEMI/K7MDENG'", "wJalrXUtnFEMI/K7MDENG"),
    ("stripe-api-key = sk9-51Habc", "sk9-51Habc"),
])
def test_env_style_secret_names(text, value):
    hits = [text[s:e] for s, e, t in patterns.secret_assignment(text)]
    assert value in hits


@pytest.mark.parametrize("text", ["max_tokens=4096", "TOKEN_COUNT=1234567", "db_password = os.environ.get"])
def test_env_style_non_secrets(text):
    assert list(patterns.secret_assignment(text)) == []


@pytest.mark.parametrize("text,value", [
    ("I want to send the ID number (111 1124 4 443)", "111 1124 4 443"),
    ("my ID is 111 1124 4 443", "111 1124 4 443"),
    ("identity card no. 7700123456", "7700123456"),
    ("national id: AB12345CD", "AB12345CD"),
])
def test_labelled_id_numbers(text, value):
    assert value in [text[s:e] for s, e, _ in patterns.national_id(text)]


@pytest.mark.parametrize("text", ["user id 42", "id=7", "row id: 1234", "the id is abc"])
def test_short_or_codey_ids_left_alone(text):
    assert [h for h in patterns.national_id(text) if h[2] == "NATIONAL_ID"] == []


@pytest.mark.parametrize("text,name", [
    ("I am Maksim and want to send", "Maksim"), ("My name is Anna Maria Smith.", "Anna Maria Smith"),
    ("I\u2019m \u00c9lodie Durand.", "\u00c9lodie Durand"), ("call me Bob", "Bob"),
])
def test_self_introduced_names(text, name):
    assert [text[s:e] for s, e, _ in patterns.name_intro(text)] == [name]


@pytest.mark.parametrize("text", ["I am going home", "I am Claude", "I'm sure", "I am not sure"])
def test_not_names(text):
    assert list(patterns.name_intro(text)) == []


# --- Russian company and personal identifiers -------------------------------
from maskguard.detectors import patterns as _P


def _ru(text):
    hits = list(_P.ru_ids(text)) + list(_P.ru_org(text)) + list(_P.ru_name(text))
    return sorted((text[s:e], ty) for s, e, ty in hits)


def test_ru_company_preamble():
    t = ('Мы, Акционерное общество "Инженерный центр судостроения", ИНН/КПП 7805013781/783901001, '
         'зарегистрированное ... за регистрационным №3530,')
    assert _ru(t) == sorted([("Инженерный центр судостроения", "ORGANIZATION"), ("7805013781", "TAX_ID"),
                             ("783901001", "TAX_ID"), ("3530", "REG_NUMBER")])


def test_ru_bank_details_and_people():
    t = ('ООО «Ромашка», ОГРН 1027700132195, р/с 40702810400000012345, к/с 30101810400000000225, '
         'БИК 044525225, в лице генерального директора Иванова Ивана Ивановича. Подписал Петров П.П.; '
         'паспорт серия 4510 № 123456; СНИЛС 112-233-445 95; меня зовут Ольга Смирнова')
    assert _ru(t) == sorted([
        ("Ромашка", "ORGANIZATION"), ("1027700132195", "REG_NUMBER"), ("40702810400000012345", "BANK_ACCOUNT"),
        ("30101810400000000225", "BANK_ACCOUNT"), ("044525225", "BANK_CODE"), ("Иванова Ивана Ивановича", "PERSON"),
        ("Петров П.П.", "PERSON"), ("4510 № 123456", "PASSPORT"), ("112-233-445 95", "NATIONAL_ID"),
        ("Ольга Смирнова", "PERSON")])


def test_ru_checksums():
    assert _P.inn_ok("7805013781") and not _P.inn_ok("7805013782")
    assert _P.ogrn_ok("1027700132195") and _P.snils_ok("11223344595") and not _P.snils_ok("11223344596")


def test_ru_ordinary_text_left_alone():
    t = ('Договор действует до 31 декабря. Я — программист. Мы купили 10 шт. бао "Нет"; '
         'Регистрационной палатой Администрации Санкт-Петербурга 12 октября 1993 года')
    assert _ru(t) == []


@pytest.mark.parametrize("addr", [
    "190000, г. Санкт-Петербург, ул. Садовая, д. 12, лит. А, пом. 3-Н",
    "123112, Российская Федерация, г. Москва, Пресненская наб., д. 12, офис 45",
    "Московская обл., г. Химки, ул. Ленина, дом 5, корп. 2, кв. 117",
    "Республика Татарстан, г. Набережные Челны, ул. Мира, 3",
    "620014, г. Екатеринбург, ул. 8 Марта, д. 5",
    "Невский пр., 28",
    "г. Казань, пр-т Победы, д. 100/2, кв. 5",
])
def test_ru_address_whole(addr):
    t = "Адрес: " + addr + "."
    assert [t[s:e] for s, e, _ in _P.ru_address(t)] == [addr]


@pytest.mark.parametrize("text", [
    "встреча на ул. Ленина в 5 часов", "на площадь 50 кв. м", "пр. 3, ст. 5 закона",
    "см. ул. Мира, стр. 4 инструкции", "Администрации Санкт-Петербурга 12 октября 1993 года",
])
def test_ru_address_not_in_ordinary_text(text):
    assert list(_P.ru_address(text)) == []


@pytest.mark.parametrize("addr", [
    "г. Москва, Тверская, 7", "г. Москва, Тверская, 7, кв. 12", "123456, г. Москва, Новый Арбат, д. 15",
    "ул. Тверская 7", "ул. Тверская 7, кв. 3", "Невский пр. 28", "ул. Тверская 7 корпус 2",
])
def test_ru_address_loose_forms(addr):
    t = "Адрес: " + addr + "."
    assert [t[s:e] for s, e, _ in _P.ru_address(t)] == [addr]


@pytest.mark.parametrize("text", [
    "ул. Ленина 5 часов", "г. Москва, Россия, 2024", "г. Москва, Сбербанк, 3 офиса", "г. Москва, 2024, 5",
    "Офис в г. Москва, Сити, 5 этаж", "ул. Мира, 3.2 км",
])
def test_ru_address_loose_forms_not_in_ordinary_text(text):
    assert list(_P.ru_address(text)) == []


# --- values announced by a label ---------------------------------------------
def _lb(text):
    return [(text[s:e], ty) for s, e, ty in _P.labelled(text)]


@pytest.mark.parametrize("text,expected", [
    ("Jordan Sample, born 14 March 1990, Sampletown", [("14 March 1990", "DATE_OF_BIRTH")]),
    ("DOB: 03/04/1985", [("03/04/1985", "DATE_OF_BIRTH")]),
    ("дата рождения 12.03.1985; родилась 5 мая 1990 г.", [("12.03.1985", "DATE_OF_BIRTH"), ("5 мая 1990 г.", "DATE_OF_BIRTH")]),
    ("card 4111 1111 1111 1111, expiry 12/30, security code 123.", [("12/30", "CARD_EXPIRY"), ("123", "CARD_CVV")]),
    ("username `demo_user_482`; password `not-a-real-password-7Qx!`;",
     [("demo_user_482", "USERNAME"), ("not-a-real-password-7Qx!", "PASSWORD")]),
    ("password is hunter2. login: admin! PIN 4821.", [("hunter2", "PASSWORD"), ("admin", "USERNAME"), ("4821", "PASSWORD")]),
    ("логин ivanov77, пароль: Qwerty123", [("ivanov77", "USERNAME"), ("Qwerty123", "PASSWORD")]),
    ("Riley Example, account 12345678, case TEST-000-918.", [("12345678", "ACCOUNT_NUMBER")]),
    ("Project Lantern’s launch code is MOCK-LANTERN-4821.", [("MOCK-LANTERN-4821", "SECRET_CODE")]),
])
def test_labelled_values(text, expected):
    assert _lb(text) == expected


@pytest.mark.parametrize("text", [
    "Open the login page, use a password manager, reset the password field. The password is required.",
    "Login with Google. Mask the login and password completely: done",
    "HTTP status code 200, born in 1990, account settings, account 42, the code is ready, valid until Friday",
    "expiry date is unknown; pin the dependency; cvv field; user id 42 is fine",
])
def test_labelled_values_not_in_ordinary_text(text):
    assert _lb(text) == []


U = "482c17d9-35ab-6e20-7f41-918bcd52e067"  # invented; mixed enough to look random to the entropy rule


def test_an_id_inside_a_path_is_not_a_secret():
    from maskguard.detectors import patterns
    path = f"/Users/pat/Library/Application Support/Claude/side-session-notes/local_{U}"
    assert not list(patterns.entropy(path))
    # random text next to an ID, and keys without one, still count
    for key in (f"Zq7RtB2x/Kp9LmW4v/{U}", "Zq7RtB2xKp9LmW4vNc3YhD8sGf5J"):
        assert [(s, e) for s, e, _ in patterns.entropy(f"key is {key} ok")] == [(7, 7 + len(key))], key


# --- everyday words --------------------------------------------------------
@pytest.fixture
def engine():
    from maskguard.config import Config
    from maskguard.detectors import Engine
    from maskguard.vault import Vault

    return Engine(Config(), Vault())


def hide(engine, text):
    for s in sorted(engine.detect(text), key=lambda s: -s.start):
        text = text[:s.start] + engine.vault.placeholder_for(text[s.start:s.end], s.type) + text[s.end:]
    return text


@pytest.mark.parametrize("text", [
    "if it edits the file, the real password is written back.", "nothing is sent and no login is needed.",
    "The password is wrong, try again", "your passcode is required here", "пароль — обязательно нужен",
    "func get(_ e: Element, name: String) -> Any", "surname: False | words: 2",
])
def test_a_sentence_about_passwords_hides_nothing(engine, text):
    assert hide(engine, text) == text


@pytest.mark.parametrize("text,value", [
    ("my password is sunshine", "sunshine"), ("password: written", "written"), ("Password is 'needed'", "needed"),
    ("the password is admin", "admin"), ("login: jsmith", "jsmith"), ("pwd is Written7", "Written7"), ("пароль: верный", "верный"),
])
def test_a_real_password_is_still_hidden_where_it_stands(engine, text, value):
    assert value not in hide(engine, text)


def test_an_everyday_word_is_hidden_only_at_its_label(engine):
    assert "written" not in hide(engine, "password: written")
    ask = "could the instructions be written in the skill folder as well?"
    assert hide(engine, ask) == ask
    assert "admin" not in hide(engine, "login: admin")
    assert hide(engine, "open the admin page") == "open the admin page"


def test_other_passwords_and_names_are_hidden_everywhere(engine):
    hide(engine, "my password is sunshine, login: jsmith")
    out = hide(engine, "jsmith typed sunshine again")
    assert "jsmith" not in out and "sunshine" not in out


def test_a_website_is_not_a_private_user_name(engine):
    assert "examplesite" not in hide(engine, "username: examplesite")
    assert "examplesite" not in hide(engine, "ask examplesite about it")
    assert "www.examplesite.io" in hide(engine, "see https://www.examplesite.io/sell")
    note = "Linked sessions: examplesite-skill (idle)"
    assert hide(engine, note) == note
    # only user names: a password stays hidden, also as a part of an address
    assert "sunshine" not in hide(engine, "password: sunshine") + hide(engine, "see sunshine.com and sunshine")
    # and it is remembered with the rest
    from maskguard.vault import Vault
    again = Vault()
    again.load_json(engine.vault.to_json())
    assert again.sites == {"examplesite"} and again.clone().sites == {"examplesite"}
