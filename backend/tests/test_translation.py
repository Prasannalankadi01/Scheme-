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
    load_language_overlay,
    plan_language_batches,
    reject_candidate,
    resolve_scheme_language,
    run_translation_pipeline,
    save_language_overlay,
    seed_demo_telugu,
    validate_scheme_translation,
)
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
            {"title": "దశ 1", "detail": "https://pmkisan.gov.in పోర్టల్ సందర్శించండి."},
            {"title": "దశ 2", "detail": "155261 కు కాల్ చేయండి లేదా ఆధార్ సమర్పించండి."},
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
    ) -> ClientCallResponse:
        idx = len(self.calls) + 1
        self.calls.append({
            "call": idx,
            "model_id": model_id,
            "prompt": prompt,
            "lowest_thinking_level": lowest_thinking_level,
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
            text=json.dumps({"hi": _valid_te_translation(s)}),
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
    # Safe fields show approved translation; critical fields fall back to English
    assert resolved.fields["name"] == "సమీక్షలో ఉన్న పేరు"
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
    # Valid pending candidate -> translated, machine_translated=True
    tr_entry = {
        "status": "translated",
        "approved_fields": None,
        "pending_candidate": {"fields": _valid_te_translation(s), "source_hash": cur_hash, "validation_status": "translated"},
    }
    r_tr = resolve_scheme_language(s, "te", tr_entry)
    assert r_tr.status == "translated"
    assert r_tr.metadata["machine_translated"] is True
    assert r_tr.fields["name"] != s["name"]
    # Approved overlay -> verified, machine_translated=False
    ver_entry = {
        "status": "verified",
        "approved_fields": {"fields": _valid_te_translation(s), "approved_source_hash": cur_hash, "approved_by": "prasanna"},
        "pending_candidate": None,
    }
    r_ver = resolve_scheme_language(s, "te", ver_entry)
    assert r_ver.status == "verified"
    assert r_ver.metadata["machine_translated"] is False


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

    # If atomic write crashes during approval, disk still holds candidate untouched
    monkeypatch.setattr("app.translation.overlay.os.replace", lambda a, b: (_ for _ in ()).throw(OSError("disk error")))
    with pytest.raises(OSError):
        approve_candidate(scheme_id=s["id"], lang="te", reviewer="prasanna", note="Should rollback", overlay_dir=tmp_path)
    monkeypatch.undo()
    disk_before = load_language_overlay(tmp_path, "te")["schemes"][s["id"]]
    assert disk_before["approved_fields"] is None
    assert disk_before["pending_candidate"] is not None

    # Successful approval promotes pending_candidate -> approved_fields and clears candidate
    app = approve_candidate(
        scheme_id=s["id"],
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


# 23. Missing-language retry requests ONLY the missing languages
def test_23_missing_language_retry_requests_only_missing(tmp_path: Path):
    s = _sample_scheme()
    tr = _valid_te_translation(s)

    def responder(call_idx: int, model_id: str, prompt: str, thinking: str | None):
        if call_idx == 1:
            # Deliberately omit 'hi' from response
            return ClientCallResponse(text=json.dumps({"te": tr}))
        # Second call MUST request only ['hi'], not 'te'
        header = prompt.split("ENGLISH SOURCE:")[0]
        assert '"hi"' in header and '"te"' not in header
        return ClientCallResponse(text=json.dumps({"hi": tr}))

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


# 24. API cap including retries
def test_24_api_cap_including_retries(tmp_path: Path):
    s = _sample_scheme()
    client = MockTranslationClient(lambda *a, **k: ClientCallResponse(text="not json"))
    res = run_translation_pipeline(
        schemes=[s],
        languages=["te"],
        overlay_dir=tmp_path,
        model_id="gemini-3.1-flash-lite",
        max_api_calls=2,
        max_api_retries=5,
        client=client,
    )
    assert len(client.calls) == 2
    assert res.stopped_due_to_budget is True
    assert res.cost_report["total_calls"] == 2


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
