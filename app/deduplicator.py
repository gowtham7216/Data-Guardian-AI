import logging
import re
import unicodedata
from collections import defaultdict
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd


# RapidFuzz provides substantially better company-name similarity than the
# previous simple token-overlap fallback.
try:
    from rapidfuzz import fuzz
    RAPIDFUZZ_AVAILABLE = True
except Exception:
    fuzz = None
    RAPIDFUZZ_AVAILABLE = False


def _simple_similarity(s1: str, s2: str) -> float:
    if not s1 or not s2:
        return 0.0

    s1_set = set(s1.lower().split())
    s2_set = set(s2.lower().split())

    if not s1_set or not s2_set:
        return 0.0

    intersection = len(s1_set & s2_set)
    union = len(s1_set | s2_set)

    return (intersection / union * 100.0) if union else 0.0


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
    "pvt",
    "pte",
    "gmbh",
    "ag",
    "plc",
    "llp",
    "lp",
    "pty",
    "private",
    "sarl",
    "sas",
    "bv",
    "nv",
    "srl",
}


COUNTRY_ALIASES = {
    "usa": "united states",
    "u.s.a": "united states",
    "u.s.a.": "united states",
    "u.s.": "united states",
    "us": "united states",
    "united states of america": "united states",
    "uk": "united kingdom",
    "u.k": "united kingdom",
    "u.k.": "united kingdom",
    "gb": "united kingdom",
    "great britain": "united kingdom",
    "england": "united kingdom",
    "ca": "canada",
    "canada": "canada",
    "in": "india",
    "ind": "india",
    "india": "india",
    "de": "germany",
    "germany": "germany",
    "fr": "france",
    "france": "france",
    "au": "australia",
    "australia": "australia",
    "sg": "singapore",
    "singapore": "singapore",
    "jp": "japan",
    "japan": "japan",
    "br": "brazil",
    "brazil": "brazil",
}

_INVALID_OR_MISSING_TOKENS = {
    "", "nan", "null", "none", "n/a", "na", "unknown", "tbd", "nil",
    "missing", "not available", "-", "--", "invalid", "invalid-id", "###invalid###",
    "not-an-email", "ht!tp:/bad-url",
}


INITIAL_WEIGHTS = {
    "company": 0.35,
    "email": 0.25,
    "phone": 0.15,
    "domain": 0.10,
    "website": 0.10,
    "country": 0.05,
}


DUPLICATE_THRESHOLD = 0.82
REVIEW_THRESHOLD = 0.62


def normalize_text(value: Any) -> str:
    if value is None:
        return ""

    if pd.isna(value):
        return ""

    text = str(value)
    text = unicodedata.normalize("NFKC", text)
    text = text.strip().lower()

    return text


def normalize_company(name: Any) -> str:
    """Normalize company names while preserving important business words."""

    text = normalize_text(name)

    if not text:
        return ""

    text = text.replace("&", " and ")
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()

    tokens = text.split()
    filtered = []

    for token in tokens:
        if token in LEGAL_SUFFIXES:
            continue

        filtered.append(token)

    text = " ".join(filtered)
    text = re.sub(r"\s+", " ", text).strip()

    return text


def normalize_email(value: Any) -> str:
    text = normalize_text(value).replace(" ", "")
    if not text or text in _INVALID_OR_MISSING_TOKENS or "@" not in text or "." not in text.split("@")[-1]:
        return ""
    return text


def normalize_phone(value: Any) -> str:
    text = normalize_text(value)
    if not text or text in _INVALID_OR_MISSING_TOKENS:
        return ""
    ext_match = re.search(r"(?i)\s*(?:ext\.?|extension|x)\s*(\d{1,6})$", text)
    base = text[: ext_match.start()] if ext_match else text
    digits = re.sub(r"\D", "", base)
    if len(digits) < 7 or len(digits) > 15:
        return ""
    return digits


def normalize_domain(value: Any) -> str:
    text = normalize_text(value)
    if not text or text in _INVALID_OR_MISSING_TOKENS or " " in text or "!" in text:
        return ""
    text = text.replace("https://", "").replace("http://", "")
    text = text.replace("www.", "")
    text = text.rstrip("/")
    text = text.split("/")[0]
    text = text.split("?")[0]
    text = text.split("#")[0]
    text = text.strip(".")
    if "." not in text:
        return ""
    return text


def normalize_website(value: Any) -> str:
    return normalize_domain(value)


def normalize_country(value: Any) -> str:
    text = normalize_text(value)

    if not text:
        return ""

    text = COUNTRY_ALIASES.get(text, text)

    return text


def _safe_fuzzy_similarity(a: str, b: str) -> float:
    if not a or not b:
        return 0.0

    try:
        if RAPIDFUZZ_AVAILABLE:
            value = fuzz.token_sort_ratio(a, b)
            return value / 100.0

        return _simple_similarity(a, b) / 100.0

    except Exception:
        return _simple_similarity(a, b) / 100.0


def _field_similarity_company(a: str, b: str) -> float:
    if not a or not b:
        return 0.0

    if a == b:
        return 1.0

    return _safe_fuzzy_similarity(a, b)


def _field_similarity_email(email_a: str, email_b: str) -> float:
    if not email_a or not email_b:
        return 0.0

    if email_a == email_b:
        return 1.0

    domain_a = (
        normalize_domain(email_a.split("@")[-1])
        if "@" in email_a
        else ""
    )

    domain_b = (
        normalize_domain(email_b.split("@")[-1])
        if "@" in email_b
        else ""
    )

    if domain_a and domain_b and domain_a == domain_b:
        return 0.55

    return 0.0


def _field_similarity_phone(phone_a: str, phone_b: str) -> float:
    if not phone_a or not phone_b:
        return 0.0

    if phone_a == phone_b:
        return 1.0

    a = phone_a.strip()
    b = phone_b.strip()

    if len(a) >= 7 and len(b) >= 7:
        if a[-7:] == b[-7:] or a[-6:] == b[-6:]:
            return 0.7

    return 0.0


def _field_similarity_domain(domain_a: str, domain_b: str) -> float:
    if not domain_a or not domain_b:
        return 0.0

    if domain_a == domain_b:
        return 1.0

    a_root = (
        domain_a.split(".")[-2:]
        if "." in domain_a
        else [domain_a]
    )

    b_root = (
        domain_b.split(".")[-2:]
        if "." in domain_b
        else [domain_b]
    )

    if a_root == b_root:
        return 0.75

    return 0.0


def _field_similarity_website(website_a: str, website_b: str) -> float:
    if not website_a or not website_b:
        return 0.0

    if website_a == website_b:
        return 1.0

    return _field_similarity_domain(website_a, website_b)


def _field_similarity_country(country_a: str, country_b: str) -> float:
    if not country_a or not country_b:
        return 0.0

    if country_a == country_b:
        return 1.0

    return 0.0


def _company_block_keys(company: str) -> List[str]:
    if not company:
        return []

    tokens = company.split()
    keys = []

    if tokens:
        keys.append(f"company:{company}")
        keys.append(f"first_token:{tokens[0]}")

        if len(tokens) > 1:
            keys.append(
                f"first_two:{' '.join(tokens[:2])}"
            )

    # Length bucket keeps company sizes aligned without comparing all pairs.
    #
    # IMPORTANT:
    # Oversized length buckets are filtered later inside _candidate_pairs().
    # We keep generating the key here so the blocking strategy remains
    # explainable and can still be used when the block is selective.
    bucket = (len(company) // 4) * 4

    if bucket >= 0:
        keys.append(f"len_bucket:{bucket}")

    return keys


_DEDUP_FIELD_ALIASES = {
    "company": {
        "company", "company_name", "organization", "organization_name",
        "organisation", "organisation_name", "business_name", "account_name",
        "account", "org", "org_name", "vendor", "vendor_name",
        "supplier", "supplier_name", "client", "client_name",
        "employer", "firm", "company_legal_name", "legal_name",
        "merchant", "merchant_name",
    },
    "email": {
        "email", "email_address", "contact_email", "work_email",
        "email_1", "email1", "primary_email", "business_email",
        "official_email", "corporate_email", "e_mail",
    },
    "phone": {
        "phone", "phone_number", "mobile", "mobile_number", "telephone",
        "contact_number", "phone_1", "phone1", "primary_phone",
        "work_phone", "direct_phone", "business_phone", "tel",
    },
    "domain": {
        "domain", "company_domain", "email_domain",
        "website_domain", "web_domain", "root_domain", "primary_domain",
    },
    "website": {
        "website", "website_url", "company_website", "url",
        "homepage", "home_page", "web", "site", "company_url",
        "org_website", "url_address",
    },
    "country": {
        "country", "country_name", "nation", "location_country",
        "country_code", "hq_country", "billing_country", "shipping_country",
        "region_country",
    },
}


def _norm_col_key(name: Any) -> str:
    text = re.sub(r"[^a-zA-Z0-9]+", "_", str(name).strip().lower())
    return re.sub(r"_+", "_", text).strip("_")


def _resolve_column_map(df: pd.DataFrame) -> Dict[str, Optional[str]]:
    """Resolve canonical dedup fields from confirmed schema mapping or column aliases."""
    col_map: Dict[str, Optional[str]] = {field: None for field in _DEDUP_FIELD_ALIASES}
    cols = list(df.columns)
    col_set = set(cols)

    confirmed = (df.attrs or {}).get("confirmed_schema_mapping") or (df.attrs or {}).get("schema_mapping")
    if isinstance(confirmed, dict):
        for field in col_map:
            entry = confirmed.get(field)
            if isinstance(entry, dict) and entry.get("status") == "confirmed":
                src = entry.get("source_column")
                if isinstance(src, str) and src in col_set:
                    col_map[field] = src

    norm_lookup = {_norm_col_key(col): str(col) for col in cols}
    for field, aliases in _DEDUP_FIELD_ALIASES.items():
        if col_map[field] is not None:
            continue
        if field in col_set:
            col_map[field] = field
            continue
        for alias in aliases:
            if alias in norm_lookup:
                col_map[field] = norm_lookup[alias]
                break

    if col_map["company"] is None and "name" in norm_lookup:
        person_markers = {"first_name", "last_name", "full_name", "given_name", "surname"}
        org_markers = {"employees", "number_of_employees", "founded", "organization_id", "org_id", "industry"}
        if not (person_markers & set(norm_lookup)) and (
            col_map["website"] is not None or col_map["domain"] is not None or bool(org_markers & set(norm_lookup))
        ):
            col_map["company"] = norm_lookup["name"]

    return col_map


def _build_record_index(
    df: pd.DataFrame,
    col_map: Optional[Dict[str, Optional[str]]] = None,
) -> List[Dict[str, Any]]:

    col_map = col_map or _resolve_column_map(df)
    company_col = col_map.get("company")
    email_col = col_map.get("email")
    phone_col = col_map.get("phone")
    domain_col = col_map.get("domain")
    website_col = col_map.get("website")
    country_col = col_map.get("country")

    label_col = col_map.get("company") or col_map.get("email") or col_map.get("domain") or col_map.get("website")

    def _col_list(col: Optional[str]) -> List[Any]:
        if col and col in df.columns:
            return df[col].tolist()
        return [None] * len(df)

    indices = df.index.tolist()
    companies = _col_list(company_col)
    emails = _col_list(email_col)
    phones = _col_list(phone_col)
    raw_domains = _col_list(domain_col)
    raw_websites = _col_list(website_col)
    countries = _col_list(country_col)
    labels = _col_list(label_col)

    records: List[Dict[str, Any]] = []

    for idx, raw_company, raw_email, raw_phone, raw_domain, raw_website, raw_country, raw_label in zip(
        indices, companies, emails, phones, raw_domains, raw_websites, countries, labels
    ):
        company = normalize_company(raw_company) if company_col else ""
        email = normalize_email(raw_email) if email_col else ""
        phone = normalize_phone(raw_phone) if phone_col else ""
        domain = normalize_domain(raw_domain or raw_website)
        website = normalize_website(raw_website) if website_col else ""
        country = normalize_country(raw_country) if country_col else ""

        email_domain = ""
        if "@" in email:
            email_domain = normalize_domain(email.split("@")[-1])

        tokens = company.split()
        first_token = tokens[0] if tokens else ""

        label = ""
        if raw_label is not None and pd.notna(raw_label):
            label = str(raw_label)

        records.append(
            {
                "row": int(idx),
                "label": label,
                "company": company,
                "company_block_key": company,
                "first_token": first_token,
                "email": email,
                "email_domain": email_domain,
                "phone": phone,
                "domain": domain,
                "website": website,
                "country": country,
                "keys": _company_block_keys(company),
            }
        )

    return records


def _candidate_pairs(
    records: List[Dict[str, Any]],
) -> List[Tuple[int, int]]:
    """
    Generate candidate record pairs using tiered blocking:
    Tier 1: Exact identity blocks (domain, email, phone, website) processed FIRST so they are never starved.
    Tier 2: Company-name blocks (exact company+country and first-token/length buckets),
            skipping pairs whose non-empty domains/websites directly conflict.
    """
    exact_blocks: Dict[str, List[int]] = defaultdict(list)
    fuzzy_blocks: Dict[str, List[int]] = defaultdict(list)
    record_by_row = {r["row"]: r for r in records}

    for record in records:
        row_id = record["row"]
        if record["domain"]:
            exact_blocks[f"domain:{record['domain']}"].append(row_id)
        if record["website"]:
            exact_blocks[f"website:{record['website']}"].append(row_id)
        if record["email"]:
            exact_blocks[f"email:{record['email']}"].append(row_id)
        if record["phone"]:
            exact_blocks[f"phone:{record['phone']}"].append(row_id)

        if record["company"]:
            if record["country"]:
                fuzzy_blocks[f"co_country:{record['company']}|{record['country']}"].append(row_id)
            else:
                fuzzy_blocks[f"company:{record['company']}"].append(row_id)
            if record["email_domain"]:
                fuzzy_blocks[f"email_domain:{record['email_domain']}"].append(row_id)
            for key in record["keys"]:
                if key.startswith(("first_token:", "first_two:", "len_bucket:")):
                    fuzzy_blocks[f"{key}|{record['country']}" if record["country"] else key].append(row_id)

    candidate_pairs: set = set()
    MAX_FUZZY_BLOCK_SIZE = 150
    MAX_EXACT_PAIRWISE_BLOCK_SIZE = 25
    MAX_CANDIDATE_PAIRS = 200_000

    def _has_conflicting_identity(r1: int, r2: int) -> bool:
        a = record_by_row[r1]
        b = record_by_row[r2]
        dom_a = a["domain"] or a["website"]
        dom_b = b["domain"] or b["website"]
        if dom_a and dom_b and dom_a != dom_b:
            return True
        if a["email"] and b["email"] and a["email_domain"] and b["email_domain"] and a["email_domain"] != b["email_domain"]:
            return True
        return False

    # Tier 1: Exact identity blocks (guaranteed full coverage, linear O(k) linking on large groups)
    for block_key, block_rows in exact_blocks.items():
        if len(candidate_pairs) >= MAX_CANDIDATE_PAIRS:
            break
        unique_rows = sorted(set(block_rows))
        if len(unique_rows) < 2:
            continue
        if len(unique_rows) > MAX_EXACT_PAIRWISE_BLOCK_SIZE:
            anchor = unique_rows[0]
            for other in unique_rows[1:]:
                candidate_pairs.add((anchor, other) if anchor < other else (other, anchor))
                if len(candidate_pairs) >= MAX_CANDIDATE_PAIRS:
                    break
            continue
        for i in range(len(unique_rows)):
            for j in range(i + 1, len(unique_rows)):
                r1, r2 = unique_rows[i], unique_rows[j]
                candidate_pairs.add((r1, r2) if r1 < r2 else (r2, r1))

    # Tier 2: Fuzzy company blocks (only compare records without conflicting domains/email domains)
    for block_key, block_rows in fuzzy_blocks.items():
        if len(candidate_pairs) >= MAX_CANDIDATE_PAIRS:
            break
        unique_rows = sorted(set(block_rows))
        if len(unique_rows) < 2:
            continue
        if block_key.startswith(("len_bucket:", "first_token:", "first_two:")) and len(unique_rows) > MAX_FUZZY_BLOCK_SIZE:
            continue

        # Sub-group inside fuzzy block by domain/no-domain to avoid O(k^2) on distinct companies with same base name
        if len(unique_rows) > 30:
            by_dom: Dict[str, List[int]] = defaultdict(list)
            no_dom: List[int] = []
            for r in unique_rows:
                rec = record_by_row[r]
                d = rec["domain"] or rec["website"] or rec["email_domain"]
                if d:
                    by_dom[d].append(r)
                else:
                    no_dom.append(r)
            groups = [g for g in by_dom.values() if len(g) >= 2]
            if no_dom:
                # Compare no-domain rows against each other and a small sample if selective
                if len(no_dom) <= MAX_FUZZY_BLOCK_SIZE:
                    groups.append(no_dom)
                if len(unique_rows) <= MAX_FUZZY_BLOCK_SIZE:
                    for nd in no_dom:
                        for other in unique_rows:
                            if nd != other:
                                p = (nd, other) if nd < other else (other, nd)
                                candidate_pairs.add(p)
            for grp in groups:
                if len(grp) > MAX_EXACT_PAIRWISE_BLOCK_SIZE:
                    anchor = grp[0]
                    for other in grp[1:]:
                        candidate_pairs.add((anchor, other) if anchor < other else (other, anchor))
                else:
                    for i in range(len(grp)):
                        for j in range(i + 1, len(grp)):
                            r1, r2 = grp[i], grp[j]
                            candidate_pairs.add((r1, r2) if r1 < r2 else (r2, r1))
            continue

        for i in range(len(unique_rows)):
            for j in range(i + 1, len(unique_rows)):
                r1, r2 = unique_rows[i], unique_rows[j]
                if _has_conflicting_identity(r1, r2):
                    continue
                candidate_pairs.add((r1, r2) if r1 < r2 else (r2, r1))
                if len(candidate_pairs) >= MAX_CANDIDATE_PAIRS:
                    break

    return sorted(candidate_pairs)


def _compute_confidence(
    fields: Dict[str, float],
    active_fields: List[str],
) -> float:

    if not active_fields:
        return 0.0

    weight_sum = sum(
        INITIAL_WEIGHTS[field]
        for field in active_fields
    )

    if weight_sum <= 0:
        return 0.0

    weighted_score = 0.0

    for field in active_fields:
        weighted_score += (
            INITIAL_WEIGHTS[field]
            * fields.get(field, 0.0)
        )

    confidence = weighted_score / weight_sum

    # Conservative conflict handling.
    #
    # High company similarity without corroborating contact data
    # is not enough to claim a duplicate on its own.
    company_score = fields.get("company", 0.0)
    email_score = fields.get("email", 0.0)
    phone_score = fields.get("phone", 0.0)
    domain_score = fields.get("domain", 0.0)

    penalty = 0.0

    if (
        company_score > 0.85
        and email_score < 0.35
        and phone_score < 0.35
    ):
        penalty += 0.10

    if (
        company_score > 0.75
        and domain_score > 0.9
        and email_score < 0.25
    ):
        penalty += 0.05

    bonus = 0.0

    if (
        email_score == 1.0
        and company_score >= 0.75
    ):
        bonus += 0.06

    if (
        phone_score == 1.0
        and company_score >= 0.7
    ):
        bonus += 0.06

    if (
        domain_score == 1.0
        and company_score >= 0.7
    ):
        bonus += 0.04

    confidence = max(
        0.0,
        min(
            1.0,
            confidence + bonus - penalty,
        ),
    )

    return round(confidence, 4)


def _matched_fields(
    field_scores: Dict[str, float],
) -> List[str]:

    matched = []

    for field, score in field_scores.items():

        if score >= 0.9:
            matched.append(field)

        elif (
            score >= 0.75
            and field in {
                "company",
                "domain",
                "website",
            }
        ):
            matched.append(field)

    return matched


def find_duplicates(
    df: pd.DataFrame,
    threshold: float = 82,
) -> List[Dict[str, Any]]:
    """
    Find duplicate or review-worthy records using tiered blocking +
    multi-field RapidFuzz similarity.

    Threshold can be passed as 0..1 (e.g. 0.82) or 0..100 (e.g. 82).
    """
    if (
        df is None
        or df.empty
        or not isinstance(df, pd.DataFrame)
    ):
        return []

    dup_cutoff = float(threshold) / 100.0 if threshold > 1 else float(threshold)
    dup_cutoff = max(0.5, min(0.99, dup_cutoff))

    col_map = _resolve_column_map(df)
    if not any(col_map.get(f) for f in ("company", "email", "phone", "domain", "website")):
        return []

    try:
        records = _build_record_index(df, col_map)
        if len(records) < 2:
            return []

        total_possible_pairs = len(records) * (len(records) - 1) / 2
        candidate_pairs = _candidate_pairs(records)
        candidate_count = len(candidate_pairs)

        reduction_percent = (
            (1 - (candidate_count / total_possible_pairs)) * 100.0
            if total_possible_pairs > 0
            else 0.0
        )

        logging.info(
            "Duplicate detection metrics: "
            "total_records=%s "
            "total_pairs=%s "
            "candidate_pairs=%s "
            "reduction=%.2f%%",
            len(records),
            total_possible_pairs,
            candidate_count,
            reduction_percent,
        )

        record_map = {record["row"]: record for record in records}
        duplicates: List[Dict[str, Any]] = []

        for row_1, row_2 in candidate_pairs:
            rec_a = record_map.get(row_1)
            rec_b = record_map.get(row_2)
            if rec_a is None or rec_b is None:
                continue

            # Guard against false positives on distinct companies sharing a generic base name
            if (
                rec_a["domain"] and rec_b["domain"] and rec_a["domain"] != rec_b["domain"]
                and (not rec_a["phone"] or not rec_b["phone"] or rec_a["phone"] != rec_b["phone"])
                and (not rec_a["email"] or not rec_b["email"] or rec_a["email"] != rec_b["email"])
            ):
                continue

            field_scores = {
                "company": _field_similarity_company(rec_a["company"], rec_b["company"]),
                "email": _field_similarity_email(rec_a["email"], rec_b["email"]),
                "phone": _field_similarity_phone(rec_a["phone"], rec_b["phone"]),
                "domain": _field_similarity_domain(rec_a["domain"], rec_b["domain"]),
                "website": _field_similarity_website(rec_a["website"], rec_b["website"]),
                "country": _field_similarity_country(rec_a["country"], rec_b["country"]),
            }

            active_fields = [
                field
                for field in INITIAL_WEIGHTS.keys()
                if (
                    field_scores.get(field, 0.0) > 0
                    or (field == "company" and (rec_a["company"] or rec_b["company"]))
                    or (field == "email" and (rec_a["email"] or rec_b["email"]))
                    or (field == "phone" and (rec_a["phone"] or rec_b["phone"]))
                    or (field == "domain" and (rec_a["domain"] or rec_b["domain"]))
                    or (field == "website" and (rec_a["website"] or rec_b["website"]))
                    or (field == "country" and (rec_a["country"] or rec_b["country"]))
                )
            ]

            if not active_fields:
                continue

            confidence = _compute_confidence(field_scores, active_fields)
            company_similarity = round(field_scores.get("company", 0.0) * 100, 2)
            matched = _matched_fields(field_scores)

            # Determine exact vs fuzzy match
            both_present_exact = all(
                field_scores[f] == 1.0
                for f in ("company", "domain", "email", "phone", "website", "country")
                if rec_a[f] and rec_b[f]
            )
            has_identity_match = any(
                field_scores[f] == 1.0 for f in ("domain", "email", "phone", "website") if rec_a[f] and rec_b[f]
            )
            is_exact = bool(both_present_exact and has_identity_match and len(matched) >= 2)

            if is_exact:
                classification = "duplicate"
                match_type = "exact"
                reason = f"Exact match on {', '.join(matched)}"
            elif confidence >= dup_cutoff:
                classification = "duplicate"
                match_type = "fuzzy"
                reason = (
                    f"Fuzzy match (company {company_similarity:.0f}%) corroborated by {', '.join(matched)}"
                    if matched
                    else f"High multi-field similarity ({round(confidence * 100)}%)"
                )
            elif confidence >= REVIEW_THRESHOLD:
                classification = "review"
                match_type = "fuzzy"
                reason = (
                    f"Uncertain candidate ({round(confidence * 100)}%) matching on {', '.join(matched)}"
                    if matched
                    else f"Uncertain similarity ({round(confidence * 100)}%)"
                )
            else:
                continue

            duplicates.append(
                {
                    "row_1": int(row_1),
                    "row_2": int(row_2),
                    "company_1": str(rec_a.get("label", "")),
                    "company_2": str(rec_b.get("label", "")),
                    "similarity": company_similarity,
                    "confidence": round(confidence, 4),
                    "classification": classification,
                    "match_type": match_type,
                    "match_reason": reason,
                    "matched_fields": matched,
                    "method": "blocked_multifield",
                }
            )

        return duplicates

    except Exception as exc:
        logging.exception(
            "Error in find_duplicates: %s",
            exc,
        )
        return []


def find_duplicates_in_column(
    df: pd.DataFrame,
    column_name: str,
    threshold: int = 90,
) -> List[Dict[str, Any]]:
    """
    Find duplicates in a specific column using the same
    blocking-based strategy.
    """

    if df is None or df.empty:
        return []

    if column_name not in df.columns:
        return []

    df_temp = df.copy()

    df_temp = df_temp.rename(
        columns={
            column_name: "company"
        }
    )

    return find_duplicates(
        df_temp,
        threshold,
    )