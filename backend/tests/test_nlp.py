import pytest

from nlp import RISK_LEXICON, extract_risk_signals


@pytest.mark.parametrize(
    "text,category,keyword",
    [
        ("The company is undergoing a regulatory investigation.", "compliance", "regulatory"),
        ("The vendor was sued by a former client.", "compliance", "sue"),
        ("Revenue has seen a sharp decline.", "financial", "revenue"),
        ("The supplier filed for insolvency.", "financial", "insolvency"),
        ("A massive server outage hit the region.", "operational", "outage"),
        ("Shipments faced repeated delays.", "operational", "delay"),
    ],
)
def test_extracts_expected_category_and_lemma(text, category, keyword):
    signals = extract_risk_signals(text)
    by_cat = {s["category"]: s for s in signals}
    assert category in by_cat
    assert by_cat[category]["keyword_matched"] == keyword


def test_evidence_is_exact_original_sentence():
    text = "Acme Corp reported strong growth. However, ACME faced a Regulatory Investigation in Q3."
    [signal] = extract_risk_signals(text)
    assert signal["category"] == "compliance"
    assert signal["context"] == "However, ACME faced a Regulatory Investigation in Q3."
    assert signal["context"] in text


def test_one_signal_per_category_per_record():
    text = "A lawsuit was filed. A regulatory fine followed. Another penalty came later."
    signals = extract_risk_signals(text)
    assert [s["category"] for s in signals] == ["compliance"]


def test_multi_category_record():
    text = "A data breach caused a regulatory investigation and a revenue loss."
    cats = {s["category"] for s in extract_risk_signals(text)}
    assert cats == {"compliance", "financial", "operational"}  # 'breach' is in two lexicons


@pytest.mark.parametrize("text", ["", "   ", "\n\t", "The vendor delivered on time and on budget."])
def test_no_signals_for_empty_or_benign_text(text):
    assert extract_risk_signals(text) == []


def test_handles_unicode_and_punctuation_noise():
    signals = extract_risk_signals("⚠️ Überraschung!!! The firm's debt — massive — keeps rising…")
    assert {s["category"] for s in signals} == {"financial"}


def test_output_shape_and_categories_are_known():
    signals = extract_risk_signals("An outage and a lawsuit and a debt default.")
    for s in signals:
        assert set(s) == {"category", "keyword_matched", "context", "evidence_start", "evidence_end"}
        assert s["category"] in RISK_LEXICON
        assert s["keyword_matched"] in RISK_LEXICON[s["category"]]


def test_extraction_is_deterministic():
    text = "Cyberattack hackers breached the database, triggering a regulatory audit and revenue decline."
    first = extract_risk_signals(text)
    for _ in range(10):
        assert extract_risk_signals(text) == first


def test_known_limitation_negation_is_not_handled():
    # Documented limitation measured by the evaluation benchmark: lexicon matching
    # has no negation handling, so "no downtime" still yields an operational signal.
    cats = {s["category"] for s in extract_risk_signals("The update deployed with no downtime.")}
    assert cats == {"operational"}


def test_evidence_offsets_point_to_exact_span():
    text = "  Intro line here.\n\n   Then a  regulatory lawsuit hit.   Revenue held steady.  "
    for s in extract_risk_signals(text):
        assert text[s["evidence_start"]:s["evidence_end"]] == s["context"]
        assert s["context"] == s["context"].strip()


@pytest.mark.parametrize("text", [
    "Quarterly review completed. All deliveries arrived on schedule.",
    "The supplier opened a second warehouse to expand capacity.",
    "Customer satisfaction scores improved for the third straight quarter.",
])
def test_clean_vendor_text_has_no_false_positives(text):
    assert extract_risk_signals(text) == []
