from datetime import datetime, timezone
import re
from typing import Any, Dict, List, Optional

import pandas as pd
from rapidfuzz.distance import Levenshtein


EMAIL_REGEX = re.compile(r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$')
DOMAIN_REGEX = re.compile(
    r'^[a-z0-9]([a-z0-9\-]{0,61}[a-z0-9])?'
    r'(\.[a-z0-9]([a-z0-9\-]{0,61}[a-z0-9])?)*'
    r'\.[a-z]{2,}$'
)

COUNTRY_ALIASES = {
    "usa": "United States",
    "us": "United States",
    "u.s.a": "United States",
    "u.s.a.": "United States",
    "u.s.": "United States",
    "u.s": "United States",
    "united states of america": "United States",
    "united states": "United States",
    "uk": "United Kingdom",
    "u.k": "United Kingdom",
    "u.k.": "United Kingdom",
    "gb": "United Kingdom",
    "gbr": "United Kingdom",
    "great britain": "United Kingdom",
    "england": "United Kingdom",
    "united kingdom": "United Kingdom",
    "ca": "Canada",
    "can": "Canada",
    "canada": "Canada",
    "in": "India",
    "ind": "India",
    "india": "India",
    "de": "Germany",
    "deu": "Germany",
    "germany": "Germany",
    "deutschland": "Germany",
    "fr": "France",
    "fra": "France",
    "france": "France",
    "au": "Australia",
    "aus": "Australia",
    "australia": "Australia",
    "sg": "Singapore",
    "sgp": "Singapore",
    "singapore": "Singapore",
    "jp": "Japan",
    "jpn": "Japan",
    "japan": "Japan",
    "br": "Brazil",
    "bra": "Brazil",
    "brazil": "Brazil",
    "brasil": "Brazil",
    "cn": "China",
    "chn": "China",
    "china": "China",
    "kr": "Korea",
    "kor": "Korea",
    "south korea": "Korea",
    "republic of korea": "Korea",
    "north korea": "Korea",
    "ru": "Russian Federation",
    "rus": "Russian Federation",
    "russia": "Russian Federation",
    "vn": "Vietnam",
    "vnm": "Vietnam",
    "vietnam": "Vietnam",
    "ae": "United Arab Emirates",
    "are": "United Arab Emirates",
    "uae": "United Arab Emirates",
    "nl": "Netherlands",
    "nld": "Netherlands",
    "es": "Spain",
    "esp": "Spain",
    "it": "Italy",
    "ita": "Italy",
    "ch": "Switzerland",
    "che": "Switzerland",
    "se": "Sweden",
    "swe": "Sweden",
    "mx": "Mexico",
    "mex": "Mexico",
    "id": "Indonesia",
    "idn": "Indonesia",
    "za": "South Africa",
    "zaf": "South Africa",
    "nz": "New Zealand",
    "nzl": "New Zealand",
    "ie": "Ireland",
    "irl": "Ireland",
    "il": "Israel",
    "isr": "Israel",
    "pl": "Poland",
    "pol": "Poland",
    "be": "Belgium",
    "bel": "Belgium",
    "at": "Austria",
    "aut": "Austria",
    "no": "Norway",
    "nor": "Norway",
    "dk": "Denmark",
    "dnk": "Denmark",
    "fi": "Finland",
    "fin": "Finland",
    "pt": "Portugal",
    "prt": "Portugal",
    "antarctica (the territory south of 60 deg s)": "Antarctica",
}

KNOWN_COUNTRIES = {
    "afghanistan", "albania", "algeria", "american samoa", "andorra", "angola", "anguilla",
    "antarctica", "antarctica (the territory south of 60 deg s)", "antigua and barbuda",
    "argentina", "armenia", "aruba", "australia", "austria", "azerbaijan", "bahamas",
    "bahrain", "bangladesh", "barbados", "belarus", "belgium", "belize", "benin",
    "bermuda", "bhutan", "bolivia", "bonaire, sint eustatius and saba",
    "bosnia and herzegovina", "botswana", "bouvet island", "brazil",
    "british indian ocean territory", "british indian ocean territory (chagos archipelago)",
    "british virgin islands", "brunei darussalam", "bulgaria", "burkina faso", "burundi",
    "cabo verde", "cape verde", "cambodia", "cameroon", "canada", "cayman islands",
    "central african republic", "chad", "chile", "china", "christmas island",
    "cocos (keeling) islands", "colombia", "comoros", "congo",
    "congo, democratic republic of the", "democratic republic of the congo", "cook islands",
    "costa rica", "cote d'ivoire", "croatia", "cuba", "curacao", "cyprus",
    "czech republic", "czechia", "denmark", "djibouti", "dominica", "dominican republic",
    "ecuador", "egypt", "el salvador", "equatorial guinea", "eritrea", "estonia",
    "eswatini", "swaziland", "ethiopia", "falkland islands",
    "falkland islands (malvinas)", "faroe islands", "fiji", "finland", "france",
    "french guiana", "french polynesia", "french southern territories", "gabon", "gambia",
    "georgia", "germany", "ghana", "gibraltar", "greece", "greenland", "grenada",
    "guadeloupe", "guam", "guatemala", "guernsey", "guinea", "guinea-bissau", "guyana",
    "haiti", "heard island and mcdonald islands", "holy see",
    "holy see (vatican city state)", "honduras", "hong kong", "hungary", "iceland",
    "india", "indonesia", "iran", "iraq", "ireland", "isle of man", "israel", "italy",
    "jamaica", "japan", "jersey", "jordan", "kazakhstan", "kenya", "kiribati", "korea",
    "kuwait", "kyrgyzstan", "lao people's democratic republic", "laos", "latvia",
    "lebanon", "lesotho", "liberia", "libya", "libyan arab jamahiriya", "liechtenstein",
    "lithuania", "luxembourg", "macao", "madagascar", "malawi", "malaysia", "maldives",
    "mali", "malta", "marshall islands", "martinique", "mauritania", "mauritius",
    "mayotte", "mexico", "micronesia", "moldova", "monaco", "mongolia", "montenegro",
    "montserrat", "morocco", "mozambique", "myanmar", "namibia", "nauru", "nepal",
    "netherlands", "netherlands antilles", "new caledonia", "new zealand", "nicaragua",
    "niger", "nigeria", "niue", "norfolk island", "north macedonia", "macedonia",
    "northern mariana islands", "norway", "oman", "pakistan", "palau",
    "palestinian territory", "palestine", "panama", "papua new guinea", "paraguay", "peru",
    "philippines", "pitcairn", "pitcairn islands", "poland", "portugal", "puerto rico",
    "qatar", "reunion", "romania", "russian federation", "russia", "rwanda",
    "saint barthelemy", "saint helena", "saint kitts and nevis", "saint lucia",
    "saint martin", "saint pierre and miquelon", "saint vincent and the grenadines",
    "samoa", "san marino", "sao tome and principe", "saudi arabia", "senegal", "serbia",
    "seychelles", "sierra leone", "singapore", "sint maarten", "slovakia",
    "slovakia (slovak republic)", "slovenia", "solomon islands", "somalia",
    "south africa", "south georgia and the south sandwich islands", "south sudan", "spain",
    "sri lanka", "sudan", "suriname", "svalbard and jan mayen",
    "svalbard & jan mayen islands", "sweden", "switzerland", "syrian arab republic",
    "syria", "taiwan", "tajikistan", "tanzania", "thailand", "timor-leste", "togo",
    "tokelau", "tonga", "trinidad and tobago", "tunisia", "turkey", "turkiye",
    "turkmenistan", "turks and caicos islands", "tuvalu", "uganda", "ukraine",
    "united arab emirates", "united kingdom", "united states",
    "united states minor outlying islands", "united states virgin islands", "uruguay",
    "uzbekistan", "vanuatu", "venezuela", "vietnam", "viet nam", "wallis and futuna",
    "western sahara", "yemen", "zambia", "zimbabwe",
}
KNOWN_COUNTRIES.update({country.lower() for country in COUNTRY_ALIASES.values()})
KNOWN_COUNTRIES.update({key.lower() for key in COUNTRY_ALIASES})

LEGAL_SUFFIXES = {
    "inc",
    "incorporated",
    "ltd",
    "limited",
    "llc",
    "corp",
    "corporation",
    "co",
    "company",
    "group",
    "holdings",
    "partners",
}

UNUSABLE_COMPANY_TOKENS = {"???", "?", "@@", "###invalid###", "invalid"}
FIELD_MISSING_TOKENS = {"", "n/a", "na", "none", "null", "tbd", "unknown", "nan", "nil", "missing", "not available", "-", "--"}
GENERIC_ONLY_COMPANY_WORDS = {"group", "holdings", "partners", "solutions", "technologies", "technology", "global", "corp", "inc", "llc", "ltd", "limited"}
AMBIGUOUS_COMPANY_MARKERS = {"ambiguous", "placeholder", "tbd", "sample company", "test company"}
SUPPORTED_FIELDS = ["company", "title", "email", "phone", "domain", "website", "country"]
_CACHE_MISS = object()


def _clean_string(value: Any) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, float) and (value != value or value in {float("inf"), float("-inf")}):
        return None
    try:
        if value != value:
            return None
    except Exception:
        pass
    text = str(value).strip()
    if not text or text.lower() == "nan":
        return None
    return text


def _issue(
    row: int,
    field: str,
    value: Any,
    status: str,
    severity: str,
    message: str,
    correction_available: bool = False,
    correction_source: str = "none",
) -> Dict[str, Any]:
    if hasattr(value, "item") and not isinstance(value, (bytes, bytearray)):
        try:
            value = value.item()
        except Exception:
            pass
    return {
        "row": int(row),
        "field": field,
        "original_value": value,
        "status": str(status).lower(),
        "severity": str(severity).upper(),
        "message": message,
        "correction_available": bool(correction_available),
        "correction_source": correction_source,
        "issue": message,
        "value": value,
    }


def _normalize_email(value: Any) -> str:
    text = _clean_string(value)
    if text is None:
        return ""
    return text.strip().lower()


def _normalize_phone(value: Any) -> str:
    text = _clean_string(value)
    if text is None:
        return ""
    return re.sub(r"\D", "", text)


def _normalize_domain(value: Any) -> str:
    text = _clean_string(value)
    if text is None:
        return ""
    text = text.lower().strip()
    text = re.sub(r"^https?://", "", text)
    text = re.sub(r"^www\.", "", text)
    text = text.split("/")[0].split("?")[0].split("#")[0]
    text = text.rstrip("/")
    return text.strip(".")


def _normalize_website(value: Any) -> str:
    text = _clean_string(value)
    if text is None:
        return ""
    text = text.lower().strip().rstrip("/")
    if not re.match(r"^https?://", text):
        text = "https://" + text
    return text


def _normalize_country(value: Any) -> str:
    text = _clean_string(value)
    if text is None:
        return ""
    normalized = text.strip().lower()
    if normalized in COUNTRY_ALIASES:
        return COUNTRY_ALIASES[normalized]
    return text.strip()


def _normalize_company(value: Any) -> str:
    text = _clean_string(value)
    if text is None:
        return ""

    result = text.replace("&", " and ")
    result = re.sub(r"[^a-zA-Z0-9\s]", " ", result)
    result = re.sub(r"\s+", " ", result).strip()

    filtered = []
    for token in result.split():
        if token.lower() in LEGAL_SUFFIXES:
            continue
        filtered.append(token)

    result = " ".join(filtered)
    return re.sub(r"\s+", " ", result).strip()


def _field_status_for_company(value: Any) -> Optional[Dict[str, Any]]:
    if value is None:
        return _issue(0, "company", value, "missing", "HIGH", "Missing company name")

    text = _clean_string(value)
    if text is None:
        return _issue(0, "company", value, "missing", "HIGH", "Missing company name")

    lowered = text.lower()
    if lowered in FIELD_MISSING_TOKENS:
        return _issue(0, "company", value, "missing", "HIGH", "Missing company name")

    if lowered in UNUSABLE_COMPANY_TOKENS or "??" in lowered or "@@" in lowered or "###invalid###" in lowered:
        return _issue(0, "company", value, "invalid", "HIGH", "Company name is unusable", False, "none")

    if len(text) < 2:
        return _issue(0, "company", value, "needs_review", "MEDIUM", "Company name is unusually short; review recommended", True, "llm")

    words = re.findall(r"[a-zA-Z0-9]+", lowered)
    if any(marker in lowered for marker in AMBIGUOUS_COMPANY_MARKERS) or (
        words and all(w in GENERIC_ONLY_COMPANY_WORDS for w in words)
    ):
        return _issue(0, "company", value, "needs_review", "MEDIUM", "Company name is ambiguous and may need manual review", True, "llm")

    normalized = _normalize_company(value)
    if normalized and normalized.lower() != text.lower():
        safe_change = bool(re.search(r"\s{2,}", text) or text != text.strip() or "&" in text)
        if safe_change and len(normalized) >= 2:
            return _issue(0, "company", value, "corrected", "LOW", "Company name normalized for safe matching", True, "rule")

    if text == text.lower() and len(text) >= 3:
        return _issue(0, "company", value, "corrected", "LOW", "Company name casing normalized", True, "rule")

    return None


def _field_status_for_title(value: Any) -> Optional[Dict[str, Any]]:
    if value is None:
        return _issue(0, "title", value, "missing", "MEDIUM", "Missing job title")

    text = _clean_string(value)
    if text is None:
        return _issue(0, "title", value, "missing", "MEDIUM", "Missing job title")

    normalized = re.sub(r"\s+", " ", text).strip()
    if len(normalized) < 2:
        return _issue(0, "title", value, "missing", "MEDIUM", "Job title is blank or too short")

    if normalized.lower() in (UNUSABLE_COMPANY_TOKENS | {"n/a", "na", "none", "null", "tbd", "unknown"}) or "??" in normalized or normalized.isdigit():
        return _issue(0, "title", value, "invalid", "MEDIUM", "Job title is invalid or unusable", False, "none")

    if normalized != text:
        return _issue(0, "title", value, "corrected", "LOW", "Whitespace cleaned from job title", True, "rule")

    return None


def _field_status_for_email(value: Any) -> Optional[Dict[str, Any]]:
    if value is None:
        return _issue(0, "email", value, "missing", "HIGH", "Missing email address")

    text = _clean_string(value)
    if text is None:
        return _issue(0, "email", value, "missing", "HIGH", "Missing email address")

    if text.lower() in FIELD_MISSING_TOKENS:
        return _issue(0, "email", value, "missing", "HIGH", "Missing email address")

    normalized = _normalize_email(value)
    if not normalized:
        return _issue(0, "email", value, "invalid", "HIGH", "Email address is empty or malformed", False, "none")

    if normalized.count("@") != 1:
        return _issue(0, "email", value, "invalid", "HIGH", "Email address format is invalid", False, "none")

    local_part, domain_part = normalized.rsplit("@", 1)
    if not local_part or not domain_part:
        return _issue(0, "email", value, "invalid", "HIGH", "Email address format is invalid", False, "none")
    if domain_part.startswith(".") or domain_part.endswith(".") or ".." in domain_part:
        return _issue(0, "email", value, "invalid", "HIGH", "Email address format is invalid", False, "none")
    if not re.match(r"^[a-z0-9.-]+\.[a-z]{2,}$", domain_part, re.IGNORECASE):
        return _issue(0, "email", value, "invalid", "HIGH", "Email address format is invalid", False, "none")
    if not EMAIL_REGEX.match(normalized):
        return _issue(0, "email", value, "invalid", "HIGH", "Email address format is invalid", False, "none")

    if text != text.strip() or text != text.lower():
        return _issue(0, "email", value, "corrected", "LOW", "Email normalized for safe formatting", True, "rule")

    return None


CLEAN_INTL_PHONE_PATTERN = re.compile(r"^\+\d{1,3}[\s\-]\d{6,14}(?:\s*(?:ext\.?|x)\s*\d{1,6})?$", re.IGNORECASE)


def _field_status_for_phone(value: Any) -> Optional[Dict[str, Any]]:
    if value is None:
        return _issue(0, "phone", value, "missing", "MEDIUM", "Missing phone number")

    text = _clean_string(value)
    if text is None:
        return _issue(0, "phone", value, "missing", "MEDIUM", "Missing phone number")

    if text.lower() in FIELD_MISSING_TOKENS:
        return _issue(0, "phone", value, "missing", "MEDIUM", "Missing phone number")

    # Separate optional trailing extension (e.g. "x41185", "ext. 969") before checking base digits
    ext_match = re.search(r"(?i)\s*(?:ext\.?|extension|x)\s*(\d{1,6})$", text)
    base_text = text[:ext_match.start()].strip() if ext_match else text
    ext_digits = ext_match.group(1) if ext_match else ""

    digits = _normalize_phone(base_text)
    if not digits:
        return _issue(0, "phone", value, "invalid", "MEDIUM", "Phone number is empty or unusable", False, "none")

    if not re.fullmatch(r"[0-9\s\-+()./]+", base_text):
        return _issue(0, "phone", value, "invalid", "MEDIUM", "Phone number contains unsupported characters", False, "none")

    # ITU-T E.164 international phone numbers carry 7 to 15 digits
    if len(digits) < 7:
        return _issue(0, "phone", value, "invalid", "MEDIUM", "Phone number is too short to be valid", False, "none")

    if len(digits) > 15:
        return _issue(0, "phone", value, "invalid", "MEDIUM", "Phone number exceeds maximum valid digit length", False, "none")

    # Clean international E.164 spaced format (e.g., "+1 00064584", "+91 00200000") or canonical digits are already valid
    canonical_phone = f"{digits} x{ext_digits}" if ext_digits else digits
    if text == canonical_phone or CLEAN_INTL_PHONE_PATTERN.match(text):
        return None

    return _issue(0, "phone", value, "corrected", "LOW", "Phone number normalized for safe formatting", True, "rule")


def _field_status_for_domain(value: Any) -> Optional[Dict[str, Any]]:
    if value is None:
        return _issue(0, "domain", value, "missing", "MEDIUM", "Missing domain")

    text = _clean_string(value)
    if text is None:
        return _issue(0, "domain", value, "missing", "MEDIUM", "Missing domain")

    if text.lower() in FIELD_MISSING_TOKENS:
        return _issue(0, "domain", value, "missing", "MEDIUM", "Missing domain")

    normalized = _normalize_domain(value)
    if not normalized:
        return _issue(0, "domain", value, "invalid", "MEDIUM", "Domain is empty or malformed", False, "none")

    if not DOMAIN_REGEX.match(normalized):
        if re.search(r"[\s]", text) or "@" in text:
            return _issue(0, "domain", value, "invalid", "MEDIUM", "Domain contains unsupported characters", False, "none")
        return _issue(0, "domain", value, "invalid", "MEDIUM", "Domain structure is malformed or unsupported", False, "none")

    if normalized != text.lower().strip().rstrip("/"):
        return _issue(0, "domain", value, "corrected", "LOW", "Domain normalized by removing protocol and web prefixes", True, "rule")

    return None


def _field_status_for_website(value: Any) -> Optional[Dict[str, Any]]:
    if value is None:
        return _issue(0, "website", value, "missing", "MEDIUM", "Missing website")

    text = _clean_string(value)
    if text is None:
        return _issue(0, "website", value, "missing", "MEDIUM", "Missing website")

    if text.lower() in FIELD_MISSING_TOKENS:
        return _issue(0, "website", value, "missing", "MEDIUM", "Missing website")

    if re.search(r"\s", text) or "!" in text:
        return _issue(0, "website", value, "invalid", "MEDIUM", "Website structure is malformed", False, "none")

    normalized = _normalize_website(value)
    domain_part = _normalize_domain(normalized)
    if not domain_part or not DOMAIN_REGEX.match(domain_part):
        return _issue(0, "website", value, "invalid", "MEDIUM", "Website structure is malformed", False, "none")

    if not re.match(r"^https?://[a-z0-9.-]+\.[a-z]{2,}(?::\d+)?(?:/.*)?$", normalized):
        return _issue(0, "website", value, "invalid", "MEDIUM", "Website structure is malformed", False, "none")

    if not re.match(r"^https?://", text.strip(), re.IGNORECASE):
        return _issue(0, "website", value, "corrected", "LOW", "Website missing protocol; defaulted to https", True, "rule")

    if normalized.rstrip("/") != text.rstrip("/").lower():
        return _issue(0, "website", value, "corrected", "LOW", "Website normalized to a safe canonical URL", True, "rule")

    return None


def _field_status_for_country(value: Any) -> Optional[Dict[str, Any]]:
    if value is None:
        return _issue(0, "country", value, "missing", "LOW", "Missing country")

    text = _clean_string(value)
    if text is None:
        return _issue(0, "country", value, "missing", "LOW", "Missing country")

    if text.lower() in FIELD_MISSING_TOKENS:
        if text.lower() in {"n/a", "na", "unknown", "tbd", "missing", "none", "null"}:
            return _issue(0, "country", value, "missing", "LOW", "Missing country")
        return _issue(0, "country", value, "invalid", "MEDIUM", "Country value is unusable", False, "none")

    if text.lower() in {"?", "??", "???", "###invalid###"}:
        return _issue(0, "country", value, "invalid", "MEDIUM", "Country value is unusable", False, "none")

    normalized = _normalize_country(value)
    canonical_lower = normalized.lower()
    if canonical_lower in KNOWN_COUNTRIES:
        if text.strip().lower() != canonical_lower:
            return _issue(0, "country", value, "corrected", "LOW", "Country normalized to a canonical value", True, "rule")
        if text.strip() != normalized and (text.strip().isupper() or text.strip().islower()):
            return _issue(0, "country", value, "corrected", "LOW", "Country casing normalized to canonical form", True, "rule")
        return None

    if text.isdigit() or any(ch.isdigit() for ch in text):
        return _issue(0, "country", value, "invalid", "MEDIUM", "Country value looks numeric and is invalid", False, "none")

    return _issue(0, "country", value, "needs_review", "LOW", "Country value is not recognized and may require review", True, "llm")


def _validate_field(field: str, value: Any, row: int) -> Optional[Dict[str, Any]]:
    validators = {
        "company": _field_status_for_company,
        "title": _field_status_for_title,
        "email": _field_status_for_email,
        "phone": _field_status_for_phone,
        "domain": _field_status_for_domain,
        "website": _field_status_for_website,
        "country": _field_status_for_country,
    }
    validator = validators.get(field)
    if validator is None:
        return None
    issue = validator(value)
    if issue is None:
        return None
    issue["row"] = int(row)
    issue["field"] = field
    issue["original_value"] = value
    issue["value"] = value
    return issue


UNIVERSAL_MISSING_TOKENS = {
    "",
    "null",
    "none",
    "nan",
    "na",
    "n/a",
    "undefined",
    "?",
    "??",
    "???",
    "unknown",
    "tbd",
    "nil",
    "missing",
    "-",
    "--",
    "not available",
    "#n/a",
    "#value!",
    "#ref!",
}

DATE_CELL_PATTERN = re.compile(
    r"^(?:\d{4}[-/]\d{1,2}[-/]\d{1,2}(?:[T\s].*)?|\d{1,2}[-/]\d{1,2}[-/]\d{2,4})$"
)
BOOLEAN_VALUE_PAIRS = (
    {"true", "false"},
    {"yes", "no"},
    {"y", "n"},
    {"0", "1"},
)
NON_NEGATIVE_HINTS = (
    "age",
    "tenure",
    "headcount",
    "employees",
    "employee_count",
    "count",
    "quantity",
    "qty",
    "price",
    "cost",
    "budget",
    "revenue",
    "salary",
    "amount",
    "attendance",
    "score",
    "rate",
    "percent",
    "pct",
    "%",
)
PERCENT_HINTS = ("percent", "pct", "(%)", "_rate", "response_rate")
DATE_CHRONOLOGY_PAIRS = (
    ("start_date", "end_date"),
    ("last_contact_date", "next_followup_date"),
    ("order_date", "delivery_date"),
    ("order_date", "renewal_date"),
    ("created_at", "updated_at"),
    ("created_date", "updated_date"),
)


def _code_signature(text: str) -> str:
    """Summarize alpha/digit/separator structure of an identifier string."""
    parts: List[str] = []
    for match in re.finditer(r"[A-Z]+|[a-z]+|\d+|[^A-Za-z0-9]+", text):
        token = match.group(0)
        if token.isdigit():
            parts.append(f"9{{{len(token)}}}")
        elif token.isalpha():
            prefix = "A" if token.isupper() else ("a" if token.islower() else "M")
            parts.append(f"{prefix}{{{len(token)}}}")
        else:
            parts.append(token)
    return "".join(parts)


CORRUPT_VALUE_MARKERS = {
    "###invalid###",
    "invalid",
    "invalid-id",
    "invalid_id",
    "invalid_dt",
    "not-a-date",
    "not a date",
    "bad_value",
    "corrupt",
    "corrupted",
    "#div/0!",
    "#name?",
    "#num!",
    "#value!",
    "#ref!",
}

_NUM_WORDS_ONES = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4,
    "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
    "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
}
_NUM_WORDS_TENS = {
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
    "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
}


def parse_numeric_representation(val: Any) -> Optional[float]:
    """Parse standard numbers, currency/percent strings ($352,000, 1.5M, $25k), and number words."""
    if val is None:
        return None
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        if val != val or val in {float("inf"), float("-inf")}:
            return None
        return float(val)
    text = str(val).strip()
    if not text:
        return None
    low = text.lower()
    if low in UNIVERSAL_MISSING_TOKENS or low in CORRUPT_VALUE_MARKERS:
        return None

    cleaned = re.sub(r"[$€£¥₹,~%\s]", "", low)
    if re.fullmatch(r"[-+]?\d+(?:\.\d+)?", cleaned):
        return float(cleaned)
    shorthand = re.fullmatch(r"([-+]?\d+(?:\.\d+)?)(k|m|b)", cleaned)
    if shorthand:
        mult = {"k": 1_000.0, "m": 1_000_000.0, "b": 1_000_000_000.0}[shorthand.group(2)]
        return float(shorthand.group(1)) * mult

    word_norm = re.sub(r"[-_]+", " ", low).strip()
    if word_norm in _NUM_WORDS_ONES:
        return float(_NUM_WORDS_ONES[word_norm])
    if word_norm in _NUM_WORDS_TENS:
        return float(_NUM_WORDS_TENS[word_norm])
    parts = word_norm.split()
    if len(parts) == 2 and parts[0] in _NUM_WORDS_TENS and parts[1] in _NUM_WORDS_ONES:
        return float(_NUM_WORDS_TENS[parts[0]] + _NUM_WORDS_ONES[parts[1]])
    if len(parts) == 2 and parts[0] in _NUM_WORDS_ONES and parts[1] == "hundred":
        return float(_NUM_WORDS_ONES[parts[0]] * 100)
    return None


POSTAL_CODE_VALID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9\s\-]{1,10}[A-Za-z0-9]$")


def _universal_column_masks(series: pd.Series, col_name: Optional[str] = None) -> tuple[pd.Series, pd.Series]:
    """Return boolean masks (missing_mask, invalid_mask) aligned to series.index."""
    lowered = series.astype(str).str.strip().str.lower()
    missing_mask = series.isna() | lowered.isin(UNIVERSAL_MISSING_TOKENS)
    invalid_mask = pd.Series(False, index=series.index)

    non_missing = series[~missing_mask]
    total_valid = len(non_missing)
    if total_valid < 3:
        return missing_mask, invalid_mask

    non_missing_text = lowered.loc[non_missing.index]
    header = str(col_name or getattr(series, "name", "") or "").lower().replace(" ", "_")

    # Explicit corrupt sentinel tokens in any column
    explicit_corrupt = non_missing_text.isin(CORRUPT_VALUE_MARKERS)
    if explicit_corrupt.any():
        invalid_mask.loc[non_missing.index[explicit_corrupt]] = True

    # Postal / ZIP code validation
    if any(tok in header for tok in ("postal", "zip_code", "zipcode", "postcode")):
        raw_texts = non_missing.astype(str).str.strip()
        bad_postal = explicit_corrupt | ~raw_texts.str.match(POSTAL_CODE_VALID_PATTERN)
        if bad_postal.any():
            invalid_mask.loc[non_missing.index[bad_postal]] = True
        return missing_mask, invalid_mask

    # 1. Predominantly numeric columns (>=70% numeric, including formatted currency/units) + semantic bounds
    if total_valid >= 3:
        numeric_converted = pd.to_numeric(non_missing, errors="coerce")
        raw_num_valid = int(numeric_converted.notna().sum())
        num_valid = raw_num_valid
        raw_ratio = raw_num_valid / total_valid

        # Parse formatted currency / unit strings ($352,000, $1.5k, 2.4M, 20%) for non-ID numeric/revenue cols
        if raw_num_valid < total_valid and not any(tok in header for tok in ("_id", "id_", "code", "postal", "zip", "phone")):
            sample_check = non_missing.head(200).map(parse_numeric_representation)
            if float(sample_check.notna().mean()) >= 0.70:
                na_sub = non_missing[numeric_converted.isna()]
                if not na_sub.empty:
                    unique_vals = na_sub.astype(str).str.strip().unique().tolist()
                    parsed_map = {v: parse_numeric_representation(v) for v in unique_vals}
                    reparsed = pd.to_numeric(na_sub.astype(str).str.strip().map(parsed_map), errors="coerce")
                    parsed_extra = int(reparsed.notna().sum())
                    # Accept formatted representations as valid when header is revenue or >=5% use formatted units;
                    # keep rare <5% stray symbol drift (e.g. 1 "$25,000" in 40 raw numbers) flagged for auto-fix.
                    allow_formatted = ("revenue" in header) or ((parsed_extra / total_valid) >= 0.05) or (raw_ratio < 0.90)
                    if allow_formatted:
                        numeric_converted = numeric_converted.copy()
                        numeric_converted.loc[na_sub.index] = reparsed
                        num_valid = int(numeric_converted.notna().sum())

        if 0.70 <= (num_valid / total_valid) <= 1.0:
            bad_mask = numeric_converted.isna()
            if any(hint in header for hint in NON_NEGATIVE_HINTS):
                bad_mask |= numeric_converted < 0
            if any(hint in header for hint in PERCENT_HINTS):
                valid_nums = numeric_converted.dropna()
                if len(valid_nums) >= 3 and float(((valid_nums >= 0) & (valid_nums <= 100)).mean()) >= 0.80:
                    bad_mask |= numeric_converted > 100
            if any(tok in header for tok in ("founded_year", "year_founded", "established_year", "birth_year")):
                current_year = datetime.now(timezone.utc).year
                bad_mask |= (numeric_converted < 1800) | (numeric_converted > current_year + 1)
            if bad_mask.any():
                invalid_mask.loc[non_missing.index[bad_mask]] = True
            return missing_mask, invalid_mask

    # 2. Predominantly date columns (>=60% date-like) with unparseable date values
    sample_text = non_missing_text.head(200)
    date_like_ratio = float(sample_text.str.match(DATE_CELL_PATTERN).mean()) if len(sample_text) else 0.0
    if date_like_ratio >= 0.60:
        parsed_dates = pd.to_datetime(non_missing, errors="coerce", format="mixed")
        parsed_ratio = float(parsed_dates.notna().mean())
        if 0.60 <= parsed_ratio < 1.0:
            invalid_mask.loc[non_missing.index[parsed_dates.isna()]] = True
            return missing_mask, invalid_mask

    # 3. Binary / boolean flag columns (>=80% from a canonical 2-value set) with stray tokens
    if total_valid >= 5:
        value_counts = non_missing_text.value_counts()
        if 2 < len(value_counts) <= 10:
            top_pair = set(value_counts.head(2).index.tolist())
            if any(top_pair == valid_pair for valid_pair in BOOLEAN_VALUE_PAIRS):
                pair_coverage = int(value_counts.head(2).sum()) / total_valid
                if pair_coverage >= 0.80:
                    invalid_mask.loc[non_missing.index[~non_missing_text.isin(top_pair)]] = True
                    return missing_mask, invalid_mask

    # 4. Structured identifier / code columns with pattern drift
    if total_valid >= 10 and any(tok in header for tok in ("_id", "id_", "code", "sku", "identifier")):
        raw_texts = non_missing.astype(str).str.strip()
        sigs = raw_texts.map(_code_signature)
        sig_counts = sigs.value_counts()
        if not sig_counts.empty:
            top_sig = sig_counts.index[0]
            top_ratio = int(sig_counts.iloc[0]) / total_valid
            has_structured_prefix = any(ch in top_sig for ch in ("A", "a", "-", "_")) and "9" in top_sig
            if top_ratio >= 0.80 and has_structured_prefix:
                bad_sig_mask = sigs != top_sig
                if bad_sig_mask.any():
                    invalid_mask.loc[non_missing.index[bad_sig_mask]] = True
                return missing_mask, invalid_mask

    # 5. Low/medium cardinality categorical columns with rare near-typo anomalies
    if total_valid >= 30:
        norm_counts = non_missing_text.value_counts()
        if 2 <= len(norm_counts) <= 250:
            min_dom = max(10, int(total_valid * 0.005)) if len(norm_counts) <= 25 else max(6, int(total_valid * 0.003))
            dominant = [k for k, cnt in norm_counts.items() if cnt >= min_dom]
            if dominant and (int(norm_counts.loc[dominant].sum()) / total_valid) >= 0.80:
                typo_tokens = set()
                for variant, cnt in norm_counts.items():
                    if cnt < min_dom and len(variant) >= 2:
                        max_dist = 2 if len(variant) >= 5 else 1
                        if any(
                            variant != dom
                            and abs(len(variant) - len(dom)) <= max_dist
                            and Levenshtein.distance(variant, dom) <= max_dist
                            for dom in dominant
                        ):
                            typo_tokens.add(variant)
                if typo_tokens:
                    invalid_mask.loc[non_missing.index[non_missing_text.isin(typo_tokens)]] = True
                    return missing_mask, invalid_mask

    # 6. Masked PII columns (e.g. 'B**** K*******') with inconsistent/leaked lowercase or chars
    if total_valid >= 30:
        raw_texts = non_missing.astype(str).str.strip()
        sample_masked = raw_texts.head(200)
        masked_ratio = float(sample_masked.str.match(r"^[A-Z]\*+(?:\s+[A-Z]\*+)+$").mean())
        if masked_ratio >= 0.80:
            bad_mask = ~raw_texts.str.match(r"^[A-Z]\*+(?:\s+[A-Z]\*+)+$")
            if bad_mask.any():
                invalid_mask.loc[non_missing.index[bad_mask]] = True

    return missing_mask, invalid_mask


def _chronological_date_mask(df: pd.DataFrame) -> Dict[str, pd.Series]:
    """Identify reversed date pairs such as end_date < start_date across paired columns."""
    violations: Dict[str, pd.Series] = {}
    col_lookup = {str(col).lower().replace(" ", "_"): col for col in df.columns}
    for start_key, end_key in DATE_CHRONOLOGY_PAIRS:
        start_col = col_lookup.get(start_key)
        end_col = col_lookup.get(end_key)
        if not start_col or not end_col:
            continue
        start_dt = pd.to_datetime(df[start_col], errors="coerce", format="mixed")
        end_dt = pd.to_datetime(df[end_col], errors="coerce", format="mixed")
        bad = start_dt.notna() & end_dt.notna() & (end_dt < start_dt)
        if bad.any():
            violations[str(end_col)] = bad
    return violations


def validate_custom_rules(
    df: pd.DataFrame,
    custom_rules: Optional[List[Dict[str, Any]]] = None,
    max_issues_per_rule: int = 100,
) -> tuple[List[Dict[str, Any]], pd.Series, pd.Series]:
    """Evaluate user-defined column validation rules and return (issues, missing_row_mask, invalid_row_mask)."""
    if df is None or df.empty or not custom_rules:
        empty_mask = pd.Series(False, index=df.index if df is not None else [])
        return [], empty_mask, empty_mask

    issues: List[Dict[str, Any]] = []
    row_missing = pd.Series(False, index=df.index)
    row_invalid = pd.Series(False, index=df.index)

    for rule in custom_rules:
        if not isinstance(rule, dict):
            continue
        col = rule.get("column")
        rule_type = str(rule.get("rule_type") or "").lower().strip()
        if not col or col not in df.columns or not rule_type:
            continue

        series = df[col]
        lowered = series.astype(str).str.strip().str.lower()
        col_missing = series.isna() | lowered.isin(UNIVERSAL_MISSING_TOKENS)

        if rule_type == "required":
            row_missing |= col_missing
            for idx in df.index[col_missing][:max_issues_per_rule]:
                issues.append(
                    _issue(
                        int(idx),
                        str(col),
                        series.loc[idx],
                        "missing",
                        "HIGH",
                        f"Custom rule failed: '{col}' is required",
                        False,
                        "rule",
                    )
                )

        elif rule_type == "unique":
            non_null = series[~col_missing]
            dup_mask = pd.Series(False, index=df.index)
            dup_mask.loc[non_null.index] = non_null.duplicated(keep="first")
            row_invalid |= dup_mask
            for idx in df.index[dup_mask][:max_issues_per_rule]:
                issues.append(
                    _issue(
                        int(idx),
                        str(col),
                        series.loc[idx],
                        "invalid",
                        "HIGH",
                        f"Custom rule failed: duplicate value '{series.loc[idx]}' in unique column '{col}'",
                        False,
                        "rule",
                    )
                )

        elif rule_type == "regex":
            pattern = str(rule.get("pattern") or "").strip()
            if not pattern:
                continue
            try:
                compiled = re.compile(pattern)
            except re.error:
                continue
            non_null = series[~col_missing]
            bad = pd.Series(False, index=df.index)
            bad.loc[non_null.index] = ~non_null.astype(str).str.strip().str.match(compiled)
            row_invalid |= bad
            for idx in df.index[bad][:max_issues_per_rule]:
                issues.append(
                    _issue(
                        int(idx),
                        str(col),
                        series.loc[idx],
                        "invalid",
                        "HIGH",
                        f"Custom rule failed: '{series.loc[idx]}' does not match regex '{pattern}'",
                        False,
                        "rule",
                    )
                )

        elif rule_type == "range":
            min_val = rule.get("min")
            max_val = rule.get("max")
            has_min = min_val is not None and str(min_val).strip() != ""
            has_max = max_val is not None and str(max_val).strip() != ""
            if not has_min and not has_max:
                continue
            non_null = series[~col_missing]
            nums = pd.to_numeric(non_null, errors="coerce")
            bad_sub = nums.isna()
            if has_min:
                bad_sub |= nums < float(min_val)
            if has_max:
                bad_sub |= nums > float(max_val)
            bad = pd.Series(False, index=df.index)
            bad.loc[non_null.index] = bad_sub
            row_invalid |= bad
            for idx in df.index[bad][:max_issues_per_rule]:
                issues.append(
                    _issue(
                        int(idx),
                        str(col),
                        series.loc[idx],
                        "invalid",
                        "HIGH",
                        f"Custom rule failed: '{series.loc[idx]}' is outside range [{min_val if has_min else '-inf'}, {max_val if has_max else '+inf'}]",
                        False,
                        "rule",
                    )
                )

        elif rule_type == "allowed_values":
            raw_allowed = rule.get("allowed_values")
            if isinstance(raw_allowed, str):
                allowed = {v.strip().lower() for v in raw_allowed.split(",") if v.strip()}
            elif isinstance(raw_allowed, list):
                allowed = {str(v).strip().lower() for v in raw_allowed if str(v).strip()}
            else:
                allowed = set()
            if not allowed:
                continue
            non_null = series[~col_missing]
            bad = pd.Series(False, index=df.index)
            bad.loc[non_null.index] = ~lowered.loc[non_null.index].isin(allowed)
            row_invalid |= bad
            for idx in df.index[bad][:max_issues_per_rule]:
                issues.append(
                    _issue(
                        int(idx),
                        str(col),
                        series.loc[idx],
                        "invalid",
                        "HIGH",
                        f"Custom rule failed: '{series.loc[idx]}' is not in allowed values for '{col}'",
                        False,
                        "rule",
                    )
                )

    return issues, row_missing, row_invalid


def validate_universal_rows(
    df,
    max_issues: int = 500,
    columns: Optional[List[str]] = None,
    include_duplicate_rows: bool = True,
) -> List[Dict[str, Any]]:
    """Universal validation for any tabular dataset with arbitrary columns."""
    if df is None or df.empty:
        return []

    target_columns = [col for col in (columns if columns is not None else list(df.columns)) if col in df.columns]
    if not target_columns:
        return []

    issues: List[Dict[str, Any]] = []
    total_rows = len(df)
    missing_budget = max(100, max_issues - 200)

    col_masks: Dict[Any, tuple[pd.Series, pd.Series]] = {}
    for col in target_columns:
        col_masks[col] = _universal_column_masks(df[col], col_name=str(col))

    # 1. Missing / placeholder values
    for col in target_columns:
        series = df[col]
        missing_mask, _ = col_masks[col]
        missing_indices = df.index[missing_mask].tolist()

        for idx in missing_indices[:50]:
            issues.append({
                "row": int(idx),
                "field": str(col),
                "original_value": series.loc[idx],
                "value": series.loc[idx],
                "status": "missing",
                "severity": "MEDIUM",
                "message": f"Missing or placeholder value in column '{col}'",
                "can_auto_correct": False,
                "suggested_source": "none",
            })
            if len(issues) >= missing_budget:
                break
        if len(issues) >= missing_budget:
            break

    # 2. Invalid values (type purity, malformed dates, invalid boolean flags)
    for col in target_columns:
        if len(issues) >= max_issues:
            break
        series = df[col]
        _, invalid_mask = col_masks[col]
        if not invalid_mask.any():
            continue
        bad_indices = df.index[invalid_mask].tolist()
        for idx in bad_indices[:30]:
            val = series.loc[idx]
            issues.append({
                "row": int(idx),
                "field": str(col),
                "original_value": val,
                "value": val,
                "status": "invalid",
                "severity": "HIGH",
                "message": f"Invalid or inconsistent value '{val}' in column '{col}'",
                "can_auto_correct": True,
                "suggested_source": "rule",
            })
            if len(issues) >= max_issues:
                break

    # 3. Cross-column date chronology (e.g. end_date < start_date)
    if len(issues) < max_issues:
        for end_col, bad_mask in _chronological_date_mask(df).items():
            if end_col not in target_columns:
                continue
            for idx in df.index[bad_mask][:30]:
                val = df.loc[idx, end_col]
                issues.append({
                    "row": int(idx),
                    "field": str(end_col),
                    "original_value": val,
                    "value": val,
                    "status": "invalid",
                    "severity": "HIGH",
                    "message": f"Chronological date conflict in '{end_col}' (precedes paired start/contact date)",
                    "can_auto_correct": False,
                    "suggested_source": "none",
                })
                if len(issues) >= max_issues:
                    break

    # 4. Exact duplicate rows
    if include_duplicate_rows and total_rows > 1 and len(issues) < max_issues:
        dup_mask = df.duplicated(keep="first")
        if dup_mask.any():
            for idx in df.index[dup_mask][:50]:
                issues.append({
                    "row": int(idx),
                    "field": "row",
                    "original_value": "Duplicate",
                    "value": "Duplicate",
                    "status": "invalid",
                    "severity": "HIGH",
                    "message": "Entire row is an exact duplicate of a previous record",
                    "can_auto_correct": True,
                    "suggested_source": "rule",
                })
                if len(issues) >= max_issues:
                    break

    return issues


def summarize_universal_metrics(
    df,
    columns: Optional[List[str]] = None,
    include_duplicate_rows: bool = True,
    return_masks: bool = False,
) -> Dict[str, Any]:
    """Compute true uncapped missing, invalid, duplicate, and affected row counts."""
    if df is None or df.empty:
        base = {
            "missing_cells": 0,
            "missing_rows": 0,
            "invalid_cells": 0,
            "invalid_rows": 0,
            "duplicate_rows": 0,
            "affected_rows": 0,
        }
        if return_masks:
            empty_mask = pd.Series(False, index=df.index if df is not None else [])
            base["missing_row_mask"] = empty_mask
            base["invalid_row_mask"] = empty_mask
            base["affected_row_mask"] = empty_mask
        return base

    target_columns = [col for col in (columns if columns is not None else list(df.columns)) if col in df.columns]
    if not target_columns:
        base = {
            "missing_cells": 0,
            "missing_rows": 0,
            "invalid_cells": 0,
            "invalid_rows": 0,
            "duplicate_rows": 0,
            "affected_rows": 0,
        }
        if return_masks:
            empty_mask = pd.Series(False, index=df.index)
            base["missing_row_mask"] = empty_mask
            base["invalid_row_mask"] = empty_mask
            base["affected_row_mask"] = empty_mask
        return base

    row_has_missing = pd.Series(False, index=df.index)
    row_has_invalid = pd.Series(False, index=df.index)
    missing_cells = 0
    invalid_cells = 0

    for col in target_columns:
        col_missing, col_invalid = _universal_column_masks(df[col], col_name=str(col))
        missing_cells += int(col_missing.sum())
        invalid_cells += int(col_invalid.sum())
        row_has_missing |= col_missing
        row_has_invalid |= col_invalid

    for end_col, bad_mask in _chronological_date_mask(df).items():
        if end_col in target_columns:
            invalid_cells += int(bad_mask.sum())
            row_has_invalid |= bad_mask

    dup_mask = (
        df.duplicated(keep="first")
        if (include_duplicate_rows and len(df) > 1)
        else pd.Series(False, index=df.index)
    )
    dup_rows = int(dup_mask.sum())
    affected_mask = row_has_missing | row_has_invalid | dup_mask

    result: Dict[str, Any] = {
        "missing_cells": missing_cells,
        "missing_rows": int(row_has_missing.sum()),
        "invalid_cells": invalid_cells + dup_rows,
        "invalid_rows": int((row_has_invalid | dup_mask).sum()),
        "duplicate_rows": dup_rows,
        "affected_rows": int(affected_mask.sum()),
    }
    if return_masks:
        result["missing_row_mask"] = row_has_missing
        result["invalid_row_mask"] = row_has_invalid | dup_mask
        result["affected_row_mask"] = affected_mask
    return result


def validate_rows(
    df,
    exclude_columns: Optional[List[str]] = None,
    custom_rules: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Validate rows using business rules, universal column checks, and optional custom rules."""
    if df is None or df.empty:
        return []

    has_business_fields = any(field in df.columns for field in SUPPORTED_FIELDS)

    if has_business_fields:
        issues: List[Dict[str, Any]] = []
        active_fields = [field for field in SUPPORTED_FIELDS if field in df.columns]
        indices = df.index.tolist()
        for field in active_fields:
            field_cache: Dict[Any, Optional[Dict[str, Any]]] = {}
            for idx, val in zip(indices, df[field].tolist()):
                cache_key = None if val is None else val
                try:
                    cached = field_cache.get(cache_key, _CACHE_MISS)
                except TypeError:
                    cached = _CACHE_MISS
                if cached is _CACHE_MISS:
                    template = _validate_field(field, val, 0)
                    try:
                        field_cache[cache_key] = template
                    except TypeError:
                        pass
                else:
                    template = cached
                if template is not None and template.get("status") != "valid":
                    issue = dict(template)
                    issue["row"] = int(idx)
                    issues.append(issue)

        if len(df) >= 30 and "title" in active_fields:
            _, title_typo_mask = _universal_column_masks(df["title"], col_name="title")
            if title_typo_mask.any():
                already_flagged = {(i.get("row"), i.get("field")) for i in issues}
                for idx in df.index[title_typo_mask][:30]:
                    if (int(idx), "title") not in already_flagged:
                        val = df.loc[idx, "title"]
                        issues.append(
                            _issue(
                                int(idx),
                                "title",
                                val,
                                "invalid",
                                "MEDIUM",
                                f"Possible typo or rare variant '{val}' in job title",
                                True,
                                "rule",
                            )
                        )

        excluded = set(SUPPORTED_FIELDS) | set(exclude_columns or ())
        extra_cols = [col for col in df.columns if col not in excluded]
        if extra_cols:
            has_entity_key = any(field in df.columns for field in ("company", "email", "phone", "domain", "website"))
            issues.extend(
                validate_universal_rows(
                    df,
                    columns=extra_cols,
                    include_duplicate_rows=not has_entity_key,
                )
            )
    else:
        # Universal validation fallback for unknown schemas (e.g. e-commerce, transactions)
        issues = validate_universal_rows(df)

    if custom_rules:
        custom_issues, _, _ = validate_custom_rules(df, custom_rules)
        issues.extend(custom_issues)

    return issues


def summarize_validation_issues(df, issues: List[Dict[str, Any]]) -> Dict[str, Any]:
    total_rows = 0 if df is None else len(df)
    issue_count = len(issues or [])
    affected_row_ids = {
        int(issue["row"])
        for issue in issues
        if issue.get("row") is not None and issue.get("status") in {"missing", "invalid"}
    }
    affected_rows = len(affected_row_ids)
    valid_rows = max(0, total_rows - affected_rows)

    missing_fields = sum(1 for issue in issues if issue.get("status") == "missing")
    invalid_fields = sum(1 for issue in issues if issue.get("status") == "invalid")
    corrected_fields = sum(1 for issue in issues if issue.get("status") == "corrected")
    review_required = sum(1 for issue in issues if issue.get("status") == "needs_review")

    severity_breakdown = {"high": 0, "medium": 0, "low": 0}
    for issue in issues:
        severity = str(issue.get("severity", "LOW")).lower()
        if severity in severity_breakdown:
            severity_breakdown[severity] += 1

    field_breakdown: Dict[str, Dict[str, int]] = {}
    for field in SUPPORTED_FIELDS:
        field_breakdown[field] = {"missing": 0, "invalid": 0, "corrected": 0, "needs_review": 0, "valid": 0}

    for issue in issues:
        field = issue.get("field")
        if not field:
            continue
        if field not in field_breakdown:
            field_breakdown[field] = {"missing": 0, "invalid": 0, "corrected": 0, "needs_review": 0, "valid": 0}
        status = str(issue.get("status", "valid")).lower()
        if status in field_breakdown[field]:
            field_breakdown[field][status] += 1

    return {
        "total_rows": total_rows,
        "valid_rows": valid_rows,
        "affected_rows": affected_rows,
        "issue_count": issue_count,
        "missing_fields": missing_fields,
        "invalid_fields": invalid_fields,
        "corrected_fields": corrected_fields,
        "review_required": review_required,
        "missing_field_count": missing_fields,
        "invalid_field_count": invalid_fields,
        "corrected_field_count": corrected_fields,
        "review_required_count": review_required,
        "field_breakdown": field_breakdown,
        "severity_breakdown": severity_breakdown,
        "duplicate_rows": 0,
        "duplicate_pairs": 0,
        "consistency_issues": 0,
    }


__all__ = [
    "SUPPORTED_FIELDS",
    "validate_rows",
    "validate_universal_rows",
    "validate_custom_rules",
    "summarize_validation_issues",
    "summarize_universal_metrics",
    "_issue",
]
