"""Every kind of private data maskguard promises to hide, in the forms people really write it. All invented.

Each case is (kind, text with the private part between ⟦ and ⟧).
"""
AT = "@"
B64 = "q7RtZ2xKp9LmW4vNc3YhD8sGf5Jb6TzX"
CASES: list[tuple[str, str]] = []


def add(kind: str, *texts: str) -> None:
    CASES.extend((kind, t) for t in texts)


M = f"jane.roe{AT}example.com"
add("email", f"write to ⟦{M}⟧ please", f"MAIL: ⟦{M.upper()}⟧", f"<⟦{M}⟧>", f"[mail](mailto:⟦{M}⟧)", f'{{"email": "⟦{M}⟧"}}',
    f"id,email\n1,⟦{M}⟧", f"⟦j+tag{AT}mail.example.co.uk⟧", f"почта ⟦{M}⟧.", "⟦jane.roe [at] example [dot] com⟧", "⟦jane.roe(at)example.com⟧")
add("phone", "call ⟦+1 415 555 0134⟧ now", "⟦(415) 555-0134⟧", "⟦415-555-0134⟧", "⟦415.555.0134⟧", "call me at ⟦4155550134⟧",
    "⟦+44 20 7946 0958⟧", "⟦+79161234567⟧", "⟦+7 (916) 123-45-67⟧", "⟦8 (916) 123-45-67⟧", "⟦89161234567⟧", "⟦+1.415.555.0134⟧",
    "phone: ⟦4155550134⟧", '{"phone": "⟦4155550134⟧"}', "phoneNumber: '⟦4155550134⟧'", "name,phone\nx,⟦4155550134⟧", "мой номер ⟦9161234567⟧",
    "⟦0044 20 7946 0958⟧", "<phone>⟦4155550134⟧</phone>", "тел. ⟦8-916-123-45-67⟧", "mobile ⟦07700 900123⟧")
add("card", "card ⟦4111 1111 1111 1111⟧", "⟦4111-1111-1111-1111⟧", "⟦4111111111111111⟧", "amex ⟦3782 822463 10005⟧", '"card_number": "⟦4111111111111111⟧"',
    "⟦5555 5555 5555 4444⟧ exp ⟦12/28⟧ cvv ⟦123⟧", '{"cvv": "⟦123⟧", "expiry": "⟦12/2028⟧"}', "CVC: ⟦4321⟧", "expires ⟦12/28⟧", "card,exp,cvc\n⟦4111111111111111⟧,⟦01/29⟧,⟦999⟧",
    "карта ⟦2200 1234 5678 9010⟧", "срок действия ⟦12/28⟧", "card number: ⟦4111 1111 1111 1112⟧")
add("bank", "IBAN ⟦GB82 WEST 1234 5698 7654 32⟧", "⟦DE89370400440532013000⟧", "account number ⟦12345678⟧", "Account: ⟦000123456789⟧", '"accountNumber": "⟦12345678⟧"',
    "SWIFT: ⟦DEUTDEFF500⟧", '"swift": "⟦DEUTDEFF500⟧"', "routing number ⟦021000021⟧", "sort code ⟦20-00-00⟧", "р/с ⟦40702810900000012345⟧", "БИК ⟦044525225⟧",
    "расчётный счёт ⟦40702810900000012345⟧", "к/с ⟦30101810400000000225⟧", "account_number,routing_number\n⟦12345678⟧,⟦021000021⟧", "iban: ⟦gb82west12345698765432⟧")
add("national id", "SSN ⟦123-45-6789⟧", "SSN: ⟦123456789⟧", "my social security number is ⟦123 45 6789⟧", '"ssn": "⟦123456789⟧"', "NINO ⟦AB123456C⟧", "⟦AB 12 34 56 C⟧",
    "СНИЛС ⟦112-233-445 95⟧", "СНИЛС: ⟦11223344595⟧", "national id: ⟦AB-99812-X⟧", '"national_id": "⟦9981234567⟧"', "name,ssn\nx,⟦123-45-6789⟧", "ИИН ⟦900101300123⟧", "Aadhaar ⟦2345 6789 0123⟧")
add("passport", "Passport number ⟦123456789⟧", "passport: ⟦C01X00T47⟧", '"passport_number": "⟦C01X00T47⟧"', "паспорт ⟦4509 123456⟧", "паспорт серия ⟦4509 номер 123456⟧",
    "серия ⟦4509⟧ № ⟦123456⟧ паспорт", "passport no. is ⟦C01X00T47⟧", "загранпаспорт ⟦75 1234567⟧")
add("birth date", "DOB ⟦01/02/1990⟧", "born on ⟦5 March 1990⟧", "date of birth: ⟦1990-03-05⟧", '"date_of_birth": "⟦1990-03-05⟧"', '"birthDate":"⟦1990-03-05⟧"', "dob=⟦1990-03-05⟧",
    "дата рождения ⟦05.03.1990⟧", "родилась ⟦5 марта 1990⟧", "my birthday is ⟦March 5, 1990⟧", "name,dob\nx,⟦1990-03-05⟧", "<dob>⟦1990-03-05⟧</dob>", "д.р. ⟦05.03.1990⟧", "⟦05.03.1990⟧ г.р.", "I was born ⟦March 5th 1990⟧")
add("name", "my name is ⟦Jane Roe⟧", "I'm ⟦Jane Roe⟧", "my name is ⟦jane roe⟧", "Dear Mr. ⟦Roe⟧,", "Hi ⟦Jane⟧,", "Customer: ⟦Jane Roe⟧", f"⟦Jane Roe⟧ <⟦{M}⟧>", '"full_name": "⟦Jane Roe⟧"',
    '"firstName": "⟦Jane⟧", "lastName": "⟦Roe⟧"', f'{{"name": "⟦Jane Roe⟧", "email": "⟦{M}⟧"}}', "меня зовут ⟦Анна Петрова⟧", "⟦Иванов И.И.⟧", "⟦Иванов Иван Иванович⟧", "директор ⟦Иван Петров⟧",
    "| Contact | Role |\n|---|---|\n| ⟦Jane Roe⟧ | Lead |", "first_name,last_name\n⟦Jane⟧,⟦Roe⟧", "<customerName>⟦Jane Roe⟧</customerName>", "Best regards,\n⟦Jane Roe⟧", "Patient ⟦Jane Roe⟧, age 40",
    "имя: ⟦Анна⟧", "ФИО ⟦Петрова Анна⟧", "Employee name - ⟦Jane Roe⟧", "Mrs ⟦Roe-Smith⟧ called", "customer ⟦Jane Roe⟧ called")
add("address", "I live at ⟦123 Main Street⟧", "⟦1600 Pennsylvania Ave⟧ NW, ⟦Washington, DC 20500⟧", "⟦221B Baker Street⟧", "⟦42 Elm St., Apt 5⟧", "address: ⟦Hauptstraße 12, 10115 Berlin⟧", "⟦12 rue de la Paix⟧",
    "⟦ул. Ленина, д. 5, кв. 12⟧", "адрес: ⟦Москва, Ленина 5-12⟧", '"address": "⟦5 Oak Hill, Springfield⟧"', '"street": "⟦5 Oak Hill⟧", "zip": "⟦90210⟧"', "name,address\nx,\"⟦5 Oak Hill, Springfield⟧\"",
    "postcode ⟦SW1A 1AA⟧", "⟦SW1A 1AA⟧", "PO Box ⟦1234⟧", "⟦г. Казань, ул. Баумана, 7⟧", "ZIP: ⟦90210⟧", "coordinates ⟦55.7558, 37.6173⟧", '"lat": ⟦55.75581⟧, "lng": ⟦37.61732⟧')
add("password", "password is ⟦hunter2⟧", "password: ⟦hunter2⟧", "my password ⟦hunter22⟧", "pass: ⟦x1y2z3⟧", "pw: ⟦x1y2z3⟧", 'password = "⟦hunter2!⟧"', '{"password": "⟦correct horse battery⟧"}', "DB_PASSWORD=⟦S3cret!2026⟧",
    "DB_PASS=⟦S3cret!2026⟧", "db_password: ⟦secretword⟧", "пароль ⟦qwerty123⟧", "пароль: ⟦Кот2020⟧", "Пароль — ⟦qwerty123⟧", "пин-код ⟦1234⟧", "PIN ⟦1234⟧", "PIN: ⟦1234⟧", "wifi password: ⟦homesweet⟧", "user,password\nx,⟦hunter2⟧",
    "postgres://⟦bob:pa55word⟧@db.example.com/x", "Server=db;User Id=⟦sa⟧;Password=⟦Pa55word⟧;", "curl -u ⟦bob:pa55word⟧ https://x.example", "<password>⟦hunter2⟧</password>", "--password ⟦hunter2⟧", "passphrase: ⟦blue tiger nine⟧", "login/password: ⟦bob⟧ / ⟦pa55word⟧",
    '"pin": ⟦1234⟧', "the password for the server is ⟦hunter2⟧")
add("username", "username ⟦jroe77⟧", "login: ⟦jroe⟧", '"username": "⟦jroe⟧"', "user name is ⟦jroe77⟧", "логин ⟦jroe77⟧", "id,username\n1,⟦jroe⟧", "user_id: ⟦jroe77⟧", "telegram ⟦@jane_roe⟧", "https://instagram.com/⟦jane.roe⟧", "my skype is ⟦jane.roe77⟧")
add("key", f"sk-ant-⟦{B64}⟧", "⟦AKIAIOSFODNN7EXAMPLE⟧", f"aws_secret_access_key = ⟦{B64}a1B2c3D4⟧", f"⟦ghp_{B64}abcd⟧", f"⟦xoxb-1234567890-{B64}⟧", f"api key is ⟦{B64}⟧", "api_key: ⟦abc123def456⟧", "API key ⟦abc123def456⟧", '"apiKey": "⟦abc123def456⟧"', '"token": "⟦abc123def456⟧"',
    f"Authorization: Bearer ⟦{B64}⟧", f"Authorization: Basic ⟦am9objpwYTU1d29yZA==⟧", "⟦eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0In0.c2lnbmF0dXJlMTIz⟧", "⟦-----BEGIN RSA PRIVATE KEY-----\nMIIabc\n-----END RSA PRIVATE KEY-----⟧", "SECRET_KEY=⟦abc123def456⟧", "secret: ⟦abc123def456⟧", "client_secret=⟦abc123def456⟧",
    "verification code is ⟦482913⟧", "your code: ⟦482913⟧", "код подтверждения ⟦482913⟧", "ключ: ⟦abc123def456⟧", "токен ⟦abc123def456⟧", "seed phrase: ⟦apple river stone cloud table green house light water paper mouse chair⟧", "Cookie: session=⟦abc123def456789⟧", "door code ⟦4471⟧", "OTP ⟦482913⟧", "license key ⟦ABCD-1234-EFGH-5678⟧")
add("network", "server ⟦203.0.113.7⟧", "⟦2001:db8::8a2e:370:7334⟧", "MAC ⟦00:1B:44:11:3A:B7⟧", "ssh ⟦db-01.corp.internal⟧", "IMEI ⟦490154203237518⟧", "serial number ⟦C02XK1ABJGH5⟧", '"ip": "⟦203.0.113.7⟧"')
add("company", "⟦Acme Widgets Ltd⟧ signed", "ООО «⟦Ромашка⟧»", "ООО ⟦Ромашка⟧", "company: ⟦Acme Widgets⟧", '"company": "⟦Acme Widgets⟧"', "ИП ⟦Петров Иван⟧", "ИНН ⟦7707083893⟧", "КПП ⟦770701001⟧", "ОГРН ⟦1027700132195⟧", "EIN ⟦12-3456789⟧", "VAT: ⟦DE123456789⟧", '"inn": "⟦7707083893⟧"', "компания ⟦Ромашка⟧")
add("documents", "driver's license ⟦D1234567⟧", "водительское удостоверение ⟦77 12 345678⟧", "contract No. ⟦2024/118-A⟧", "договор № ⟦45-К/2024⟧", "invoice #⟦INV-88231⟧", "policy number: ⟦PL-9912345⟧", "employee ID ⟦E-10422⟧", "⟦EMP-10422⟧", "student id: ⟦88231⟧", "customer number ⟦88231⟧", "VIN ⟦1HGCM82633A004352⟧", "license plate ⟦ABC 1234⟧", "⟦А123ВС777⟧", '"license_plate": "⟦ABC1234⟧"', "табельный номер ⟦004512⟧", '"employeeId": "⟦E10422⟧"')
add("health", "MRN ⟦00482913⟧", "diagnosis: ⟦type 2 diabetes⟧", "diagnosed with ⟦type 2 diabetes⟧", "диагноз: ⟦гипертония⟧", '"diagnosis": "⟦type 2 diabetes⟧"', "полис ОМС ⟦7700001234567890⟧", "insurance number ⟦XH-882134⟧", "name,diagnosis\nx,⟦asthma⟧", "blood type ⟦AB+⟧", "I take ⟦Prozac⟧ daily")
add("money", "salary ⟦$120,000⟧", "my salary is ⟦120000⟧", "зарплата ⟦150 000 руб.⟧", '"salary": ⟦120000⟧', "name,salary\nx,⟦120000⟧", "I earn ⟦$95,000⟧ a year", "bonus: ⟦$5,000⟧", "оклад ⟦80 тыс. руб.⟧")
add("crypto", "⟦0x742d35Cc6634C0532925a3b844Bc454e4438f44e⟧", "⟦1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa⟧")

# Written after the rules, as a check on them: whole sentences, several kinds in one.
SENTENCES = [  # invented keys are written in two pieces, so that secret scanners don't report this file
    'Hi, this is ⟦Laura Bennett⟧ from the billing team',
    'Regards,\n⟦Tom Whitfield⟧',
    'Please send it to ⟦Marcus Lindqvist⟧ at ⟦marcus.l@example.org⟧',
    'You can reach Sarah on ⟦0171 496 0233⟧',
    'emergency contact: ⟦Helen Moss⟧, ⟦+44 20 7946 0321⟧',
    'cell - ⟦(415) 555-0148⟧',
    'тел. для связи ⟦8 (912) 555-01-77⟧',
    'Visa ⟦4242 4242 4242 4242⟧ exp ⟦04/29⟧ cvc ⟦318⟧',
    'Wire to account no. ⟦0048213377⟧, routing ⟦021000021⟧',
    'Sort code ⟦20-45-67⟧, account ⟦73920184⟧',
    '{"ssn":"⟦521-44-9081⟧","dateOfBirth":"⟦1987-03-14⟧","firstName":"⟦Olivia⟧","lastName":"⟦Grant⟧"}',
    'my social is ⟦521-44-9081⟧',
    'Passport number ⟦K4417702⟧',
    'He was born on ⟦14 March 1987⟧',
    'Родился ⟦14.03.1987⟧ в Казани',
    'Меня зовут ⟦Анна Котова⟧, я живу по адресу ⟦ул. Лесная, д. 4, кв. 17⟧',
    'Ship to ⟦48 Elm Street, Boston, MA 02118⟧',
    'We live at ⟦17 Rosewood Avenue, Leeds⟧',
    'wifi password is ⟦Blue!Fox77⟧',
    'PASSWORD=⟦Tr0ub4dor⟧',
    'my pin is ⟦4471⟧',
    'пароль от почты: ⟦Zima2024!⟧',
    'db: postgres://app:⟦s3cretPw9⟧@db.internal/prod',
    'export GITHUB_TOKEN=⟦gh' 'p_a8Kd03Lq9ZxV72bTnM41RwYe65UpSg1cHj0F⟧',
    'Your verification code is ⟦482913⟧',
    'ssh deploy@⟦203.0.113.45⟧',
    'user: ⟦lbennett82⟧',
    'I work at ⟦Northfield Dental LLC⟧',
    'Employer: ⟦Northfield Dental⟧',
    'She has ⟦type 2 diabetes⟧',
    'Patient was prescribed ⟦metformin⟧',
    'allergic to ⟦penicillin⟧',
    'My salary is ⟦$84,500⟧',
    'Зарплата ⟦120 000 руб⟧',
    'He makes ⟦$9,200⟧ a month',
    'Net worth: ⟦$2,400,000⟧',
    'ИНН ⟦7707083893⟧, СНИЛС ⟦112-233-445 95⟧',
    'plate number ⟦7ABC123⟧',
    'VIN ⟦1HGCM82633A004352⟧',
    'Meet me at ⟦51.5033, -0.1196⟧',
    'employee id ⟦EMP-20417⟧',
    'Name | Phone\n⟦Laura Bennett⟧ | ⟦415-555-0148⟧',
    '<phone>⟦4155550148⟧</phone>',
    'send bitcoin to ⟦bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq⟧',
    'insurance policy ⟦HX-5529103⟧',
    'my mother ⟦Margaret Grant⟧ called',
    'Invoice INV-20931 for ⟦Laura Bennett⟧',
    'Dear Mr. ⟦Holloway⟧, your appointment is on Monday',
    'I spoke with ⟦Priyanka Deshmukh⟧ yesterday about the loan',
    'Signed by ⟦Giorgos Papadakis⟧ on behalf of the buyer',
    'Contact: ⟦Rebecca Stone⟧, ⟦rebecca_stone@example.net⟧, ⟦+1-312-555-0187⟧',
    'Tel ⟦+49 30 901820⟧',
    'my phone is ⟦07700 900461⟧',
    'her mobile: ⟦07700 900 982⟧',
    'Mastercard ending, full number ⟦5555 5555 5555 4444⟧',
    'CVV ⟦902⟧, expires ⟦11/2027⟧',
    'IBAN: ⟦DE89 3704 0044 0532 0130 00⟧',
    'BIC ⟦COBADEFFXXX⟧',
    'my bank account is ⟦4400128837⟧',
    'SSN ⟦219-09-9999⟧',
    'driver license ⟦D1234567⟧',
    'passport no ⟦533380006⟧',
    'DOB: ⟦07/22/1990⟧',
    'I was born on ⟦July 22, 1990⟧',
    'date of birth ⟦22.07.1990⟧',
    'My address is ⟦902 Birch Road, Denver, CO 80203⟧',
    'Адрес доставки: ⟦г. Самара, ул. Мира, д. 8⟧',
    'Login: ⟦rstone⟧, password: ⟦Winter#2031⟧',
    'the password is ⟦Winter#2031⟧',
    'the pin code is ⟦8830⟧',
    'api_key = "⟦sk' '-proj-Ab3dEf6hIj9kLm2nOp5qRs8tUv1wXy4z⟧"',
    'AWS_SECRET_ACCESS_KEY=⟦wJalrXUtnFEMIK7MDENGbPxRfiCYzzKEYabcd⟧',
    'Bearer ⟦ey' 'JhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0In0.c2lnbmF0dXJlX3ZhbHVl⟧',
    'door code is ⟦5519⟧',
    'код из смс: ⟦739204⟧',
    'client: ⟦Brightwater Holdings Ltd⟧',
    'договор с ООО «⟦Северный ветер⟧»',
    'diagnosed with ⟦asthma⟧ in 2019',
    'blood type ⟦O-⟧',
    'annual salary: ⟦95,000 USD⟧',
    'email,amount\n⟦kim@example.com⟧,20',
    '- name: ⟦Rebecca Stone⟧\n  email: ⟦rebecca_stone@example.net⟧',
    '<customer><name>⟦Rebecca Stone⟧</name><email>⟦rebecca_stone@example.net⟧</email></customer>',
    'server at ⟦192.168.14.22⟧ is down',
    'MAC ⟦00:1A:2B:3C:4D:5E⟧',
    'Мой коллега ⟦Фарид Мамедов⟧ уволен',
    'Звонил ⟦Игорь Савельев⟧, просил перезвонить на ⟦+7 495 555-01-32⟧',
    'tracking for patient ⟦Oyelaran Adeyemi⟧, MRN ⟦00482913⟧',
]
CASES += [("sentence", s) for s in SENTENCES]
