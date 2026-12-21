from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest

from app.translation import (
    ALL_LANGUAGES,
    SEEDED_BY_DEMO,
    SEEDED_PROVENANCE_NOTE,
    STALE_NOTICE,
    TARGET_LANGUAGES,
    ApiCallLedger,
    OverlayCorruptError,
    approve_candidate,
    atomic_write_json,
    compute_cost_report,
    compute_coverage_report,
    compute_source_hash,
    derive_scheme_status,
    extract_translatable_source,
    load_dataset_records,
    load_language_overlay,
    plan_language_batches,
    promote_approved_records,
    reject_candidate,
    resolve_scheme_language,
    run_translation_pipeline,
    save_language_overlay,
    seed_demo_telugu,
    validate_scheme_translation,
    validate_priority_manifest,
)
from app.translation.priority import PRIORITY_MANIFEST_PATH, build_priority_manifest
from app.translation.translator import MASTER_DATASET_PATH, ClientCallResponse

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_PATH = REPO_ROOT / "data" / "rules" / "demo_schemes.json"


def _sample_scheme(scheme_id: str = "test-pm-kisan") -> dict[str, Any]:
    return {
        "id": scheme_id,
        "name": "Pradhan Mantri Kisan Samman Nidhi (PM-KISAN)",
        "summary": "Income support of ₹6,000 per year in 3 installments of ₹2,000 to farmers.",
        "description": "Income support of ₹6,000 per year in 3 installments of ₹2,000 to farmers.",
        "benefit": "₹6,000 per year via DBT and ₹2,000 every 4 months. Visit https://pmkisan.gov.in.",
        "benefits_full": "₹6,000 per year via DBT and ₹2,000 every 4 months. Visit https://pmkisan.gov.in.",
        "source_meta": {
            "eligibility_text": "All landholding farmer families in 2025 with cultivable land (up to 3 installments)."
        },
        "documents": [
            {"id": "doc-1", "name": "Aadhaar Card"},
            {"id": "doc-2", "name": "Land record"},
        ],
        "steps": [
            {"title": "Step 1", "detail": "Visit https://pmkisan.gov.in portal."},
            {"title": "Step 2", "detail": "Call 155261 or submit Aadhaar."},
        ],
    }


def _valid_te_translation(scheme: dict[str, Any] | None = None) -> dict[str, Any]:
    _ = scheme
    return {
        "name": "Pradhan Mantri Kisan Samman Nidhi (PM-KISAN) (ప్రధానమంత్రి కిసాన్)",
        "summary": "రైతులకు ₹2,000 చొప్పున 3 వాయిదాలలో సంవత్సరానికి ₹6,000 ఆదాయ మద్దతు.",
        "description": "రైతులకు ₹2,000 చొప్పున 3 వాయిదాలలో సంవత్సరానికి ₹6,000 ఆదాయ మద్దతు.",
        "benefit": "DBT ద్వారా సంవత్సరానికి ₹6,000 మరియు ప్రతి 4 నెలలకు ₹2,000. https://pmkisan.gov.in చూడండి.",
        "benefits_full": "DBT ద్వారా సంవత్సరానికి ₹6,000 మరియు ప్రతి 4 నెలలకు ₹2,000. https://pmkisan.gov.in చూడండి.",
        "eligibility_text": "2025 లో సాగు భూమి ఉన్న రైతు కుటుంబాలకు (3 వాయిదాల వరకు) PM-KISAN వర్తిస్తుంది.",
        "documents": {"doc-1": "ఆధార్ కార్డు", "doc-2": "భూమి రికార్డు"},
        "steps": [
            {"title": "Step 1", "detail": "https://pmkisan.gov.in పోర్టల్ సందర్శించండి."},
            {"title": "Step 2", "detail": "155261 కు కాల్ చేయండి లేదా ఆధార్ సమర్పించండి."},
        ],
        "rules": {},
    }


def _valid_hi_translation(scheme: dict[str, Any] | None = None) -> dict[str, Any]:
    _ = scheme
    return {
        "name": "Pradhan Mantri Kisan Samman Nidhi (PM-KISAN) (प्रधानमंत्री किसान)",
        "summary": "किसानों को ₹2,000 की 3 किस्तों में प्रति वर्ष ₹6,000 की आय सहायता।",
        "description": "किसानों को ₹2,000 की 3 किस्तों में प्रति वर्ष ₹6,000 की आय सहायता।",
        "benefit": "DBT के माध्यम से प्रति वर्ष ₹6,000 और हर 4 महीने में ₹2,000। https://pmkisan.gov.in देखें।",
        "benefits_full": "DBT के माध्यम से प्रति वर्ष ₹6,000 और हर 4 महीने में ₹2,000। https://pmkisan.gov.in देखें।",
        "eligibility_text": "2025 में खेती योग्य भूमि वाले किसान परिवारों (3 किस्तों तक) पर PM-KISAN लागू है।",
        "documents": {"doc-1": "आधार कार्ड", "doc-2": "भूमि अभिलेख"},
        "steps": [
            {"title": "Step 1", "detail": "https://pmkisan.gov.in पोर्टल पर जाएं।"},
            {"title": "Step 2", "detail": "155261 पर कॉल करें या आधार जमा करें।"},
        ],
        "rules": {},
    }


class MockTranslationClient:
    """Mock Gemini client returning configurable JSON responses and usage metadata."""

    def __init__(self, responder):
        self.responder = responder
        self.calls: list[dict[str, Any]] = []

    def generate_json(
        self,
        *,
        model_id: str,
        prompt: str,
        lowest_thinking_level: str | None,
        max_output_tokens: int | None = None,
        timeout: float | None = None,
    ) -> ClientCallResponse:
        idx = len(self.calls) + 1
        self.calls.append({
            "call": idx,
            "model_id": model_id,
            "prompt": prompt,
            "lowest_thinking_level": lowest_thinking_level,
            "max_output_tokens": max_output_tokens,
            "timeout": timeout,
        })
        return self.responder(idx, model_id, prompt, lowest_thinking_level)


# 1. Unchanged numbers accepted
def test_1_unchanged_numbers_accepted():
    s = _sample_scheme()
    res = validate_scheme_translation(s, "te", _valid_te_translation(s))
    assert res.valid is True
    assert res.errors == []


# 2. Changed number rejected
def test_2_changed_number_rejected():
    s = _sample_scheme()
    bad = _valid_te_translation(s)
    bad["summary"] = "రైతులకు ₹2,000 చొప్పున 3 వాయిదాలలో సంవత్సరానికి ₹5,000 ఆదాయ మద్దతు."
    res = validate_scheme_translation(s, "te", bad)
    assert res.valid is False
    assert res.status == "needs_review"
    assert any("number multiset mismatch" in e for e in res.errors)


# 3. Dropped repeated number rejected
def test_3_dropped_repeated_number_rejected():
    s = _sample_scheme()
    s["summary"] = "Two equal grants of 50% and 50% support."
    bad = _valid_te_translation(s)
    bad["summary"] = "కేవలం ఒక్క 50% మద్దతు మాత్రమే."
    res = validate_scheme_translation(s, "te", bad)
    assert res.valid is False
    assert any("number multiset mismatch" in e for e in res.errors)


# 4. Changed URL rejected
def test_4_changed_url_rejected():
    s = _sample_scheme()
    bad = _valid_te_translation(s)
    bad["benefit"] = "DBT ద్వారా సంవత్సరానికి ₹6,000 మరియు ప్రతి 4 నెలలకు ₹2,000. https://fake-site.example చూడండి."
    res = validate_scheme_translation(s, "te", bad)
    assert res.valid is False
    assert any("URL/domain mismatch" in e for e in res.errors)


# 5. Changed currency rejected
def test_5_changed_currency_rejected():
    s = _sample_scheme()
    bad = _valid_te_translation(s)
    bad["benefit"] = "DBT ద్వారా సంవత్సరానికి 6,000 మరియు ప్రతి 4 నెలలకు 2,000. https://pmkisan.gov.in చూడండి."
    res = validate_scheme_translation(s, "te", bad)
    assert res.valid is False
    assert any("currency" in e for e in res.errors)


# 6. Native-digit equivalent accepted
def test_6_native_digit_equivalent_accepted():
    s = _sample_scheme()
    good = _valid_te_translation(s)
    # Use Telugu Unicode digits ౬,౦౦౦ (6,000), ౩ (3), ౨,౦౦౦ (2,000)
    good["summary"] = "రైతులకు ₹౨,౦౦౦ చొప్పున ౩ వాయిదాలలో సంవత్సరానికి ₹౬,౦౦౦ ఆదాయ మద్దతు."
    res = validate_scheme_translation(s, "te", good)
    assert res.valid is True, res.errors


# 7. Number-word equivalent accepted
def test_7_number_word_equivalent_accepted():
    s = _sample_scheme()
    s["summary"] = "Support in three installments for farmers."
    good = _valid_te_translation(s)
    good["summary"] = "రైతులకు మూడు వాయిదాలలో సహాయం."
    res = validate_scheme_translation(s, "te", good)
    assert res.valid is True, res.errors


# 8. Missing document ID rejected
def test_8_missing_document_id_rejected():
    s = _sample_scheme()
    bad = _valid_te_translation(s)
    del bad["documents"]["doc-2"]
    res = validate_scheme_translation(s, "te", bad)
    assert res.valid is False
    assert any("missing document IDs" in e for e in res.errors)


# 9. Changed step count rejected
def test_9_changed_step_count_rejected():
    s = _sample_scheme()
    bad = _valid_te_translation(s)
    bad["steps"] = bad["steps"][:1]
    res = validate_scheme_translation(s, "te", bad)
    assert res.valid is False
    assert any("steps: count mismatch" in e for e in res.errors)


# 10. Dynamic batching on the ~12,000-character example
def test_10_dynamic_batching_12k_scheme():
    scheme: dict[str, Any] | None = None
    if MASTER_DATASET_PATH.is_file():
        master = json.loads(MASTER_DATASET_PATH.read_text(encoding="utf-8"))
        scheme = next((r for r in master if r.get("id") == "hf-pm-yasasvipmsobcebcdnts"), None)

    if scheme is None:
        # Synthetic equal-length (~12,144 unique chars) fallback if master file is absent
        scheme = {
            "id": "hf-pm-yasasvipmsobcebcdnts",
            "name": "PM-YASASVI: Post-Matric Scholarship for OBC, EBC and DNT Students",
            "summary": "Scholarship scheme. " * 200,
            "description": "Detailed post-matric guidelines. " * 150,
            "benefit": "Financial scholarship assistance. " * 100,
            "benefits_full": "Comprehensive maintenance allowance and fee support. " * 80,
            "source_meta": {"eligibility_text": "Annual parental income threshold details. " * 50},
            "documents": [{"id": "doc-1", "name": "Income certificate"}],
            "steps": [{"title": "Step 1", "detail": "Apply via NSP portal."}],
        }

    plan = plan_language_batches(scheme, TARGET_LANGUAGES, model_id="gemini-3.1-flash-lite")
    assert plan.unique_source_chars > 11_000
    assert plan.model_output_token_limit == 65536
    assert plan.safe_budget_40pct == int(65536 * 0.40)
    assert plan.effective_safe_budget == int(65536 * 0.40 * 0.90)
    assert len(plan.batches) > 1
    assert sum(len(b) for b in plan.batches) == len(TARGET_LANGUAGES)
    for b_idx, b_tokens in enumerate(plan.batch_estimated_output_tokens):
        assert b_tokens <= plan.effective_safe_budget, f"Batch {b_idx} exceeded effective budget"

    # Also confirm single-language > effective_budget triggers field-group splitting
    huge_scheme = {
        "id": "huge-overflow",
        "name": "Huge Scheme",
        "summary": "A " * 18_000,
        "description": "B " * 18_000,
        "benefit": "C " * 5_000,
        "benefits_full": "D " * 5_000,
        "documents": [{"id": "doc-1", "name": "ID"}],
        "steps": [{"title": "Step 1", "detail": "Details"}],
    }
    huge_plan = plan_language_batches(huge_scheme, ["te", "hi"], model_id="gemini-3.1-flash-lite")
    assert "te" in huge_plan.split_by_field_required
    assert len(huge_plan.split_by_field_required["te"]) >= 2


# 11. Resume from existing overlay
def test_11_resume_from_existing_overlay(tmp_path: Path):
    s = _sample_scheme()
    # Pre-populate 'te' as already translated for current hash
    cur_hash = compute_source_hash(s)
    ov_te = {
        "version": 1,
        "language": "te",
        "schemes": {
            s["id"]: {
                "status": "translated",
                "source_hash": cur_hash,
                "approved_fields": None,
                "pending_candidate": {
                    "fields": _valid_te_translation(s),
                    "source_hash": cur_hash,
                    "model": "gemini-3.1-flash-lite",
                    "validation_status": "translated",
                },
            }
        },
    }
    save_language_overlay(tmp_path, "te", ov_te)

    client = MockTranslationClient(
        lambda idx, m, p, t: ClientCallResponse(
            text=json.dumps({"hi": _valid_hi_translation(s)}),
            usage_metadata={"input_tokens": 100, "output_tokens": 200},
        )
    )
    res = run_translation_pipeline(
        schemes=[s],
        languages=["te", "hi"],
        overlay_dir=tmp_path,
        model_id="gemini-3.1-flash-lite",
        client=client,
    )
    assert len(client.calls) == 1
    # Only 'hi' was requested; 'te' was skipped on resume
    assert '"hi"' in client.calls[0]["prompt"] and '"te"' not in client.calls[0]["prompt"].split("ENGLISH SOURCE:")[0]
    assert res.coverage_report["schemes"][0]["per_language"]["te"] == "translated"
    assert res.coverage_report["schemes"][0]["per_language"]["hi"] == "translated"


# 12. Dry run: no writes, no API calls
def test_12_dry_run_no_writes_no_api_calls(tmp_path: Path):
    s = _sample_scheme()

    def boom(*args, **kwargs):
        raise AssertionError("Gemini client must never be called during --dry-run")

    client = MockTranslationClient(boom)
    res = run_translation_pipeline(
        schemes=[s],
        languages=["te", "hi"],
        overlay_dir=tmp_path,
        model_id="gemini-3.1-flash-lite",
        dry_run=True,
        client=client,
    )
    assert res.dry_run is True
    assert client.calls == []
    assert list(tmp_path.iterdir()) == []
    assert res.cost_report["total_calls"] == 0
    assert res.cost_report["by_model"][0]["estimated_input_tokens"] > 0
    assert res.cost_report["by_model"][0]["measured_input_tokens"] == 0


# 13. Approved fields never overwritten
def test_13_approved_fields_never_overwritten(tmp_path: Path):
    s = _sample_scheme()
    old_hash = compute_source_hash(s)
    approved_snap = _valid_te_translation(s)
    approved_snap["name"] = "APPROVED IMMUTABLE TITLE"

    save_language_overlay(
        tmp_path,
        "te",
        {
            "version": 1,
            "language": "te",
            "schemes": {
                s["id"]: {
                    "status": "verified",
                    "source_hash": old_hash,
                    "approved_fields": {
                        "fields": approved_snap,
                        "approved_source_hash": old_hash,
                        "approved_by": "human_reviewer",
                        "approved_at": "2026-12-19T00:00:00Z",
                    },
                    "pending_candidate": None,
                }
            },
        },
    )

    # Change English source -> approved_source_hash becomes stale, new candidate generated
    s["summary"] = "Updated 2026 summary with ₹7,000 support."
    new_cand = _valid_te_translation(s)
    new_cand["summary"] = "2026 కొత్త ₹7,000 మద్దతు."
    client = MockTranslationClient(
        lambda idx, m, p, t: ClientCallResponse(text=json.dumps({"te": new_cand}))
    )
    run_translation_pipeline(
        schemes=[s],
        languages=["te"],
        overlay_dir=tmp_path,
        model_id="gemini-3.1-flash-lite",
        client=client,
    )
    saved = load_language_overlay(tmp_path, "te")["schemes"][s["id"]]
    assert saved["approved_fields"]["fields"]["name"] == "APPROVED IMMUTABLE TITLE"
    assert saved["approved_fields"]["approved_source_hash"] == old_hash
    assert saved["status"] == "stale"
    assert saved["pending_candidate"]["fields"]["summary"] == "2026 కొత్త ₹7,000 మద్దతు."


# 14. Seeded Telugu never regenerated or overwritten
def test_14_seeded_telugu_never_regenerated_or_overwritten(tmp_path: Path):
    first = seed_demo_telugu(DEMO_PATH, tmp_path)
    assert first["seeded"] == 5 and first["skipped"] == 0

    second = seed_demo_telugu(DEMO_PATH, tmp_path)
    assert second["seeded"] == 0 and second["skipped"] == 5

    te_data = load_language_overlay(tmp_path, "te")["schemes"]
    assert te_data["demo-student"]["approved_fields"]["approved_by"] == SEEDED_BY_DEMO
    assert te_data["demo-student"]["approved_fields"]["reviewer_note"] == SEEDED_PROVENANCE_NOTE
    orig_name_te = te_data["demo-student"]["approved_fields"]["fields"]["name"]

    demo_schemes = json.loads(DEMO_PATH.read_text(encoding="utf-8"))
    client = MockTranslationClient(lambda *a, **k: (_ for _ in ()).throw(AssertionError("Should not call API for seeded te")))
    res = run_translation_pipeline(
        schemes=demo_schemes,
        languages=["te"],
        overlay_dir=tmp_path,
        model_id="gemini-3.1-flash-lite",
        client=client,
    )
    assert client.calls == []
    assert res.schemes_skipped == 5
    after = load_language_overlay(tmp_path, "te")["schemes"]["demo-student"]
    assert after["approved_fields"]["fields"]["name"] == orig_name_te


# 15. Stale approved handling
def test_15_stale_approved_handling():
    s = _sample_scheme()
    old_hash = compute_source_hash(s)
    approved_snap = _valid_te_translation(s)
    approved_snap["name"] = "సమీక్షలో ఉన్న పేరు"
    approved_snap["benefit"] = "పాత ₹1,000 ప్రయోజనం"
    approved_snap["eligibility_text"] = "పాత అర్హత నియమం"

    # Mutate English source
    s["benefit"] = "New ₹8,000 benefit"
    entry = {
        "status": "verified",
        "approved_fields": {
            "fields": approved_snap,
            "approved_source_hash": old_hash,
            "approved_by": "prasanna",
            "approved_at": "2026-12-19T00:00:00Z",
        },
        "pending_candidate": None,
    }
    resolved = resolve_scheme_language(s, "te", entry)
    assert resolved.status == "stale"
    assert resolved.metadata["stale"] is True
    assert resolved.metadata["stale_notice"] == STALE_NOTICE
    # Stale translations are never served.
    assert resolved.fields["name"] == s["name"]
    assert resolved.fields["benefit"] == "New ₹8,000 benefit"
    assert resolved.fields["eligibility_text"] == s["source_meta"]["eligibility_text"]


# 16. Outdated candidate without approved snapshot serves English for ALL fields
def test_16_outdated_candidate_serves_english_for_all_fields():
    s = _sample_scheme()
    old_hash = compute_source_hash(s)
    cand = _valid_te_translation(s)
    s["name"] = "Updated English Name Only"

    entry = {
        "status": "translated",
        "approved_fields": None,
        "pending_candidate": {
            "fields": cand,
            "source_hash": old_hash,
            "validation_status": "translated",
        },
    }
    resolved = resolve_scheme_language(s, "te", entry)
    assert resolved.status == "stale"
    assert resolved.source_kind == "stale_candidate"
    assert resolved.fields["name"] == "Updated English Name Only"
    assert resolved.fields["summary"] == s["summary"]
    assert resolved.fields["documents"]["doc-1"] == "Aadhaar Card"


# 17. Resolution-order correctness
def test_17_resolution_order_correctness():
    s = _sample_scheme()
    cur_hash = compute_source_hash(s)

    # English
    assert resolve_scheme_language(s, "en", None).source_kind == "english"
    # Pending -> English
    assert resolve_scheme_language(s, "hi", None).status == "pending"
    # needs_review -> English
    nr_entry = {
        "status": "needs_review",
        "approved_fields": None,
        "pending_candidate": {"fields": _valid_te_translation(s), "source_hash": cur_hash, "validation_status": "needs_review"},
    }
    assert resolve_scheme_language(s, "te", nr_entry).fields["name"] == s["name"]
    # Valid but unapproved candidate always falls back to English.
    tr_entry = {
        "status": "translated",
        "approved_fields": None,
        "pending_candidate": {"fields": _valid_te_translation(s), "source_hash": cur_hash, "validation_status": "translated"},
    }
    r_tr = resolve_scheme_language(s, "te", tr_entry)
    assert r_tr.status == "needs_review"
    assert r_tr.source_kind == "english"
    assert r_tr.metadata["machine_translated"] is False
    assert r_tr.fields["name"] == s["name"]
    # Approved overlay -> verified, machine_translated=False
    ver_entry = {
        "status": "verified",
        "approved_fields": {"fields": _valid_te_translation(s), "approved_source_hash": cur_hash, "approved_by": "prasanna"},
        "pending_candidate": None,
    }
    r_ver = resolve_scheme_language(s, "te", ver_entry)
    assert r_ver.status == "verified"
    assert r_ver.metadata["machine_translated"] is False


def test_rejected_candidate_is_never_served():
    s = _sample_scheme()
    cur_hash = compute_source_hash(s)
    entry = {
        "status": "needs_review",
        "pending_candidate": {
            "fields": _valid_te_translation(s),
            "source_hash": cur_hash,
            "validation_status": "translated",
            "rejected_by": "reviewer",
        },
    }

    resolved = resolve_scheme_language(s, "te", entry)

    assert resolved.status == "needs_review"
    assert resolved.metadata["rejected"] is True
    assert resolved.fields == extract_translatable_source(s)


def test_inline_step_and_rule_only_translations_without_hash_metadata_fall_back():
    s = _sample_scheme()
    s["name_te"] = "Old translation of the previous English name"
    s["steps"][0]["title_te"] = "మొదటి దశ"
    s["name"] = "Updated English scheme name"
    s["rules"] = [
        {"id": "income", "condition": "Income must be below the limit.", "condition_te": "ఆదాయం పరిమితిలో ఉండాలి."}
    ]

    resolved = resolve_scheme_language(s, "te")

    assert resolved.status == "pending"
    assert resolved.fields["name"] == "Updated English scheme name"
    assert resolved.fields["steps"][0]["title"] == s["steps"][0]["title"]
    assert resolved.fields["steps"][0]["detail"] == s["steps"][0]["detail"]
    assert resolved.fields["rules"]["income"] == "Income must be below the limit."


def test_inline_translation_with_missing_or_invalid_approval_metadata_falls_back():
    s = _sample_scheme()
    s["name_te"] = "పాత లేదా ఆమోదించని పేరు"
    cur_hash = compute_source_hash(s)

    missing_metadata = resolve_scheme_language(s, "te")
    malformed_metadata = resolve_scheme_language(
        s,
        "te",
        {
            "approved_fields": {
                "fields": {"name": s["name_te"]},
                "approved_source_hash": cur_hash,
            }
        },
    )
    stale_metadata = resolve_scheme_language(
        s,
        "te",
        {
            "approved_fields": {
                "fields": {"name": s["name_te"]},
                "approved_source_hash": "old-source-hash",
                "approved_by": "reviewer",
            }
        },
    )

    assert missing_metadata.fields["name"] == s["name"]
    assert malformed_metadata.fields["name"] == s["name"]
    assert stale_metadata.status == "stale"
    assert stale_metadata.fields["name"] == s["name"]


def test_inline_text_is_served_only_through_hash_matched_approval():
    s = _sample_scheme()
    s["name_te"] = "ఆమోదించిన పేరు"
    cur_hash = compute_source_hash(s)

    resolved = resolve_scheme_language(
        s,
        "te",
        {
            "approved_fields": {
                "fields": {"name": s["name_te"]},
                "approved_source_hash": cur_hash,
                "approved_by": "reviewer",
            }
        },
    )

    assert resolved.status == "verified"
    assert resolved.source_kind == "approved_overlay"
    assert resolved.fields["name"] == s["name_te"]


def test_malformed_overlay_entries_fall_back_without_raising(caplog):
    s = _sample_scheme()

    for bad_entry in (
        "bad",
        {"approved_fields": {"fields": {"documents": []}, "approved_source_hash": "hash", "approved_by": "r"}},
        {
            "pending_candidate": {
                "fields": {"steps": [{"title": 123}]},
                "source_hash": compute_source_hash(s),
                "validation_status": "translated",
            }
        },
        {
            "pending_candidate": {
                "fields": _valid_te_translation(s),
                "source_hash": compute_source_hash(s),
                "validation_status": "needs_review",
                "validation_errors": 123,
            }
        },
    ):
        resolved = resolve_scheme_language(s, "hi", bad_entry)
        assert resolved.fields == extract_translatable_source(s)

    assert "Ignoring malformed translation overlay entry" in caplog.text


# 18 & 19. Partial status derivation + per-language & global coverage counts
def test_18_and_19_partial_status_and_coverage_counts(tmp_path: Path):
    assert derive_scheme_status({"te": "verified", "hi": "pending"}) == "partial"
    assert derive_scheme_status({l: "translated" for l in TARGET_LANGUAGES}) == "translated"
    assert derive_scheme_status({l: ("verified" if l == "te" else "translated") for l in TARGET_LANGUAGES}) == "translated"
    assert derive_scheme_status({l: "verified" for l in TARGET_LANGUAGES}) == "verified"
    assert derive_scheme_status({"te": "needs_review", "hi": "verified"}) == "needs_review"
    assert derive_scheme_status({"te": "stale", "hi": "needs_review"}) == "stale"

    s = _sample_scheme()
    cur_hash = compute_source_hash(s)
    save_language_overlay(
        tmp_path,
        "te",
        {
            "version": 1,
            "language": "te",
            "schemes": {
                s["id"]: {
                    "status": "verified",
                    "approved_fields": {"fields": _valid_te_translation(s), "approved_source_hash": cur_hash, "approved_by": "p"},
                    "pending_candidate": None,
                }
            },
        },
    )
    save_language_overlay(
        tmp_path,
        "hi",
        {
            "version": 1,
            "language": "hi",
            "schemes": {
                s["id"]: {
                    "status": "translated",
                    "approved_fields": None,
                    "pending_candidate": {"fields": _valid_te_translation(s), "source_hash": cur_hash, "validation_status": "translated"},
                }
            },
        },
    )
    cov = compute_coverage_report([s], tmp_path, TARGET_LANGUAGES)
    row = cov["schemes"][0]
    assert row["scheme_status"] == "partial"
    assert row["completed_of_12"] == 2
    assert row["counts"]["verified"] == 1
    assert row["counts"]["translated"] == 1
    assert row["counts"]["pending"] == 10
    assert cov["by_language"]["te"]["verified"] == 1
    assert cov["by_language"]["hi"]["translated"] == 1
    assert cov["by_language"]["ta"]["pending"] == 1


# 20. Atomic write crash/failure simulation (including Windows PermissionError retry)
def test_20_atomic_write_retry_and_failure_safety(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    target = tmp_path / "te.json"
    atomic_write_json(target, {"version": 1, "language": "te", "schemes": {"s1": {"status": "ok"}}})

    # Transient PermissionError recovers on retry
    real_replace = os.replace
    attempts = {"n": 0}

    def flaky_replace(src, dst):
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise PermissionError("Simulated Windows lock")
        real_replace(src, dst)

    monkeypatch.setattr("app.translation.overlay.os.replace", flaky_replace)
    atomic_write_json(target, {"version": 1, "language": "te", "schemes": {"s1": {"status": "updated"}}})
    assert attempts["n"] == 2
    assert json.loads(target.read_text(encoding="utf-8"))["schemes"]["s1"]["status"] == "updated"

    # Persistent failure preserves previous valid JSON without partial corruption or stray .tmp
    def always_fail(src, dst):
        raise PermissionError("Locked permanently")

    monkeypatch.setattr("app.translation.overlay.os.replace", always_fail)
    with pytest.raises(PermissionError):
        atomic_write_json(target, {"version": 1, "language": "te", "schemes": {"s1": {"status": "corrupted"}}}, max_replace_retries=2)
    assert json.loads(target.read_text(encoding="utf-8"))["schemes"]["s1"]["status"] == "updated"
    assert not any(p.name.endswith(".tmp") for p in tmp_path.iterdir())

    # Corrupted overlay detection
    bad_file = tmp_path / "hi.json"
    bad_file.write_text("{broken json", encoding="utf-8")
    with pytest.raises(OverlayCorruptError):
        load_language_overlay(tmp_path, "hi")


# 21 & 22. Review approval & rejection + notes & timestamps + atomic write safety
def test_21_and_22_review_approve_reject_notes_and_timestamps(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    s = _sample_scheme()
    cur_hash = compute_source_hash(s)
    cand_fields = _valid_te_translation(s)
    save_language_overlay(
        tmp_path,
        "te",
        {
            "version": 1,
            "language": "te",
            "schemes": {
                s["id"]: {
                    "status": "translated",
                    "source_hash": cur_hash,
                    "approved_fields": None,
                    "pending_candidate": {
                        "fields": cand_fields,
                        "source_hash": cur_hash,
                        "model": "gemini-3.1-flash-lite",
                        "validation_status": "translated",
                    },
                }
            },
        },
    )

    # Rejection keeps approved_fields None and logs note + timestamp
    rej = reject_candidate(
        scheme_id=s["id"],
        lang="te",
        reviewer="prasanna",
        note="Needs cleaner Telugu phrasing",
        overlay_dir=tmp_path,
    )
    assert rej["status"] == "needs_review"
    assert rej["audit_entry"]["note"] == "Needs cleaner Telugu phrasing"
    assert rej["audit_entry"]["at"]

    # A subsequent successful revalidation creates a fresh, approvable candidate.
    refreshed = load_language_overlay(tmp_path, "te")
    refreshed_entry = refreshed["schemes"][s["id"]]
    refreshed_entry["status"] = "translated"
    refreshed_entry["source_hash"] = cur_hash
    refreshed_entry["pending_candidate"] = {
        "fields": cand_fields,
        "source_hash": cur_hash,
        "model": "gemini-3.1-flash-lite",
        "validation_status": "translated",
        "validation_errors": [],
    }
    save_language_overlay(tmp_path, "te", refreshed)

    # If atomic write crashes during approval, disk still holds candidate untouched
    monkeypatch.setattr("app.translation.overlay.os.replace", lambda a, b: (_ for _ in ()).throw(OSError("disk error")))
    with pytest.raises(OSError):
        approve_candidate(scheme=s, lang="te", reviewer="prasanna", note="Should rollback", overlay_dir=tmp_path)
    monkeypatch.undo()
    disk_before = load_language_overlay(tmp_path, "te")["schemes"][s["id"]]
    assert disk_before["approved_fields"] is None
    assert disk_before["pending_candidate"] is not None

    # Successful approval promotes pending_candidate -> approved_fields and clears candidate
    app = approve_candidate(
        scheme=s,
        lang="te",
        reviewer="prasanna",
        note="Verified against PM-KISAN portal",
        overlay_dir=tmp_path,
    )
    assert app["status"] == "verified"
    assert app["approved_fields"]["approved_by"] == "prasanna"
    assert app["approved_fields"]["reviewer_note"] == "Verified against PM-KISAN portal"
    assert app["approved_fields"]["approved_at"]
    assert app["pending_candidate"] is None


def test_approval_rejects_unvalidated_stale_and_invalid_candidates(tmp_path: Path):
    s = _sample_scheme()
    cur_hash = compute_source_hash(s)

    def save_candidate(directory: Path, source_hash: str, status: str, fields: dict[str, Any]) -> None:
        save_language_overlay(
            directory,
            "te",
            {
                "version": 1,
                "language": "te",
                "schemes": {
                    s["id"]: {
                        "status": status,
                        "source_hash": source_hash,
                        "approved_fields": None,
                        "pending_candidate": {
                            "fields": fields,
                            "source_hash": source_hash,
                            "validation_status": status,
                            "validation_errors": [],
                        },
                    }
                },
            },
        )

    needs_review_dir = tmp_path / "needs-review"
    save_candidate(needs_review_dir, cur_hash, "needs_review", _valid_te_translation(s))
    with pytest.raises(ValueError, match="has not passed validation"):
        approve_candidate(scheme=s, lang="te", reviewer="reviewer", overlay_dir=needs_review_dir)

    inconsistent_dir = tmp_path / "inconsistent-review-state"
    save_candidate(inconsistent_dir, cur_hash, "translated", _valid_te_translation(s))
    inconsistent = load_language_overlay(inconsistent_dir, "te")
    inconsistent["schemes"][s["id"]]["status"] = "needs_review"
    save_language_overlay(inconsistent_dir, "te", inconsistent)
    with pytest.raises(ValueError, match="has not passed validation"):
        approve_candidate(scheme=s, lang="te", reviewer="reviewer", overlay_dir=inconsistent_dir)

    stale_dir = tmp_path / "stale"
    old_hash = cur_hash
    s["summary"] = "Updated English source summary."
    save_candidate(stale_dir, old_hash, "translated", _valid_te_translation(s))
    with pytest.raises(ValueError, match="source hash is stale"):
        approve_candidate(scheme=s, lang="te", reviewer="reviewer", overlay_dir=stale_dir)

    invalid_dir = tmp_path / "invalid"
    current_hash = compute_source_hash(s)
    save_candidate(invalid_dir, current_hash, "translated", {"name": "not a complete valid translation"})
    with pytest.raises(ValueError, match="failed current validation"):
        approve_candidate(scheme=s, lang="te", reviewer="reviewer", overlay_dir=invalid_dir)


# 23. Missing-language retry requests ONLY the missing languages
def test_23_missing_language_retry_requests_only_missing(tmp_path: Path):
    s = _sample_scheme()
    tr_te = _valid_te_translation(s)
    tr_hi = _valid_hi_translation(s)

    def responder(call_idx: int, model_id: str, prompt: str, thinking: str | None):
        if call_idx == 1:
            # Deliberately omit 'hi' from response
            return ClientCallResponse(text=json.dumps({"te": tr_te}))
        # Second call MUST request only ['hi'], not 'te'
        header = prompt.split("ENGLISH SOURCE:")[0]
        assert '"hi"' in header and '"te"' not in header
        return ClientCallResponse(text=json.dumps({"hi": tr_hi}))

    client = MockTranslationClient(responder)
    res = run_translation_pipeline(
        schemes=[s],
        languages=["te", "hi"],
        overlay_dir=tmp_path,
        model_id="gemini-3.1-flash-lite",
        client=client,
    )
    assert len(client.calls) == 2
    assert res.coverage_report["schemes"][0]["per_language"]["te"] == "translated"
    assert res.coverage_report["schemes"][0]["per_language"]["hi"] == "translated"


# 24. API cap including 429 retries (non-429 malformed/error is not retried blindly)
def test_24_api_cap_including_retries(tmp_path: Path):
    s = _sample_scheme()

    class Http429Error(RuntimeError):
        status_code = 429

    def fail_429(*a, **k):
        raise Http429Error("429 RESOURCE_EXHAUSTED")

    client = MockTranslationClient(fail_429)
    res = run_translation_pipeline(
        schemes=[s],
        languages=["te"],
        overlay_dir=tmp_path,
        model_id="gemini-3.1-flash-lite",
        max_api_calls=1,
        max_429_retries=2,
        retry_429_backoff_seconds=0.0,
        sleep_fn=lambda _: None,
        client=client,
    )
    assert len(client.calls) == 1
    assert res.stopped_due_to_budget is True
    assert res.cost_report["total_calls"] == 1


# 25. API cap including back-translation
def test_25_api_cap_including_backtranslation(tmp_path: Path):
    s = _sample_scheme()
    tr = _valid_te_translation(s)

    def responder(call_idx: int, *args):
        if call_idx == 1:
            return ClientCallResponse(text=json.dumps({"te": tr}))
        raise AssertionError("Should not exceed max_api_calls=1 for backtranslation")

    client = MockTranslationClient(responder)
    res = run_translation_pipeline(
        schemes=[s],
        languages=["te"],
        overlay_dir=tmp_path,
        model_id="gemini-3.1-flash-lite",
        max_api_calls=1,
        verify_backtranslation=True,
        client=client,
    )
    assert len(client.calls) == 1
    assert res.stopped_due_to_budget is True


# 26. API cap including comparison-model calls
def test_26_api_cap_including_comparison_model_calls():
    ledger = ApiCallLedger(max_api_calls=2)
    r1 = ledger.reserve_call(
        model_id="gemini-3.1-flash-lite",
        purpose="translate",
        scheme_id="demo-student",
        languages=["te"],
        retry_index=0,
        estimated_input_tokens=200,
        estimated_output_tokens=500,
    )
    ledger.record_measurement(r1, {"input_tokens": 180, "output_tokens": 450})
    r2 = ledger.reserve_call(
        model_id="gemini-3.8-flash",
        purpose="comparison",
        scheme_id="demo-student",
        languages=["te"],
        retry_index=0,
        estimated_input_tokens=200,
        estimated_output_tokens=600,
    )
    ledger.record_measurement(r2, {"input_tokens": 180, "output_tokens": 580, "output_token_details": {"reasoning": 120}})

    with pytest.raises(Exception, match="API call cap"):
        ledger.reserve_call(
            model_id="gemini-3.8-flash",
            purpose="comparison",
            scheme_id="demo-farmer",
            languages=["te"],
            retry_index=0,
            estimated_input_tokens=200,
            estimated_output_tokens=600,
        )


# 27. Thinking-token reporting, including unavailable metadata
def test_27_thinking_token_reporting_and_unavailable():
    ledger = ApiCallLedger(max_api_calls=5)
    c1 = ledger.reserve_call(
        model_id="gemini-3.8-flash",
        purpose="comparison",
        scheme_id="s1",
        languages=["te"],
        retry_index=0,
        estimated_input_tokens=100,
        estimated_output_tokens=300,
    )
    ledger.record_measurement(
        c1,
        {"input_tokens": 100, "output_tokens": 400, "output_token_details": {"reasoning": 85}},
    )
    c2 = ledger.reserve_call(
        model_id="gemini-3.1-flash-lite",
        purpose="translate",
        scheme_id="s1",
        languages=["te"],
        retry_index=0,
        estimated_input_tokens=100,
        estimated_output_tokens=300,
    )
    # Missing thinking metadata must be recorded as "unavailable", never invented
    ledger.record_measurement(c2, {"input_tokens": 100, "output_tokens": 250})

    rep = compute_cost_report(ledger)
    assert rep["calls"][0]["measured_thinking_tokens"] == 85
    assert rep["calls"][1]["measured_thinking_tokens"] == "unavailable"


# 28. Standard-price cost reporting
def test_28_standard_price_cost_reporting():
    ledger = ApiCallLedger()
    # Standard rate for gemini-3.8-flash is $1.50/1M in, $7.50/1M out (not intro $0.75/$3.75)
    c1 = ledger.reserve_call(
        model_id="gemini-3.8-flash",
        purpose="comparison",
        scheme_id="s1",
        languages=["te"],
        retry_index=0,
        estimated_input_tokens=500_000,
        estimated_output_tokens=500_000,
    )
    ledger.record_measurement(c1, {"input_tokens": 1_000_000, "output_tokens": 1_000_000})

    # Unknown model marked "unverified"
    c2 = ledger.reserve_call(
        model_id="gemini-unknown-preview",
        purpose="translate",
        scheme_id="s1",
        languages=["te"],
        retry_index=0,
        estimated_input_tokens=1000,
        estimated_output_tokens=1000,
    )
    ledger.record_measurement(c2, {"input_tokens": 1000, "output_tokens": 1000})

    rep = compute_cost_report(ledger)
    assert rep["pricing_basis"] == "standard"
    assert rep["pricing_source_url"] == "https://ai.google.dev/gemini-api/docs/pricing"
    assert rep["date_checked"] == "2026-12-19"

    m38 = next(m for m in rep["by_model"] if m["model_id"] == "gemini-3.8-flash")
    assert m38["measured_cost_usd"]["input"] == 1.5
    assert m38["measured_cost_usd"]["output"] == 7.5
    assert m38["measured_cost_usd"]["total"] == 9.0
    assert m38["estimated_cost_usd"]["input"] == 0.75
    assert m38["estimated_cost_usd"]["output"] == 3.75

    munk = next(m for m in rep["by_model"] if m["model_id"] == "gemini-unknown-preview")
    assert munk["pricing_verified"] is False
    assert munk["measured_cost_usd"]["total"] == "unverified"


# ---------------------------------------------------------------------------
# Stage B2 Mocked Client & Validator Golden Tests (zero live API calls)
# ---------------------------------------------------------------------------


def test_29_gemini_client_thinking_config_max_tokens_and_timeout(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    import langchain_google_genai
    from types import SimpleNamespace
    from app.translation.translator import GeminiTranslationClient

    captured_kwargs: list[dict[str, Any]] = []

    class DummyChat:
        def __init__(self, **kwargs: Any) -> None:
            captured_kwargs.append(kwargs)

        def invoke(self, prompt: str) -> Any:
            return SimpleNamespace(
                content='{"te": {"name": "test"}}',
                usage_metadata={"input_tokens": 10, "output_tokens": 20},
                response_metadata={},
            )

    monkeypatch.setattr(langchain_google_genai, "ChatGoogleGenerativeAI", DummyChat)

    # Default timeout is 180s; thinking_config passes {"thinking_level": ...}
    cli = GeminiTranslationClient(api_key="AIzaFakeTestKeyForMockOnly")
    cli.generate_json(
        model_id="gemini-3.5-flash-lite",
        prompt="hello",
        lowest_thinking_level="minimal",
        max_output_tokens=23592,
    )
    assert captured_kwargs[0]["timeout"] == 180
    assert captured_kwargs[0]["max_output_tokens"] == 23592
    assert captured_kwargs[0]["thinking_config"] == {"thinking_level": "minimal"}
    assert "thinking_level" not in captured_kwargs[0]

    # Configurable timeout overrides default
    cli_custom = GeminiTranslationClient(api_key="AIzaFakeTestKeyForMockOnly", timeout=95)
    cli_custom.generate_json(
        model_id="gemini-3.8-flash",
        prompt="hello",
        lowest_thinking_level="low",
        max_output_tokens=23592,
        timeout=210,
    )
    assert captured_kwargs[1]["timeout"] == 210
    assert captured_kwargs[1]["max_output_tokens"] == 23592
    assert captured_kwargs[1]["thinking_config"] == {"thinking_level": "low"}

    # Pipeline passes max_output_tokens == effective_safe_budget & default timeout == 180
    s = _sample_scheme()
    mock = MockTranslationClient(
        lambda *a, **k: ClientCallResponse(text=json.dumps({"te": _valid_te_translation(s)}))
    )
    res = run_translation_pipeline(
        schemes=[s],
        languages=["te"],
        overlay_dir=tmp_path,
        model_id="gemini-3.5-flash-lite",
        client=mock,
    )
    assert len(mock.calls) == 1
    assert mock.calls[0]["max_output_tokens"] == int(65536 * 0.40 * 0.90)
    assert mock.calls[0]["timeout"] == 180
    assert res.effective_request_params["max_output_tokens"] == int(65536 * 0.40 * 0.90)
    assert res.effective_request_params["timeout_seconds"] == 180
    assert res.effective_request_params["thinking_config"] == {"thinking_level": "minimal"}


def test_30_timeout_splits_batches_recursively_without_identical_retry(tmp_path: Path):
    s = _sample_scheme()

    class DeadlineError(RuntimeError):
        code = 504

    seen_batches: list[list[str]] = []

    def responder(call_idx: int, model_id: str, prompt: str, thinking: str | None):
        # Extract target languages from prompt header
        import re as _re
        header = prompt.split("ENGLISH SOURCE:")[0]
        m = _re.search(r"keyed by exact language code:\s*(\[[^\]]+\])", header)
        assert m is not None, f"Could not parse target languages from prompt header: {header}"
        requested = json.loads(m.group(1))
        seen_batches.append(requested)
        # Fail 12-lang parent AND first 6-lang child with 504 -> must split 12 -> [6, 6], first 6 -> [3, 3]
        if len(requested) == 12:
            raise DeadlineError("504 DEADLINE_EXCEEDED")
        if len(requested) == 6 and requested[0] == "te":
            raise TimeoutError("Request timed out")
        # Succeed for 3-lang and second 6-lang child
        out = {}
        for l in requested:
            out[l] = _valid_te_translation(s) if l == "te" else _valid_hi_translation(s)
        return ClientCallResponse(
            text=json.dumps(out),
            usage_metadata={"input_tokens": 100, "output_tokens": 200},
        )

    client = MockTranslationClient(responder)
    res = run_translation_pipeline(
        schemes=[s],
        languages=list(TARGET_LANGUAGES),
        overlay_dir=tmp_path,
        model_id="gemini-3.8-flash",
        max_api_calls=10,
        client=client,
    )
    # Call 1: 12 langs (504) -> split [6, 6]
    # Call 2: 6 langs [te..bn] (timeout) -> split [3, 3]
    # Call 3: 3 langs [te, hi, ta] (ok)
    # Call 4: 3 langs [kn, ml, bn] (ok)
    # Call 5: 6 langs [mr..as] (ok)
    assert [len(b) for b in seen_batches] == [12, 6, 3, 3, 6]
    assert seen_batches.count(list(TARGET_LANGUAGES)) == 1  # never resent identical 12-lang request
    assert res.cost_report["total_calls"] == 5
    calls = res.cost_report["calls"]
    assert calls[0]["status"] == "error" and calls[0]["http_status"] == 504 and calls[0]["split_triggered"] is True
    assert calls[1]["parent_call_number"] == 1 and calls[1]["batch_role"] == "child" and calls[1]["split_triggered"] is True
    assert calls[2]["parent_call_number"] == 2 and calls[2]["batch_role"] == "child" and calls[2]["status"] == "ok"
    # Verify max_output_tokens & default timeout 180 passed on every request
    for c in client.calls:
        assert c["max_output_tokens"] == int(65536 * 0.40 * 0.90)
        assert c["timeout"] == 180


def test_31_budget_stops_unaffordable_split_and_reports_unfinished(tmp_path: Path):
    s = _sample_scheme()

    def always_timeout(*a, **k):
        raise TimeoutError("504 DEADLINE_EXCEEDED")

    client = MockTranslationClient(always_timeout)
    # Budget=2: Call 1 uses 1 call (12 langs) and times out. Remaining=1 < 2 children needed for split -> STOP!
    res = run_translation_pipeline(
        schemes=[s],
        languages=list(TARGET_LANGUAGES),
        overlay_dir=tmp_path,
        model_id="gemini-3.8-flash",
        max_api_calls=2,
        client=client,
    )
    assert len(client.calls) == 1
    assert res.cost_report["total_calls"] == 1
    assert res.stopped_due_to_budget is True
    assert set(res.unfinished_languages[s["id"]]) == set(TARGET_LANGUAGES)


def test_32_http_429_single_delayed_retry_and_no_blind_retry_on_400(tmp_path: Path):
    s = _sample_scheme()
    sleeps: list[float] = []

    class Http429Error(RuntimeError):
        status_code = 429

    class Http400Error(RuntimeError):
        status_code = 400

    # 1. Single delayed retry succeeds on 2nd call
    def succeed_on_retry(call_idx: int, *a):
        if call_idx == 1:
            raise Http429Error("429 RESOURCE_EXHAUSTED")
        return ClientCallResponse(text=json.dumps({"te": _valid_te_translation(s)}))

    res_ok = run_translation_pipeline(
        schemes=[s],
        languages=["te"],
        overlay_dir=tmp_path / "ok",
        model_id="gemini-3.5-flash-lite",
        retry_429_backoff_seconds=2.5,
        max_429_retries=1,
        sleep_fn=sleeps.append,
        client=MockTranslationClient(succeed_on_retry),
    )
    assert sleeps == [2.5]
    assert res_ok.cost_report["total_calls"] == 2
    assert res_ok.cost_report["calls"][1]["retried"] is True

    # 2. If retry also gets 429, stop at 2 calls total (at most 1 retry)
    sleeps2: list[float] = []
    client_fail = MockTranslationClient(lambda *a: (_ for _ in ()).throw(Http429Error("429")))
    res_fail = run_translation_pipeline(
        schemes=[s],
        languages=["te"],
        overlay_dir=tmp_path / "fail429",
        model_id="gemini-3.5-flash-lite",
        retry_429_backoff_seconds=1.5,
        max_429_retries=1,
        sleep_fn=sleeps2.append,
        client=client_fail,
    )
    assert sleeps2 == [1.5]
    assert len(client_fail.calls) == 2
    assert res_fail.unfinished_languages[s["id"]] == ["te"]

    # 3. Other errors (HTTP 400 / malformed JSON) are NOT retried blindly
    client_400 = MockTranslationClient(lambda *a: (_ for _ in ()).throw(Http400Error("400 Bad Request")))
    res_400 = run_translation_pipeline(
        schemes=[s],
        languages=["te"],
        overlay_dir=tmp_path / "fail400",
        model_id="gemini-3.5-flash-lite",
        client=client_400,
    )
    assert len(client_400.calls) == 1
    assert res_400.unfinished_languages[s["id"]] == ["te"]


def test_33_reasoning_tokens_unavailable_never_zero_and_errors_hide_keys(tmp_path: Path):
    s = _sample_scheme()
    ledger = ApiCallLedger(max_api_calls=5)
    r = ledger.reserve_call(
        model_id="gemini-3.5-flash-lite",
        purpose="translate",
        scheme_id="s1",
        languages=["te"],
        retry_index=0,
        estimated_input_tokens=100,
        estimated_output_tokens=200,
    )
    ledger.record_measurement(r, {"input_tokens": 90, "output_tokens": 180})
    rep = compute_cost_report(ledger)
    assert rep["calls"][0]["measured_thinking_tokens"] == "unavailable"
    assert rep["by_model"][0]["measured_thinking_tokens"] == "unavailable"

    # Simulated API error containing key substring must be redacted cleanly
    def leak_error(*a, **k):
        raise RuntimeError("HTTP 500 x-goog-api-key=AIzaSuperSecretLeaked999 failed")

    res = run_translation_pipeline(
        schemes=[s],
        languages=["te"],
        overlay_dir=tmp_path,
        model_id="gemini-3.5-flash-lite",
        client=MockTranslationClient(leak_error),
    )
    dumped = json.dumps(res.cost_report) + json.dumps(res.failed_requests)
    assert "AIzaSuperSecretLeaked999" not in dumped


def test_34_mixed_script_rejects_stage_b_devanagari_in_telugu_and_unauthorized_latin():
    s = {
        "id": "hf-pm-kisan",
        "name": "Pradhan Mantri Kisan Samman Nidhi (PM-KISAN)",
        "summary": "With a view to provide income support to all landholding farmers' families, Central Sector Scheme PM-KISAN.",
        "description": "",
        "benefit": "Financial assistance of ₹6,000 per year.",
        "benefits_full": "",
        "source_meta": {"eligibility_text": "All landholding farmers' families are eligible."},
        "documents": [{"id": "doc-1", "name": "Aadhaar Card."}],
        "steps": [
            {"title": "Step 1", "detail": 'Click "New Farmer Registration" on https://pmkisan.gov.in.'},
        ],
    }

    # Exact Stage B Telugu excerpt with Devanagari leakage: 'సాగుयोग्यమైన'
    leaked = {
        "name": "ప్రధాన మంత్రి కిసాన్ సమ్మాన్ నిధి (PM-KISAN)",
        "summary": "దేశంలోని సాగుयोग्यమైన భూమి ఉన్న రైతు కుటుంబాలకు PM-KISAN ఆదాయ మద్దతు.",
        "benefit": "సంవత్సరానికి ₹6,000 ఆర్థిక సహాయం.",
        "eligibility_text": "తమ పేరిట భూమి ఉన్న రైతు కుటుంబాలు అర్హులు.",
        "documents": {"doc-1": "ఆధార్ కార్డ్."},
        "steps": [{"title": "Step 1", "detail": 'https://pmkisan.gov.in లో "New Farmer Registration" క్లిక్ చేయండి.'}],
    }
    res_leak = validate_scheme_translation(s, "te", leaked)
    assert res_leak.valid is False
    assert res_leak.status == "needs_review"
    assert any("foreign script leakage detected (Devanagari" in e for e in res_leak.errors)

    # Clean Telugu with permitted quoted button label, URL, Step 1, and PM-KISAN acronym passes
    clean = dict(leaked)
    clean["summary"] = "దేశంలోని సాగుయోగ్యమైన భూమి ఉన్న రైతు కుటుంబాలకు PM-KISAN ఆదాయ మద్దతు."
    res_clean = validate_scheme_translation(s, "te", clean)
    assert res_clean.valid is True, res_clean.errors

    # Unauthorized ordinary English word inside Telugu running text fails
    latin_leak = dict(clean)
    latin_leak["eligibility_text"] = "తమ పేరిట farmer భూమి ఉన్న కుటుంబాలు అర్హులు."
    res_latin = validate_scheme_translation(s, "te", latin_leak)
    assert res_latin.valid is False
    assert any("unauthorized Latin text" in e for e in res_latin.errors)


def test_35_word_derived_one_ignored_on_both_sides_but_digit_1_strict():
    demo = json.loads(DEMO_PATH.read_text(encoding="utf-8"))
    farmer = next(r for r in demo if r["id"] == "demo-farmer")

    # Stage B golden Telugu 'ఒక రైతు' for English 'Applicant is a farmer' must be ACCEPTED
    tr_ok = {
        "name": "డెమో రైతు పెట్టుబడి సహాయం (DEMO Farmer Input Assistance)",
        "summary": "రైతులకు నమూనా కాలానుగుణ మద్దతు.",
        "benefit": "నమూనా పెట్టుబడి వ్యయ మద్దతు.",
        "documents": {
            "identity": "గుర్తింపు రుజువు",
            "land": "భూమి యాజమాన్య రికార్డు",
            "residence": "నివాస ధ్రువీకరణ పత్రం",
            "bank": "బ్యాంకు పాస్‌బుక్ (మొదటి పేజీ)",
        },
        "steps": [
            {"title": "అర్హతను తనిఖీ చేయండి", "detail": "అధికారిక మార్గదర్శకాలలోని ప్రతి షరతును నిర్ధారించండి."},
            {"title": "పత్రాలను సేకరించండి", "detail": "జాబితాలోని ప్రతి పత్రం యొక్క స్పష్టమైన కాపీలను ఉంచుకోండి."},
            {"title": "దరఖాస్తును సమర్పించండి", "detail": "అసలు పథకం యొక్క అధికారిక పోర్టల్ లేదా సేవా కేంద్రాన్ని ఉపయోగించండి."},
            {"title": "రశీదును భద్రపరుచుకోండి", "detail": "తదుపరి విచారణ కోసం రసీదు సంఖ్యను నమోదు చేసుకోండి."},
        ],
        "rules": {
            "demo-farmer-r1": "దరఖాస్తుదారు ఒక రైతు అయి ఉండాలి",
            "demo-farmer-r2": "వయస్సు 18 సంవత్సరాలు లేదా అంతకంటే ఎక్కువ",
            "demo-farmer-r9": "ఆంధ్రప్రదేశ్ నివాసి అయి ఉండాలి",
        },
    }
    res_ok = validate_scheme_translation(farmer, "te", tr_ok)
    assert res_ok.valid is True, res_ok.errors

    # Literal digit '1' in English MUST NOT be dropped or replaced by word 'ఒక'
    s_num = _sample_scheme()
    s_num["summary"] = "Support in 1 installment of ₹6,000 for 3 years."
    tr_drop_digit_1 = _valid_te_translation(s_num)
    tr_drop_digit_1["summary"] = "3 సంవత్సరాలకు ₹6,000 ఒక వాయిదాలో మద్దతు."
    res_drop = validate_scheme_translation(s_num, "te", tr_drop_digit_1)
    assert res_drop.valid is False
    assert any("number multiset mismatch" in e for e in res_drop.errors)

    # Literal digit '1' added in Telugu when English only had 'a' MUST be rejected
    tr_bad_digit = json.loads(json.dumps(tr_ok))
    tr_bad_digit["rules"]["demo-farmer-r1"] = "దరఖాస్తుదారు 1 రైతు అయి ఉండాలి"
    res_added_digit = validate_scheme_translation(farmer, "te", tr_bad_digit)
    assert res_added_digit.valid is False

    # Hindi 'एक', Punjabi 'ਇੱਕ', Urdu 'ایک' for 'Applicant is a farmer' also accepted
    from app.translation.validator import _compare_pair
    for l_code, phrase in [
        ("hi", "आवेदक एक किसान होना चाहिए"),
        ("pa", "ਬਿਨੈਕਾਰ ਇੱਕ ਕਿਸਾਨ ਹੋਣਾ ਚਾਹੀਦਾ ਹੈ"),
        ("ur", "درخواست گزار ایک کسان ہونا چاہیے"),
    ]:
        errs_l: list[str] = []
        _compare_pair("rules[demo-farmer-r1]", "Applicant is a farmer", phrase, errs_l, [], lang=l_code)
        assert errs_l == [], f"Failed for {l_code}: {errs_l}"


def test_36_assamese_four_and_all_12_language_number_words():
    s = _sample_scheme()
    s["summary"] = "₹6,000 in 3 installments of ₹2,000 every four months."
    s["description"] = s["summary"]
    s["benefit"] = "Six months validity and ten benefits."
    s["benefits_full"] = "Six months validity and ten benefits."
    tr_as = {
        "name": "Pradhan Mantri Kisan Samman Nidhi (PM-KISAN)",
        "summary": "প্ৰতি চাৰি মাহত ₹2,000/- কৈ 3 টা সমান কিস্তিত ₹6,000/-।",
        "description": "প্ৰতি চাৰি মাহত ₹2,000/- কৈ 3 টা সমান কিস্তিত ₹6,000/-।",
        "benefit": "ছয় মাহৰ বৈধতা আৰু দহটা সুবিধা।",
        "benefits_full": "ছয় মাহৰ বৈধতা আৰু দহটা সুবিধা।",
        "eligibility_text": "2025 চনত 3 বাৰ PM-KISAN লাভ।",
        "documents": {"doc-1": "আধাৰ কাৰ্ড", "doc-2": "মাটিৰ নথি"},
        "steps": [
            {"title": "Step 1", "detail": "https://pmkisan.gov.in চাব।"},
            {"title": "Step 2", "detail": "155261 নম্বৰত কল কৰক।"},
        ],
    }
    tr_as["benefit"] = "ছয় মাহৰ বৈধতা আৰু দহ সুবিধা।"
    tr_as["benefits_full"] = "ছয় মাহৰ বৈধতা আৰু দহ সুবিধা।"
    res_as = validate_scheme_translation(s, "as", tr_as)
    assert res_as.valid is True, res_as.errors

    from app.translation.validator import extract_number_multiset
    for word, expected in [("চাৰি", "4"), ("তিনি", "3"), ("আঠ", "8"), ("দহ", "10"), ("ஆறு", "6"), ("ಏಳು", "7"), ("എട്ട്", "8"), ("नऊ", "9"), ("દસ", "10"), ("ਛੇ", "6"), ("ନଅ", "9"), ("آٹھ", "8"), ("সাত", "7")]:
        assert extract_number_multiset(word) == {expected: 1}, f"Failed for {word}"


def test_37_localized_rupee_markers_and_changed_amount_detection():
    s = _sample_scheme()
    s["summary"] = "Annual income up to Rs 2,50,000."
    s["description"] = "Annual income up to Rs 2,50,000."
    samples = [
        ("te", "వార్షిక ఆదాయం రూ. 2,50,000 వరకు."),
        ("hi", "वार्षिक आय रु. 2,50,000 तक।"),
        ("ta", "ஆண்டு வருமானம் ரூ 2,50,000 வரை."),
        ("kn", "ವಾರ್ಷಿಕ ಆದಾಯ ರೂ 2,50,000 ವರೆಗೆ."),
        ("ml", "വാർഷിക വരുമാനം രൂ 2,50,000 വരെ."),
        ("bn", "বার্ষিক আয় ২,৫০,০০০ টাকা পর্যন্ত।"),
        ("pa", "ਸਾਲਾਨਾ ਆਮਦਨ ਰੁ. 2,50,000 ਤੱਕ।"),
        ("or", "ବାର୍ଷିକ ଆୟ ୨,୫୦,୦୦୦ ଟଙ୍କା ପର୍ଯ୍ୟନ୍ତ।"),
        ("ur", "سالانہ آمدنی 2,50,000 روپے تک۔"),
    ]
    from app.translation.validator import _compare_pair
    for lang, text in samples:
        errs: list[str] = []
        warns: list[str] = []
        _compare_pair("summary", s["summary"], text, errs, warns, lang=lang, scheme_name=s["name"])
        assert errs == [], f"{lang} localized rupee marker failed: {errs}"

    # Valid localized marker with changed amount MUST fail
    errs_bad: list[str] = []
    _compare_pair("summary", s["summary"], "ਸਾਲਾਨਾ ਆਮਦਨ ਰੁ. 2,40,000 ਤੱਕ।", errs_bad, [], lang="pa")
    assert any("number multiset mismatch" in e for e in errs_bad)


def test_38_acronym_indic_suffixes_positive_and_negative():
    from app.translation.validator import _compare_pair
    src_step = "Enter the received OTP to authenticate your Aadhaar with UIDAI."

    # Stage B Telugu suffix attachment passes
    errs_ok: list[str] = []
    _compare_pair(
        "steps[3].detail",
        src_step,
        "UIDAIతో మీ ఆధార్‌ని ప్రమాణీకరించడానికి అందిన OTPని నమోదు చేయండి.",
        errs_ok,
        [],
        lang="te",
    )
    assert errs_ok == [], errs_ok

    # Arbitrary Latin word containing acronym must fail BOTH acronym check and mixed-script check
    errs_bad: list[str] = []
    _compare_pair(
        "steps[3].detail",
        src_step,
        "myUIDAIword తో foobarOTP నమోదు చేయండి.",
        errs_bad,
        [],
        lang="te",
    )
    assert len(errs_bad) >= 2


def test_39_stage_b_marathi_invented_5_and_yasasvi_repeated_1_regression():
    from app.translation.validator import _compare_pair, extract_number_multiset

    # Stage B Marathi invented '5' on 'Keep the receipt' remains rejected
    errs_mr: list[str] = []
    _compare_pair("steps[3].title", "Keep the receipt", "पावती 5 जतन करा", errs_mr, [], lang="mr")
    assert any("number multiset mismatch" in e for e in errs_mr)

    # Golden excerpt from hf-pm-yasasvipmsobcebcdnts['benefits_full']
    golden_bf = (
        "**Total (in ₹)**1Group 1: Degree and Post Graduate level professional courses10,000/-10,000/-20,000/-"
        "2Group 2: Certificate8,000/-5,000/-13,000/-"
        "3Group 3: Graduate courses6,000/-2,000/-8,000/-"
        "4Group 4: courses5,000/-05,000/-**Note 01:** DBT only."
    )
    counts = extract_number_multiset(golden_bf, include_words=False)
    assert counts["1"] == 3  # 1Group + Group 1 + Note 01
    assert counts["10000"] == 2
    assert counts["8000"] == 2
    assert counts["6000"] == 1
    assert counts["5000"] == 3
    assert "0" not in counts  # no spurious '0' from ',000' slices

    # Dropping the repeated '1' in '**1Group' MUST be detected
    mutated_bf = golden_bf.replace("**1Group", "**Group", 1)
    errs_mut: list[str] = []
    _compare_pair("benefits_full", golden_bf, mutated_bf, errs_mut, [], lang="en")
    assert any("number multiset mismatch" in e for e in errs_mut)


# ---------------------------------------------------------------------------
# Stage B3 Offline Regression Tests (zero live API calls)
# ---------------------------------------------------------------------------


def test_40_hyphenated_acronym_suffixes_and_combining_mark_leakage():
    from app.translation.validator import check_mixed_script

    src_otp = "Enter the received OTP to authenticate your Aadhaar with UIDAI."
    src_csc = "[Online - via CSC]"
    src_vle = "The VLE will fill in land details."

    # Positive Stage B2 real hyphenated suffixes in ta, bn, as
    assert check_mixed_script("steps[3].detail", src_otp, "UIDAI உடன் உங்கள் ஆதாரைச் சரிபார்க்க பெறப்பட்ட OTP-ஐ உள்ளிடவும்.", "ta") == []
    assert check_mixed_script("steps[3].detail", src_otp, "UIDAI-এর মাধ্যমে আপনার আধার প্রমাণীকরণের জন্য প্রাপ্ত OTP লিখুন।", "bn") == []
    assert check_mixed_script("steps[7].detail", src_csc, "[অনলাইন - CSC-এর মাধ্যমে]", "bn") == []
    assert check_mixed_script("steps[10].detail", src_vle, "VLE-য়ে ভূমিৰ বিৱৰণ পূৰণ কৰিব।", "as") == []

    # Invalid compound/ordinary Latin words still rejected
    assert check_mixed_script("steps[3].detail", src_otp, "foo-OTP உள்ளிடவும்.", "ta") != []
    assert check_mixed_script("steps[3].detail", src_otp, "రశీదు (acknowledgement number) నమోదు చేయండి.", "te") != []

    # Combining-mark leakage (standalone Devanagari matra/virama U+094B / U+094D in Telugu) caught
    assert check_mixed_script("summary", "Support", "మద్దతు\u094b కోసం", "te") != []
    # Real Stage B2 cross-script examples
    assert check_mixed_script("summary", "Cultivable land", "దేశంలోని సాగుयोग्य భూమి", "te") != []
    assert check_mixed_script("summary", "Cultivable land", "ખેતીલાयक જમીન", "gu") != []
    assert check_mixed_script("steps[4].detail", "Required information", "आवश्यक ସୂଚନା", "or") != []


def test_41_step_title_preservation_and_descriptive_anti_replacement():
    demo = json.loads(DEMO_PATH.read_text(encoding="utf-8"))
    farmer = next(r for r in demo if r["id"] == "demo-farmer")

    # Stage B2 Run A failure: replacing descriptive step titles with 'Step 1'..'Step 4' MUST be rejected
    bad_titles = {
        "name": "డెమో రైతు పెట్టుబడి సహాయం (DEMO Farmer Input Assistance)",
        "summary": "రైతులకు నమూనా కాలానుగుణ మద్దతు.",
        "benefit": "నమూనా పెట్టుబడి వ్యయ మద్దతు.",
        "documents": {
            "identity": "గుర్తింపు రుజువు",
            "land": "భూమి యాజమాన్య రికార్డు",
            "residence": "నివాస ధ్రువీకరణ పత్రం",
            "bank": "బ్యాంకు పాస్‌బుక్ (మొదటి పేజీ)",
        },
        "steps": [
            {"title": "Step 1", "detail": "అధికారిక మార్గదర్శకాలలోని ప్రతి షరతును నిర్ధారించండి."},
            {"title": "Step 2", "detail": "జాబితాలోని ప్రతి పత్రం యొక్క స్పష్టమైన కాపీలను ఉంచుకోండి."},
            {"title": "Step 3", "detail": "అసలు పథకం యొక్క అధికారిక పోర్టల్ లేదా సేవా కేంద్రాన్ని ఉపయోగించండి."},
            {"title": "Step 4", "detail": "తదుపరి విచారణ కోసం రసీదు సంఖ్యను నమోదు చేసుకోండి."},
        ],
        "rules": {
            "demo-farmer-r1": "దరఖాస్తుదారు రైతు",
            "demo-farmer-r2": "వయస్సు 18 లేదా అంతకంటే ఎక్కువ",
            "demo-farmer-r9": "ఆంధ్రప్రదేశ్ నివాసి",
        },
    }
    res_bad = validate_scheme_translation(farmer, "te", bad_titles)
    assert res_bad.valid is False
    assert any("descriptive step title replaced with generic" in e for e in res_bad.errors)

    # Literal 'Step 1' in source changed to 'Step 2' or translated must also fail
    s_lit = _sample_scheme()
    tr_lit = _valid_te_translation(s_lit)
    assert validate_scheme_translation(s_lit, "te", tr_lit).valid is True
    tr_lit_wrong = json.loads(json.dumps(tr_lit))
    tr_lit_wrong["steps"][0]["title"] = "దశ 1"
    res_lit = validate_scheme_translation(s_lit, "te", tr_lit_wrong)
    assert res_lit.valid is False
    assert any("expected exact step title 'Step 1'" in e for e in res_lit.errors)


def test_42_false_negation_and_direction_warnings_eliminated():
    from app.translation.validator import _compare_pair, compare_backtranslation

    # 1. 'Khasra No.' / 'Kahta No.' must NOT trigger negation warning
    errs_no: list[str] = []
    warns_no: list[str] = []
    _compare_pair(
        "steps[10].detail",
        "The VLE will fill in the Land details like Survey/ Kahta No., Khasra No., and area of land.",
        "భూమి పత్రాలలో పేర్కొన్న సర్వే/ ఖాతా నెం., ఖస్రా నెం., మరియు భూమి విస్తీర్ణం వివరాలను VLE పూరిస్తారు.",
        errs_no,
        warns_no,
        lang="te",
    )
    assert errs_no == [], errs_no
    assert not any("negation" in w for w in warns_no), warns_no
    bt_no = compare_backtranslation("Survey/ Kahta No., Khasra No.", "Survey/ Khata No., Khasra No.", "steps[10].detail")
    assert bt_no.errors == []

    # 2. Telugu 'తప్పనిసరి' (mandatory) must NOT trigger negation warning
    errs_mand: list[str] = []
    warns_mand: list[str] = []
    _compare_pair(
        "steps[4].detail",
        "Fill in the required information and upload the mandatory documents.",
        "అవసరమైన సమాచారాన్ని పూరించండి మరియు తప్పనిసరి పత్రాలను అప్‌లోడ్ చేయండి.",
        errs_mand,
        warns_mand,
        lang="te",
    )
    assert errs_mand == []
    assert not any("negation" in w for w in warns_mand), warns_mand

    # Real negation flip is still flagged
    warns_real: list[str] = []
    _compare_pair("eligibility_text", "Applicants are not eligible.", "దరఖాస్తుదారులు అర్హులు.", [], warns_real, lang="te")
    assert any("negation" in w for w in warns_real)

    # 3. Ordinary 'under' in 'under the scheme' no longer emits threshold warning; numeric 'under Rs 2,50,000' still warns
    warns_ord: list[str] = []
    _compare_pair(
        "eligibility_text",
        "All landholding farmers' families are eligible to get benefit under the scheme.",
        "భూమి ఉన్న రైతు కుటుంబాలన్నీ ఈ పథకం కింద ప్రయోజనం పొందేందుకు అర్హులు.",
        [],
        warns_ord,
        lang="te",
    )
    assert not any("threshold direction" in w for w in warns_ord), warns_ord

    warns_thresh: list[str] = []
    _compare_pair(
        "eligibility_text",
        "Income under Rs 2,50,000 per year.",
        "సంవత్సరానికి ఆదాయం రూ. 2,50,000 లోపు.",
        [],
        warns_thresh,
        lang="te",
    )
    assert any("threshold direction" in w for w in warns_thresh)


def test_43_structured_field_completeness_and_extra_keys():
    s = _sample_scheme()
    tr = _valid_te_translation(s)
    tr["unexpected_extra"] = "noise"
    res = validate_scheme_translation(s, "te", tr)
    assert res.valid is False
    assert any("unexpected translated keys" in e for e in res.errors)

    # Scheme with rules rejects non-dict or unexpected rule IDs
    demo = json.loads(DEMO_PATH.read_text(encoding="utf-8"))
    farmer = next(r for r in demo if r["id"] == "demo-farmer")
    bad_rules = {
        "name": "డెమో రైతు",
        "summary": "రైతులకు మద్దతు.",
        "benefit": "పెట్టుబడి మద్దతు.",
        "documents": {"identity": "రుజువు", "land": "భూమి", "residence": "నివాసం", "bank": "బ్యాంక్"},
        "steps": [
            {"title": "తనిఖీ", "detail": "షరతు చూడండి."},
            {"title": "సేకరణ", "detail": "పత్రాలు ఉంచండి."},
            {"title": "సమర్పణ", "detail": "పోర్టల్ ఉపయోగించండి."},
            {"title": "రసీదు", "detail": "నంబర్ రాసుకోండి."},
        ],
        "rules": {"demo-farmer-r1": "రైతు", "demo-farmer-r2": "18 లేదా ఎక్కువ", "demo-farmer-r9": "ఆంధ్రప్రదేశ్", "extra-rule": "x"},
    }
    res_r = validate_scheme_translation(farmer, "te", bad_rules)
    assert res_r.valid is False
    assert any("unexpected rule IDs" in e for e in res_r.errors)


def test_44_bounded_503_retry_and_disable_flag(tmp_path: Path):
    s = _sample_scheme()
    sleeps: list[float] = []

    class Http503Error(RuntimeError):
        code = 503

    # 1. Default max_503_retries=1 performs 1 delayed retry and succeeds
    def ok_on_503_retry(call_idx: int, *a):
        if call_idx == 1:
            raise Http503Error("503 UNAVAILABLE")
        return ClientCallResponse(text=json.dumps({"te": _valid_te_translation(s)}))

    res_ok = run_translation_pipeline(
        schemes=[s],
        languages=["te"],
        overlay_dir=tmp_path / "ok503",
        model_id="gemini-3.8-flash",
        retry_503_backoff_seconds=3.5,
        max_503_retries=1,
        sleep_fn=sleeps.append,
        client=MockTranslationClient(ok_on_503_retry),
    )
    assert sleeps == [3.5]
    assert res_ok.cost_report["total_calls"] == 2
    assert res_ok.cost_report["calls"][1]["purpose"] == "retry_503"
    assert res_ok.cost_report["calls"][1]["retried"] is True

    # 2. Persistent 503 stops after 1 retry (no uncontrolled loop) and respects --max-api-calls
    client_503 = MockTranslationClient(lambda *a: (_ for _ in ()).throw(Http503Error("503 UNAVAILABLE")))
    res_stop = run_translation_pipeline(
        schemes=[s],
        languages=["te"],
        overlay_dir=tmp_path / "stop503",
        model_id="gemini-3.8-flash",
        max_api_calls=5,
        max_503_retries=1,
        retry_503_backoff_seconds=0.0,
        sleep_fn=lambda _: None,
        client=client_503,
    )
    assert len(client_503.calls) == 2

    # 3. Respects budget=1 (cannot exceed max_api_calls on 503 retry)
    client_cap = MockTranslationClient(lambda *a: (_ for _ in ()).throw(Http503Error("503 UNAVAILABLE")))
    res_cap = run_translation_pipeline(
        schemes=[s],
        languages=["te"],
        overlay_dir=tmp_path / "cap503",
        model_id="gemini-3.8-flash",
        max_api_calls=1,
        max_503_retries=1,
        sleep_fn=lambda _: None,
        client=client_cap,
    )
    assert len(client_cap.calls) == 1
    assert res_cap.stopped_due_to_budget is True

    # 4. Disabling 503 retry (max_503_retries=0) stops after 1 attempt
    client_zero = MockTranslationClient(lambda *a: (_ for _ in ()).throw(Http503Error("503 UNAVAILABLE")))
    run_translation_pipeline(
        schemes=[s],
        languages=["te"],
        overlay_dir=tmp_path / "zero503",
        model_id="gemini-3.8-flash",
        max_503_retries=0,
        sleep_fn=lambda _: None,
        client=client_zero,
    )
    assert len(client_zero.calls) == 1


def test_45_revalidate_only_offline_preserves_approvals_and_zero_calls(tmp_path: Path):
    from app.translation import revalidate_overlays

    s = _sample_scheme()
    cur_hash = compute_source_hash(s)

    # Tamil pending candidate using hyphenated acronym suffix (previously flagged needs_review, now valid)
    ta_cand = {
        "name": "Pradhan Mantri Kisan Samman Nidhi (PM-KISAN)",
        "summary": "விவசாயிகளுக்கு 3 தவணைகளில் ஆண்டுக்கு ₹6,000 மற்றும் ₹2,000 உதவி.",
        "description": "விவசாயிகளுக்கு 3 தவணைகளில் ஆண்டுக்கு ₹6,000 மற்றும் ₹2,000 உதவி.",
        "benefit": "DBT மூலம் ஆண்டுக்கு ₹6,000 மற்றும் 4 மாதங்களுக்கு ₹2,000. https://pmkisan.gov.in பார்க்கவும்.",
        "benefits_full": "DBT மூலம் ஆண்டுக்கு ₹6,000 மற்றும் 4 மாதங்களுக்கு ₹2,000. https://pmkisan.gov.in பார்க்கவும்.",
        "eligibility_text": "2025 இல் 3 தவணைகள் வரை PM-KISAN தகுதி.",
        "documents": {"doc-1": "ஆதார் அட்டை", "doc-2": "நில ஆவணம்"},
        "steps": [
            {"title": "Step 1", "detail": "https://pmkisan.gov.in பார்க்கவும்."},
            {"title": "Step 2", "detail": "155261 அல்லது OTP-ஐ உள்ளிடவும்."},
        ],
        "rules": {},
    }
    save_language_overlay(
        tmp_path,
        "ta",
        {
            "version": 1,
            "language": "ta",
            "schemes": {
                s["id"]: {
                    "status": "needs_review",
                    "source_hash": cur_hash,
                    "approved_fields": None,
                    "pending_candidate": {
                        "fields": ta_cand,
                        "source_hash": cur_hash,
                        "model": "gemini-3.8-flash",
                        "validation_status": "needs_review",
                        "validation_errors": ["old hyphen error"],
                    },
                }
            },
        },
    )

    # Approved Telugu snapshot MUST stay untouched and status MUST stay verified (candidate NOT auto-verified)
    save_language_overlay(
        tmp_path,
        "te",
        {
            "version": 1,
            "language": "te",
            "schemes": {
                s["id"]: {
                    "status": "verified",
                    "source_hash": cur_hash,
                    "approved_fields": {
                        "fields": _valid_te_translation(s),
                        "approved_source_hash": cur_hash,
                        "approved_by": "prasanna",
                        "approved_at": "2026-12-19T00:00:00Z",
                        "reviewer_note": "Keep intact",
                    },
                    "pending_candidate": None,
                }
            },
        },
    )

    rep = revalidate_overlays(schemes=[s], languages=["ta", "te"], overlay_dir=tmp_path)
    assert rep["api_calls_made"] == 0
    assert rep["revalidated_entries"] == 1

    ta_after = load_language_overlay(tmp_path, "ta")["schemes"][s["id"]]
    # Must move to 'translated', NEVER 'verified'
    assert ta_after["status"] == "translated"
    assert ta_after["pending_candidate"]["validation_status"] == "translated"
    assert ta_after["pending_candidate"]["validation_errors"] == []

    te_after = load_language_overlay(tmp_path, "te")["schemes"][s["id"]]
    assert te_after["status"] == "verified"
    assert te_after["approved_fields"]["approved_by"] == "prasanna"
    assert te_after["approved_fields"]["reviewer_note"] == "Keep intact"


def test_priority_manifest_is_balanced_and_priority_dataset_is_bounded():
    master = json.loads(MASTER_DATASET_PATH.read_text(encoding="utf-8"))
    manifest = json.loads(PRIORITY_MANIFEST_PATH.read_text(encoding="utf-8"))
    validate_priority_manifest(manifest, master)
    assert manifest == build_priority_manifest(master)
    assert manifest == build_priority_manifest(master)
    assert len(manifest["schemes"]) == 100
    assert len({entry["scheme_id"] for entry in manifest["schemes"]}) == 100
    assert sum(entry["level"] == "Central" for entry in manifest["schemes"]) == 50
    assert sum(entry["state"] == "Andhra Pradesh" for entry in manifest["schemes"]) == 50
    assert manifest["target_languages"] == list(TARGET_LANGUAGES)
    assert manifest["planned_scheme_language_combinations"] == 1200
    assert set(manifest["central_category_distribution"].values()) == {4, 5}
    assert all(
        "do not imply source verification" in entry["selection_rationale"]
        for entry in manifest["schemes"]
        if entry["level"] == "Central"
    )
    assert len(load_dataset_records(dataset="priority")) == 100


def _approved_staging_entry(
    scheme: dict[str, Any],
    fields: dict[str, Any],
    source_hash: str | None = None,
) -> dict[str, Any]:
    approved_hash = source_hash or compute_source_hash(scheme)
    return {
        "status": "verified",
        "source_hash": approved_hash,
        "approved_fields": {
            "fields": fields,
            "approved_source_hash": approved_hash,
            "approved_by": "stage-e-reviewer",
            "approved_at": "2026-01-02T03:04:05+00:00",
            "reviewer_note": "Reviewed against the official source.",
        },
        "pending_candidate": None,
        "audit_log": [{
            "action": "approved",
            "by": "stage-e-reviewer",
            "at": "2026-01-02T03:04:05+00:00",
            "approved_source_hash": approved_hash,
        }],
    }


def test_promotion_is_dry_run_first_and_preserves_active_data_and_audit(tmp_path: Path):
    s = _sample_scheme("priority-promote")
    staging_dir = tmp_path / "staging"
    active_dir = tmp_path / "active"
    active_target = {
        "status": "needs_review",
        "source_hash": "older-hash",
        "pending_candidate": {"fields": {"name": "unapproved active candidate"}},
        "audit_log": [{"action": "preexisting", "by": "existing-reviewer"}],
    }
    unrelated = {"status": "needs_review", "audit_log": [{"action": "unrelated"}]}
    save_language_overlay(
        active_dir,
        "te",
        {"version": 1, "language": "te", "schemes": {
            s["id"]: active_target,
            "unrelated-scheme": unrelated,
        }},
    )
    save_language_overlay(
        staging_dir,
        "te",
        {"version": 1, "language": "te", "schemes": {
            s["id"]: _approved_staging_entry(s, _valid_te_translation(s)),
        }},
    )

    dry_run = promote_approved_records(
        schemes=[s],
        staging_dir=staging_dir,
        active_dir=active_dir,
        languages=["te"],
    )
    assert dry_run["dry_run"] is True
    assert dry_run["eligible_count"] == 1
    assert dry_run["promoted_count"] == 0
    assert load_language_overlay(active_dir, "te")["schemes"][s["id"]] == active_target

    applied = promote_approved_records(
        schemes=[s],
        staging_dir=staging_dir,
        active_dir=active_dir,
        languages=["te"],
        dry_run=False,
        promoter="release-reviewer",
    )
    assert applied["promoted_count"] == 1
    active = load_language_overlay(active_dir, "te")["schemes"]
    promoted = active[s["id"]]
    assert promoted["approved_fields"]["approved_by"] == "stage-e-reviewer"
    assert promoted["pending_candidate"] == active_target["pending_candidate"]
    assert promoted["audit_log"][0] == active_target["audit_log"][0]
    assert promoted["audit_log"][1]["action"] == "approved"
    assert promoted["audit_log"][2]["action"] == "promoted"
    assert promoted["audit_log"][2]["by"] == "release-reviewer"
    assert active["unrelated-scheme"] == unrelated

    repeated = promote_approved_records(
        schemes=[s],
        staging_dir=staging_dir,
        active_dir=active_dir,
        languages=["te"],
        dry_run=False,
    )
    assert repeated["already_active_count"] == 1
    assert repeated["promoted_count"] == 0
    assert len(load_language_overlay(active_dir, "te")["schemes"][s["id"]]["audit_log"]) == 3


def test_promotion_skips_unapproved_invalid_and_stale_records(tmp_path: Path):
    unapproved = _sample_scheme("unapproved")
    stale = _sample_scheme("stale")
    invalid = _sample_scheme("invalid")
    stale_hash = compute_source_hash(stale)
    stale["summary"] = "Changed source after staging."

    unapproved_entry = {
        "status": "translated",
        "source_hash": compute_source_hash(unapproved),
        "approved_fields": None,
        "pending_candidate": {
            "fields": _valid_te_translation(unapproved),
            "source_hash": compute_source_hash(unapproved),
            "validation_status": "translated",
        },
    }
    invalid_entry = _approved_staging_entry(invalid, {"name": "incomplete translation"})
    stale_entry = _approved_staging_entry(stale, _valid_te_translation(stale), stale_hash)
    staging_dir = tmp_path / "staging"
    active_dir = tmp_path / "active"
    save_language_overlay(
        staging_dir,
        "te",
        {"version": 1, "language": "te", "schemes": {
            unapproved["id"]: unapproved_entry,
            stale["id"]: stale_entry,
            invalid["id"]: invalid_entry,
        }},
    )

    report = promote_approved_records(
        schemes=[unapproved, stale, invalid],
        staging_dir=staging_dir,
        active_dir=active_dir,
        languages=["te"],
        dry_run=False,
    )
    assert report["eligible_count"] == 0
    assert {item["reason"] for item in report["skipped"]} == {
        "not_explicitly_approved",
        "stale_source_hash",
        "translation_validation_failed",
    }
    assert not (active_dir / "te.json").exists()


def test_promotion_never_overwrites_an_existing_active_approval(tmp_path: Path):
    s = _sample_scheme("active-approval-conflict")
    current_hash = compute_source_hash(s)
    old_active = {
        "status": "verified",
        "source_hash": current_hash,
        "approved_fields": {
            "fields": {"name": "Existing active approval"},
            "approved_source_hash": current_hash,
            "approved_by": "existing-reviewer",
        },
        "audit_log": [{"action": "existing-approval"}],
    }
    staging_dir = tmp_path / "staging"
    active_dir = tmp_path / "active"
    save_language_overlay(
        staging_dir,
        "te",
        {"version": 1, "language": "te", "schemes": {
            s["id"]: _approved_staging_entry(s, _valid_te_translation(s)),
        }},
    )
    save_language_overlay(
        active_dir,
        "te",
        {"version": 1, "language": "te", "schemes": {s["id"]: old_active}},
    )

    report = promote_approved_records(
        schemes=[s],
        staging_dir=staging_dir,
        active_dir=active_dir,
        languages=["te"],
        dry_run=False,
    )
    assert report["promoted_count"] == 0
    assert report["skipped"][0]["reason"] == "active_approval_conflict"
    assert load_language_overlay(active_dir, "te")["schemes"][s["id"]] == old_active


def test_promotion_rejects_duplicate_scheme_ids(tmp_path: Path):
    s = _sample_scheme("duplicate")
    with pytest.raises(ValueError, match="Duplicate scheme ID"):
        promote_approved_records(
            schemes=[s, s],
            staging_dir=tmp_path / "staging",
            active_dir=tmp_path / "active",
            languages=["te"],
        )

