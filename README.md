# Pyrova Fire-Safety CAD & Readiness Copilot

An evidence-linked fire-protection project intake, 11-stage workflow, multi-agent CAD drafting studio, Auto-BOQ estimator, and controlled engineering handoff workspace inspired by [Pyrova](https://pyrova.colakin.ai/).

- **Live Static Web Demo (GitHub Pages):** https://pravinkumardatafreak.github.io/firesafety-is-the-best-safety/
- **GitHub Repository:** https://github.com/pravinkumardatafreak/firesafety-is-the-best-safety

> **Scope & Safety Notice:** This prototype organizes project evidence and drafts concept fire-safety CAD layouts for early engineering review. It does **not** determine code compliance, replace hydraulic/smoke calculations, or substitute for a licensed fire-protection engineer or approved fire strategy. **Not for construction, procurement, or authority submission.**

---

## Project Structure

```text
app/
  config.py                      # Paths, limits, roles, safety notice
  database.py                    # SQLite + SQLAlchemy engine & additive migrations
  models.py                      # Tenant, Project, Document, Revision, ExtractionRun, EvidenceItem, Requirement, Clarification, GeneratedDrawing, AuditEvent
  schemas.py                     # Pydantic request/response contracts
  main.py                        # FastAPI API routes, tenant/role guardrails, static UI serving
  services/
    ai_copilot.py                # Optional Google AI Studio review (gemini-3.5-flash-lite + fallback)
    boq_commercial.py            # Contractor Catalogue BOQ matching (>=85% target) & Commercial Manager guardrails
    cad_fire_agents.py           # 5-agent CAD engine (GeometryCluster, CodeRules, Suppression/Pipe, Hydrant/A* Egress, DXF/SVG QA)
    dxf_extractor.py             # ezdxf + streaming >25 MB DXF extractor + SVG preview
    elt_pipeline.py              # Immutable SHA-256 original storage + ELT orchestration
    exporter.py                  # Controlled Handoff Pack exports (JSON, CSV, ReportLab PDF)
    pdf_text_extractor.py        # pypdf native text extraction + NEEDS_OCR & untrusted-text flagging
    requirement_proposer.py      # Evidence-linked requirement proposals & spec-vs-addendum conflict detection
    storage.py                   # Path-safe local file store
static/                          # Full FastAPI web client (7 tabs, live 5-step guide, drag-and-drop upload, pan/zoom CAD)
docs/                            # Static GitHub Pages site + pre-computed demo_data.json (all 6 deliverable DXFs + 8-file manifest)
deliverables/                    # Capstone guide, README_MVP.txt, coordination DXFs, and architectural XREF sources
tests/
  test_elt_and_workflow.py       # 8-test pytest integration suite
.github/workflows/pages.yml      # Automated GitHub Pages deployment from docs/
run.py                           # Local FastAPI/Uvicorn launcher (http://127.0.0.1:8000)
requirements.txt                 # Python dependencies
```

---

## Key Capabilities

1. **11-Stage End-to-End Project Path:** Phase A (Stages 1–6: Enquiry In → Fire Code Lock → Requirements & Clarifications → Design & Quantities → BOM & Price → Approval & Quote) and Phase B (Stages 7–11: Detailed Design → Authority Submission → IFC & Shop Drawings → Material Submittals → As-Built & Handover).
2. **Immutable ELT & Evidence Traceability:** Preserves originals verbatim by SHA-256 checksum, tracks current vs. superseded revisions, flags scanned PDF pages (`NEEDS_OCR`) and untrusted prompt patterns, and keeps regulatory context `UNVERIFIED` until confirmed by a reviewer.
3. **5-Agent CAD Drafting Studio (Pyrova Layers):**
   - Supports **Jurisdiction Packs:** `NCC / AS (Australia)`, `NFPA (NFPA 13 / 72)`, `UAE FLSC 2018`, `NBC 2016 (India)`.
   - Streams massive DXFs (>25 MB, including 164 MB `OAB-25A09`) with `BLOCK`/`INSERT` expansion, filters coordinate outliers and schedule-table noise, enforces wall clearance, avoids mechanical/duct clashes, and runs wall-aware **A\* egress routing**.
   - Outputs AutoCAD `R2010` `.dxf` drawings with standard layers (`A-WALL`, `A-ANNO`, `FP-SPRK`, `FP-PIPE`, `FP-SIZE` `Ø25`–`Ø100`, `FA-SMOKE`, `FA-MCP`, `FA-ALARM-LOOP`, `VE-SPKR`, `FH-REEL`, `CA-AGENT`, `EL-EXIT`, `DIM`, `NCC-TRAVEL-ALERT`), a preliminary remote-head hydraulic check, and a stamped `AU FIRE SAFETY DRAFT` paper-space sheet.
4. **4 Role-Based Output Views & Governance Gates:**
   - **Design Engineer View:** Interactive pan/zoom CAD viewer, 14 layer toggles, symbol inspector, and Named Engineer 2FA Sign-Off gate.
   - **Estimator & Commercial Manager View:** Auto-BOQ matched against Contractor Catalogue with editable margins and Commercial Floor / Value Threshold guardrails.
   - **Bid & Spec Audit View:** Clause review coverage, spec-vs-addendum conflict cards, and optional **Google AI Studio** (`gemini-3.5-flash-lite`) review.

---

## Quick Start (Local Full-Stack Server)

```powershell
pip install -r requirements.txt
python run.py
```

Open **http://127.0.0.1:8000/** in Chrome to upload custom `.dxf`, `.pdf`, or `.txt` files, load the workspace deliverables pack, draft `.dxf` drawings, and export JSON/CSV/PDF handoff packs.

### Google AI Studio Setup (Optional)

Set `GEMINI_API_KEY` in your shell before running `python run.py`, or paste your key in the **Bid & Spec Audit** tab's Google AI Studio form (uses `gemini-3.5-flash-lite` with automatic fallback).

### Automated Tests

```powershell
python -m pytest -v
```
