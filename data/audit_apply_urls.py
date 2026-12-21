"""Audit and populate `applyUrl` for all 4,693 schemes in master_schemes.json.

Strict rules:
- Searches ONLY local scheme data (`steps`, `apply_url`, `description`, `benefits_full`, `source_meta`, `pages`).
- NEVER guesses, constructs, or scrapes any external website.
- Prefers application/registration links (`form`), then official `.gov.in` / `.nic.in` website (`website`).
- Non-`.gov.in`/`.nic.in` domains are placed in a `check_manually` CSV/JSON list.
- Optional `--check-links` flag tests extracted URLs with HTTP HEAD/GET and flags broken ones WITHOUT deleting them.

Outputs:
- `data/schemes/processed/apply_url_audit.csv`
- `data/schemes/processed/apply_url_check_manually.csv`
- Updates `applyUrl` (and `apply_url_type`) inside `master_schemes.json` ONLY with verified local links.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import csv
import json
import re
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
MASTER_PATH = ROOT / "data" / "schemes" / "processed" / "master_schemes.json"
AUDIT_CSV = ROOT / "data" / "schemes" / "processed" / "apply_url_audit.csv"
MANUAL_CSV = ROOT / "data" / "schemes" / "processed" / "apply_url_check_manually.csv"

URL_RE = re.compile(r"https?://[^\s)\]>\"',;]+", re.IGNORECASE)
FORM_HINT_RE = re.compile(
    r"(apply|register|registration|login|sign[-_ ]?up|signup|application|enroll|enrolment|form|otr|submit)",
    re.IGNORECASE,
)
OFFLINE_RE = re.compile(
    r"\b(offline|in[- ]person|visit the (nearest|office|concerned|district|block|taluka|panchayat)|"
    r"submit (the )?(application|form) (to|at) the|hard copy|physically|application form from the office)\b",
    re.IGNORECASE,
)
ONLINE_HINT_RE = re.compile(r"\b(online|portal|website|click on|register|login|e-district)\b", re.IGNORECASE)

NSP_APPLY_URL = "https://scholarships.gov.in/otrapplication/#/registration-page"
PM_KISAN_URL = "https://pmkisan.gov.in"
NSP_MATCH_RE = re.compile(r"\b(scholarships\.gov\.in|national scholarship portal|\bnsp\b)\b", re.IGNORECASE)
PM_KISAN_RE = re.compile(r"\b(pm[- ]?kisan|pradhan mantri kisan samman nidhi|pmkisan\.gov\.in)\b", re.IGNORECASE)


def clean_url(raw: str | None) -> str | None:
    if not raw:
        return None
    u = raw.strip().rstrip(".,;:)")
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


def host_of(url: str) -> str:
    return (urlparse(url).hostname or "").lower().split(":")[0]


def is_gov_domain(url: str) -> bool:
    h = host_of(url)
    return h.endswith(".gov.in") or h == "gov.in" or h.endswith(".nic.in") or h == "nic.in"


def is_myscheme(url: str) -> bool:
    return "myscheme.gov.in" in host_of(url)


def gather_candidate_urls(scheme: dict) -> tuple[list[tuple[str, str]], str]:
    """Collect real URLs from application process (`steps`) and references without inventing anything."""
    candidates: list[tuple[str, str]] = []
    seen: set[str] = set()

    def add(raw: str | None, source: str) -> None:
        u = clean_url(raw)
        if not u or u in seen or is_myscheme(u):
            return
        seen.add(u)
        candidates.append((u, source))

    steps_text = " ".join(
        f"{st.get('title', '')} {st.get('detail', '')}" for st in (scheme.get("steps") or [])
    )
    for found in URL_RE.findall(steps_text):
        add(found, "steps")

    add(scheme.get("apply_url"), "apply_url")
    add(scheme.get("applyUrl"), "existing_applyUrl")

    # Also check text inside description / benefits_full / source_meta
    extra_text = " ".join([
        str(scheme.get("description") or ""),
        str(scheme.get("benefits_full") or ""),
        str((scheme.get("source_meta") or {}).get("eligibility_text") or ""),
    ])
    for found in URL_RE.findall(extra_text):
        add(found, "reference_text")

    return candidates, steps_text


def score_candidate(url: str, source: str) -> tuple[int, int, int]:
    """Higher score = better match: prefer form/registration links, non-PDF, https, steps."""
    pdf_pen = 0 if not is_pdf(url) else -10
    form_bonus = 5 if (FORM_HINT_RE.search(url) and not is_pdf(url)) else 0
    https_bonus = 2 if url.lower().startswith("https://") else 0
    src_bonus = 2 if source in ("existing_applyUrl", "steps") else 1
    return (pdf_pen + form_bonus + https_bonus, src_bonus, 1 if not is_pdf(url) else 0)


def check_url_status(url: str, timeout: float = 8.0) -> str:
    """Test a single URL with HEAD then GET fallback. Never modifies or deletes URLs."""
    headers = {"User-Agent": "Mozilla/5.0 (compatible; JanSahayakLinkAudit/1.0)"}
    for method in ("HEAD", "GET"):
        req = urllib.request.Request(url, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                code = getattr(resp, "status", 200)
                return f"ok ({code})"
        except urllib.error.HTTPError as e:
            if method == "HEAD" and e.code in (403, 405, 400):
                continue
            return f"broken (HTTP {e.code})"
        except urllib.error.URLError as e:
            return f"broken ({type(e.reason).__name__})"
        except Exception as e:
            return f"broken ({type(e).__name__})"
    return "broken (unknown)"


def main() -> None:
    parser = argparse.ArgumentParser(description="Audit official applyUrl links for all schemes.")
    parser.add_argument("--check-links", action="store_true", help="Test extracted URLs over HTTP.")
    parser.add_argument("--max-workers", type=int, default=16, help="Concurrency for link checking.")
    parser.add_argument("--timeout", type=float, default=8.0, help="Per-request timeout in seconds.")
    args = parser.parse_args()

    schemes = json.loads(MASTER_PATH.read_text(encoding="utf-8"))
    audit_rows: list[dict] = []
    manual_rows: list[dict] = []
    unique_urls_to_check: set[str] = set()

    for s in schemes:
        name = s.get("name", "")
        sid = s.get("id", "")
        state = s.get("state", "")
        candidates, steps_text = gather_candidate_urls(s)
        combined = f"{name} {steps_text} {s.get('apply_url') or ''}"

        chosen_url = ""
        link_type = ""
        source_note = ""

        # Known exact direct links provided by user
        if PM_KISAN_RE.search(name) or "pmkisan.gov.in" in combined.lower():
            chosen_url = PM_KISAN_URL
            link_type = "website"
            source_note = "provided_rule_pmkisan"
        elif NSP_MATCH_RE.search(combined) and s.get("category") in ("education", "scholarship", "skills_employment"):
            chosen_url = NSP_APPLY_URL
            link_type = "form"
            source_note = "provided_rule_nsp"
        else:
            gov_cands = [(u, src) for (u, src) in candidates if is_gov_domain(u) and not is_pdf(u)]
            other_cands = [(u, src) for (u, src) in candidates if not is_gov_domain(u) and not is_pdf(u)]

            for u, src in other_cands:
                manual_rows.append({
                    "scheme_id": sid,
                    "scheme_name": name,
                    "state": state,
                    "domain": host_of(u),
                    "url": u,
                    "source": src,
                })

            if gov_cands:
                gov_cands.sort(key=lambda pair: score_candidate(pair[0], pair[1]), reverse=True)
                chosen_url, src = gov_cands[0]
                link_type = "form" if FORM_HINT_RE.search(chosen_url) else "website"
                source_note = src
            else:
                has_offline = bool(OFFLINE_RE.search(steps_text))
                has_online = bool(ONLINE_HINT_RE.search(steps_text))
                if has_offline and not has_online:
                    link_type = "offline"
                    source_note = "offline_steps"
                else:
                    link_type = "MyScheme only"
                    source_note = "pdf_only_or_missing"

        if chosen_url:
            unique_urls_to_check.add(chosen_url)

        s["applyUrl"] = chosen_url or None
        s["apply_url_type"] = link_type
        s["apply_mode"] = (
            "online" if chosen_url else ("offline" if link_type == "offline" else "myscheme")
        )

        audit_rows.append({
            "scheme_id": sid,
            "scheme_name": name,
            "state": state,
            "applyUrl": chosen_url,
            "link_type": link_type,
            "status": "not_checked",
            "source": source_note,
        })

    # Optional live HTTP testing (never deletes URLs)
    if args.check_links and unique_urls_to_check:
        print(f"Testing {len(unique_urls_to_check)} unique URLs (workers={args.max_workers}, timeout={args.timeout}s)...")
        url_status: dict[str, str] = {}
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.max_workers) as pool:
            futs = {pool.submit(check_url_status, u, args.timeout): u for u in unique_urls_to_check}
            for i, fut in enumerate(concurrent.futures.as_completed(futs), 1):
                u = futs[fut]
                url_status[u] = fut.result()
                if i % 200 == 0 or i == len(futs):
                    print(f"  Checked {i}/{len(futs)}")
        for row in audit_rows:
            if row["applyUrl"]:
                row["status"] = url_status.get(row["applyUrl"], "unknown")
            else:
                row["status"] = "no_direct_url"
    else:
        for row in audit_rows:
            if not row["applyUrl"]:
                row["status"] = "no_direct_url"

    # Save CSV reports
    with AUDIT_CSV.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=["scheme_id", "scheme_name", "state", "applyUrl", "link_type", "status", "source"],
        )
        writer.writeheader()
        writer.writerows(audit_rows)

    with MANUAL_CSV.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=["scheme_id", "scheme_name", "state", "domain", "url", "source"],
        )
        writer.writeheader()
        writer.writerows(manual_rows)

    MASTER_PATH.write_text(json.dumps(schemes, ensure_ascii=False), encoding="utf-8")

    counts: dict[str, int] = {}
    for r in audit_rows:
        counts[r["link_type"]] = counts.get(r["link_type"], 0) + 1
    print(f"Total schemes audited: {len(audit_rows)}")
    print("Link type counts:", counts)
    print(f"Check-manually non-gov entries: {len(manual_rows)}")
    print(f"Unique gov URLs extracted: {len(unique_urls_to_check)}")
    print("Saved:", AUDIT_CSV)
    print("Saved:", MANUAL_CSV)
    if args.check_links:
        broken = sum(1 for r in audit_rows if r["status"].startswith("broken"))
        ok = sum(1 for r in audit_rows if r["status"].startswith("ok"))
        print(f"Link check summary: ok={ok}, broken={broken}, no_direct_url={len(audit_rows) - ok - broken}")


if __name__ == "__main__":
    main()
