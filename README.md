# JanSahayak AI

> **The Right Government Scheme, For Every Citizen.**

An agentic AI + RAG assistant that helps citizens find government schemes, check eligibility with transparent rules, see the documents they need, and understand how to apply, in **English and Telugu**.

Built by **Team NEXORA** for **Innovision AP 2026** (Theme: *Agentic AI & RAG for Smart Government Services*).

> **Important:** All bundled schemes are fictional **DEMO data**. Do not present them as real. See [Adding a real scheme](#adding-a-real-scheme) to use official data.

---

## Table of Contents

1. [Problem Statement](#problem-statement)
2. [Solution Overview](#solution-overview)
3. [Key Features](#key-features)
4. [System Architecture](#system-architecture)
5. [RAG Pipeline](#rag-pipeline)
6. [Tech Stack](#tech-stack)
7. [Project Structure](#project-structure)
8. [Getting Started](#getting-started)
9. [Configuration (Gemini)](#configuration-gemini)
10. [Using the App](#using-the-app)
11. [Adding a Real Scheme](#adding-a-real-scheme)
12. [Testing](#testing)
13. [Responsible AI and Safety](#responsible-ai-and-safety)
14. [Limitations](#limitations)
15. [Troubleshooting](#troubleshooting)
16. [Demo Script (3 minutes)](#demo-script-3-minutes)
17. [Future Scope](#future-scope)
18. [Team](#team)

---

## Problem Statement

Citizens struggle to identify suitable government schemes because eligibility, documents, benefits and application steps are scattered across websites and lengthy PDFs.

- Information is fragmented across many portals and long PDF guidelines.
- Eligibility rules are hard to interpret, so people miss schemes they qualify for.
- Required documents are unclear, causing rejected or delayed applications.
- Most guidance is not available in simple, local-language terms.

## Solution Overview

JanSahayak AI lets a citizen describe their situation in simple language and get a personalized answer covering:

- which schemes fit them,
- why they do or do not qualify,
- which documents to carry,
- where and how to apply,
- with **source references** to official documents.

## Key Features

| Feature | Description |
|---|---|
| Multilingual assistant | Ask in English or Telugu by text; voice input where the browser supports it |
| Smart scheme finder | Matches schemes to age, occupation, income, location and need |
| AI eligibility checker | Rule-based checks that explain why you may or may not qualify |
| Document assistance | Shows required documents, accepts PDF uploads, flags missing ones |
| RAG knowledge search | Answers from scheme PDFs with citation chips |
| Application guidance | Step-by-step explanation of where and how to apply |
| Live agent view | Shows which agents ran for each question |
| Safe fallback | If no source is found, the system says so instead of guessing |

## System Architecture

```
Citizen (React web app: text, voice, PDF upload)
        |
        v
AI Orchestrator Agent (LangGraph)   <- selects agents using keyword rules
        |
        +--> Scheme Finder        finds relevant schemes
        +--> Eligibility Checker  plain-Python rule engine
        +--> Document Assistant   checks document lists
        +--> Application Guide    explains application steps
        |
        v
RAG Retrieval System  --> searches passages from government PDFs
        |
        v
Government Knowledge Base: PDFs + embeddings + FAISS vector store
        |
        v
Final personalized answer: schemes, eligibility, documents, official sources
```

**Design decisions**

- The orchestrator picks agents with keyword rules; unneeded agents are skipped.
- **Eligibility is plain Python**, not an LLM, so decisions are transparent and repeatable.
- **Gemini only words the final answer.** Citation chips are built from stored metadata, not generated text.
- Without a Gemini key, the app still runs offline with keyword search and template answers.

## RAG Pipeline

1. Collect official scheme PDFs (`data/schemes/`)
2. Extract text with PyPDF
3. Split text into meaningful chunks
4. Generate embeddings
5. Store them in a FAISS vector database
6. Retrieve passages relevant to the question
7. Gemini answers using those passages, with source references

## Tech Stack

| Layer | Technology |
|---|---|
| Frontend | React + Vite + Tailwind CSS |
| Backend | Python + FastAPI (REST + SSE) |
| AI model | Gemini API (optional) |
| Agents | LangGraph |
| RAG | LangChain + embeddings |
| Vector DB | FAISS |
| PDF extraction | PyPDF |
| Database | SQLite (agent status logs only) |

## Project Structure

```
JanSahayak-AI/
├── backend/
│   └── app/
│       ├── api/routes.py            REST and SSE endpoints
│       ├── core/                    Configuration and shared utilities
│       ├── eligibility/engine.py    Rule engine
│       ├── graph/workflow.py        LangGraph agents
│       └── rag/store.py             PDF ingestion and FAISS
├── frontend/
│   └── src/
│       ├── pages/                   The six screens
│       ├── i18n.ts                  English / Telugu text
│       ├── App.tsx
│       └── Landing.tsx
├── data/
│   ├── rules/                       Scheme definitions (JSON)
│   ├── schemes/                     Official scheme PDFs
│   └── vectorstore/                 FAISS index
├── run.py                           One-command launcher
├── .env                             Created on first run
└── README.md
```

## Getting Started

### Prerequisites

- **Python 3.11 to 3.13** (tick *Add to PATH* on Windows)
- **Node.js LTS**
- Internet access on the first run (packages are downloaded)

### Run in VS Code

1. Clone or unzip the project:
   ```bash
   git clone https://github.com/Prasannalankadi01/Jansahayak-AI.git
   ```
2. In VS Code choose **File > Open Folder** and select the project folder.
3. Open **Terminal > New Terminal** and run:
   ```bash
   python run.py          # macOS/Linux: python3 run.py
   ```
   You can also press **Ctrl+Shift+B**.
4. Open the app:
   - App: http://localhost:5173
   - API docs: http://localhost:8000/docs

## Configuration (Gemini)

Gemini is optional. To turn it on, put your key and model names in `.env` (created on first run), then restart.

```env
GEMINI_API_KEY=your_key_here
```

> Never commit `.env`. It is listed in `.gitignore`.

**Privacy note:** With Gemini on, your question and the retrieved scheme text are sent to Google. Profile fields and uploaded files are **not** sent. Without a key, the app runs fully offline with keyword search and template answers.

## Using the App

The app has six screens:

| Screen | Purpose |
|---|---|
| Home | Overview and entry point |
| My Profile | Enter age, state, occupation, income, etc. |
| AI Assistant | Ask questions in English or Telugu, with live agents and citations |
| Schemes | Browse schemes and see Eligible / Not eligible / Needs verification |
| Documents | Required-document checklist and PDF upload |
| How to Apply | Application timeline and verification warning |

Use the language toggle to switch between English and Telugu. Check Gemini's wording against the cited pages.

## Adding a Real Scheme

1. Save the official PDF as `data/schemes/my-scheme.pdf` (a text PDF, not a scan).
2. Add `data/rules/my_scheme.json`, a list shaped like `demo_schemes.json`, with:
   - a new `id`,
   - `"demo": false`,
   - `"source_document": "my-scheme.pdf"`,
   - the official `https` link,
   - no `pages` field.
3. Each rule needs the real `source_page` and `"verification": "verified"`, set **only after someone has checked it against the PDF**. Other rules show *Needs verification*.
4. If a scheme has conditions the rules do not cover, add them as **unverified** rules so it is never wrongly shown as *Eligible*.
5. Restart the app.
6. Once all data is real, remove `demo_schemes.json` and update the DEMO banner and landing figures (`frontend/src/i18n.ts`, `App.tsx`, `Landing.tsx`).

## Testing

```bash
cd backend
../.venv/bin/python -m pytest -q          # macOS/Linux
..\.venv\Scripts\python -m pytest -q      # Windows
```

## Responsible AI and Safety

- **Grounded answers:** responses are built from retrieved official passages, with citations.
- **Safe fallback:** if no source is found, the system says so instead of guessing.
- **Transparent eligibility:** decisions come from explicit rules, not LLM judgment.
- **Verification status:** unverified rules are labelled *Needs verification*.
- **Privacy:** no login; the profile stays in the browser; uploads are discarded after the readability check.

## Limitations

- No login. The profile stays in the browser; SQLite stores only agent status logs.
- Uploads are checked as readable PDFs and discarded. Contents are not verified.
- Voice input needs a supporting browser such as Chrome, and internet.
- Telugu keyword search is basic when offline. Telugu PDFs may extract poorly.
- It cannot submit applications or track their status.
- Bundled schemes are demo data until replaced with verified official data.

## Troubleshooting

| Problem | Fix |
|---|---|
| `python` not found | Reinstall with *Add to PATH*, or use `py run.py` |
| Port 8000 or 5173 busy | Close the other program using it |
| "Could not reach the server" | Check the terminal for backend errors |
| Package install fails | Use Python 3.12, delete `.venv`, run again |

## Demo Script (3 minutes)

| Time | Step |
|---|---|
| 20s | **Problem:** scheme information is scattered and hard to understand |
| 30s | **Profile:** age 22, Andhra Pradesh, student, income 100000 |
| 60s | **Assistant:** ask the student question; point out the live agents and citations |
| 30s | **Schemes:** change income to 300000 in the profile and show *Not eligible* |
| 20s | **Documents:** upload PDFs, show the progress ring |
| 10s | **Apply:** timeline and verification warning |
| 10s | **Impact:** Telugu switch and what real official data would add |

## Future Scope

- Verified real data for Andhra Pradesh and Central schemes (scholarships, farmer support, welfare)
- Login and saved applications with status tracking
- More Indian languages
- Stronger Telugu PDF extraction
- Integration with IBM watsonx.ai

## Team

**Team NEXORA**, Department of Artificial Intelligence & Machine Learning, Bonam Venkata Chalamayya Engineering College

| Member | Area |
|---|---|
| P. Teja Jayasri | Team member |
| S. Lavanya | Team member |
| L. Prasanna | Team member |
| V. SriDevi | Team member |

Suggested work split: Frontend (`frontend/`), Backend (`api/`, `core/`), AI/RAG (`graph/`, `rag/`), Quality and data (`eligibility/`, `data/`, tests).

---

*Built for Innovision AP 2026.*