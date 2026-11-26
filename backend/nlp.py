"""spaCy-based risk-signal extraction.

Pipeline per risk record: lowercase -> tokenize -> drop stop words/punctuation ->
lemmatize -> match lemmas against a category lexicon -> return the sentence that
contains the match as evidence. One primary signal is recorded per category per
record; the scoring engine deduplicates categories again across records.
"""
from typing import Any, Dict, List

import spacy

try:
    nlp = spacy.load("en_core_web_sm")
except OSError as exc:  # pragma: no cover - environment problem, not a code path
    raise RuntimeError(
        "spaCy model 'en_core_web_sm' is not installed. Install it with: "
        "pip install https://github.com/explosion/spacy-models/releases/download/"
        "en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl"
    ) from exc

EXTRACTOR_VERSION = f"spacy-lemma-lexicon/1.0 ({nlp.meta['name']} {nlp.meta['version']})"

# Define risk lexicons based on lemmas
RISK_LEXICON: Dict[str, List[str]] = {
    "compliance": ["regulatory", "investigation", "lawsuit", "breach", "penalty", "fine", "sue", "violation", "audit",
                   "compliance"],
    "financial": ["revenue", "decline", "bankrupt", "loss", "debt", "insolvency", "liquidate", "drop", "margin"],
    "operational": ["outage", "incident", "downtime", "disruption", "delay", "failure", "cyberattack", "hack", "breach"]
}


def extract_risk_signals(text: str) -> List[Dict[str, Any]]:
    """
    Processes text using lemmatization and sentence boundary detection
    to extract risk signals and their surrounding context.

    Returns a list of {"category", "keyword_matched", "context", "evidence_start",
    "evidence_end"} where `context` is the exact sentence from the original text in
    which the keyword was found and text[evidence_start:evidence_end] == context.
    The offsets are None in the rare case that lowercasing shifted character offsets.
    """
    if not text or not text.strip():
        return []

    lowered = text.lower()
    doc = nlp(lowered)
    # str.lower() keeps character offsets for virtually all input; when it does not
    # (a few special Unicode characters), fall back to the lowercased sentence.
    offsets_preserved = len(lowered) == len(text)

    detected_signals: List[Dict[str, Any]] = []
    seen_categories = set()

    # Extract root lemmas, ignoring punctuation and common stop words
    lemmas = {token.lemma_ for token in doc if not token.is_stop and not token.is_punct}

    for category, keywords in RISK_LEXICON.items():
        if category in seen_categories:
            continue
        for keyword in keywords:
            if keyword not in lemmas:
                continue
            # Find the sentence containing the lemma to provide contextual evidence
            for sent in doc.sents:
                if keyword in {t.lemma_ for t in sent}:
                    start, end = sent.start_char, sent.end_char
                    if offsets_preserved:
                        # Trim surrounding whitespace while keeping offsets exact.
                        while start < end and text[start].isspace():
                            start += 1
                        while end > start and text[end - 1].isspace():
                            end -= 1
                        evidence, span = text[start:end], (start, end)
                    else:
                        evidence, span = sent.text.strip(), (None, None)
                    detected_signals.append({
                        "category": category,
                        "keyword_matched": keyword,
                        "context": evidence,
                        "evidence_start": span[0],
                        "evidence_end": span[1],
                    })
                    seen_categories.add(category)
                    break
            if category in seen_categories:
                break

    return detected_signals
