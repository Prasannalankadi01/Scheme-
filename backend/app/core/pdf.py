"""Minimal pure-Python PDF summary generator for saved citizen applications."""
from __future__ import annotations

import textwrap
from typing import Any


def _ascii_safe(value: Any) -> str:
    text = str(value or "").replace("₹", "Rs. ").replace("–", "-").replace("—", "-")
    text = text.replace("“", '"').replace("”", '"').replace("’", "'").replace("‘", "'")
    return text.encode("latin-1", errors="ignore").decode("latin-1")


def _pdf_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _mask_aadhaar(value: Any) -> str:
    digits = "".join(ch for ch in str(value or "") if ch.isdigit())
    if len(digits) == 12:
        return f"XXXX-XXXX-{digits[-4:]}"
    return _ascii_safe(value)


def build_application_pdf(app_record: dict) -> bytes:
    """Build a valid multi-line A4 PDF summary for an application record."""
    lines: list[tuple[bool, str]] = [
        (True, "JanSahayak AI - Application Summary"),
        (False, f"Application ID: {app_record['application_id']}"),
        (False, f"Status: {app_record['status']}    Date: {app_record['created_at'][:10]}"),
        (False, "Note: Your application is saved in JanSahayak AI. Final submission is on the official portal."),
        (False, "-" * 78),
        (True, "Scheme Details"),
        (False, f"Scheme: {app_record['scheme_name']}"),
        (False, f"Level / Jurisdiction: {app_record['scheme_level']} - {app_record['scheme_state']}"),
        (False, f"Eligibility Result: {app_record['eligibility_status']}"),
    ]
    if app_record.get("official_apply_url"):
        lines.append((False, f"Official Apply Portal: {app_record['official_apply_url']}"))
    if app_record.get("myscheme_url"):
        lines.append((False, f"MyScheme Reference: {app_record['myscheme_url']}"))

    lines.extend([(False, ""), (True, "Applicant & Application Details")])
    form_data = app_record.get("form_data") or {}
    for key, val in form_data.items():
        if val in (None, "", []):
            continue
        label = key.replace("_", " ").title()
        display = _mask_aadhaar(val) if "aadhaar" in key.lower() else val
        lines.append((False, f"{label}: {display}"))

    lines.extend([(False, ""), (True, "Documents Checklist")])
    docs = app_record.get("uploaded_docs") or []
    if not docs:
        lines.append((False, "No scheme document checklist items recorded."))
    else:
        for doc in docs:
            status = f"Uploaded ({doc['filename']})" if doc.get("filename") else "Missing / Not uploaded"
            lines.append((False, f"- {doc.get('name', doc.get('id', 'Document'))}: {status}"))

    wrapped: list[tuple[bool, str]] = []
    for bold, raw in lines:
        safe = _ascii_safe(raw)
        if not safe:
            wrapped.append((bold, ""))
            continue
        for chunk in textwrap.wrap(safe, width=82, break_long_words=True) or [""]:
            wrapped.append((bold, chunk))

    lines_per_page = 46
    pages_lines = [
        wrapped[i:i + lines_per_page]
        for i in range(0, max(1, len(wrapped)), lines_per_page)
    ]

    objects: list[bytes] = []

    def add_obj(body: str | bytes) -> int:
        data = body.encode("latin-1") if isinstance(body, str) else body
        objects.append(data)
        return len(objects)

    font_regular = add_obj("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    font_bold = add_obj("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>")
    pages_id = add_obj("")  # placeholder replaced below

    page_ids: list[int] = []
    for page_chunk in pages_lines:
        cmds = ["BT", "/F1 10 Tf", "48 790 Td"]
        for idx, (bold, text) in enumerate(page_chunk):
            if idx == 0 and bold:
                cmds.append("/F2 13 Tf")
            elif bold:
                cmds.append("/F2 11 Tf")
            else:
                cmds.append("/F1 10 Tf")
            cmds.append(f"({_pdf_escape(text)}) Tj")
            cmds.append("0 -16 Td")
        cmds.append("ET")
        stream = "\n".join(cmds).encode("latin-1")
        content_id = add_obj(
            f"<< /Length {len(stream)} >>\nstream\n".encode("latin-1") + stream + b"\nendstream"
        )
        page_id = add_obj(
            f"<< /Type /Page /Parent {pages_id} 0 R /MediaBox [0 0 595 842] "
            f"/Resources << /Font << /F1 {font_regular} 0 R /F2 {font_bold} 0 R >> >> "
            f"/Contents {content_id} 0 R >>"
        )
        page_ids.append(page_id)

    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects[pages_id - 1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("latin-1")
    catalog_id = add_obj(f"<< /Type /Catalog /Pages {pages_id} 0 R >>")

    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj_num, body in enumerate(objects, 1):
        offsets.append(len(out))
        out.extend(f"{obj_num} 0 obj\n".encode("latin-1"))
        out.extend(body)
        out.extend(b"\nendobj\n")

    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("latin-1"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    out.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\n"
        f"startxref\n{xref_pos}\n%%EOF\n".encode("latin-1")
    )
    return bytes(out)
