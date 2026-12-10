import json

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from maskguard import placeholder as ph
from maskguard.config import Config
from maskguard.masker import Masker
from maskguard.vault import Vault

SEEDS = [
    "jane.doe@example.com", "+44 20 7946 0958", "4111 1111 1111 1111", "123-45-6789",
    "192.168.10.42", "AKIAIOSFODNN7EXAMPLE", "<<EMAIL_1>>", "<< email_2 >>", "<<", ">>",
    "<<LITERAL_1>>", "Acme", "日本語テキスト", "😀", "\\n\"quoted\"", "```py\nx = 1\n```", "_", "1",
]
fragments = st.one_of(st.sampled_from(SEEDS), st.text(alphabet="<>_ aAzZ09@.:-\n\t\"\\é😀", max_size=8), st.text(max_size=6))
texts = st.lists(fragments, max_size=12).map("".join)


def fresh():
    return Masker(Config(terms={"Acme": "CLIENT"}), Vault())


@settings(max_examples=600, suppress_health_check=[HealthCheck.too_slow])
@given(texts)
def test_unmask_mask_identity(x):
    m = fresh()
    masked, spans = m.mask_text(x)
    assert m.vault.unmask(masked) == x
    # every placeholder-looking thing in the output was minted by us
    for mt in ph.TOLERANT_RE.finditer(masked):
        assert m.vault.lookup(ph.canonical(mt)) is not None


@settings(max_examples=300, suppress_health_check=[HealthCheck.too_slow])
@given(texts)
def test_json_escaped_unmask(x):
    m = fresh()
    masked, _ = m.mask_text(x)
    raw = json.dumps({"v": masked}, ensure_ascii=False)
    assert json.loads(m.vault.unmask(raw, json_escape=True))["v"] == x


@settings(max_examples=300)
@given(texts, texts)
def test_consistent_placeholders(a, b):
    m = fresh()
    ma, _ = m.mask_text(a + " jane.doe@example.com ")
    mb, _ = m.mask_text(" jane.doe@example.com " + b)
    p = m.vault._by_value["jane.doe@example.com"]
    assert p in ma and p in mb


def test_seeded_values_never_in_output():
    m = fresh()
    text = " | ".join(SEEDS[:6]) + " Acme"
    masked, _ = m.mask_text(text)
    for v in SEEDS[:6] + ["Acme"]:
        assert v not in masked
    assert m.vault.unmask(masked) == text


def test_tolerant_unmask_counts_warning():
    v = Vault()
    p = v.placeholder_for("x@y.com", "EMAIL")
    assert p == "<<EMAIL_1>>"
    assert v.unmask("to << email_1 >> and <<Email_1>>") == "to x@y.com and x@y.com"
    assert v.tolerant_hits == 2
    assert v.unmask("<<EMAIL_9>>") == "<<EMAIL_9>>" and v.unknown_hits == 1
