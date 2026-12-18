"""Stage A: Verify, import, normalize, and analyze duplicates for Dataset 2 (CC BY 4.0).

Does NOT call Gemini embeddings, does NOT modify existing project code, and does NOT
auto-generate verified eligibility rules. All imported schemes stay 'needs_verification'
with rules=[].
"""
from __future__ import annotations

import csv
import hashlib
import html
import json
import re
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "schemes" / "raw"
PROCESSED_DIR = ROOT / "data" / "schemes" / "processed"
RAW_CSV = RAW_DIR / "huggingface_schemes.csv"

HF_REPO_API = "https://huggingface.co/api/datasets/smartduketech/indian-government-schemes-2025"
HF_CSV_URL = "https://huggingface.co/datasets/smartduketech/indian-government-schemes-2025/resolve/main/Schemes.csv"
HF_DATASET_URL = "https://huggingface.co/datasets/smartduketech/indian-government-schemes-2025"
HEADERS = {"User-Agent": "JanSahayak-AI-Importer/1.0"}

UNION_TERRITORIES = {
    "Andaman and Nicobar Islands",
    "Chandigarh",
    "Dadra & Nagar Haveli and Daman & Diu",
    "Delhi",
    "Jammu and Kashmir",
    "Ladakh",
    "Lakshadweep",
    "Puducherry",
}

CATEGORY_RULES = [
    ("education", ("education", "scholarship", "fellowship", "student")),
    ("agriculture", ("agriculture", "farmer", "rural & environment", "animal", "fisheries")),
    ("health", ("health", "wellness", "medical")),
    ("business", ("business", "entrepreneurship", "msme", "industry", "commerce")),
    ("pension", ("pension", "senior citizen", "old age", "widow")),
    ("skills_employment", ("skills", "employment")),
    ("housing", ("housing", "shelter")),
    ("women_child", ("women and child", "maternity")),
    ("banking_finance", ("banking", "financial services", "insurance")),
    ("social_welfare", ("social welfare", "empowerment")),
]


def clean_text(value: str | None) -> str:
    if not value:
        return ""
    text = value.strip()
    if text.lower() in ("null", "none", "nan"):
        return ""
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def parse_json_list(value: str | None) -> list[str]:
    text = clean_text(value)
    if not text or text == "[]":
        return []
    try:
        parsed = json.loads(text)
        if isinstance(parsed, list):
            return [str(x).strip() for x in parsed if str(x).strip()]
    except json.JSONDecodeError:
        pass
    return [part.strip(" []'\"") for part in text.split(",") if part.strip(" []'\"")]


def parse_bool(value: str | None) -> bool | None:
    text = clean_text(value).lower()
    if text == "true":
        return True
    if text == "false":
        return False
    return None


def parse_int(value: str | None) -> int | None:
    text = clean_text(value)
    if not text:
        return None
    try:
        return int(float(text))
    except ValueError:
        return None


def summarize(text: str, limit: int = 240) -> str:
    one_line = re.sub(r"\s+", " ", text).strip()
    if len(one_line) <= limit:
        return one_line
    cut = one_line[:limit].rsplit(" ", 1)[0]
    return f"{cut}..."


def map_category(raw_category: str, name: str) -> tuple[str, list[str]]:
    tags = [t.strip() for t in raw_category.split(",") if t.strip() and t.strip().lower() != "null"]
    haystack = f"{raw_category} {name}".lower()
    for slug, keywords in CATEGORY_RULES:
        if any(k in haystack for k in keywords):
            return slug, tags
    return "other", tags


def map_jurisdiction(raw_state: str) -> tuple[str, str, str]:
    state = clean_text(raw_state)
    if state == "Central":
        return "Central", "All India", "Central"
    if state in UNION_TERRITORIES:
        return "Union Territory", state, "Union Territory"
    return "State", state, "State"


def parse_documents(raw_docs: str) -> list[dict]:
    cleaned = clean_text(raw_docs)
    if not cleaned:
        return []
    docs = []
    seen = set()
    for line in cleaned.splitlines():
        item = re.sub(r"^[-*•\d.)\s]+", "", line).strip()
        if not item or item.lower() in seen:
            continue
        seen.add(item.lower())
        docs.append({"id": f"doc-{len(docs) + 1}", "name": item})
    return docs


def parse_steps(raw_process: str) -> list[dict]:
    cleaned = clean_text(raw_process)
    if not cleaned:
        return []
    steps = []
    for line in cleaned.splitlines():
        item = line.strip()
        if not item or item.lower() in ("[online]", "[offline]"):
            continue
        match = re.match(r"^(Step\s*\d+)\s*[:.-]\s*(.+)$", item, flags=re.IGNORECASE)
        if match:
            steps.append({"title": match.group(1).title(), "detail": match.group(2).strip()})
        else:
            steps.append({"title": f"Step {len(steps) + 1}", "detail": item})
    return steps[:12]


def norm_name(name: str) -> str:
    text = clean_text(name).lower()
    text = re.sub(r"[“”\"'`’]", "", text)
    text = re.sub(r"[–—\-]+", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def canonical_url(url: str) -> str:
    u = clean_text(url).lower().rstrip("/")
    return re.sub(r"^http://", "https://", u)


def verify_and_download_dataset2() -> dict:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    req_meta = urllib.request.Request(HF_REPO_API, headers=HEADERS)
    with urllib.request.urlopen(req_meta, timeout=20) as r:
        meta = json.loads(r.read().decode("utf-8"))

    if not RAW_CSV.exists():
        req_csv = urllib.request.Request(HF_CSV_URL, headers=HEADERS)
        with urllib.request.urlopen(req_csv, timeout=60) as r:
            data = r.read()
        RAW_CSV.write_bytes(data)
    else:
        data = RAW_CSV.read_bytes()

    sha256 = hashlib.sha256(data).hexdigest()
    return {
        "dataset_id": meta.get("id"),
        "created_at": meta.get("createdAt"),
        "last_modified": meta.get("lastModified"),
        "card_license": (meta.get("cardData") or {}).get("license"),
        "siblings": [s.get("rfilename") for s in meta.get("siblings", [])],
        "raw_file": str(RAW_CSV.relative_to(ROOT)).replace("\\", "/"),
        "file_bytes": len(data),
        "sha256": sha256,
    }


def normalize_record(row: dict) -> dict:
    slug = clean_text(row.get("slug"))
    name = clean_text(row.get("name"))
    level, state, jurisdiction_type = map_jurisdiction(row.get("state", ""))
    category, raw_categories = map_category(clean_text(row.get("category")), name)
    description = clean_text(row.get("description"))
    benefits = clean_text(row.get("benefits"))
    eligibility_text = clean_text(row.get("eligibility_text"))
    application_process = clean_text(row.get("application_process"))
    documents_raw = clean_text(row.get("documents_required"))
    myscheme_url = clean_text(row.get("official_url"))
    apply_url = clean_text(row.get("apply_url"))

    documents = parse_documents(documents_raw)
    steps = parse_steps(application_process)
    ministry = clean_text(row.get("ministry")) or None
    department = clean_text(row.get("department")) or None
    beneficiary_type = clean_text(row.get("beneficiary_type")) or None
    scraped_at = clean_text(row.get("scraped_at")) or None

    page1_parts = [p for p in (name, description, f"Benefit: {benefits}" if benefits else "", f"Category: {', '.join(raw_categories)}" if raw_categories else "") if p]
    page2_parts = [p for p in (
        f"Eligibility (unverified third-party text): {eligibility_text}" if eligibility_text else "",
        f"Documents: {', '.join(d['name'] for d in documents)}" if documents else "",
    ) if p]
    pages = [{"page": 1, "text": "\n".join(page1_parts)}]
    if page2_parts:
        pages.append({"page": 2, "text": "\n".join(page2_parts)})

    return {
        "id": f"hf-{slug}",
        "slug": slug,
        "demo": False,
        "verification_status": "needs_verification",
        "level": level,
        "jurisdiction_type": jurisdiction_type,
        "state": state,
        "category": category,
        "categories": raw_categories,
        "name": name,
        "summary": summarize(description or benefits or name),
        "description": description,
        "benefit": summarize(benefits, 280) if benefits else "",
        "benefits_full": benefits,
        "official_url": myscheme_url or apply_url or None,
        "apply_url": apply_url or None,
        "source_document": f"myscheme.gov.in ({slug})",
        "rules": [],  # Strict policy: never auto-create verified or executable rules from third-party text
        "documents": documents,
        "steps": steps,
        "pages": pages,
        "source_meta": {
            "source_dataset": "smartduketech/indian-government-schemes-2025",
            "source_id": slug,
            "myscheme_url": myscheme_url or None,
            "ministry": ministry,
            "department": department,
            "beneficiary_type": beneficiary_type,
            "scraped_at": scraped_at,
            "eligibility_text": eligibility_text,
            "parsed_eligibility_hints": {
                "age_min": parse_int(row.get("eligibility_age_min")),
                "age_max": parse_int(row.get("eligibility_age_max")),
                "gender": clean_text(row.get("eligibility_gender")) or None,
                "caste": parse_json_list(row.get("eligibility_caste")),
                "income_max": parse_int(row.get("eligibility_income_max")),
                "residence": clean_text(row.get("eligibility_residence")) or None,
                "eligible_states": parse_json_list(row.get("eligibility_state")),
                "disability": parse_bool(row.get("eligibility_disability")),
                "bpl": parse_bool(row.get("eligibility_bpl")),
            },
        },
    }


def detect_duplicates(records: list[dict]) -> dict:
    by_slug = defaultdict(list)
    by_url = defaultdict(list)
    by_name_state = defaultdict(list)
    by_state_level = defaultdict(list)

    for rec in records:
        by_slug[rec["slug"]].append(rec)
        if rec["source_meta"]["myscheme_url"]:
            by_url[canonical_url(rec["source_meta"]["myscheme_url"])].append(rec)
        key = (norm_name(rec["name"]), rec["state"], rec["level"])
        by_name_state[key].append(rec)
        by_state_level[(rec["state"], rec["level"])].append(rec)

    findings = []
    seen_pairs = set()

    def add_finding(kind: str, reason: str, group: list[dict], score: float = 1.0):
        ids = tuple(sorted(r["id"] for r in group))
        if (kind, ids) in seen_pairs:
            return
        seen_pairs.add((kind, ids))
        findings.append({
            "kind": kind,
            "reason": reason,
            "similarity": round(score, 4),
            "status": "pending_manual_review",
            "action_taken": "preserved_all_records",
            "records": [
                {
                    "id": r["id"],
                    "slug": r["slug"],
                    "name": r["name"],
                    "level": r["level"],
                    "state": r["state"],
                    "official_url": r["official_url"],
                }
                for r in group
            ],
        })

    for slug, grp in by_slug.items():
        if len(grp) > 1:
            add_finding("exact_slug", "Duplicate slug", grp)
    for url, grp in by_url.items():
        if len(grp) > 1:
            add_finding("exact_official_url", "Duplicate canonical official_url", grp)
    for (nname, state, level), grp in by_name_state.items():
        if len(grp) > 1:
            add_finding("exact_normalized_name_same_state", "Identical normalized name within same state and level", grp)

    # Near-duplicate check strictly within identical (state, level) buckets
    sm = SequenceMatcher()
    for (state, level), grp in by_state_level.items():
        n = len(grp)
        for i in range(n):
            a = grp[i]
            na = norm_name(a["name"])
            sm.set_seq1(na)
            for j in range(i + 1, n):
                b = grp[j]
                nb = norm_name(b["name"])
                if na == nb or abs(len(na) - len(nb)) > 15:
                    continue
                sm.set_seq2(nb)
                if sm.quick_ratio() < 0.90:
                    continue
                ratio = sm.ratio()
                if ratio >= 0.90:
                    add_finding("high_name_similarity_same_state", "High name similarity within same state and level (>= 0.90); requires human check to distinguish variants (e.g. Rural/Urban or Class/Category)", [a, b], ratio)

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "total_records_inspected": len(records),
        "policy": {
            "cross_state_merges_allowed": False,
            "fuzzy_auto_delete": False,
            "all_records_preserved": True,
        },
        "summary": {
            "exact_slug_duplicates": sum(1 for f in findings if f["kind"] == "exact_slug"),
            "exact_url_duplicates": sum(1 for f in findings if f["kind"] == "exact_official_url"),
            "exact_name_same_state_duplicates": sum(1 for f in findings if f["kind"] == "exact_normalized_name_same_state"),
            "high_similarity_same_state_flagged": sum(1 for f in findings if f["kind"] == "high_name_similarity_same_state"),
            "total_flagged_groups": len(findings),
        },
        "flagged_groups": findings,
    }


def main() -> None:
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    source_info = verify_and_download_dataset2()

    with RAW_CSV.open("r", encoding="utf-8", errors="replace", newline="") as f:
        rows = list(csv.DictReader(f))

    normalized = [normalize_record(r) for r in rows]
    dup_report = detect_duplicates(normalized)

    flagged_ids = defaultdict(list)
    for idx, grp in enumerate(dup_report["flagged_groups"]):
        for rec in grp["records"]:
            flagged_ids[rec["id"]].append({"group_index": idx, "kind": grp["kind"], "status": grp["status"]})

    master = []
    for rec in normalized:
        item = dict(rec)
        if rec["id"] in flagged_ids:
            item["duplicate_flags"] = flagged_ids[rec["id"]]
        master.append(item)

    attribution = {
        "dataset_name": "Indian Government Schemes 2025 (Dataset card title: Indian Government Schemes Dataset 2026)",
        "repository_url": HF_DATASET_URL,
        "maintainer": "SmartDuke Technologies (schemefit.com)",
        "original_portal": "https://www.myscheme.gov.in (Digital India Corporation, MeitY, Government of India)",
        "license": "CC BY 4.0",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "license_verification_note": "Declared as cc-by-4.0 in Hugging Face dataset metadata (cardData) and README.md; no standalone LICENSE file exists in the repository.",
        "required_attribution_text": "Scheme catalog data sourced from Indian Government Schemes 2025 by SmartDuke Technologies (schemefit.com), originally compiled from myscheme.gov.in, licensed under CC BY 4.0.",
        "modifications_made": "Normalized fields to JanSahayak AI schema, distinguished Central/State/Union Territory levels, preserved source provenance, and enforced 'needs_verification' status with rules=[].",
        "imported_at": datetime.now(timezone.utc).isoformat(),
        "source_verification": source_info,
        "record_counts": {
            "total": len(master),
            "by_level": dict(Counter(r["level"] for r in master)),
            "by_category": dict(Counter(r["category"] for r in master)),
            "andhra_pradesh": sum(1 for r in master if r["state"] == "Andhra Pradesh"),
        },
    }

    (PROCESSED_DIR / "normalized_schemes.json").write_text(
        json.dumps(normalized, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (PROCESSED_DIR / "master_schemes.json").write_text(
        json.dumps(master, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (PROCESSED_DIR / "duplicate_report.json").write_text(
        json.dumps(dup_report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (PROCESSED_DIR / "attribution.json").write_text(
        json.dumps(attribution, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print("Stage A import complete:")
    print("  Raw CSV:", RAW_CSV, f"({source_info['file_bytes']} bytes, sha256={source_info['sha256'][:12]}...)")
    print("  Total normalized records:", len(normalized))
    print("  Levels:", dict(Counter(r["level"] for r in master)))
    print("  Duplicate summary:", dup_report["summary"])


if __name__ == "__main__":
    main()
