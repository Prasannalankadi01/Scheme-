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
    assert done["result"]["citations"][0]["page"] >= 1
    completed = {e["agent"] for e in events if e.get("status") == "completed"}
    assert completed == {"orchestrator", "scheme_finder", "eligibility", "documents", "guide"}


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
