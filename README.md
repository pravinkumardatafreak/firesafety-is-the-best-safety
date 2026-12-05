# Pyrova Project Readiness Copilot (MVP)

An evidence-linked fire-protection project intake, requirements review, and controlled engineering handoff workspace built from [Pyrova_Colakin_Capstone_Project_Guide.md](deliverables/Pyrova_Colakin_Capstone_Project_Guide.md).

> **Scope & Safety Notice:** This prototype organizes project evidence and supports early human review. It does **not** determine code compliance, create an engineered fire-protection design, or replace a licensed engineer, fire-safety professional, authority, or approved fire strategy. **Not for construction, procurement, or authority submission.**

## Features Implemented

- **Stage A — Enquiry & Project Setup:** Creates project intakes with `country_jurisdiction`, `state_territory`, `building_use_classification`, `applicable_code_edition`, and `fire_strategy_status` explicitly defaulted to `UNVERIFIED` until a human confirms them.
- **Stage B — Immutable ELT & Document Register:** Preserves uploaded originals verbatim by SHA-256 checksum under `data/storage/originals/`, supports superseding revisions (`Rev A` -> `Rev B`), extracts DXF metadata/layers/XREFs/TEXT/MTEXT + SVG preview via `ezdxf` (plus a streaming scanner for >25 MB DXFs), extracts PDF pages via `pypdf` with empty/scanned page `NEEDS_OCR` flagging, and extracts line-numbered text/markdown/CSV/JSON with prompt-injection pattern flagging.
- **Stage C — Evidence-Linked Requirements & Gap Review:** Proposes candidate system scope, cited codes/standards, occupancy indicators, performance numbers, missing XREFs, and unverified status gaps—each linked to exact source citations (`filename`, `revision`, `page/layer/handle`). Reviewers can `Accept/Verify`, `Edit`, `Flag Conflict`, `Reject`, or `Raise Clarification`.
- **Stage D — Clarifications & Decision Log:** Tracks questions, owners, due dates, responses, and scope-impact decisions.
- **Stage E — Controlled Handoff Pack Exports:** Exports JSON, CSV, and PDF review packs with safety watermarks, document register, citations, clarifications, and audit trail.
- **Stage F — Pyrova 11-Stage Workflow, CAD Drafting & Role Views:**
  - **11-Stage Pipeline (Phase A: Stages 1–6 Enquiry; Phase B: Stages 7–11 Delivery)** with Jurisdiction Pack locking (`NCC / AS (Australia)`, `NFPA 13/72`, `UAE FLSC 2018`, `NBC 2016 (India)`).
  - **Pyrova Standard CAD Layers (`FP-SPRK`, `FP-PIPE`, `FP-SIZE` Ø25–Ø100, `FA-SMOKE`, `FA-MCP`, `FA-ALARM-LOOP`, `VE-SPKR`, `FH-REEL`, `CA-AGENT`, `EL-EXIT`, `DIM`)** with streaming `BLOCK`/`INSERT` expansion for >25 MB DXFs, schedule-table filtering, wall clearance, MEP clash avoidance, A\* egress routing, and remote-head hydraulic check.
  - **4 Role-Based Output Views:** Design Engineer CAD Studio (with 2FA Named Engineer Sign-Off & Stamp), Estimator Auto-BOQ (Contractor Catalogue match ≥85%), Commercial Manager Guardrails (margin floor & value threshold), and Bid & Spec Audit (clause coverage, spec-vs-addendum conflicts, and optional Google AI Studio Gemini review).
- **Multi-Tenant Isolation & Audit Trail:** Enforces `X-Tenant-Id` checks across all routes and records every state change with an actor, role, and `trace_id`.

## Google AI Studio Integration

Set `GEMINI_API_KEY` in your environment (or paste it in the **Bid & Spec Audit** tab's Google AI Studio input) to run on-demand Gemini 2.5 Flash review over extracted clauses and CAD summaries.

## GitHub & GitHub Pages (`github.io`) Deployment

Because GitHub Pages hosts static files only (and does not execute the Python FastAPI + `ezdxf` backend), this repo includes a self-contained interactive static site in [`docs/`](docs/) plus [`.github/workflows/pages.yml`](.github/workflows/pages.yml):

1. Initialize and push to your GitHub repository:
   ```powershell
   git init
   git add .
   git commit -m "Pyrova Fire-Safety CAD Copilot MVP"
   git branch -M main
   git remote add origin https://github.com/<YOUR_USERNAME>/<YOUR_REPO>.git
   git push -u origin main
   ```
2. In your GitHub repository, open **Settings → Pages → Build and deployment → Source** and select **GitHub Actions** (or **Deploy from a branch → `main` / `/docs`**).
3. Your interactive demo will publish to `https://<YOUR_USERNAME>.github.io/<YOUR_REPO>/`. For live `.dxf`/`.pdf` uploads, run `python run.py` locally or deploy the FastAPI backend to Cloud Run / Render / Railway.

## Quick Start

1. **Run the server:**
   ```powershell
   python run.py
   ```
   Then open `http://127.0.0.1:8000` in your browser.
2. **Load the supplied sample deliverables:** Click **Load Sample Workspace Pack** in the left sidebar to ingest the sample files in `deliverables/` into a demo project without altering the originals.
3. **Run the automated test suite:**
   ```powershell
   python -m pytest -v
   ```
