"""Automated validation for multilingual scheme translations and back-translation signals."""
from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .hashing import extract_translatable_source

# Native Indic/Arabic Unicode digit zero codepoints mapped to ASCII '0'-'9'
_DIGIT_RANGES = (
    ("\u0966", "\u096f"),  # Devanagari (hi, mr)
    ("\u09e6", "\u09ef"),  # Bengali / Assamese (bn, as)
    ("\u0a66", "\u0a6f"),  # Gurmukhi (pa)
    ("\u0ae6", "\u0aef"),  # Gujarati (gu)
    ("\u0b66", "\u0b6f"),  # Odia (or)
    ("\u0be6", "\u0bef"),  # Tamil (ta)
    ("\u0c66", "\u0c6f"),  # Telugu (te)
    ("\u0ce6", "\u0cef"),  # Kannada (kn)
    ("\u0d66", "\u0d6f"),  # Malayalam (ml)
    ("\u06f0", "\u06f9"),  # Extended Arabic-Indic (ur)
    ("\u0660", "\u0669"),  # Arabic-Indic
)

_DIGIT_TRANS: dict[int, str] = {}
for _start, _end in _DIGIT_RANGES:
    for _offset in range(10):
        _DIGIT_TRANS[ord(_start) + _offset] = str(_offset)

# Common English number words -> canonical integer strings (standalone words)
_EN_NUMBER_WORDS: dict[str, str] = {
    "zero": "0",
    "one": "1",
    "two": "2",
    "three": "3",
    "four": "4",
    "five": "5",
    "six": "6",
    "seven": "7",
    "eight": "8",
    "nine": "9",
    "ten": "10",
    "eleven": "11",
    "twelve": "12",
    "thirteen": "13",
    "fourteen": "14",
    "fifteen": "15",
    "sixteen": "16",
    "seventeen": "17",
    "eighteen": "18",
    "nineteen": "19",
    "twenty": "20",
    "thirty": "30",
    "forty": "40",
    "fifty": "50",
    "sixty": "60",
    "seventy": "70",
    "eighty": "80",
    "ninety": "90",
}

# Common unambiguous Indic standalone number words mapped to canonical integer strings
_INDIC_NUMBER_WORDS: dict[str, str] = {
    # Telugu
    "ఒక": "1", "ఒకటి": "1", "రెండు": "2", "మూడు": "3", "నాలుగు": "4", "ఐదు": "5",
    "ఆరు": "6", "ఏడు": "7", "ఎనిమిది": "8", "తొమ్మిది": "9", "పది": "10",
    # Hindi / Marathi
    "एक": "1", "दो": "2", "तीन": "3", "चार": "4", "पाँच": "5", "पांच": "5",
    "छह": "6", "सात": "7", "आठ": "8", "नौ": "9", "दस": "10",
    "दोन": "2", "पाच": "5", "सहा": "6", "दहा": "10",
    # Tamil
    "ஒன்று": "1", "இரண்டு": "2", "மூன்று": "3", "நான்கு": "4", "ஐந்து": "5",
    # Kannada
    "ಒಂದು": "1", "ಎರಡು": "2", "ಮೂರು": "3", "ನಾಲ್ಕು": "4", "ಐದು": "5",
    # Malayalam
    "ഒന്ന്": "1", "രണ്ട്": "2", "മൂന്ന്": "3", "നാല്": "4", "അഞ്ച്": "5",
    # Bengali / Assamese
    "এক": "1", "দুই": "2", "তিন": "3", "চার": "4", "পাঁচ": "5",
    # Gujarati
    "બે": "2", "ત્રણ": "3", "ચાર": "4", "પાંચ": "5",
    # Punjabi
    "ਇੱਕ": "1", "ਦੋ": "2", "ਤਿੰਨ": "3", "ਚਾਰ": "4", "ਪੰਜ": "5",
    # Odia
    "ଏକ": "1", "ଦୁଇ": "2", "ତିନି": "3", "ଚାରି": "4", "ପାଞ୍ଚ": "5",
    # Urdu
    "ایک": "1", "دو": "2", "تین": "3", "چار": "4", "پانچ": "5",
}

_CURRENCY_RE = re.compile(
    r"(₹|(?<![A-Za-z])Rs\.?(?![A-Za-z])|(?<![A-Za-z])INR(?![A-Za-z])"
    r"|રૂ\.?|रु\.?|रुपये|రూ\.?|రు\.?|రూపాయలు|ரூ\.?|ರೂ\.?|രൂ\.?|টাকা|টকা|روپے)",
    re.IGNORECASE,
)
_URL_RE = re.compile(r"https?://[^\s)\],\"'<>]+|(?:www\.)?[a-z0-9.-]+\.(?:gov|nic)\.in(?:/[^\s)\],\"'<>]*)?", re.IGNORECASE)
_PHONE_RE = re.compile(r"(?<!\d)(?:1800[-\s]?\d{3}[-\s]?\d{3,4}|155261|1930|(?:\+91[-\s]?)?[6-9]\d{9})(?!\d)")
_YEAR_RE = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")
_DATE_RE = re.compile(r"(?<!\d)\d{1,2}[/-]\d{1,2}[/-]\d{2,4}(?!\d)")
_ACRONYM_RE = re.compile(
    r"\b(?:PM-[A-Z]{2,10}|AB-PMJAY|PMFBY|PMJAY|PMAY|PMUY|PMMY|PMVVY|MGNREGA|"
    r"NRLM|DDUGKY|AICTE|UGC|NSAP|NSP|UDID|BOCW|APBOCWWB|MSME|DPIIT|SC|ST|OBC|EBC|DNT|BPL|AAY|SHG|KCC|UIDAI|OTP|CSC|IFSC)\b"
)

_EN_NEGATION_RE = re.compile(r"\b(?:not|no|never|without|excluding|except|unless|neither|nor|ineligible|disqualified)\b", re.IGNORECASE)
_INDIC_NEGATION_TOKENS = (
    "కాదు", "లేదు", "లేని", "మినహా", "తప్ప", "కాని", "అర్హులు కారు",  # te
    "नहीं", "बिना", "छोड़कर", "अलावा", "अपात्र", "नाही", "शिवाय",  # hi/mr
    "இல்லை", "அல்ல", "தவிர",  # ta
    "ಇಲ್ಲ", "ಅಲ್ಲ", "ಹೊರತು",  # kn
    "അല്ല", "ഇല്ല", "ഒഴികെ",  # ml
    "নয়", "নেই", "ছাড়া", "ব্যতীত", "নহয়",  # bn/as
    "નથી", "સિવાય",  # gu
    "ਨਹੀਂ", "ਬਿਨਾਂ", "ਛੱਡ ਕੇ",  # pa
    "ନାହିଁ", "ନୁହେଁ", "ବ୍ୟତୀତ",  # or
    "نہیں", "بغیر", "سوائے", "علاوہ",  # ur
)

_EN_DIRECTION_RE = re.compile(
    r"\b(?:minimum|at least|maximum|at most|up to|upto|below|under|above|over|more than|less than|exceeding)\b",
    re.IGNORECASE,
)


def normalize_digits(text: str) -> str:
    return text.translate(_DIGIT_TRANS)


def extract_number_multiset(text: str, *, include_words: bool = True) -> Counter[str]:
    """Extract normalized numeric tokens (ASCII, Indic digits, optional number words) as a multiset."""
    norm = normalize_digits(text)
    counts: Counter[str] = Counter()

    # Match numbers with optional Indian/Western comma grouping and decimals (e.g. 2,50,000 or 5.5)
    for match in re.finditer(r"(?<![A-Za-z0-9])\d[\d,]*(?:\.\d+)?(?![A-Za-z0-9])", norm):
        raw = match.group(0).replace(",", "")
        if "." in raw:
            raw = raw.rstrip("0").rstrip(".") or "0"
        else:
            raw = str(int(raw))
        counts[raw] += 1

    if include_words:
        lower_tokens = re.findall(r"[A-Za-z]+", norm.lower())
        for tok in lower_tokens:
            if tok in _EN_NUMBER_WORDS:
                counts[_EN_NUMBER_WORDS[tok]] += 1
        # Split whitespace/punctuation tokens for Indic number words
        for tok in re.split(r"[\s,.;:!?()\"'“”‘’/\-]+", norm):
            if tok in _INDIC_NUMBER_WORDS:
                counts[_INDIC_NUMBER_WORDS[tok]] += 1
    return counts


def _extract_urls(text: str) -> Counter[str]:
    return Counter(m.group(0).rstrip(".").lower() for m in _URL_RE.finditer(text))


def _extract_phones(text: str) -> Counter[str]:
    norm = normalize_digits(text)
    return Counter(re.sub(r"[\s-]", "", m.group(0)) for m in _PHONE_RE.finditer(norm))


def _extract_dates_and_years(text: str) -> tuple[Counter[str], Counter[str]]:
    norm = normalize_digits(text)
    dates = Counter(m.group(0) for m in _DATE_RE.finditer(norm))
    years = Counter(m.group(0) for m in _YEAR_RE.finditer(norm))
    return dates, years


def _has_currency(text: str) -> bool:
    return bool(_CURRENCY_RE.search(text))


def _compare_pair(
    field_label: str,
    src_text: str,
    dst_text: str,
    errors: list[str],
    warnings: list[str],
) -> None:
    if not src_text.strip():
        return
    if not dst_text.strip():
        errors.append(f"{field_label}: missing translated text")
        return

    src_nums = extract_number_multiset(src_text)
    dst_nums = extract_number_multiset(dst_text)
    if src_nums != dst_nums:
        errors.append(
            f"{field_label}: number multiset mismatch (expected={dict(src_nums)}, got={dict(dst_nums)})"
        )

    if _has_currency(src_text) and not _has_currency(dst_text):
        errors.append(f"{field_label}: currency symbol/marker missing from translation")

    src_urls = _extract_urls(src_text)
    dst_urls = _extract_urls(dst_text)
    if src_urls != dst_urls:
        errors.append(f"{field_label}: URL/domain mismatch (expected={dict(src_urls)}, got={dict(dst_urls)})")

    src_phones = _extract_phones(src_text)
    dst_phones = _extract_phones(dst_text)
    if src_phones != dst_phones:
        errors.append(
            f"{field_label}: phone/helpline mismatch (expected={dict(src_phones)}, got={dict(dst_phones)})"
        )

    src_dates, src_years = _extract_dates_and_years(src_text)
    dst_dates, dst_years = _extract_dates_and_years(dst_text)
    if src_dates != dst_dates or src_years != dst_years:
        errors.append(
            f"{field_label}: date/year mismatch (expected dates={dict(src_dates)} years={dict(src_years)}, "
            f"got dates={dict(dst_dates)} years={dict(dst_years)})"
        )

    src_acronyms = Counter(m.group(0) for m in _ACRONYM_RE.finditer(src_text))
    if src_acronyms:
        dst_acronyms = Counter(m.group(0) for m in _ACRONYM_RE.finditer(dst_text))
        for acr, cnt in src_acronyms.items():
            if dst_acronyms[acr] < cnt:
                errors.append(f"{field_label}: official acronym {acr!r} missing or altered")

    # Polarity & negation checks (eligibility/benefit critical)
    src_neg = len(_EN_NEGATION_RE.findall(src_text))
    dst_neg = sum(dst_text.count(tok) for tok in _INDIC_NEGATION_TOKENS) + len(_EN_NEGATION_RE.findall(dst_text))
    if src_neg > 0 and dst_neg == 0:
        warnings.append(f"{field_label}: English contains negation ({src_neg}x) but no negation marker detected")
    elif src_neg == 0 and dst_neg > 0:
        warnings.append(f"{field_label}: translation introduces negation marker absent in English")

    if _EN_DIRECTION_RE.search(src_text) and field_label in ("eligibility_text", "benefit", "benefits_full"):
        warnings.append(f"{field_label}: contains threshold direction terms requiring human review")


@dataclass
class ValidationResult:
    valid: bool
    status: str  # "translated" or "needs_review"
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def validate_scheme_translation(
    scheme: dict[str, Any],
    lang: str,
    translated_fields: dict[str, Any],
) -> ValidationResult:
    """Validate translated fields for one scheme and one target language."""
    src = extract_translatable_source(scheme)
    errors: list[str] = []
    warnings: list[str] = []

    if not isinstance(translated_fields, dict):
        return ValidationResult(valid=False, status="needs_review", errors=["Translation payload must be an object"])

    # Check scheme ID preservation if explicitly embedded in scalar text
    scheme_id = str(scheme.get("id") or "")

    for key in ("name", "summary", "description", "benefit", "benefits_full", "eligibility_text"):
        src_val = str(src.get(key) or "")
        if not src_val.strip():
            continue
        dst_val = str(translated_fields.get(key) or "")
        _compare_pair(key, src_val, dst_val, errors, warnings)
        if scheme_id and scheme_id in src_val and scheme_id not in dst_val:
            errors.append(f"{key}: scheme ID {scheme_id!r} missing from translation")

    # Documents keyed by ID
    src_docs: dict[str, str] = src["documents"]
    dst_docs_raw = translated_fields.get("documents")
    if src_docs:
        if not isinstance(dst_docs_raw, dict):
            errors.append("documents: expected dict keyed by document ID")
        else:
            missing_ids = sorted(set(src_docs.keys()) - set(dst_docs_raw.keys()))
            extra_ids = sorted(set(dst_docs_raw.keys()) - set(src_docs.keys()))
            if missing_ids:
                errors.append(f"documents: missing document IDs {missing_ids}")
            if extra_ids:
                errors.append(f"documents: unexpected document IDs {extra_ids}")
            for doc_id, s_doc in src_docs.items():
                if doc_id in dst_docs_raw:
                    _compare_pair(f"documents[{doc_id}]", s_doc, str(dst_docs_raw[doc_id] or ""), errors, warnings)

    # Steps count and order preserved
    src_steps: list[dict[str, str]] = src["steps"]
    dst_steps_raw = translated_fields.get("steps")
    if src_steps:
        if not isinstance(dst_steps_raw, list):
            errors.append("steps: expected list of step objects")
        elif len(dst_steps_raw) != len(src_steps):
            errors.append(f"steps: count mismatch (expected={len(src_steps)}, got={len(dst_steps_raw)})")
        else:
            for idx, (s_step, d_step) in enumerate(zip(src_steps, dst_steps_raw)):
                if not isinstance(d_step, dict):
                    errors.append(f"steps[{idx}]: expected object with title and detail")
                    continue
                _compare_pair(f"steps[{idx}].title", s_step["title"], str(d_step.get("title") or ""), errors, warnings)
                _compare_pair(f"steps[{idx}].detail", s_step["detail"], str(d_step.get("detail") or ""), errors, warnings)

    # Demo rules (if present)
    src_rules: dict[str, str] = src["rules"]
    dst_rules_raw = translated_fields.get("rules")
    if src_rules and isinstance(dst_rules_raw, dict):
        missing_r = sorted(set(src_rules.keys()) - set(dst_rules_raw.keys()))
        if missing_r:
            errors.append(f"rules: missing rule IDs {missing_r}")
        for r_id, r_cond in src_rules.items():
            if r_id in dst_rules_raw:
                _compare_pair(f"rules[{r_id}]", r_cond, str(dst_rules_raw[r_id] or ""), errors, warnings)

    valid = len(errors) == 0
    return ValidationResult(
        valid=valid,
        status="translated" if valid else "needs_review",
        errors=errors,
        warnings=warnings,
    )


def compare_backtranslation(
    source_english: str,
    backtranslated_english: str,
    field_label: str,
) -> ValidationResult:
    """Compare original English against back-translated English as a review signal (never proof)."""
    errors: list[str] = []
    warnings: list[str] = [
        f"{field_label}: back-translation is a review signal only; human review required before verifying"
    ]
    src_nums = extract_number_multiset(source_english)
    back_nums = extract_number_multiset(backtranslated_english)
    if src_nums != back_nums:
        errors.append(
            f"{field_label} back-translation: number multiset mismatch (src={dict(src_nums)}, back={dict(back_nums)})"
        )
    src_neg = len(_EN_NEGATION_RE.findall(source_english))
    back_neg = len(_EN_NEGATION_RE.findall(backtranslated_english))
    if (src_neg > 0) != (back_neg > 0):
        errors.append(
            f"{field_label} back-translation: negation mismatch (src={src_neg}, back={back_neg})"
        )
    src_dir = Counter(m.group(0).lower() for m in _EN_DIRECTION_RE.finditer(source_english))
    back_dir = Counter(m.group(0).lower() for m in _EN_DIRECTION_RE.finditer(backtranslated_english))
    if bool(src_dir) != bool(back_dir):
        warnings.append(
            f"{field_label} back-translation: threshold direction shift ({dict(src_dir)} vs {dict(back_dir)})"
        )
    return ValidationResult(
        valid=len(errors) == 0,
        status="translated" if not errors else "needs_review",
        errors=errors,
        warnings=warnings,
    )


def extract_demo_telugu_fields(scheme: dict[str, Any]) -> dict[str, Any]:
    """Extract existing *_te fields from a demo_schemes.json record without modifying it."""
    docs = {
        str(d["id"]): str(d.get("name_te") or "")
        for d in (scheme.get("documents") or [])
        if isinstance(d, dict) and d.get("id") is not None
    }
    steps = [
        {
            "title": str(s.get("title_te") or ""),
            "detail": str(s.get("detail_te") or ""),
        }
        for s in (scheme.get("steps") or [])
        if isinstance(s, dict)
    ]
    rules = {
        str(r["id"]): str(r.get("condition_te") or "")
        for r in (scheme.get("rules") or [])
        if isinstance(r, dict) and r.get("id") is not None and str(r.get("condition_te") or "").strip()
    }
    return {
        "name": str(scheme.get("name_te") or ""),
        "summary": str(scheme.get("summary_te") or ""),
        "description": "",
        "benefit": str(scheme.get("benefit_te") or ""),
        "benefits_full": "",
        "eligibility_text": "",
        "documents": docs,
        "steps": steps,
        "rules": rules,
    }


def calibrate_demo_validator(demo_path: Path) -> dict[str, Any]:
    """Run validator in report-only mode against existing demo Telugu without modifying or auto-approving."""
    schemes = json.loads(demo_path.read_text(encoding="utf-8"))
    accepted = 0
    rejected = 0
    fields_checked = 0
    findings: list[dict[str, Any]] = []

    for scheme in schemes:
        te_fields = extract_demo_telugu_fields(scheme)
        res = validate_scheme_translation(scheme, "te", te_fields)
        fields_checked += (
            sum(1 for k in ("name", "summary", "benefit") if str(scheme.get(k) or "").strip())
            + len(te_fields["documents"])
            + len(te_fields["steps"]) * 2
            + len(te_fields["rules"])
        )
        if res.valid:
            accepted += 1
        else:
            rejected += 1
        findings.append({
            "scheme_id": scheme["id"],
            "valid": res.valid,
            "errors": res.errors,
            "warnings": res.warnings,
        })

    return {
        "demo_path": str(demo_path),
        "schemes_checked": len(schemes),
        "fields_checked": fields_checked,
        "accepted": accepted,
        "rejected": rejected,
        "findings": findings,
    }
