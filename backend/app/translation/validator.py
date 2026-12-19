"""Automated validation for multilingual scheme translations and back-translation signals.

Number comparison trade-off (Stage B2):
    Word-derived indefinite articles and the prose word "one" (e.g., English "one",
    Telugu "ఒక", Hindi "एक", Punjabi "ਇੱਕ", Urdu "ایک", etc.) are ignored on BOTH
    sides of number-multiset comparisons. Reason: Indian languages routinely render
    English indefinite articles ("a" / "an") with word-derived "one" forms ("एक",
    "ఒక", etc.), which caused repeated false rejections when English had "a" and no
    number. Literal digits ("1" and native Unicode digits like "౧", "१", "১", "۱")
    are NEVER ignored and remain strictly compared, as are number words >= 2.
"""
from __future__ import annotations

import json
import re
import unicodedata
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

# Common English number words -> canonical integer strings (excluding word-derived "one"; see module docstring)
_EN_NUMBER_WORDS: dict[str, str] = {
    "zero": "0",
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

# Unambiguous Indic standalone number words >= 2 (and zero) across all 12 target languages.
# Word-derived "1"/indefinite-article forms are intentionally excluded on both sides (see docstring).
_INDIC_NUMBER_WORDS: dict[str, str] = {
    # Telugu (te)
    "సున్నా": "0", "రెండు": "2", "మూడు": "3", "నాలుగు": "4", "ఐదు": "5",
    "ఆరు": "6", "ఏడు": "7", "ఎనిమిది": "8", "తొమ్మిది": "9", "పది": "10",
    # Hindi (hi) & Marathi (mr)
    "शून्य": "0", "दो": "2", "तीन": "3", "चार": "4", "पाँच": "5", "पांच": "5",
    "छह": "6", "छः": "6", "सात": "7", "आठ": "8", "नौ": "9", "दस": "10",
    "दोन": "2", "पाच": "5", "सहा": "6", "नऊ": "9", "दहा": "10",
    # Tamil (ta)
    "பூஜ்ஜியம்": "0", "இரண்டு": "2", "மூன்று": "3", "நான்கு": "4", "ஐந்து": "5",
    "ஆறு": "6", "ஏழு": "7", "எட்டு": "8", "ஒன்பது": "9", "பத்து": "10",
    # Kannada (kn)
    "ಸೊನ್ನೆ": "0", "ಎರಡು": "2", "ಮೂರು": "3", "ನಾಲ್ಕು": "4", "ಐದು": "5",
    "ಆರು": "6", "ಏಳು": "7", "ಎಂಟು": "8", "ಒಂಬತ್ತು": "9", "ಹತ್ತು": "10",
    # Malayalam (ml)
    "പൂജ്യം": "0", "രണ്ട്": "2", "മൂന്ന്": "3", "നാല്": "4", "അഞ്ച്": "5",
    "ആറ്": "6", "ഏഴ്": "7", "എട്ട്": "8", "ഒൻപത്": "9", "ഒമ്പത്": "9", "പത്ത്": "10",
    # Bengali (bn) & Assamese (as)
    "শূন্য": "0", "দুই": "2", "তিন": "3", "তিনি": "3", "চার": "4", "চাৰি": "4",
    "পাঁচ": "5", "ছয়": "6", "ছয়": "6", "সাত": "7", "আট": "8", "আঠ": "8",
    "নয়": "9", "নয়": "9", "দশ": "10", "দহ": "10",
    # Gujarati (gu)
    "શૂન્ય": "0", "બે": "2", "ત્રણ": "3", "ચાર": "4", "પાંચ": "5",
    "છ": "6", "સાત": "7", "આઠ": "8", "નવ": "9", "દસ": "10",
    # Punjabi (pa)
    "ਸਿਫ਼ਰ": "0", "ਦੋ": "2", "ਤਿੰਨ": "3", "ਚਾਰ": "4", "ਪੰਜ": "5",
    "ਛੇ": "6", "ਸੱਤ": "7", "ਅੱਠ": "8", "ਨੌਂ": "9", "ਨੌ": "9", "ਦਸ": "10",
    # Odia (or)
    "ଶୂନ୍ୟ": "0", "ଦୁଇ": "2", "ତିନି": "3", "ଚାରି": "4", "ପାଞ୍ଚ": "5",
    "ଛଅ": "6", "ସାତ": "7", "ଆଠ": "8", "ନଅ": "9", "ଦଶ": "10",
    # Urdu (ur)
    "صفر": "0", "دو": "2", "تین": "3", "چار": "4", "پانچ": "5",
    "چھ": "6", "سات": "7", "آٹھ": "8", "نو": "9", "دس": "10",
}

_CURRENCY_RE = re.compile(
    r"(₹|(?<![A-Za-z])Rs\.?(?![A-Za-z])|(?<![A-Za-z])INR(?![A-Za-z])"
    r"|రూ\.?|రు\.?|రూపాయలు|రుపాయలు"
    r"|रु\.?|रुपये|रुपए|रुपया"
    r"|ரூ\.?|ரூபாய்"
    r"|ರೂ\.?|ರೂಪಾಯಿ"
    r"|രൂ\.?|രൂപ"
    r"|টাকা|টকা|(?<![\u0980-\u09FF])টা\.?(?![\u0980-\u09FF])"
    r"|રૂ\.?|રૂપિયા"
    r"|ਰੁ\.?|ਰੁਪਏ"
    r"|ଟଙ୍କା|(?<![\u0B00-\u0B7F])ଟ\.?(?![\u0B00-\u0B7F])"
    r"|روپے|روپیہ)",
    re.IGNORECASE,
)
_URL_RE = re.compile(r"https?://[^\s)\],\"'<>]+|(?:www\.)?[a-z0-9.-]+\.(?:gov|nic)\.in(?:/[^\s)\],\"'<>]*)?", re.IGNORECASE)
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?<!\d)(?:1800[-\s]?\d{3}[-\s]?\d{3,4}|155261|1930|(?:\+91[-\s]?)?[6-9]\d{9})(?!\d)")
_YEAR_RE = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")
_DATE_RE = re.compile(r"(?<!\d)\d{1,2}[/-]\d{1,2}[/-]\d{2,4}(?!\d)")
# Note: use ASCII alphanumeric boundaries so Indic suffixes like OTPని or UIDAIతో match,
# while arbitrary Latin words containing an acronym (e.g. foobarOTP) do NOT match.
_ACRONYM_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:PM-[A-Z]{2,10}|AB-PMJAY|PMFBY|PMJAY|PMAY|PMUY|PMMY|PMVVY|MGNREGA|"
    r"NRLM|DDUGKY|AICTE|UGC|NSAP|NSP|UDID|BOCW|APBOCWWB|MSME|DPIIT|SC|ST|OBC|EBC|DNT|BPL|AAY|SHG|KCC|UIDAI|OTP|CSC|IFSC|VLE|DBT|KYC|NPCI|PFMS)(?![A-Za-z0-9])"
)

# Primary Indic/Arabic script Unicode ranges for mixed-script leakage checks
_SCRIPT_RANGES: tuple[tuple[str, tuple[tuple[int, int], ...]], ...] = (
    ("Telugu", ((0x0C00, 0x0C7F),)),
    ("Devanagari", ((0x0900, 0x097F), (0xA8E0, 0xA8FF))),
    ("Tamil", ((0x0B80, 0x0BFF),)),
    ("Kannada", ((0x0C80, 0x0CFF),)),
    ("Malayalam", ((0x0D00, 0x0D7F),)),
    ("Bengali-Assamese", ((0x0980, 0x09FF),)),
    ("Gujarati", ((0x0A80, 0x0AFF),)),
    ("Gurmukhi", ((0x0A00, 0x0A7F),)),
    ("Odia", ((0x0B00, 0x0B7F),)),
    ("Arabic", ((0x0600, 0x06FF), (0x0750, 0x077F), (0x08A0, 0x08FF), (0xFB50, 0xFDFF), (0xFE70, 0xFEFF))),
)

_LANG_ALLOWED_SCRIPTS: dict[str, set[str]] = {
    "te": {"Telugu"},
    "hi": {"Devanagari"},
    "mr": {"Devanagari"},
    "ta": {"Tamil"},
    "kn": {"Kannada"},
    "ml": {"Malayalam"},
    "bn": {"Bengali-Assamese"},
    "as": {"Bengali-Assamese"},
    "gu": {"Gujarati"},
    "pa": {"Gurmukhi"},
    "or": {"Odia"},
    "ur": {"Arabic"},
}

_PERMITTED_COMMON_LATIN = {"rs", "inr", "ekyc", "e-kyc", "id", "sl", "no", "http", "https"}
_QUOTED_PHRASE_RE = re.compile(r"\"([^\"]{2,120})\"|'([^']{2,120})'|“([^”]{2,120})”|‘([^’]{2,120})’")

_EN_NEGATION_RE = re.compile(r"\b(?:not|no|never|without|excluding|except|unless|neither|nor|ineligible|disqualified)\b", re.IGNORECASE)
_EN_NO_ABBREV_RE = re.compile(
    r"\b(?:sl|sr|s|reg|id|acct|a/c|house|ward|door|khata|kahta|khasra|survey|plot|flat|bill|receipt|ref|reference|phone|mobile|application|certificate|land)\s+no\.?\b"
    r"|(?<![A-Za-z])No\.(?![A-Za-z])"
)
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
_INDIC_BOUNDARY_CHARS = r"[\s,.;:!?()\[\]\"'“”‘’/\-]"
_INDIC_NEGATION_PATTERNS = tuple(
    re.compile(rf"(?:^|{_INDIC_BOUNDARY_CHARS}){re.escape(tok)}(?=$|{_INDIC_BOUNDARY_CHARS})")
    for tok in _INDIC_NEGATION_TOKENS
)

_EN_DIRECTION_RE = re.compile(
    r"\b(?:minimum|at least|maximum|at most|up to|upto|below|above|over|more than|less than|exceeding"
    r"|under\s+(?:\d|₹|Rs\.?|INR|the\s+age\s+of|age\b)|and\s+under)\b",
    re.IGNORECASE,
)

_LITERAL_STEP_TITLE_RE = re.compile(r"^\s*Step\s+\d+\s*$", re.IGNORECASE)
_ALLOWED_TRANSLATED_KEYS = frozenset(
    {"name", "summary", "description", "benefit", "benefits_full", "eligibility_text", "documents", "steps", "rules"}
)


def _count_en_negations(text: str) -> int:
    cleaned = _EN_NO_ABBREV_RE.sub(" ", text or "")
    return len(_EN_NEGATION_RE.findall(cleaned))


def _count_indic_negations(text: str) -> int:
    return sum(len(pat.findall(text or "")) for pat in _INDIC_NEGATION_PATTERNS)


def normalize_digits(text: str) -> str:
    return text.translate(_DIGIT_TRANS)


_NUMBER_PATTERN = re.compile(
    r"(?<![A-Za-z0-9,])\d[\d,]*(?:\.\d+)?(?![A-Za-z0-9])"
    r"|(?<!\d)(?<![,])\d{1,3}(?:,\d{2,3})+(?:\.\d+)?"
    r"|(?<![A-Za-z0-9,])\d+(?=[A-Z][a-z]+)"
)


def extract_number_multiset(text: str, *, include_words: bool = True) -> Counter[str]:
    """Extract normalized numeric tokens (ASCII, Indic digits, table-concatenated numbers, number words >= 2)."""
    norm = normalize_digits(text)
    counts: Counter[str] = Counter()

    # Match standard numbers, comma-grouped numbers glued to words (e.g. courses10,000/-),
    # and table-concatenated prefixes before TitleCase headings (e.g. 1Group),
    # while skipping partial slices inside comma numbers (e.g. never match '000' of '10,000')
    # and skipping ordinals (1st/2nd) or uppercase codes (80C/80CCD).
    for match in _NUMBER_PATTERN.finditer(norm):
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


def _detect_script_name(ch: str) -> str | None:
    cp = ord(ch)
    for script_name, ranges in _SCRIPT_RANGES:
        for lo, hi in ranges:
            if lo <= cp <= hi:
                return script_name
    return None


def check_mixed_script(
    field_label: str,
    src_text: str,
    dst_text: str,
    lang: str,
    *,
    scheme_name: str = "",
) -> list[str]:
    """Detect foreign Indic/Arabic script letters and unauthorized Latin words in target-language running text."""
    if lang not in _LANG_ALLOWED_SCRIPTS or not dst_text.strip():
        return []

    errors: list[str] = []
    allowed_scripts = _LANG_ALLOWED_SCRIPTS[lang]

    # 1. Check Unicode letters ('L*') and combining marks ('Mn', 'Mc') in foreign Indic/Arabic script blocks.
    # Punctuation such as Devanagari Danda ('।', U+0964) is category 'Po' and stays allowed.
    foreign_scripts: Counter[str] = Counter()
    for ch in dst_text:
        cat = unicodedata.category(ch)
        if not (cat.startswith("L") or cat in ("Mn", "Mc")):
            continue
        script = _detect_script_name(ch)
        if script and script not in allowed_scripts:
            foreign_scripts[script] += 1
    if foreign_scripts:
        joined = ", ".join(f"{k}({v})" for k, v in sorted(foreign_scripts.items()))
        errors.append(f"{field_label}: foreign script leakage detected ({joined}) in {lang!r} text")

    # 2. Check Latin tokens: permit ONLY URLs/emails, Step <number> titles, quoted source labels,
    # official acronyms/abbreviations, official scheme name tokens, and Rs/INR.
    cleaned = _URL_RE.sub(" ", dst_text)
    cleaned = _EMAIL_RE.sub(" ", cleaned)

    if field_label.endswith(".title") and re.match(r"^\s*Step\s+\d+\b", cleaned):
        cleaned = re.sub(r"^\s*Step\b", " ", cleaned)

    src_lower = src_text.lower()
    for qm in _QUOTED_PHRASE_RE.finditer(dst_text):
        phrase = next((g for g in qm.groups() if g), "")
        if phrase and phrase.lower() in src_lower:
            cleaned = cleaned.replace(phrase, " ")

    # Use internal-only hyphens/apostrophes so Indic hyphenated suffixes (OTP-ஐ, UIDAI-এর, VLE-য়ে)
    # extract clean 'OTP', 'UIDAI', 'VLE' without trailing '-'.
    _LATIN_TOKEN_RE = r"[A-Za-z][A-Za-z0-9]*(?:[-'][A-Za-z0-9]+)*"
    src_name_tokens = {t.lower() for t in re.findall(_LATIN_TOKEN_RE, scheme_name or "")}
    src_acronyms = {m.group(0) for m in _ACRONYM_RE.finditer(src_text)}
    src_all_caps = {
        tok
        for tok in re.findall(_LATIN_TOKEN_RE, src_text + " " + (scheme_name or ""))
        if re.fullmatch(r"[A-Z][A-Z0-9-]{1,}", tok)
    }
    permitted_upper_acronyms = src_acronyms | src_all_caps
    if scheme_name and scheme_name.lower() in dst_text.lower():
        cleaned = re.sub(re.escape(scheme_name), " ", cleaned, flags=re.IGNORECASE)

    unauthorized_latin: list[str] = []
    for tok in re.findall(_LATIN_TOKEN_RE, cleaned):
        tok_low = tok.lower()
        if tok_low in _PERMITTED_COMMON_LATIN:
            continue
        if tok in permitted_upper_acronyms or _ACRONYM_RE.fullmatch(tok):
            continue
        if field_label == "name" and tok_low in src_name_tokens:
            continue
        # Allow standalone scheme-name acronyms/words only when exact uppercase/hyphenated acronym in source
        if re.fullmatch(r"[A-Z]{2,}(?:-[A-Z0-9]+)*", tok) and tok_low in (src_lower + " " + (scheme_name or "").lower()):
            continue
        # Reject single-letter Latin noise or arbitrary English words (including words containing an acronym like foobarOTP)
        unauthorized_latin.append(tok)

    if unauthorized_latin:
        sample = ", ".join(dict.fromkeys(unauthorized_latin[:5]))
        errors.append(f"{field_label}: unauthorized Latin text in {lang!r} running text ({sample})")

    return errors


def _compare_pair(
    field_label: str,
    src_text: str,
    dst_text: str,
    errors: list[str],
    warnings: list[str],
    *,
    lang: str = "en",
    scheme_name: str = "",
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

    errors.extend(check_mixed_script(field_label, src_text, dst_text, lang, scheme_name=scheme_name))

    # Polarity & negation checks (eligibility/benefit critical, avoiding 'No.' and Indic prefix false matches)
    src_neg = _count_en_negations(src_text)
    dst_neg = _count_indic_negations(dst_text) + _count_en_negations(dst_text)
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

    extra_top_keys = sorted(set(translated_fields.keys()) - _ALLOWED_TRANSLATED_KEYS)
    if extra_top_keys:
        errors.append(f"fields: unexpected translated keys {extra_top_keys}")

    # Check scheme ID preservation if explicitly embedded in scalar text
    scheme_id = str(scheme.get("id") or "")
    scheme_name = str(src.get("name") or "")

    for key in ("name", "summary", "description", "benefit", "benefits_full", "eligibility_text"):
        src_val = str(src.get(key) or "")
        if not src_val.strip():
            continue
        dst_val = str(translated_fields.get(key) or "")
        _compare_pair(key, src_val, dst_val, errors, warnings, lang=lang, scheme_name=scheme_name)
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
                    _compare_pair(
                        f"documents[{doc_id}]",
                        s_doc,
                        str(dst_docs_raw[doc_id] or ""),
                        errors,
                        warnings,
                        lang=lang,
                        scheme_name=scheme_name,
                    )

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
                s_title = str(s_step.get("title") or "").strip()
                d_title = str(d_step.get("title") or "").strip()
                if _LITERAL_STEP_TITLE_RE.fullmatch(s_title):
                    if d_title != s_title:
                        errors.append(
                            f"steps[{idx}].title: expected exact step title {s_title!r}, got {d_title!r}"
                        )
                elif _LITERAL_STEP_TITLE_RE.fullmatch(d_title):
                    errors.append(
                        f"steps[{idx}].title: descriptive step title replaced with generic {d_title!r}"
                    )
                _compare_pair(
                    f"steps[{idx}].title",
                    s_step["title"],
                    str(d_step.get("title") or ""),
                    errors,
                    warnings,
                    lang=lang,
                    scheme_name=scheme_name,
                )
                _compare_pair(
                    f"steps[{idx}].detail",
                    s_step["detail"],
                    str(d_step.get("detail") or ""),
                    errors,
                    warnings,
                    lang=lang,
                    scheme_name=scheme_name,
                )

    # Demo rules (if present)
    src_rules: dict[str, str] = src["rules"]
    dst_rules_raw = translated_fields.get("rules")
    if src_rules:
        if not isinstance(dst_rules_raw, dict):
            errors.append("rules: expected dict keyed by rule ID")
        else:
            missing_r = sorted(set(src_rules.keys()) - set(dst_rules_raw.keys()))
            extra_r = sorted(set(dst_rules_raw.keys()) - set(src_rules.keys()))
            if missing_r:
                errors.append(f"rules: missing rule IDs {missing_r}")
            if extra_r:
                errors.append(f"rules: unexpected rule IDs {extra_r}")
            for r_id, r_cond in src_rules.items():
                if r_id in dst_rules_raw:
                    _compare_pair(
                        f"rules[{r_id}]",
                        r_cond,
                        str(dst_rules_raw[r_id] or ""),
                        errors,
                        warnings,
                        lang=lang,
                        scheme_name=scheme_name,
                    )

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
    src_neg = _count_en_negations(source_english)
    back_neg = _count_en_negations(backtranslated_english)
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
