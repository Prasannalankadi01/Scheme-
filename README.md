# JanSahayak AI
*The Right Government Scheme, For Every Citizen.*

Agentic AI + RAG assistant that finds government schemes, checks eligibility with
transparent rules, lists documents and explains how to apply. English and Telugu.

> **All bundled schemes are fictional DEMO data.** Do not present them as real.

## Run in VS Code
1. Install **Python 3.11-3.13** (tick *Add to PATH*) and **Node.js LTS**.
2. Unzip, then *File > Open Folder* and choose `JanSahayak-AI`.
3. *Terminal > New Terminal*, then `python run.py` (macOS/Linux: `python3 run.py`),
   or press **Ctrl+Shift+B**. The first run downloads packages, so it needs internet.
4. Open http://localhost:5173. API docs: http://localhost:8000/docs.

## Turn on Gemini (optional)
Put your key and model names in `.env` (created on first run), then restart.
Without them the app runs offline with keyword search and template answers.
With Gemini on, your question and retrieved scheme text are sent to Google.
Profile fields and uploaded files are not sent.

## Architecture
```mermaid
flowchart LR
  UI[React UI] -- SSE --> API[FastAPI] --> O[Orchestrator]
  O --> F[Scheme Finder] --> E[Eligibility] --> D[Documents] --> G[Guide] --> R[Answer]
  F --> V[(FAISS)]
  E --> J[(Rule JSON)]
```
The orchestrator selects agents using keyword rules; unneeded agents are skipped.
Eligibility is plain Python. Gemini only words the final answer; citation chips are
built from stored metadata. Check Gemini's wording against the cited pages.

## Folders
| Path | Contents |
|---|---|
| `backend/app/graph/workflow.py` | LangGraph agents |
| `backend/app/eligibility/engine.py` | Rule engine |
| `backend/app/rag/store.py` | PDF ingestion and FAISS |
| `backend/app/api/routes.py` | REST and SSE endpoints |
| `frontend/src/pages` | The six screens |
| `data/rules` | Scheme definitions (JSON) |
| `data/schemes` | Official PDFs |

## Add a real scheme
1. Save the official PDF as `data/schemes/my-scheme.pdf` (text PDF, not a scan).
2. Add `data/rules/my_scheme.json`: a list shaped like `demo_schemes.json`, with a
   new `id`, `"demo": false`, `"source_document": "my-scheme.pdf"`, the official
   `https` link, and no `pages` field.
3. Each rule needs the real `source_page` and `"verification": "verified"`,
   only after someone has checked it against the PDF. Other rules show
   *Needs verification*. If a scheme has conditions the rules do not cover, add
   them as unverified rules so it is never wrongly shown as *Eligible*.
4. Restart. Remove `demo_schemes.json` and update the DEMO banner and landing
   figures (`frontend/src/i18n.ts`, `App.tsx`, `Landing.tsx`) once all data is real.

## Tests
`cd backend` then `../.venv/bin/python -m pytest -q`
(Windows: `..\.venv\Scripts\python -m pytest -q`).

## Limits of this prototype
- No login. The profile stays in the browser; SQLite stores only agent status logs.
- Uploads are checked as readable PDFs and discarded. Contents are **not** verified.
- Voice input needs a supporting browser such as Chrome, and internet.
- Telugu keyword search is basic offline. Telugu PDFs may extract poorly.
- It cannot submit applications or track their status.

## Troubleshooting
| Problem | Fix |
|---|---|
| `python` not found | Reinstall with *Add to PATH*, or use `py run.py` |
| Port 8000 or 5173 busy | Close the other program using it |
| "Could not reach the server" | Check the terminal for backend errors |
| Package install fails | Use Python 3.12, delete `.venv`, run again |

## 3-minute demo
1. Problem (20s): scheme information is scattered and hard to understand.
2. Profile (30s): age 22, Andhra Pradesh, student, income 100000.
3. Assistant (60s): ask the student question; point out the live agents and citations.
4. Schemes (30s): change income to 300000 in the profile and show *Not eligible*.
5. Documents (20s): upload PDFs, show the progress ring.
6. Apply (10s): timeline and verification warning.
7. Impact (10s): Telugu switch and what real official data would add.

## Team split
Frontend: `frontend/` · Backend: `api/`, `core/` · AI/RAG: `graph/`, `rag/` ·
Quality and data: `eligibility/`, `data/`, tests.
