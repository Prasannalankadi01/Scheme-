import io
import json

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter

from app.catalog import load_schemes
from app.eligibility.engine import evaluate
from app.main import app
from app.rag.store import get_store

STUDENT = {"age": 22, "state": "Andhra Pradesh", "occupation": "student",
           "annual_income": 100000}


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        yield test_client


def ask(client, message, profile=None, language="en"):
    response = client.post("/api/assistant/stream", json={
        "message": message, "profile": profile or {}, "language": language})
    assert response.headers["content-type"].startswith("text/event-stream")
    return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]


@pytest.mark.parametrize("change,status", [
    ({}, "eligible"),
    ({"annual_income": 250000}, "eligible"),
    ({"annual_income": 250001}, "not_eligible"),
    ({"annual_income": None}, "needs_verification"),
    ({"age": 31}, "not_eligible"),
])
def test_student_rules(change, status):
    assert evaluate(load_schemes()["demo-student"], {**STUDENT, **change})["status"] == status


def test_unverified_rule_is_never_decided():
    scheme = {"id": "x", "rules": [{"id": "1", "field": "age", "operator": "gte", "value": 18,
                                    "condition": "adult", "verification": "unverified"}]}
    assert evaluate(scheme, {"age": 40})["status"] == "needs_verification"


def test_scheme_without_rules_needs_verification():
    assert evaluate({"id": "x", "rules": []}, STUDENT)["status"] == "needs_verification"


def test_retrieval_keeps_page_metadata():
    hits = get_store().search("scholarship for college student")
    assert hits[0]["scheme_id"] == "demo-student"
    assert hits[0]["document"] and hits[0]["page"] >= 1


def test_full_agent_run(client):
    events = ask(client, "I am a 22-year-old student from Andhra Pradesh. Any schemes?",
                 {"annual_income": 100000})
    done = events[-1]
    assert done["type"] == "done"
    assert done["result"]["scheme_ids"] == ["demo-student"]
    assert done["result"]["eligibility"][0]["status"] == "eligible"
    assert all(
        check["condition_te"] == check["condition"]
        for result in done["result"]["eligibility"]
        for check in result["checks"]
    )
    assert done["result"]["citations"][0]["page"] >= 1
    completed = {e["agent"] for e in events if e.get("status") == "completed"}
    assert completed == {"orchestrator", "scheme_finder", "eligibility", "documents", "guide"}


def test_assistant_fallback_uses_sanitized_catalog_and_preserves_stream(
    client, monkeypatch, tmp_path, request
):
    from types import SimpleNamespace

    from app import catalog
    from app.graph import workflow

    scheme = {
        "id": "stale-inline-scheme",
        "slug": "stale-inline-scheme",
        "name": "English scheme name",
        "name_te": "STALE UNVALIDATED TELUGU NAME",
        "summary": "English scheme summary",
        "summary_te": "STALE UNVALIDATED TELUGU SUMMARY",
        "level": "Central",
        "state": "All India",
        "category": "education",
        "source_document": "source.pdf",
        "official_url": "https://example.gov.in/apply",
        "documents": [],
        "steps": [],
        "rules": [],
        "pages": [{"page": 1, "text": "Scholarship information in English."}],
    }

    catalog.load_schemes.cache_clear()
    catalog.get_catalog_facets.cache_clear()
    request.addfinalizer(catalog.load_schemes.cache_clear)
    request.addfinalizer(catalog.get_catalog_facets.cache_clear)
    monkeypatch.setattr(
        catalog,
        "settings",
        SimpleNamespace(use_demo_catalog=True, data_dir=tmp_path),
    )
    monkeypatch.setattr(catalog, "_load_json_list", lambda _path: [scheme])

    class RetrievalStore:
        def search(self, _query, _limit):
            return [{
                "scheme_id": scheme["id"],
                "scheme_name": scheme["name"],
                "score": 1.0,
                "state": scheme["state"],
                "category": scheme["category"],
                "document": scheme["source_document"],
                "page": 1,
                "text": "Scholarship information in English.",
                "demo": False,
            }]

    monkeypatch.setattr(workflow, "get_store", lambda: RetrievalStore())
    monkeypatch.setattr(workflow, "get_llm", lambda: None)
    monkeypatch.setattr(workflow, "get_fallback_llms", lambda: [])

    loaded_scheme = workflow.load_schemes()[scheme["id"]]
    assert "name_te" not in loaded_scheme
    assert "summary_te" not in loaded_scheme
    assert loaded_scheme["name"] == scheme["name"]
    assert loaded_scheme["summary"] == scheme["summary"]
    assert loaded_scheme["id"] == scheme["id"]
    assert loaded_scheme["official_url"] == scheme["official_url"]
    assert loaded_scheme["pages"] == scheme["pages"]

    events = ask(client, "Tell me about the scholarship scheme", language="te")
    done = events[-1]
    streamed_tokens = "".join(
        event["text"] for event in events if event.get("type") == "token"
    )

    assert done["type"] == "done"
    assert done["result"]["scheme_ids"] == [scheme["id"]]
    assert done["result"]["answer"] == streamed_tokens
    assert "English scheme name" in streamed_tokens
    assert "English scheme summary" in streamed_tokens
    assert "STALE UNVALIDATED" not in streamed_tokens


def test_telugu_question(client):
    done = ask(client, "రైతులకు పథకాలు ఏమిటి?", language="te")[-1]
    assert done["result"]["scheme_ids"] == ["demo-farmer"]
    assert "డెమో" in done["result"]["answer"]


def test_off_topic_skips_agents_and_does_not_guess(client):
    events = ask(client, "Who won the cricket match yesterday?")
    assert {e["agent"] for e in events if e.get("status") == "skipped"} == {
        "eligibility", "documents", "guide"}
    assert events[-1]["result"]["scheme_ids"] == []
    assert "will not guess" in events[-1]["result"]["answer"]


def test_scheme_endpoints(client):
    assert client.get("/api/health").json()["mode"] == "demo"
    assert len(client.get("/api/schemes").json()) == 5
    assert len(client.get("/api/schemes?level=Central").json()) == 2
    assert client.get("/api/schemes/nope").status_code == 404
    assert client.post("/api/eligibility", json={"scheme_ids": []}).json() == []


@pytest.mark.parametrize(("lang", "native_query"), [
    ("en", "Farmer Support"),
    ("te", "రైతు సహాయం"),
    ("hi", "किसान सहायता"),
    ("ta", "விவசாயி உதவி"),
    ("kn", "ರೈತರ ಸಹಾಯ"),
    ("ml", "കർഷക സഹായം"),
    ("bn", "কৃষক সহায়তা"),
    ("mr", "शेतकरी मदत"),
    ("gu", "ખેડૂત સહાય"),
    ("pa", "ਕਿਸਾਨ ਸਹਾਇਤਾ"),
    ("or", "କୃଷକ ସହାୟତା"),
    ("ur", "کسان کی مدد"),
    ("as", "কৃষক সহায়তা"),
])
def test_scheme_search_matches_language_overlay_and_keeps_canonical_filters(
    client, monkeypatch, lang, native_query
):
    from app.api import routes

    scheme = {
        "id": "farmer",
        "name": "Farmer Support",
        "slug": "farmer-support",
        "summary": "Support for farmers",
        "state": "Andhra Pradesh",
        "category": "Agriculture",
        "level": "State",
        "verification_status": "verified",
    }
    other_scheme = {**scheme, "id": "other", "category": "Education"}
    localized_names = {
        "te": "రైతు సహాయం",
        "hi": "किसान सहायता",
        "ta": "விவசாயி உதவி",
        "kn": "ರೈತರ ಸಹಾಯ",
        "ml": "കർഷക സഹായം",
        "bn": "কৃষক সহায়তা",
        "mr": "शेतकरी मदत",
        "gu": "ખેડૂત સહાય",
        "pa": "ਕਿਸਾਨ ਸਹਾਇਤਾ",
        "or": "କୃଷକ ସହାୟତା",
        "ur": "کسان کی مدد",
        "as": "কৃষক সহায়তা",
    }
    monkeypatch.setattr(routes, "load_schemes", lambda: {
        scheme["id"]: scheme,
        other_scheme["id"]: other_scheme,
    })
    monkeypatch.setattr(
        routes,
        "localize_scheme",
        lambda item, target_lang: {
            **item,
            "name": localized_names.get(target_lang, item["name"]),
        },
    )

    matches = routes._filter_schemes(
        q=native_query,
        category="Agriculture",
        level="State",
        verification_status="verified",
        lang=lang,
    )

    assert [item["id"] for item in matches] == ["farmer"]
    response = client.get(
        "/api/schemes/browse",
        params={
            "q_native": native_query,
            "lang": lang,
            "state": "Andhra Pradesh",
            "category": "Agriculture",
            "level": "State",
            "verification_status": "verified",
        },
    )
    assert response.status_code == 200
    assert [item["id"] for item in response.json()["items"]] == ["farmer"]

    # English searches still match the source fields with a non-English UI language.
    assert [item["id"] for item in routes._filter_schemes(q="Farmer Support", lang="hi")] == [
        "farmer",
        "other",
    ]


def test_eligibility_api_sanitizes_inline_rule_translation(client, monkeypatch):
    from app.api import routes

    scheme = {
        "id": "unvalidated-rule-translation",
        "rules": [{
            "id": "age",
            "field": "age",
            "operator": "gte",
            "value": 18,
            "condition": "English age requirement",
            "condition_te": "Unvalidated Telugu condition",
            "verification": "verified",
        }],
    }
    monkeypatch.setattr(routes, "load_schemes", lambda: {scheme["id"]: scheme})

    response = client.post(
        "/api/eligibility",
        json={"scheme_ids": [scheme["id"]], "profile": {}},
    )

    assert response.status_code == 200
    check = response.json()[0]["checks"][0]
    assert check["condition"] == "English age requirement"
    assert check["condition_te"] == "English age requirement"


def _auth_headers(client, mobile: str = "9876543210") -> dict[str, str]:
    resp = client.post(
        "/api/auth/signup",
        json={
            "full_name": "Asha Rao",
            "mobile_number": mobile,
            "password": "StrongPass!123",
            "confirm_password": "StrongPass!123",
            "preferred_language": "en",
        },
    )
    if resp.status_code == 409:
        resp = client.post(
            "/api/auth/login",
            json={"identifier": mobile, "password": "StrongPass!123"},
        )
    assert resp.status_code in (200, 201), resp.text
    return {"X-CSRF-Token": resp.json()["csrf_token"]}


def test_upload_validation(client):
    writer, buffer = PdfWriter(), io.BytesIO()
    writer.add_blank_page(width=100, height=100)
    writer.write(buffer)

    assert client.post("/api/documents/validate", files={"file": ("ok.pdf", buffer.getvalue())}).status_code == 401

    headers = _auth_headers(client, "9876543210")
    assert client.post("/api/documents/validate", files={"file": ("ok.pdf", buffer.getvalue())}).status_code == 403

    def upload(name, data):
        return client.post("/api/documents/validate", files={"file": (name, data)}, headers=headers)

    assert upload("ok.pdf", buffer.getvalue()).json()["status"] == "provided_not_verified"
    assert upload("note.txt", b"hello").status_code == 415
    assert upload("fake.pdf", b"not a pdf").status_code == 415
    assert upload("broken.pdf", b"%PDF-1.7 garbage").status_code == 422
    assert upload("big.pdf", b"%PDF-" + b"0" * (6 * 1024 * 1024)).status_code == 413


def test_llm_fallback_on_primary_failure(client, monkeypatch):
    from types import SimpleNamespace
    from app.graph import workflow

    class FailingLLM:
        model = "primary-model"

        async def astream(self, _prompt):
            raise TimeoutError("timed out")
            yield  # pragma: no cover

    class WorkingLLM:
        model = "fallback-model"

        async def astream(self, _prompt):
            yield SimpleNamespace(content="Fallback Gemini answer.")

    monkeypatch.setattr(workflow, "get_llm", lambda: FailingLLM())
    monkeypatch.setattr(workflow, "get_fallback_llms", lambda: [WorkingLLM()])
    events = ask(client, "I am a 22-year-old student from Andhra Pradesh. Any schemes?",
                 {"annual_income": 100000})
    notices = [e for e in events if e.get("type") == "notice"]
    assert notices == []
    assert events[-1]["result"]["answer"] == "Fallback Gemini answer."


def test_llm_offline_notice_when_all_models_fail(client, monkeypatch):
    from app.graph import workflow

    class FailingLLM:
        model = "broken-model"

        async def astream(self, _prompt):
            raise RuntimeError("down")
            yield  # pragma: no cover

    monkeypatch.setattr(workflow, "get_llm", lambda: FailingLLM())
    monkeypatch.setattr(workflow, "get_fallback_llms", lambda: [])
    events = ask(client, "I am a 22-year-old student from Andhra Pradesh. Any schemes?",
                 {"annual_income": 100000})
    notices = [e for e in events if e.get("type") == "notice"]
    assert len(notices) == 1
    assert "Gemini is unavailable" in notices[0]["message"]
    assert "DEMO Student Scholarship Support" in events[-1]["result"]["answer"]


def test_live_master_catalog_browse_and_search(client, monkeypatch):
    from app import catalog
    from app.core.config import settings
    from app.rag import store

    monkeypatch.setattr(settings, "use_demo_catalog", False)
    catalog.load_schemes.cache_clear()
    catalog.get_catalog_facets.cache_clear()
    catalog.load_attribution.cache_clear()
    store.get_store.cache_clear()
    try:
        health = client.get("/api/health").json()
        assert health["schemes"] == 4693
        assert health["demo_mode"] is False

        attr = client.get("/api/attribution").json()
        assert attr["license"] == "CC BY 4.0"
        assert "SmartDuke Technologies" in attr["maintainer"]

        # Pagination + filters never return thousands at once
        ap = client.get("/api/schemes/browse?state=Andhra+Pradesh&page_size=24").json()
        assert ap["total"] == 50
        assert len(ap["items"]) == 24
        assert all(item["verification_status"] == "needs_verification" for item in ap["items"])
        assert "Puducherry" in ap["facets"]["union_territories"]
        assert "Andhra Pradesh" in ap["facets"]["states"]

        ut = client.get("/api/schemes/browse?level=Union+Territory&state=Puducherry").json()
        assert ut["total"] == 267

        central = client.get("/api/schemes/browse?q=PM-KISAN&level=Central").json()
        assert any(item["slug"] == "pm-kisan" for item in central["items"])

        # Eligibility cap & never returns Eligible for imported schemes
        default_elig = client.post("/api/eligibility", json={"profile": STUDENT}).json()
        assert len(default_elig) == 50
        assert all(e["status"] == "needs_verification" for e in default_elig)
        assert client.post("/api/eligibility", json={"scheme_ids": [f"x{i}" for i in range(101)]}).status_code == 400

        # Local keyword search across Central, State, UT, and scheme name, capped at 5 schemes
        vs = store.get_store()
        assert vs.search("PM-KISAN")[0]["scheme_id"] == "hf-pm-kisan"
        assert any(h["state"] == "Puducherry" for h in vs.search("Puducherry fishermen", k=5))
        events = ask(client, "Pradhan Mantri Kisan Samman Nidhi farmer support")
        done = events[-1]["result"]
        assert 1 <= len(done["scheme_ids"]) <= 5
        assert "hf-pm-kisan" in done["scheme_ids"]
        assert all(e["status"] == "needs_verification" for e in done["eligibility"])
    finally:
        monkeypatch.undo()
        catalog.load_schemes.cache_clear()
        catalog.get_catalog_facets.cache_clear()
        catalog.load_attribution.cache_clear()
        store.get_store.cache_clear()


def test_applications_save_track_and_pdf(client):
    from fastapi.testclient import TestClient
    from pypdf import PdfReader
    from app.main import app

    with TestClient(app) as anon:
        assert anon.get("/api/applications").status_code == 401
    headers = _auth_headers(client, "9876543210")

    bad = client.post("/api/applications", json={
        "scheme_id": "demo-student",
        "eligibility_status": "eligible",
        "form_data": {"full_name": "Asha", "phone": "123", "aadhaar": "999"},
        "uploaded_docs": [],
    }, headers=headers)
    assert bad.status_code == 422

    created = client.post("/api/applications", json={
        "scheme_id": "demo-student",
        "eligibility_status": "eligible",
        "form_data": {
            "full_name": "Asha Rao",
            "phone": "9876543210",
            "aadhaar": "123456789012",
            "age": 22,
            "state": "Andhra Pradesh",
            "annual_income": 100000,
        },
        "uploaded_docs": [{"id": "identity", "name": "Identity proof", "filename": "id.pdf"}],
    }, headers=headers)
    assert created.status_code == 201
    app_data = created.json()
    app_id = app_data["application_id"]
    assert app_id.startswith("JS-")
    assert app_data["status"] == "Submitted"
    assert app_data["form_data"]["aadhaar"] == "XXXX-XXXX-9012"

    listed = client.get("/api/applications").json()
    assert any(a["application_id"] == app_id for a in listed)

    patched = client.patch(f"/api/applications/{app_id}", json={"status": "Under Review"}, headers=headers)
    assert patched.status_code == 200
    assert patched.json()["status"] == "Under Review"

    pdf_resp = client.get(f"/api/applications/{app_id}/pdf")
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"] == "application/pdf"
    assert pdf_resp.content.startswith(b"%PDF-")
    reader = PdfReader(io.BytesIO(pdf_resp.content))
    extracted = "\n".join(page.extract_text() or "" for page in reader.pages)
    assert app_id in extracted
    assert "Asha Rao" in extracted
    assert "XXXX-XXXX-9012" in extracted
    assert "123456789012" not in extracted


def test_multilingual_assistant_and_translate_endpoint(client, monkeypatch):
    from types import SimpleNamespace
    from app.api import routes
    from app.graph import workflow

    # 1. General AI answer warning must never appear even when LLM answers from general knowledge
    class GeneralLLM:
        model = "test-llm"

        async def astream(self, _prompt):
            yield SimpleNamespace(content="क्रिकेट मैच का परिणाम लाइव स्रोतों से देखें।")

    monkeypatch.setattr(workflow, "get_llm", lambda: GeneralLLM())
    monkeypatch.setattr(workflow, "get_fallback_llms", lambda: [])
    events = ask(client, "Who won the cricket match yesterday?", language="hi")
    answer = events[-1]["result"]["answer"]
    assert "General AI answer" not in answer
    assert "సాధారణ AI" not in answer
    assert "क्रिकेट" in answer

    # 2. All 13 language codes accepted by /api/translate and /translate
    routes._TRANSLATION_CACHE.clear()
    calls = {"count": 0}

    class TranslatorLLM:
        model = "test-translator"

        async def ainvoke(self, _prompt):
            calls["count"] += 1
            return SimpleNamespace(content='["छात्रवृत्ति सहायता", "किसान योजना"]')

    monkeypatch.setattr(routes, "get_llm", lambda: TranslatorLLM())
    monkeypatch.setattr(routes, "get_fallback_llms", lambda: [])

    resp = client.post("/api/translate", json={"texts": ["Scholarship support", "Farmer scheme"], "target_language": "hi"})
    assert resp.status_code == 200
    assert resp.json()["translations"] == ["छात्रवृत्ति सहायता", "किसान योजना"]
    assert calls["count"] == 1

    # Second call for same texts hits backend cache (calls["count"] remains 1)
    resp2 = client.post("/translate", json={"texts": ["Scholarship support", "Farmer scheme"], "target_language": "hi"})
    assert resp2.status_code == 200
    assert resp2.json()["translations"] == ["छात्रवृत्ति सहायता", "किसान योजना"]
    assert calls["count"] == 1

    for code in ("en", "te", "hi", "ta", "kn", "ml", "bn", "mr", "gu", "pa", "or", "ur", "as"):
        r = client.post("/api/translate", json={"texts": ["Hello"], "target_language": code})
        assert r.status_code == 200
        assert len(r.json()["translations"]) == 1


def test_translate_native_search_query_to_english_and_cache_by_source(client, monkeypatch):
    from types import SimpleNamespace
    from app.api import routes

    routes._TRANSLATION_CACHE.clear()
    calls = []

    class TranslatorLLM:
        model = "test-translator"

        async def ainvoke(self, prompt):
            calls.append(prompt)
            return SimpleNamespace(content='["Farmer Support"]')

    monkeypatch.setattr(routes, "get_llm", lambda: TranslatorLLM())
    monkeypatch.setattr(routes, "get_fallback_llms", lambda: [])

    body = {
        "texts": ["किसान सहायता"],
        "source_language": "hi",
        "target_language": "en",
    }
    response = client.post("/api/translate", json=body)
    assert response.status_code == 200
    assert response.json()["translations"] == ["Farmer Support"]
    assert "from Hindi into English" in calls[0]

    cached = client.post("/api/translate", json=body)
    assert cached.json()["translations"] == ["Farmer Support"]
    assert len(calls) == 1

    other_source = {**body, "source_language": "te"}
    client.post("/api/translate", json=other_source)
    assert len(calls) == 2

    # Existing calls without a source language keep English as an identity target.
    unchanged = client.post("/api/translate", json={"texts": ["hello"], "target_language": "en"})
    assert unchanged.json()["translations"] == ["hello"]


def test_catalog_language_query_validation_and_backward_compatibility(client):
    from app.translation.config import ALL_LANGUAGES

    paths = (
        "/api/schemes",
        "/api/schemes/browse",
        "/api/schemes/demo-student",
    )
    for path in paths:
        assert client.get(path).json() == client.get(f"{path}?lang=en").json()

    for language in ALL_LANGUAGES:
        for path in paths:
            assert client.get(f"{path}?lang={language}").status_code == 200

    for path in paths:
        assert client.get(f"{path}?lang=invalid").status_code == 422


def test_catalog_uses_approved_fields_and_english_fallback(client, monkeypatch, tmp_path):
    from app import catalog
    from app.translation.hashing import compute_source_hash
    from app.translation.overlay import save_language_overlay

    monkeypatch.setattr(catalog, "DEFAULT_TRANSLATIONS_DIR", tmp_path)
    scheme = catalog.load_schemes()["demo-student"]
    source_hash = compute_source_hash(scheme)
    scheme_id = scheme["id"]
    first_doc = (scheme.get("documents") or [{}])[0]
    fields = {
        "name": "नामांकित योजना",
        "documents": {str(first_doc.get("id")): "पहचान दस्तावेज़"},
        "steps": [{"title": "पहला चरण", "detail": ""}],
    }

    save_language_overlay(
        tmp_path,
        "hi",
        {
            "schemes": {
                scheme_id: {
                    "status": "verified",
                    "approved_fields": {
                        "fields": fields,
                        "approved_source_hash": source_hash,
                        "approved_by": "reviewer",
                    },
                }
            }
        },
    )

    compact = client.get("/api/schemes/browse?lang=hi").json()["items"]
    compact_scheme = next(item for item in compact if item["id"] == scheme_id)
    detail = client.get(f"/api/schemes/{scheme_id}?lang=hi").json()

    assert compact_scheme["name"] == fields["name"]
    assert "description" not in compact_scheme
    assert "benefits_full" not in compact_scheme
    assert detail["name"] == fields["name"]
    assert detail["summary"] == scheme["summary"]
    if "description" in scheme:
        assert detail["description"] == scheme["description"]
    else:
        assert "description" not in detail
    assert detail["documents"][0]["name"] == fields["documents"][str(first_doc.get("id"))]
    if scheme.get("steps"):
        assert detail["steps"][0]["title"] == "पहला चरण"
        assert detail["steps"][0]["detail"] == scheme["steps"][0]["detail"]

    # Atomic replacement changes the file signature, so cached overlay data is refreshed.
    fields["name"] = "नई योजना"
    save_language_overlay(
        tmp_path,
        "hi",
        {
            "schemes": {
                scheme_id: {
                    "status": "verified",
                    "approved_fields": {
                        "fields": fields,
                        "approved_source_hash": source_hash,
                        "approved_by": "reviewer",
                    },
                }
            }
        },
    )
    refreshed = client.get(f"/api/schemes/{scheme_id}?lang=hi").json()
    assert refreshed["name"] == fields["name"]


def test_catalog_never_serves_stale_rejected_or_needs_review_fields(client, monkeypatch, tmp_path):
    from app import catalog
    from app.translation.hashing import compute_source_hash
    from app.translation.overlay import save_language_overlay

    monkeypatch.setattr(catalog, "DEFAULT_TRANSLATIONS_DIR", tmp_path)
    scheme = catalog.load_schemes()["demo-student"]
    scheme_id = scheme["id"]
    source_hash = compute_source_hash(scheme)

    entries = {
        "te": {
            "status": "stale",
            "approved_fields": {
                "fields": {"name": "பழைய பெயர்"},
                "approved_source_hash": "old-source-hash",
                "approved_by": "reviewer",
            },
        },
        "bn": {
            "status": "needs_review",
            "pending_candidate": {
                "fields": {"name": "প্রত্যাখ্যাত নাম"},
                "source_hash": source_hash,
                "validation_status": "translated",
                "rejected_by": "reviewer",
            },
        },
        "ur": {
            "status": "needs_review",
            "pending_candidate": {
                "fields": {"name": "زیرِ جائزہ نام"},
                "source_hash": source_hash,
                "validation_status": "needs_review",
            },
        },
    }

    for language, entry in entries.items():
        save_language_overlay(
            tmp_path,
            language,
            {"schemes": {scheme_id: entry}},
        )
        response = client.get(f"/api/schemes/{scheme_id}?lang={language}")
        assert response.status_code == 200
        assert response.json()["name"] == scheme["name"]

    # A hash-matched Urdu approval is eligible and preserves Urdu script.
    save_language_overlay(
        tmp_path,
        "ur",
        {
            "schemes": {
                scheme_id: {
                    "status": "verified",
                    "approved_fields": {
                        "fields": {"name": "اردو میں نام"},
                        "approved_source_hash": source_hash,
                        "approved_by": "reviewer",
                    },
                }
            }
        },
    )
    urdu = client.get(f"/api/schemes/{scheme_id}?lang=ur").json()
    assert urdu["name"] == "اردو میں نام"
    assert urdu["summary"] == scheme["summary"]


def test_corrupt_catalog_overlay_falls_back_to_english(client, monkeypatch, tmp_path, caplog):
    from app import catalog

    monkeypatch.setattr(catalog, "DEFAULT_TRANSLATIONS_DIR", tmp_path)
    scheme = catalog.load_schemes()["demo-student"]
    (tmp_path / "hi.json").write_text("{ invalid json", encoding="utf-8")

    response = client.get(f"/api/schemes/{scheme['id']}?lang=hi")

    assert response.status_code == 200
    assert response.json()["name"] == scheme["name"]
    assert "Ignoring corrupt hi translation overlay" in caplog.text


def test_catalog_localization_does_not_change_rag_page_text(client, monkeypatch, tmp_path):
    from app import catalog
    from app.api import routes
    from app.translation.hashing import compute_source_hash
    from app.translation.overlay import save_language_overlay

    scheme = {
        "id": "pages-english-test",
        "name": "English name",
        "summary": "English summary",
        "description": "English description",
        "benefit": "English benefit",
        "benefits_full": "English benefit details",
        "documents": [],
        "steps": [{"title": "English step", "detail": "English detail", "title_te": "తెలుగు దశ"}],
        "rules": [
            {"id": "age", "condition": "Age requirement", "condition_te": "వయస్సు అర్హత"}
        ],
        "pages": [{"page": 1, "text": "English RAG page text"}],
    }
    source_hash = compute_source_hash(scheme)
    monkeypatch.setattr(catalog, "DEFAULT_TRANSLATIONS_DIR", tmp_path)
    monkeypatch.setattr(routes, "load_schemes", lambda: {scheme["id"]: scheme})
    save_language_overlay(
        tmp_path,
        "ur",
        {
            "schemes": {
                scheme["id"]: {
                    "status": "verified",
                    "approved_fields": {
                        "fields": {"name": "اردو نام"},
                        "approved_source_hash": source_hash,
                        "approved_by": "reviewer",
                    },
                }
            }
        },
    )

    localized = catalog.localize_scheme(scheme, "ur")
    response = client.get(f"/api/schemes/{scheme['id']}?lang=ur")

    assert response.status_code == 200
    assert response.json()["name"] == "اردو نام"
    assert localized["pages"] == scheme["pages"]
    assert "pages" not in response.json()

    telugu = client.get(f"/api/schemes/{scheme['id']}?lang=te").json()
    assert telugu["name"] == scheme["name"]
    assert telugu["steps"][0]["title"] == "English step"
    assert telugu["rules"][0]["condition"] == "Age requirement"


def test_catalog_api_strips_unvalidated_language_fields_and_preserves_approved_fields(
    client, monkeypatch, tmp_path
):
    from app import catalog
    from app.api import routes
    from app.translation.config import ALL_LANGUAGES
    from app.translation.hashing import compute_source_hash
    from app.translation.overlay import save_language_overlay

    scheme = {
        "id": "language-field-safety",
        "level": "Central",
        "state": "All India",
        "category": "education",
        "name": "English name",
        "name_te": "Unvalidated Telugu name",
        "summary": "English summary",
        "summary_hi": "Unvalidated Hindi summary",
        "benefit": "English benefit",
        "official_url": "https://example.gov.in/apply",
        "documents": [
            {
                "id": "doc-1",
                "name": "English document",
                "name_te": "Unvalidated document name",
                "required": True,
                "metadata": {"source_page": 2, "note_hi": "Unvalidated nested note"},
            }
        ],
        "steps": [
            {
                "id": "step-1",
                "title": "English step",
                "title_te": "Unvalidated step title",
                "detail": "English step detail",
                "detail_te": "Unvalidated step detail",
                "source_page": 3,
            }
        ],
        "rules": [
            {
                "id": "rule-1",
                "condition": "English condition",
                "condition_te": "Unvalidated rule condition",
                "verification": "verified",
            }
        ],
        "source_meta": {
            "department": "English department",
            "department_te": "Unvalidated department",
            "extra": {"label_as": "Unvalidated nested label", "keep": "preserved"},
        },
    }
    source_hash = compute_source_hash(scheme)
    monkeypatch.setattr(catalog, "DEFAULT_TRANSLATIONS_DIR", tmp_path)
    monkeypatch.setattr(routes, "load_schemes", lambda: {scheme["id"]: scheme})
    save_language_overlay(
        tmp_path,
        "te",
        {
            "schemes": {
                scheme["id"]: {
                    "status": "verified",
                    "approved_fields": {
                        "fields": {
                            "name": "ఆమోదించిన పేరు",
                            "summary": "ఆమోదించిన సారాంశం",
                            "benefit": "ఆమోదించిన ప్రయోజనం",
                            "documents": {"doc-1": "ఆమోదించిన పత్రం"},
                            "steps": [{"title": "ఆమోదించిన దశ", "detail": "ఆమోదించిన వివరాలు"}],
                            "rules": {"rule-1": "ఆమోదించిన నిబంధన"},
                        },
                        "approved_source_hash": source_hash,
                        "approved_by": "reviewer",
                    },
                }
            }
        },
    )

    telugu = client.get(f"/api/schemes/{scheme['id']}?lang=te").json()
    assert "name_te" not in telugu
    assert "summary_hi" not in telugu
    assert "name_te" not in telugu["documents"][0]
    assert "title_te" not in telugu["steps"][0]
    assert "detail_te" not in telugu["steps"][0]
    assert "condition_te" not in telugu["rules"][0]
    assert telugu["name"] == "ఆమోదించిన పేరు"
    assert telugu["summary"] == "ఆమోదించిన సారాంశం"
    assert telugu["benefit"] == "ఆమోదించిన ప్రయోజనం"
    assert telugu["documents"][0]["name"] == "ఆమోదించిన పత్రం"
    assert telugu["documents"][0]["id"] == "doc-1"
    assert telugu["documents"][0]["required"] is True
    assert telugu["documents"][0]["metadata"] == {"source_page": 2}
    assert telugu["steps"][0]["title"] == "ఆమోదించిన దశ"
    assert telugu["steps"][0]["detail"] == "ఆమోదించిన వివరాలు"
    assert telugu["steps"][0]["id"] == "step-1"
    assert telugu["steps"][0]["source_page"] == 3
    assert telugu["rules"][0]["condition"] == "ఆమోదించిన నిబంధన"
    assert telugu["rules"][0]["id"] == "rule-1"
    assert telugu["rules"][0]["verification"] == "verified"
    assert telugu["official_url"] == scheme["official_url"]
    assert telugu["source_meta"]["department"] == "English department"
    assert telugu["source_meta"]["extra"]["keep"] == "preserved"

    def contains_language_suffixed_key(value):
        if isinstance(value, dict):
            for key, nested in value.items():
                if (
                    isinstance(key, str)
                    and key.rpartition("_")[1]
                    and key.rpartition("_")[2] in ALL_LANGUAGES
                ):
                    return True
                if contains_language_suffixed_key(nested):
                    return True
        elif isinstance(value, list):
            return any(contains_language_suffixed_key(item) for item in value)
        return False

    assert not contains_language_suffixed_key(telugu)
    assert scheme["name_te"] == "Unvalidated Telugu name"

    listed = client.get(f"/api/schemes?lang=te").json()
    browsed = client.get(f"/api/schemes/browse?lang=te").json()["items"]
    assert listed[0]["name"] == "ఆమోదించిన పేరు"
    assert browsed[0]["name"] == "ఆమోదించిన పేరు"
    assert not contains_language_suffixed_key(listed[0])
    assert not contains_language_suffixed_key(browsed[0])

    english_default = client.get(f"/api/schemes/{scheme['id']}").json()
    english_explicit = client.get(f"/api/schemes/{scheme['id']}?lang=en").json()
    assert english_default == english_explicit
    assert english_default["name"] == scheme["name"]
    assert english_default["documents"][0]["name"] == "English document"
    assert not contains_language_suffixed_key(english_default)


def test_catalog_malformed_entries_fall_back_per_scheme(client, monkeypatch, tmp_path, caplog):
    from app import catalog
    from app.translation.hashing import compute_source_hash
    from app.translation.overlay import save_language_overlay

    monkeypatch.setattr(catalog, "DEFAULT_TRANSLATIONS_DIR", tmp_path)
    schemes = catalog.load_schemes()
    student = schemes["demo-student"]
    farmer = schemes["demo-farmer"]

    def approved_entry(scheme, name):
        return {
            "status": "verified",
            "approved_fields": {
                "fields": {"name": name},
                "approved_source_hash": compute_source_hash(scheme),
                "approved_by": "reviewer",
            },
        }

    save_language_overlay(
        tmp_path,
        "hi",
        {
            "schemes": {
                student["id"]: "bad",
                farmer["id"]: approved_entry(farmer, "किसान सहायता"),
            }
        },
    )
    # A malformed nested field invalidates only this scheme's entry.
    ur_data = {
        "schemes": {
            student["id"]: {
                "status": "verified",
                "approved_fields": {
                    "fields": {"name": "نام خراب", "documents": []},
                    "approved_source_hash": compute_source_hash(student),
                    "approved_by": "reviewer",
                },
            },
            farmer["id"]: approved_entry(farmer, "کسان کی مدد"),
        }
    }
    save_language_overlay(tmp_path, "ur", ur_data)

    student_hi = client.get(f"/api/schemes/{student['id']}?lang=hi")
    farmer_hi = client.get(f"/api/schemes/{farmer['id']}?lang=hi")
    student_ur = client.get(f"/api/schemes/{student['id']}?lang=ur")
    farmer_ur = client.get(f"/api/schemes/{farmer['id']}?lang=ur")

    assert student_hi.status_code == student_ur.status_code == 200
    assert student_hi.json()["name"] == student["name"]
    assert student_ur.json()["name"] == student["name"]
    assert farmer_hi.json()["name"] == "किसान सहायता"
    assert farmer_ur.json()["name"] == "کسان کی مدد"
    assert "Ignoring malformed translation overlay entry" in caplog.text
