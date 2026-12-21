"""Populate verified official `applyUrl` and `apply_mode` fields in master_schemes.json.

Rules (strict):
- Only real links already present in scheme data (`apply_url` or URLs inside `steps`).
- Never guess or generate URLs.
- Accept only `https://` links on official government domains (`.gov.in` or `.nic.in`),
  excluding `myscheme.gov.in` and `.pdf` files.
- Record all other domains for manual review and all schemes with no verified `applyUrl`.
"""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
MASTER_PATH = ROOT / "data" / "schemes" / "processed" / "master_schemes.json"
REPORT_PATH = ROOT / "data" / "schemes" / "processed" / "apply_url_report.json"

URL_RE = re.compile(r"https?://[^\s)\]>\"',]+", re.IGNORECASE)
OFFLINE_RE = re.compile(
    r"\b(offline|in[- ]person|visit the (nearest|office|concerned|district|block|taluka|panchayat)|"
    r"submit (the )?(application|form) (to|at) the|hard copy|physically|application form from the office)\b",
    re.IGNORECASE,
)
ONLINE_HINT_RE = re.compile(r"\b(online|portal|website|click on|register|login|e-district)\b", re.IGNORECASE)


def clean_url(raw: str | None) -> str | None:
    if not raw:
        return None
    u = raw.strip().rstrip(".,;:")
    ext = re.match(r"chrome-extension://[^/]+/(https?://.+)", u, re.IGNORECASE)
    if ext:
        u = ext.group(1)
    if re.match(r"^(blob|javascript|data|chrome-extension):", u, re.IGNORECASE):
        return None
    if re.match(r"^www\.", u, re.IGNORECASE):
        u = f"https://{u}"
    return u if re.match(r"^https?://", u, re.IGNORECASE) else None


def is_pdf(url: str) -> bool:
    return url.split("?")[0].split("#")[0].lower().endswith(".pdf")


def is_gov_domain(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower().split(":")[0]
    return host.endswith(".gov.in") or host == "gov.in" or host.endswith(".nic.in") or host == "nic.in"


def is_myscheme(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return "myscheme.gov.in" in host


NSP_APPLY_URL = "https://scholarships.gov.in/otrapplication/#/registration-page"
PM_KISAN_URL = "https://pmkisan.gov.in"

NSP_MATCH_RE = re.compile(r"\b(scholarships\.gov\.in|national scholarship portal|\bnsp\b)\b", re.IGNORECASE)
PM_KISAN_RE = re.compile(
    r"\b(pm[- ]?kisan|pradhan mantri kisan samman nidhi|pmkisan\.gov\.in)\b",
    re.IGNORECASE,
)


def main() -> None:
    schemes = json.loads(MASTER_PATH.read_text(encoding="utf-8"))

    verified_from_field = 0
    verified_from_steps = 0
    updated_overrides: list[dict] = []
    other_domain_counts: Counter[str] = Counter()
    other_domain_samples: dict[str, list[str]] = defaultdict(list)
    missing_apply_url: list[dict] = []

    for s in schemes:
        myscheme_url = (s.get("source_meta") or {}).get("myscheme_url") or s.get("official_url")
        raw_apply = clean_url(s.get("apply_url"))
        apply_url: str | None = None
        reason = ""
        steps_text = " ".join(
            f"{st.get('title', '')} {st.get('detail', '')}" for st in (s.get("steps") or [])
        )
        name_text = s.get("name", "")
        combined_text = f"{name_text} {raw_apply or ''} {steps_text}"
        prev_apply_url = s.get("applyUrl")

        # 0. Exact direct portal rules provided by user (NSP scholarships & PM-KISAN)
        if PM_KISAN_RE.search(name_text) or "pmkisan.gov.in" in combined_text.lower():
            apply_url = PM_KISAN_URL
            if prev_apply_url != apply_url:
                updated_overrides.append({
                    "id": s["id"],
                    "name": name_text,
                    "state": s.get("state", ""),
                    "applyUrl": apply_url,
                    "matched_rule": "PM-KISAN",
                })
        elif NSP_MATCH_RE.search(combined_text) and s.get("category") in ("education", "scholarship", "skills_employment"):
            apply_url = NSP_APPLY_URL
            if prev_apply_url != apply_url:
                updated_overrides.append({
                    "id": s["id"],
                    "name": name_text,
                    "state": s.get("state", ""),
                    "applyUrl": apply_url,
                    "matched_rule": "NSP",
                })

        # 1. Check existing apply_url field if not matched above
        if not apply_url and raw_apply:
            if is_pdf(raw_apply):
                reason = "pdf_only"
            elif not raw_apply.startswith("https://"):
                reason = "non_https"
            elif is_myscheme(raw_apply):
                reason = "myscheme_only"
            elif is_gov_domain(raw_apply):
                apply_url = raw_apply
                verified_from_field += 1
            else:
                host = (urlparse(raw_apply).hostname or "").lower()
                other_domain_counts[host] += 1
                if len(other_domain_samples[host]) < 2 and raw_apply not in other_domain_samples[host]:
                    other_domain_samples[host].append(raw_apply)
                reason = f"non_gov_domain:{host}"
        elif not apply_url:
            reason = "missing"

        # 2. If not found, scan steps text for a real https:// .gov.in / .nic.in webpage
        if not apply_url and steps_text:
            for found in URL_RE.findall(steps_text):
                cand = clean_url(found)
                if not cand or is_pdf(cand) or is_myscheme(cand):
                    continue
                if cand.startswith("https://") and is_gov_domain(cand):
                    apply_url = cand
                    verified_from_steps += 1
                    reason = ""
                    break

        if apply_url:
            s["applyUrl"] = apply_url
            s["apply_mode"] = "online"
        else:
            s["applyUrl"] = None
            has_offline = bool(OFFLINE_RE.search(steps_text))
            has_online_hint = bool(ONLINE_HINT_RE.search(steps_text))
            if has_offline and not has_online_hint:
                s["apply_mode"] = "offline"
            else:
                s["apply_mode"] = "myscheme"
            missing_apply_url.append({
                "id": s["id"],
                "name": name_text,
                "state": s.get("state", ""),
                "apply_mode": s["apply_mode"],
                "reason": reason,
                "myscheme_url": myscheme_url,
            })

    MASTER_PATH.write_text(json.dumps(schemes, ensure_ascii=False), encoding="utf-8")

    mode_counts = Counter(s["apply_mode"] for s in schemes)
    report = {
        "total_schemes": len(schemes),
        "verified_apply_url_total": verified_from_field + verified_from_steps + sum(1 for s in schemes if s.get("applyUrl") in (NSP_APPLY_URL, PM_KISAN_URL)),
        "nsp_pmkisan_updated_count": len(updated_overrides),
        "nsp_pmkisan_updated": updated_overrides,
        "verified_from_apply_url_field": verified_from_field,
        "verified_from_steps": verified_from_steps,
        "missing_apply_url_total": len(missing_apply_url),
        "apply_mode_counts": dict(mode_counts),
        "other_domains_for_manual_check": [
            {"domain": dom, "count": cnt, "samples": other_domain_samples[dom]}
            for dom, cnt in other_domain_counts.most_common()
        ],
        "schemes_without_apply_url": missing_apply_url,
    }
    REPORT_PATH.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    print("Total:", report["total_schemes"])
    print("NSP / PM-KISAN updated:", len(updated_overrides))
    for item in updated_overrides:
        print(f"  [{item['matched_rule']}] {item['id']} | {item['name']} -> {item['applyUrl']}")
    print("Verified applyUrl (total online):", mode_counts["online"])
    print("Missing applyUrl:", report["missing_apply_url_total"])
    print("Modes:", dict(mode_counts))


if __name__ == "__main__":
    main()
