"""Phase 1 Admin Panel tests: RBAC, CSRF, RAG sync, document privacy, announcements, user blocking."""
from __future__ import annotations

import io

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.catalog import invalidate_scheme_cache, load_schemes
from app.core.database import User, engine
from app.core.security import CSRF_HEADER
from app.main import app
from app.rag.store import get_store


def _make_minimal_pdf() -> bytes:
    """Create a tiny valid single-page PDF in memory for upload tests."""
    return (
        b"%PDF-1.4\n"
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n"
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n"
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] >> endobj\n"
        b"xref\n0 4\n0000000000 65535 f \n0000000009 00000 n \n"
        b"0000000058 00000 n \n0000000115 00000 n \n"
        b"trailer << /Size 4 /Root 1 0 R >>\nstartxref\n186\n%%EOF\n"
    )


def _signup_and_get_csrf(client: TestClient, email: str, name: str, password: str = "SafePass123") -> tuple[int, str]:
    res = client.post(
        "/api/auth/signup",
        json={
            "full_name": name,
            "email": email,
            "password": password,
            "confirm_password": password,
            "preferred_language": "en",
        },
    )
    assert res.status_code == 201, res.text
    data = res.json()
    return data["user"]["id"], data["csrf_token"]


def _promote_to_admin(email: str) -> None:
    with Session(engine) as session:
        user = session.scalar(select(User).where(User.email == email))
        assert user is not None
        user.role = "admin"
        session.commit()


def test_admin_routes_require_admin_role_and_auth():
    with TestClient(app) as anon:
        assert anon.get("/api/admin/dashboard").status_code == 401
        assert anon.get("/api/admin/schemes").status_code == 401
        assert anon.get("/api/admin/users").status_code == 401
        assert anon.get("/api/admin/applications").status_code == 401
        assert anon.get("/api/admin/documents").status_code == 401
        assert anon.get("/api/admin/announcements").status_code == 401

    with TestClient(app) as user_client:
        _, csrf = _signup_and_get_csrf(user_client, "normal_rbac@example.com", "Normal User")
        hdr = {CSRF_HEADER: csrf}

        # GET routes must all return 403 for a normal user
        for path in (
            "/api/admin/dashboard",
            "/api/admin/schemes",
            "/api/admin/users",
            "/api/admin/users/1",
            "/api/admin/applications",
            "/api/admin/documents",
            "/api/admin/announcements",
        ):
            r = user_client.get(path)
            assert r.status_code == 403, f"Expected 403 for GET {path}, got {r.status_code}"

        # Mutating admin routes must also return 403 for a normal user
        mutating_calls = [
            ("POST", "/api/admin/schemes", {"name": "X", "level": "State", "state": "Andhra Pradesh", "category": "health", "summary": "Test"}),
            ("PUT", "/api/admin/schemes/demo-1", {"name": "X", "level": "State", "state": "Andhra Pradesh", "category": "health", "summary": "Test"}),
            ("PATCH", "/api/admin/schemes/demo-1/visibility", {"is_hidden": True}),
            ("DELETE", "/api/admin/schemes/demo-1", None),
            ("PATCH", "/api/admin/users/1/block", {"is_active": False}),
            ("PATCH", "/api/admin/applications/JS-2026-0001", {"status": "Approved"}),
            ("PATCH", "/api/admin/documents/1", {"status": "Verified"}),
            ("POST", "/api/admin/announcements", {"title_en": "Hi", "body_en": "Body"}),
            ("PUT", "/api/admin/announcements/1", {"title_en": "Hi", "body_en": "Body"}),
            ("DELETE", "/api/admin/announcements/1", None),
        ]
        for method, path, payload in mutating_calls:
            r = user_client.request(method, path, json=payload, headers=hdr)
            assert r.status_code == 403, f"Expected 403 for {method} {path}, got {r.status_code}"


def test_admin_csrf_enforced_on_mutations():
    with TestClient(app) as admin_client:
        _signup_and_get_csrf(admin_client, "admin_csrf@example.com", "Admin CSRF")
        _promote_to_admin("admin_csrf@example.com")

        # Without X-CSRF-Token header, mutation must fail with 403
        r = admin_client.post(
            "/api/admin/announcements",
            json={"title_en": "No CSRF", "body_en": "Should fail"},
        )
        assert r.status_code == 403


def test_scheme_overrides_sync_with_rag_and_preserve_old_applications():
    with TestClient(app) as admin_client, TestClient(app) as user_client:
        _, admin_csrf = _signup_and_get_csrf(admin_client, "admin_schemes@example.com", "Admin Schemes")
        _promote_to_admin("admin_schemes@example.com")
        admin_hdr = {CSRF_HEADER: admin_csrf}

        _, user_csrf = _signup_and_get_csrf(user_client, "citizen_app@example.com", "Citizen App")
        user_hdr = {CSRF_HEADER: user_csrf}

        # 1. Admin creates a new custom scheme
        create_res = admin_client.post(
            "/api/admin/schemes",
            json={
                "name": "Zeta Quantum Scholarship 2026",
                "level": "Central",
                "state": "All India",
                "category": "education",
                "summary": "Special fellowship for zeta quantum computing students.",
                "benefit": "Rs 50,000 per year",
                "documents": [{"id": "id_proof", "name": "ID Proof"}],
                "steps": [{"title": "Apply", "detail": "Submit online"}],
            },
            headers=admin_hdr,
        )
        assert create_res.status_code == 201, create_res.text
        sid = create_res.json()["id"]

        # Must appear in public browse, detail (and increment view_count), and FAISS RAG search
        assert sid in load_schemes()
        assert user_client.get(f"/api/schemes/{sid}").status_code == 200
        rag_hits = get_store().search("Zeta Quantum Scholarship", k=5)
        assert any(h["scheme_id"] == sid for h in rag_hits)

        # User submits an application for that scheme
        app_res = user_client.post(
            "/api/applications",
            json={
                "scheme_id": sid,
                "eligibility_status": "needs_verification",
                "form_data": {"full_name": "Citizen App", "phone": "9876543210", "aadhaar": "123456789012"},
                "uploaded_docs": [],
            },
            headers=user_hdr,
        )
        assert app_res.status_code == 201, app_res.text
        app_id = app_res.json()["application_id"]

        # Normal user CANNOT change their own application status
        deny_patch = user_client.patch(
            f"/api/applications/{app_id}",
            json={"status": "Approved"},
            headers=user_hdr,
        )
        assert deny_patch.status_code == 403

        # Admin updates application status + remark; user sees both
        upd_res = admin_client.patch(
            f"/api/admin/applications/{app_id}",
            json={"status": "Under Review", "admin_remark": "Waiting for income proof"},
            headers=admin_hdr,
        )
        assert upd_res.status_code == 200, upd_res.text
        assert upd_res.json()["status"] == "Under Review"
        assert upd_res.json()["admin_remark"] == "Waiting for income proof"

        # 2. Admin hides the scheme -> removed from public API and RAG/FAISS
        hide_res = admin_client.patch(
            f"/api/admin/schemes/{sid}/visibility",
            json={"is_hidden": True},
            headers=admin_hdr,
        )
        assert hide_res.status_code == 200
        assert sid not in load_schemes()
        assert user_client.get(f"/api/schemes/{sid}").status_code == 404
        rag_hits_hidden = get_store().search("Zeta Quantum Scholarship", k=5)
        assert not any(h["scheme_id"] == sid for h in rag_hits_hidden)

        # 3. Admin deletes the scheme -> still removed, old application MUST still open!
        del_res = admin_client.delete(f"/api/admin/schemes/{sid}", headers=admin_hdr)
        assert del_res.status_code == 200
        assert sid not in load_schemes()
        apps_after = user_client.get("/api/applications").json()
        matched = [a for a in apps_after if a["application_id"] == app_id]
        assert len(matched) == 1
        assert matched[0]["status"] == "Under Review"
        assert matched[0]["admin_remark"] == "Waiting for income proof"
        assert user_client.get(f"/api/applications/{app_id}/pdf").status_code == 200

        invalidate_scheme_cache()


def test_document_upload_privacy_and_review():
    with TestClient(app) as owner_c, TestClient(app) as other_c, TestClient(app) as admin_c:
        _, owner_csrf = _signup_and_get_csrf(owner_c, "doc_owner@example.com", "Doc Owner")
        _, _ = _signup_and_get_csrf(other_c, "doc_other@example.com", "Doc Other")
        _, admin_csrf = _signup_and_get_csrf(admin_c, "doc_admin@example.com", "Doc Admin")
        _promote_to_admin("doc_admin@example.com")

        # Owner uploads a PDF
        up = owner_c.post(
            "/api/documents/upload",
            data={"doc_type_id": "aadhaar", "doc_label": "Aadhaar Card", "scheme_id": "demo-1"},
            files={"file": ("my_aadhaar.pdf", io.BytesIO(_make_minimal_pdf()), "application/pdf")},
            headers={CSRF_HEADER: owner_csrf},
        )
        assert up.status_code == 201, up.text
        doc_id = up.json()["id"]
        assert up.json()["status"] == "Pending"

        # Another normal user CANNOT view or delete it
        assert other_c.get(f"/api/documents/{doc_id}/file").status_code == 403
        assert other_c.delete(f"/api/documents/{doc_id}").status_code == 403

        # Owner CAN view it
        owner_file = owner_c.get(f"/api/documents/{doc_id}/file")
        assert owner_file.status_code == 200
        assert owner_file.headers.get("X-Content-Type-Options") == "nosniff"
        assert "private" in (owner_file.headers.get("Cache-Control") or "")

        # Admin CAN view it, reject requires a reason, then verify/reject works
        assert admin_c.get(f"/api/documents/{doc_id}/file").status_code == 200
        no_reason = admin_c.patch(
            f"/api/admin/documents/{doc_id}",
            json={"status": "Rejected", "review_reason": ""},
            headers={CSRF_HEADER: admin_csrf},
        )
        assert no_reason.status_code == 422

        rej = admin_c.patch(
            f"/api/admin/documents/{doc_id}",
            json={"status": "Rejected", "review_reason": "Blurry scan"},
            headers={CSRF_HEADER: admin_csrf},
        )
        assert rej.status_code == 200
        assert rej.json()["status"] == "Rejected"
        assert rej.json()["review_reason"] == "Blurry scan"

        # Owner sees status & reason, then can delete their own upload
        my_docs = owner_c.get("/api/documents").json()
        assert my_docs[0]["status"] == "Rejected"
        assert my_docs[0]["review_reason"] == "Blurry scan"
        assert owner_c.delete(f"/api/documents/{doc_id}", headers={CSRF_HEADER: owner_csrf}).status_code == 200
        assert owner_c.get("/api/documents").json() == []


def test_announcements_fallback_and_user_blocking():
    with TestClient(app) as admin_c, TestClient(app) as target_c:
        admin_id, admin_csrf = _signup_and_get_csrf(admin_c, "ann_admin@example.com", "Ann Admin")
        _promote_to_admin("ann_admin@example.com")
        admin_hdr = {CSRF_HEADER: admin_csrf}

        target_id, _ = _signup_and_get_csrf(target_c, "target_block@example.com", "Target User")

        # Create announcement with English only (no Telugu) -> Telugu request falls back to English
        en_only = admin_c.post(
            "/api/admin/announcements",
            json={"title_en": "Portal Maintenance", "body_en": "Brief downtime tonight.", "is_active": True},
            headers=admin_hdr,
        )
        assert en_only.status_code == 201
        te_list = target_c.get("/api/announcements?lang=te").json()
        assert any(a["title"] == "Portal Maintenance" and a["language"] == "en" for a in te_list)

        # Admin cannot block themselves
        self_block = admin_c.patch(
            f"/api/admin/users/{admin_id}/block",
            json={"is_active": False},
            headers=admin_hdr,
        )
        assert self_block.status_code == 400

        # Admin blocks target user -> target's active session is immediately revoked
        blk = admin_c.patch(
            f"/api/admin/users/{target_id}/block",
            json={"is_active": False},
            headers=admin_hdr,
        )
        assert blk.status_code == 200
        assert blk.json()["is_active"] is False
        assert target_c.get("/api/auth/me").status_code == 401

        # Dashboard returns real counts
        dash = admin_c.get("/api/admin/dashboard")
        assert dash.status_code == 200
        assert dash.json()["totals"]["blocked_users"] >= 1
