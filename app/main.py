from __future__ import annotations

import html
import json
import re
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from email.parser import BytesParser
from email.policy import default as email_default
from pathlib import Path

import ezdxf
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.config import DELIVERABLES_DIR, MAX_UPLOAD_BYTES, PARSER_VERSION, ROLES, SAFETY_DISCLAIMER, STATIC_DIR, ensure_directories
from app.database import SessionLocal, get_db, init_db
from app.models import (
    AuditEvent,
    Clarification,
    Document,
    DocumentRevision,
    EvidenceItem,
    ExtractionRun,
    GeneratedDrawing,
    Project,
    Requirement,
    ReviewDecision,
    Tenant,
)
from app.schemas import (
    ClarificationCreate,
    ClarificationUpdate,
    CommercialApproveRequest,
    DraftFireSafetyRequest,
    EngineerSignoffRequest,
    ProjectContextUpdate,
    ProjectCreate,
    RequirementCreate,
    RequirementDecisionRequest,
    SampleLoadRequest,
    StageUpdateRequest,
)
from app.services.ai_copilot import run_gemini_copilot_review
from app.services.boq_commercial import build_estimator_boq
from app.services.cad_fire_agents import (
    HAZARD_SPRINKLER_SPACING_M,
    JURISDICTION_PACKS,
    NCC_CLASS_DEFAULTS,
    AustralianCodeSpec,
    run_australian_fire_safety_agents,
)
from app.services.elt_pipeline import UploadValidationError, ingest_document_bytes, record_audit
from app.services.exporter import build_handoff_payload, render_handoff_csv, render_handoff_pdf
from app.services.requirement_proposer import generate_proposals_for_project
from app.services.storage import (
    allocate_generated_dxf_path,
    resolve_derived_path,
    resolve_original_path,
    save_preview_svg,
)


def _ensure_default_tenants() -> None:
    db = SessionLocal()
    try:
        for tid, name in (
            ("tenant-default", "Pyrova Demo Contractor (Tenant A)"),
            ("tenant-secondary", "Isolated Secondary Contractor (Tenant B)"),
        ):
            if not db.get(Tenant, tid):
                db.add(Tenant(id=tid, name=name, policy_notes="Prototype isolated tenant"))
        db.commit()
    finally:
        db.close()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    ensure_directories()
    init_db()
    _ensure_default_tenants()
    yield


app = FastAPI(
    title="Pyrova Project Readiness Copilot",
    version=PARSER_VERSION,
    description="Evidence-linked fire-protection project intake, requirements review, and controlled engineering handoff.",
    lifespan=lifespan,
)

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


def get_actor_context(
    x_tenant_id: str = Header(default="tenant-default"),
    x_actor_name: str = Header(default="Alex Morgan"),
    x_actor_role: str = Header(default="Estimator"),
) -> dict[str, str]:
    """Read local demo actor/tenant headers (prototype lacks JWT auth; upgrade before multi-user deployment)."""
    role = x_actor_role if x_actor_role in ROLES else "Estimator"
    return {
        "tenant_id": x_tenant_id.strip() or "tenant-default",
        "actor": x_actor_name.strip() or "Anonymous Reviewer",
        "actor_role": role,
    }


def _require_roles(ctx: dict[str, str], allowed_roles: set[str], action_label: str) -> None:
    if ctx["actor_role"] not in allowed_roles:
        allowed_str = ", ".join(sorted(allowed_roles))
        raise HTTPException(
            status_code=403,
            detail=f"Role '{ctx['actor_role']}' is not permitted for {action_label}. Allowed roles: {allowed_str}.",
        )


def _get_project_checked(
    db: Session, project_id: str, ctx: dict[str, str], action_attempted: str = "READ_PROJECT"
) -> Project:
    proj = db.get(Project, project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found.")
    if proj.tenant_id != ctx["tenant_id"]:
        record_audit(
            db,
            tenant_id=proj.tenant_id,
            project_id=proj.id,
            actor=ctx["actor"],
            actor_role=ctx["actor_role"],
            action="UNAUTHORIZED_TENANT_ACCESS_DENIED",
            object_type="Project",
            object_id=proj.id,
            detail={"attempted_by_tenant": ctx["tenant_id"], "action": action_attempted},
        )
        db.commit()
        raise HTTPException(status_code=403, detail="Cross-tenant access denied and logged.")
    return proj


PYROVA_11_STAGES = [
    {"num": 1, "phase": "Phase A: Enquiry", "name": "Enquiry In"},
    {"num": 2, "phase": "Phase A: Enquiry", "name": "Fire Code Lock"},
    {"num": 3, "phase": "Phase A: Enquiry", "name": "Requirements & Clarifications"},
    {"num": 4, "phase": "Phase A: Enquiry", "name": "Design & Quantities"},
    {"num": 5, "phase": "Phase A: Enquiry", "name": "BOM & Price"},
    {"num": 6, "phase": "Phase A: Enquiry", "name": "Approval & Quote"},
    {"num": 7, "phase": "Phase B: Delivery", "name": "Detailed Design"},
    {"num": 8, "phase": "Phase B: Delivery", "name": "Authority Submission"},
    {"num": 9, "phase": "Phase B: Delivery", "name": "IFC & Shop Drawings"},
    {"num": 10, "phase": "Phase B: Delivery", "name": "Material Submittals"},
    {"num": 11, "phase": "Phase B: Delivery", "name": "As-Built & Handover"},
]


def _serialize_project(p: Project) -> dict:
    return {
        "id": p.id,
        "tenant_id": p.tenant_id,
        "name": p.name,
        "client_name": p.client_name,
        "enquiry_reference": p.enquiry_reference,
        "owner": p.owner,
        "due_date": p.due_date,
        "country_jurisdiction": p.country_jurisdiction,
        "state_territory": p.state_territory,
        "building_use_classification": p.building_use_classification,
        "applicable_code_edition": p.applicable_code_edition,
        "fire_strategy_status": p.fire_strategy_status,
        "context_verified": p.context_verified,
        "context_verified_by": p.context_verified_by,
        "context_verified_at": p.context_verified_at.isoformat() if p.context_verified_at else None,
        "workflow_state": p.workflow_state,
        "stage_number": p.stage_number,
        "jurisdiction_pack": p.jurisdiction_pack,
        "engineer_approved_by": p.engineer_approved_by,
        "engineer_approved_at": p.engineer_approved_at.isoformat() if p.engineer_approved_at else None,
        "commercial_approved_by": p.commercial_approved_by,
        "commercial_approved_at": p.commercial_approved_at.isoformat() if p.commercial_approved_at else None,
        "created_at": p.created_at.isoformat(),
        "updated_at": p.updated_at.isoformat(),
    }


@app.get("/")
def serve_ui():
    index_path = STATIC_DIR / "index.html"
    if not index_path.exists():
        return JSONResponse({"message": "Pyrova Project Readiness Copilot API running. UI not built yet."})
    return FileResponse(str(index_path))


@app.get("/api/health")
def health():
    return {"status": "ok", "parser_version": PARSER_VERSION}


@app.get("/api/meta")
def metadata():
    sample_files = []
    if DELIVERABLES_DIR.exists():
        for p in sorted(DELIVERABLES_DIR.rglob("*")):
            if p.is_file() and p.suffix.lower() in (".dxf", ".txt", ".pdf", ".md"):
                sample_files.append(
                    {
                        "name": p.name,
                        "relative_path": p.relative_to(DELIVERABLES_DIR).as_posix(),
                        "size_bytes": p.stat().st_size,
                        "is_xref_source": "source_xrefs" in p.parts,
                    }
                )
    return {
        "safety_disclaimer": SAFETY_DISCLAIMER,
        "roles": ROLES,
        "parser_version": PARSER_VERSION,
        "sample_files": sample_files,
        "ncc_classes": NCC_CLASS_DEFAULTS,
        "jurisdiction_packs": JURISDICTION_PACKS,
        "stages": PYROVA_11_STAGES,
        "hazard_spacings": HAZARD_SPRINKLER_SPACING_M,
        "tenants": [
            {"id": "tenant-default", "name": "Pyrova Demo Contractor (Tenant A)"},
            {"id": "tenant-secondary", "name": "Isolated Secondary Contractor (Tenant B)"},
        ],
    }


@app.get("/api/projects")
def list_projects(db: Session = Depends(get_db), ctx: dict[str, str] = Depends(get_actor_context)):
    projects = db.scalars(
        select(Project).where(Project.tenant_id == ctx["tenant_id"]).order_by(Project.created_at.desc())
    ).all()
    out = []
    for p in projects:
        doc_count = len(db.scalars(select(Document.id).where(Document.project_id == p.id)).all())
        req_count = len(db.scalars(select(Requirement.id).where(Requirement.project_id == p.id)).all())
        open_clars = len(
            db.scalars(
                select(Clarification.id).where(
                    Clarification.project_id == p.id,
                    Clarification.status.in_(["OPEN", "AWAITING_RESPONSE"]),
                )
            ).all()
        )
        item = _serialize_project(p)
        item["stats"] = {"documents": doc_count, "requirements": req_count, "open_clarifications": open_clars}
        out.append(item)
    return {"projects": out}


@app.post("/api/projects", status_code=201)
def create_project(
    body: ProjectCreate,
    db: Session = Depends(get_db),
    ctx: dict[str, str] = Depends(get_actor_context),
):
    if not db.get(Tenant, ctx["tenant_id"]):
        db.add(Tenant(id=ctx["tenant_id"], name=ctx["tenant_id"]))
        db.flush()

    proj = Project(
        tenant_id=ctx["tenant_id"],
        name=body.name.strip(),
        client_name=body.client_name.strip() or "Unconfirmed",
        enquiry_reference=body.enquiry_reference.strip(),
        owner=body.owner.strip(),
        due_date=body.due_date,
    )
    db.add(proj)
    db.flush()

    generate_proposals_for_project(db, proj)
    record_audit(
        db,
        tenant_id=proj.tenant_id,
        project_id=proj.id,
        actor=ctx["actor"],
        actor_role=ctx["actor_role"],
        action="PROJECT_CREATED",
        object_type="Project",
        object_id=proj.id,
        detail={"name": proj.name},
    )
    db.commit()
    db.refresh(proj)
    return _serialize_project(proj)


@app.get("/api/projects/{project_id}")
def get_project_workspace(
    project_id: str,
    db: Session = Depends(get_db),
    ctx: dict[str, str] = Depends(get_actor_context),
):
    proj = _get_project_checked(db, project_id, ctx)

    docs = db.scalars(select(Document).where(Document.project_id == proj.id).order_by(Document.created_at)).all()
    revs = db.scalars(
        select(DocumentRevision).where(DocumentRevision.project_id == proj.id).order_by(DocumentRevision.uploaded_at.desc())
    ).all()
    runs = db.scalars(select(ExtractionRun).where(ExtractionRun.project_id == proj.id)).all()
    reqs = db.scalars(select(Requirement).where(Requirement.project_id == proj.id).order_by(Requirement.created_at)).all()
    clars = db.scalars(
        select(Clarification).where(Clarification.project_id == proj.id).order_by(Clarification.created_at.desc())
    ).all()
    evidences = db.scalars(select(EvidenceItem).where(EvidenceItem.project_id == proj.id)).all()
    decisions = db.scalars(
        select(ReviewDecision).where(ReviewDecision.project_id == proj.id).order_by(ReviewDecision.created_at.desc()).limit(50)
    ).all()
    audits = db.scalars(
        select(AuditEvent).where(AuditEvent.project_id == proj.id).order_by(AuditEvent.created_at.desc()).limit(60)
    ).all()
    drafts = db.scalars(
        select(GeneratedDrawing)
        .where(GeneratedDrawing.project_id == proj.id)
        .order_by(GeneratedDrawing.created_at.desc())
    ).all()

    run_by_rev = {r.document_revision_id: r for r in runs}
    rev_by_id = {r.id: r for r in revs}
    ev_by_id = {e.id: e for e in evidences}

    doc_list = []
    for doc in docs:
        doc_revs = []
        for r in [rv for rv in revs if rv.document_id == doc.id]:
            run = run_by_rev.get(r.id)
            doc_revs.append(
                {
                    "id": r.id,
                    "original_filename": r.original_filename,
                    "revision_label": r.revision_label,
                    "supersedes_revision_id": r.supersedes_revision_id,
                    "is_current": r.is_current,
                    "sha256_checksum": r.sha256_checksum,
                    "extension": r.extension,
                    "file_size_bytes": r.file_size_bytes,
                    "uploader": r.uploader,
                    "uploaded_at": r.uploaded_at.isoformat(),
                    "review_status": r.review_status,
                    "has_preview_svg": bool(r.preview_svg_key),
                    "extraction_run": (
                        {
                            "id": run.id,
                            "parser_name": run.parser_name,
                            "parser_version": run.parser_version,
                            "status": run.status,
                            "page_or_layout_count": run.page_or_layout_count,
                            "evidence_count": run.evidence_count,
                            "needs_ocr_pages": json.loads(run.needs_ocr_pages_json or "[]"),
                            "metadata": json.loads(run.metadata_json or "{}"),
                            "errors": json.loads(run.errors_json or "[]"),
                            "latency_ms": run.latency_ms,
                            "trace_id": run.trace_id,
                        }
                        if run
                        else None
                    ),
                }
            )
        doc_list.append(
            {
                "id": doc.id,
                "logical_name": doc.logical_name,
                "document_type": doc.document_type,
                "created_at": doc.created_at.isoformat(),
                "revisions": doc_revs,
            }
        )

    def _hydrate_citations(ev_ids: list[str]) -> list[dict]:
        out = []
        for eid in ev_ids:
            ev = ev_by_id.get(eid)
            if not ev:
                continue
            rv = rev_by_id.get(ev.document_revision_id)
            out.append(
                {
                    "id": ev.id,
                    "revision_id": ev.document_revision_id,
                    "filename": rv.original_filename if rv else "unknown",
                    "revision_label": rv.revision_label if rv else "?",
                    "is_current": rv.is_current if rv else False,
                    "source_type": ev.source_type,
                    "page_or_entity_ref": ev.page_or_entity_ref,
                    "cad_layer": ev.cad_layer,
                    "cad_location": ev.cad_location,
                    "excerpt": ev.normalized_text[:200],
                    "confidence": ev.confidence,
                    "flags": json.loads(ev.flags_json or "[]"),
                }
            )
        return out

    req_list = []
    for req in reqs:
        ev_ids = json.loads(req.evidence_ids_json or "[]")
        req_list.append(
            {
                "id": req.id,
                "category": req.category,
                "title": req.title,
                "statement": req.statement,
                "proposed_value": req.proposed_value,
                "origin": req.origin,
                "status": req.status,
                "uncertainty_note": req.uncertainty_note,
                "reviewer": req.reviewer,
                "reviewer_role": req.reviewer_role,
                "decision_rationale": req.decision_rationale,
                "evidence_ids": ev_ids,
                "citations": _hydrate_citations(ev_ids),
                "updated_at": req.updated_at.isoformat(),
            }
        )

    clar_list = []
    for c in clars:
        ev_ids = json.loads(c.evidence_ids_json or "[]")
        clar_list.append(
            {
                "id": c.id,
                "question": c.question,
                "category": c.category,
                "owner": c.owner,
                "due_date": c.due_date,
                "status": c.status,
                "linked_requirement_id": c.linked_requirement_id,
                "response_text": c.response_text,
                "decision_summary": c.decision_summary,
                "decided_by": c.decided_by,
                "citations": _hydrate_citations(ev_ids),
                "created_at": c.created_at.isoformat(),
                "updated_at": c.updated_at.isoformat(),
            }
        )

    return {
        "safety_disclaimer": SAFETY_DISCLAIMER,
        "project": _serialize_project(proj),
        "documents": doc_list,
        "requirements": req_list,
        "clarifications": clar_list,
        "evidence_total": len(evidences),
        "review_decisions": [
            {
                "id": d.id,
                "target_type": d.target_type,
                "target_id": d.target_id,
                "actor": d.actor,
                "actor_role": d.actor_role,
                "action": d.action,
                "rationale": d.rationale,
                "created_at": d.created_at.isoformat(),
            }
            for d in decisions
        ],
        "audit_events": [
            {
                "id": a.id,
                "actor": a.actor,
                "actor_role": a.actor_role,
                "action": a.action,
                "object_type": a.object_type,
                "object_id": a.object_id,
                "detail": json.loads(a.detail_json or "{}"),
                "trace_id": a.trace_id,
                "created_at": a.created_at.isoformat(),
            }
            for a in audits
        ],
        "generated_drawings": [
            {
                "id": g.id,
                "source_revision_id": g.source_revision_id,
                "source_filename": g.source_filename,
                "ncc_class": g.ncc_class,
                "hazard_class": g.hazard_class,
                "parameters": json.loads(g.parameters_json or "{}"),
                "agent_trace": json.loads(g.agent_trace_json or "[]"),
                "summary": json.loads(g.summary_json or "{}"),
                "created_by": g.created_by,
                "created_by_role": g.created_by_role,
                "engineer_signed_by": g.engineer_signed_by,
                "engineer_signed_at": g.engineer_signed_at.isoformat() if g.engineer_signed_at else None,
                "signoff_notes": g.signoff_notes,
                "created_at": g.created_at.isoformat(),
            }
            for g in drafts
        ],
    }


@app.patch("/api/projects/{project_id}/context")
def update_project_context(
    project_id: str,
    body: ProjectContextUpdate,
    db: Session = Depends(get_db),
    ctx: dict[str, str] = Depends(get_actor_context),
):
    proj = _get_project_checked(db, project_id, ctx, "UPDATE_CONTEXT")
    if body.mark_verified:
        _require_roles(ctx, {"Fire-Protection Engineer", "Project Manager", "Administrator"}, "context verification")
    proj.country_jurisdiction = body.country_jurisdiction.strip()
    proj.state_territory = body.state_territory.strip()
    proj.building_use_classification = body.building_use_classification.strip()
    proj.applicable_code_edition = body.applicable_code_edition.strip()
    proj.fire_strategy_status = body.fire_strategy_status

    has_unverified = any(
        val.upper() == "UNVERIFIED"
        for val in (
            proj.country_jurisdiction,
            proj.state_territory,
            proj.building_use_classification,
            proj.applicable_code_edition,
        )
    )
    proj.context_verified = bool(body.mark_verified and not has_unverified)
    if proj.context_verified:
        proj.context_verified_by = f"{ctx['actor']} ({ctx['actor_role']})"
        proj.context_verified_at = datetime.now(timezone.utc)
        # Resolve the auto-generated context gap if present
        ctx_gaps = db.scalars(
            select(Requirement).where(
                Requirement.project_id == proj.id,
                Requirement.title == "Project Regulatory & Fire-Strategy Context Unverified",
            )
        ).all()
        for g in ctx_gaps:
            g.status = "VERIFIED"
            g.reviewer = ctx["actor"]
            g.reviewer_role = ctx["actor_role"]
            g.decision_rationale = body.rationale or "Context explicitly confirmed by reviewer."
    else:
        proj.context_verified_by = None
        proj.context_verified_at = None

    db.add(
        ReviewDecision(
            project_id=proj.id,
            tenant_id=proj.tenant_id,
            target_type="PROJECT_CONTEXT",
            target_id=proj.id,
            actor=ctx["actor"],
            actor_role=ctx["actor_role"],
            action="CONTEXT_CONFIRMED" if proj.context_verified else "CONTEXT_UPDATED",
            rationale=body.rationale or "Updated project jurisdiction/code/strategy context",
        )
    )
    record_audit(
        db,
        tenant_id=proj.tenant_id,
        project_id=proj.id,
        actor=ctx["actor"],
        actor_role=ctx["actor_role"],
        action="PROJECT_CONTEXT_UPDATED",
        object_type="Project",
        object_id=proj.id,
        detail={"context_verified": proj.context_verified, "fire_strategy_status": proj.fire_strategy_status},
    )
    db.commit()
    db.refresh(proj)
    return _serialize_project(proj)


def _parse_upload_payload(content_type: str, body: bytes) -> tuple[str, bytes, str, str | None]:
    """Parse multipart/form-data (via stdlib email parser) or JSON base64 upload without requiring python-multipart."""
    ct_low = content_type.lower()
    if "multipart/form-data" in ct_low:
        raw_msg = f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("latin-1") + body
        msg = BytesParser(policy=email_default).parsebytes(raw_msg)
        filename = "upload.bin"
        file_bytes = b""
        revision_label = "Rev A"
        document_id: str | None = None
        for part in msg.iter_parts():
            name = part.get_param("name", header="content-disposition")
            if name == "file":
                filename = part.get_filename() or "upload.bin"
                payload = part.get_payload(decode=True)
                file_bytes = payload if payload is not None else b""
            elif name == "revision_label":
                val = part.get_content()
                if isinstance(val, str) and val.strip():
                    revision_label = val.strip()
            elif name == "document_id":
                val = part.get_content()
                if isinstance(val, str) and val.strip():
                    document_id = val.strip()
        return filename, file_bytes, revision_label, document_id

    if "application/json" in ct_low:
        import base64

        obj = json.loads(body.decode("utf-8"))
        filename = str(obj.get("filename") or "upload.bin")
        file_bytes = base64.b64decode(obj.get("content_base64") or "")
        revision_label = str(obj.get("revision_label") or "Rev A").strip() or "Rev A"
        doc_id = obj.get("document_id")
        return filename, file_bytes, revision_label, str(doc_id).strip() if doc_id else None

    raise HTTPException(status_code=415, detail="Expected multipart/form-data or application/json upload.")


@app.post("/api/projects/{project_id}/documents", status_code=201)
async def upload_document(
    project_id: str,
    request: Request,
    db: Session = Depends(get_db),
    ctx: dict[str, str] = Depends(get_actor_context),
):
    proj = _get_project_checked(db, project_id, ctx, "UPLOAD_DOCUMENT")
    cl_hdr = request.headers.get("content-length")
    if cl_hdr and cl_hdr.isdigit() and int(cl_hdr) > MAX_UPLOAD_BYTES + (2 * 1024 * 1024):
        raise HTTPException(
            status_code=413,
            detail=f"Upload exceeds maximum allowed size of {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.",
        )
    raw_body = await request.body()
    if len(raw_body) > MAX_UPLOAD_BYTES + (2 * 1024 * 1024):
        raise HTTPException(
            status_code=413,
            detail=f"Upload exceeds maximum allowed size of {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.",
        )
    content_type = request.headers.get("content-type", "")
    filename, data, revision_label, document_id = _parse_upload_payload(content_type, raw_body)
    try:
        doc, rev, run, new_reqs = ingest_document_bytes(
            db,
            project=proj,
            filename=filename,
            data=data,
            actor=ctx["actor"],
            actor_role=ctx["actor_role"],
            revision_label=revision_label,
            document_id=document_id,
        )
    except UploadValidationError as exc:
        record_audit(
            db,
            tenant_id=proj.tenant_id,
            project_id=proj.id,
            actor=ctx["actor"],
            actor_role=ctx["actor_role"],
            action="DOCUMENT_UPLOAD_REJECTED",
            object_type="Project",
            object_id=proj.id,
            detail={"filename": filename, "reason": str(exc)},
        )
        db.commit()
        raise HTTPException(status_code=400, detail=str(exc))

    return {
        "document_id": doc.id,
        "revision_id": rev.id,
        "revision_label": rev.revision_label,
        "sha256": rev.sha256_checksum,
        "extraction_run_id": run.id,
        "extraction_status": run.status,
        "evidence_count": run.evidence_count,
        "new_requirements_proposed": new_reqs,
        "errors": json.loads(run.errors_json or "[]"),
    }


@app.post("/api/projects/{project_id}/documents/load-samples")
def load_workspace_samples(
    project_id: str,
    body: SampleLoadRequest,
    db: Session = Depends(get_db),
    ctx: dict[str, str] = Depends(get_actor_context),
):
    proj = _get_project_checked(db, project_id, ctx, "LOAD_SAMPLES")
    candidates = [
        DELIVERABLES_DIR / "README_MVP.txt",
        DELIVERABLES_DIR / "Fire_Safety_MVP_Ground_Floor.dxf",
        DELIVERABLES_DIR / "Fire_Safety_MVP_Flooring_HONOR.dxf",
        DELIVERABLES_DIR / "Fire_Safety_MVP_OAB-25A09.dxf",
    ]
    if body.include_architectural_sources:
        candidates.extend(
            [
                DELIVERABLES_DIR / "source_xrefs" / "Flooring_HONOR_Architectural_Source.dxf",
                DELIVERABLES_DIR / "source_xrefs" / "Ground_Floor_Architectural_Source.dxf",
            ]
        )
    if body.include_massive_oab:
        candidates.append(DELIVERABLES_DIR / "source_xrefs" / "OAB-25A09_Fire_Existing_Architectural_Source.dxf")

    results = []
    for path in candidates:
        if not path.exists():
            continue
        doc, rev, run, new_reqs = ingest_document_bytes(
            db,
            project=proj,
            filename=path.name,
            data=path.read_bytes(),
            actor=ctx["actor"],
            actor_role=ctx["actor_role"],
            revision_label="Rev A",
        )
        results.append(
            {
                "filename": path.name,
                "document_id": doc.id,
                "revision_id": rev.id,
                "status": run.status,
                "evidence_count": run.evidence_count,
                "new_requirements": new_reqs,
            }
        )
    return {"loaded": results}


@app.post("/api/projects/{project_id}/cad-draft", status_code=201)
def draft_fire_safety_cad(
    project_id: str,
    body: DraftFireSafetyRequest,
    db: Session = Depends(get_db),
    ctx: dict[str, str] = Depends(get_actor_context),
):
    proj = _get_project_checked(db, project_id, ctx, "CAD_DRAFT_FIRE_SAFETY")

    source_path: Path | None = None
    source_filename = ""
    source_rev_id: str | None = None

    if body.revision_id:
        rev = db.get(DocumentRevision, body.revision_id)
        if not rev or rev.project_id != proj.id or rev.tenant_id != proj.tenant_id:
            raise HTTPException(status_code=404, detail="Selected document revision not found in project.")
        if rev.extension.lower() != ".dxf":
            raise HTTPException(status_code=400, detail="Agentic CAD drafting requires a .dxf source drawing.")
        source_path = resolve_original_path(rev.storage_key)
        source_filename = rev.original_filename
        source_rev_id = rev.id
    elif body.workspace_sample_path:
        base_dir = DELIVERABLES_DIR.resolve()
        candidate = (base_dir / body.workspace_sample_path).resolve()
        if not candidate.is_relative_to(base_dir) or not candidate.is_file():
            raise HTTPException(status_code=404, detail="Workspace sample DXF not found.")
        if candidate.suffix.lower() != ".dxf":
            raise HTTPException(status_code=400, detail="Selected workspace file is not a .dxf file.")
        source_path = candidate
        source_filename = candidate.name
    else:
        raise HTTPException(status_code=400, detail="Provide either revision_id or workspace_sample_path.")

    if not source_path.exists():
        raise HTTPException(status_code=404, detail="Source DXF file missing on disk.")

    draft_id = f"drw_{uuid.uuid4().hex[:12]}"
    dxf_rel_key, dxf_abs_path = allocate_generated_dxf_path(proj.tenant_id, proj.id, draft_id, source_filename)

    spec = AustralianCodeSpec(
        jurisdiction_pack=body.jurisdiction_pack,
        ncc_class=body.ncc_class,
        hazard_class=body.hazard_class,
        unit_mode=body.unit_mode,
        sprinkler_spacing_m=body.sprinkler_spacing_m,
        detector_spacing_m=body.detector_spacing_m,
        hydrant_radius_m=body.hydrant_radius_m,
        hose_reel_radius_m=body.hose_reel_radius_m,
        emergency_light_spacing_m=body.emergency_light_spacing_m,
        max_travel_distance_m=body.max_travel_distance_m,
        include_sprinklers=body.include_sprinklers,
        include_detection=body.include_detection,
        include_hydrants=body.include_hydrants,
        include_hose_reels=body.include_hose_reels,
        include_egress=body.include_egress,
        include_voice_evac=body.include_voice_evac,
        include_clean_agent=body.include_clean_agent,
    )

    try:
        svg_content, summary, agent_traces = run_australian_fire_safety_agents(
            source_path, source_filename, spec, dxf_abs_path
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    svg_rel_key = save_preview_svg(proj.tenant_id, proj.id, draft_id, svg_content)
    rec = GeneratedDrawing(
        id=draft_id,
        project_id=proj.id,
        tenant_id=proj.tenant_id,
        source_revision_id=source_rev_id,
        source_filename=source_filename,
        ncc_class=body.ncc_class,
        hazard_class=body.hazard_class,
        parameters_json=body.model_dump_json(),
        agent_trace_json=json.dumps(agent_traces, ensure_ascii=False),
        summary_json=json.dumps(summary, ensure_ascii=False),
        output_dxf_key=dxf_rel_key,
        output_svg_key=svg_rel_key,
        created_by=ctx["actor"],
        created_by_role=ctx["actor_role"],
    )
    db.add(rec)
    record_audit(
        db,
        tenant_id=proj.tenant_id,
        project_id=proj.id,
        actor=ctx["actor"],
        actor_role=ctx["actor_role"],
        action="AU_FIRE_CAD_DRAFT_GENERATED",
        object_type="GeneratedDrawing",
        object_id=rec.id,
        detail={
            "source_filename": source_filename,
            "ncc_class": body.ncc_class,
            "hazard_class": body.hazard_class,
            "total_devices": summary.get("total_devices", 0),
        },
    )
    if proj.stage_number < 4:
        proj.stage_number = 4
    if body.jurisdiction_pack:
        proj.jurisdiction_pack = body.jurisdiction_pack
    db.commit()
    db.refresh(rec)

    return {
        "id": rec.id,
        "source_filename": rec.source_filename,
        "ncc_class": rec.ncc_class,
        "hazard_class": rec.hazard_class,
        "parameters": json.loads(rec.parameters_json or "{}"),
        "agent_trace": agent_traces,
        "summary": summary,
        "engineer_signed_by": rec.engineer_signed_by,
        "engineer_signed_at": None,
        "signoff_notes": rec.signoff_notes,
        "created_at": rec.created_at.isoformat(),
    }


@app.delete("/api/projects/{project_id}")
def delete_project(
    project_id: str,
    db: Session = Depends(get_db),
    ctx: dict[str, str] = Depends(get_actor_context),
):
    proj = _get_project_checked(db, project_id, ctx, "DELETE_PROJECT")
    db.delete(proj)
    db.commit()
    return {"deleted": project_id}


@app.patch("/api/projects/{project_id}/stage")
def update_project_stage(
    project_id: str,
    body: StageUpdateRequest,
    db: Session = Depends(get_db),
    ctx: dict[str, str] = Depends(get_actor_context),
):
    proj = _get_project_checked(db, project_id, ctx, "UPDATE_STAGE")
    # Governance gate: cannot issue quote (stage >= 6) without named engineer approval
    if body.stage_number >= 6 and not proj.engineer_approved_by:
        raise HTTPException(
            status_code=400,
            detail="Governance Gate: Named Fire-Protection Engineer Sign-Off is required before Stage 6 (Approval & Quote) or Phase B.",
        )
    proj.stage_number = body.stage_number
    if body.jurisdiction_pack:
        proj.jurisdiction_pack = body.jurisdiction_pack
    record_audit(
        db,
        tenant_id=proj.tenant_id,
        project_id=proj.id,
        actor=ctx["actor"],
        actor_role=ctx["actor_role"],
        action="PROJECT_STAGE_UPDATED",
        object_type="Project",
        object_id=proj.id,
        detail={"stage_number": proj.stage_number, "jurisdiction_pack": proj.jurisdiction_pack},
    )
    db.commit()
    db.refresh(proj)
    return _serialize_project(proj)


@app.post("/api/projects/{project_id}/cad-drafts/{draft_id}/signoff")
def signoff_cad_draft(
    project_id: str,
    draft_id: str,
    body: EngineerSignoffRequest,
    db: Session = Depends(get_db),
    ctx: dict[str, str] = Depends(get_actor_context),
):
    proj = _get_project_checked(db, project_id, ctx, "ENGINEER_SIGNOFF")
    _require_roles(ctx, {"Fire-Protection Engineer", "Administrator"}, "engineer drawing sign-off")
    rec = db.get(GeneratedDrawing, draft_id)
    if not rec or rec.project_id != proj.id:
        raise HTTPException(status_code=404, detail="Generated drawing not found.")

    now = datetime.now(timezone.utc)
    signed_label = f"{body.engineer_name.strip()} (Self-Attested Prototype Sign-Off)"
    rec.engineer_signed_by = signed_label
    rec.engineer_signed_at = now
    rec.signoff_notes = body.rationale.strip()

    # Stamp project engineer approval without jumping earlier skipped stages
    proj.engineer_approved_by = signed_label
    proj.engineer_approved_at = now
    if proj.stage_number == 4:
        proj.stage_number = 5

    # Update SVG status banner only (preserve hydrant red #7f1d1d and keep NOT FOR CONSTRUCTION)
    svg_path = resolve_derived_path(rec.output_svg_key)
    if svg_path.exists():
        svg_txt = svg_path.read_text(encoding="utf-8")
        safe_eng = html.escape(body.engineer_name.strip())
        svg_txt = svg_txt.replace(
            "CHECKED: Awaiting engineer — NOT FOR CONSTRUCTION",
            f"CHECKED: {safe_eng} — CONCEPT ONLY (NOT FOR CONSTRUCTION)",
        )
        svg_txt = re.sub(
            r'(<rect\b[^>]*\bid="cadStatusBanner"[^>]*\bfill=")#7f1d1d(")',
            r"\g<1>#14532d\2",
            svg_txt,
        )
        svg_path.write_text(svg_txt, encoding="utf-8")

    # Keep downloadable DXF title block synchronized with SVG sign-off state
    dxf_path = resolve_derived_path(rec.output_dxf_key)
    if dxf_path.exists():
        try:
            dxf_doc = ezdxf.readfile(str(dxf_path))
            if "AU FIRE SAFETY DRAFT" in dxf_doc.layouts:
                for ent in dxf_doc.layouts.get("AU FIRE SAFETY DRAFT"):
                    if ent.dxftype() == "TEXT" and "CHECKED: Awaiting engineer" in ent.dxf.text:
                        parts = ent.dxf.text.split("|")[0].strip()
                        ent.dxf.text = (
                            f"{parts} | CHECKED: {body.engineer_name.strip()} | "
                            f"STAMP: CONCEPT ONLY ({now.strftime('%Y-%m-%d')})"
                        )
                        ent.dxf.layer = "AU-TITLEBLOCK"
            dxf_doc.saveas(str(dxf_path))
        except Exception:
            pass

    summary = json.loads(rec.summary_json or "{}")
    if "title_block_stamp" in summary:
        summary["title_block_stamp"]["checked"] = signed_label
        summary["title_block_stamp"]["stamp"] = f"Concept Only ({now.strftime('%Y-%m-%d')})"
        rec.summary_json = json.dumps(summary, ensure_ascii=False)

    db.add(
        ReviewDecision(
            project_id=proj.id,
            tenant_id=proj.tenant_id,
            target_type="GENERATED_DRAWING",
            target_id=rec.id,
            actor=ctx["actor"],
            actor_role=ctx["actor_role"],
            action="ENGINEER_PROTOTYPE_SIGNOFF",
            rationale=body.rationale.strip(),
        )
    )
    record_audit(
        db,
        tenant_id=proj.tenant_id,
        project_id=proj.id,
        actor=ctx["actor"],
        actor_role=ctx["actor_role"],
        action="ENGINEER_PROTOTYPE_SIGNOFF",
        object_type="GeneratedDrawing",
        object_id=rec.id,
        detail={
            "engineer_named": body.engineer_name.strip(),
            "attestation": "self_attested_no_external_registry_check",
            "license_ref_supplied": bool(body.license_or_pin.strip()),
        },
    )
    db.commit()
    return {"id": rec.id, "engineer_signed_by": rec.engineer_signed_by, "summary": summary}


@app.get("/api/projects/{project_id}/estimator-boq")
def get_estimator_boq(
    project_id: str,
    draft_id: str | None = Query(default=None),
    margin_pct: float = Query(default=22.0, ge=0.0, le=80.0),
    margin_floor_pct: float = Query(default=18.0, ge=0.0, le=60.0),
    value_limit: float = Query(default=150000.0, ge=1000.0, le=10000000.0),
    db: Session = Depends(get_db),
    ctx: dict[str, str] = Depends(get_actor_context),
):
    proj = _get_project_checked(db, project_id, ctx, "VIEW_ESTIMATOR_BOQ")
    if draft_id:
        dr = db.get(GeneratedDrawing, draft_id)
    else:
        dr = db.scalar(
            select(GeneratedDrawing)
            .where(GeneratedDrawing.project_id == proj.id)
            .order_by(GeneratedDrawing.created_at.desc())
        )
    if not dr or dr.project_id != proj.id:
        return {"has_draft": False, "items": [], "summary": {}, "guardrails": []}

    summary = json.loads(dr.summary_json or "{}")
    boq = build_estimator_boq(
        summary.get("device_counts", {}),
        margin_pct=margin_pct,
        margin_floor_pct=margin_floor_pct,
        value_limit=value_limit,
    )
    boq["has_draft"] = True
    boq["draft_id"] = dr.id
    boq["source_filename"] = dr.source_filename
    boq["engineer_signed_by"] = dr.engineer_signed_by
    boq["commercial_approved_by"] = proj.commercial_approved_by
    return boq


@app.post("/api/projects/{project_id}/commercial-approve")
def approve_commercial_quote(
    project_id: str,
    body: CommercialApproveRequest,
    db: Session = Depends(get_db),
    ctx: dict[str, str] = Depends(get_actor_context),
):
    proj = _get_project_checked(db, project_id, ctx, "COMMERCIAL_APPROVE")
    _require_roles(ctx, {"Commercial Manager", "Administrator"}, "commercial quote approval")
    if not proj.engineer_approved_by:
        raise HTTPException(
            status_code=400,
            detail="Named Fire-Protection Engineer Sign-Off is required before Commercial Manager quote approval.",
        )
    now = datetime.now(timezone.utc)
    proj.commercial_approved_by = f"{ctx['actor']} ({ctx['actor_role']})"
    proj.commercial_approved_at = now
    if proj.stage_number < 6:
        proj.stage_number = 6
    proj.workflow_state = "QUOTE_APPROVED"
    record_audit(
        db,
        tenant_id=proj.tenant_id,
        project_id=proj.id,
        actor=ctx["actor"],
        actor_role=ctx["actor_role"],
        action="COMMERCIAL_QUOTE_APPROVED",
        object_type="Project",
        object_id=proj.id,
        detail={"margin_pct": body.margin_pct, "rationale": body.rationale},
    )
    db.commit()
    db.refresh(proj)
    return _serialize_project(proj)


@app.post("/api/projects/{project_id}/ai-review")
def ai_studio_review(
    project_id: str,
    x_gemini_api_key: str | None = Header(default=None),
    db: Session = Depends(get_db),
    ctx: dict[str, str] = Depends(get_actor_context),
):
    proj = _get_project_checked(db, project_id, ctx, "AI_STUDIO_REVIEW")
    reqs = db.scalars(select(Requirement).where(Requirement.project_id == proj.id).limit(20)).all()
    latest_dr = db.scalar(
        select(GeneratedDrawing)
        .where(GeneratedDrawing.project_id == proj.id)
        .order_by(GeneratedDrawing.created_at.desc())
    )
    res = run_gemini_copilot_review(
        api_key=x_gemini_api_key,
        project_name=proj.name,
        jurisdiction_pack=proj.jurisdiction_pack,
        requirements_excerpt=[{"title": r.title, "status": r.status, "statement": r.statement[:180]} for r in reqs],
        cad_summary=json.loads(latest_dr.summary_json) if latest_dr else None,
    )
    record_audit(
        db,
        tenant_id=proj.tenant_id,
        project_id=proj.id,
        actor=ctx["actor"],
        actor_role=ctx["actor_role"],
        action="GOOGLE_AI_STUDIO_REVIEW",
        object_type="Project",
        object_id=proj.id,
        detail={"configured": res["configured"], "model": res["model"]},
    )
    db.commit()
    return res


@app.get("/api/projects/{project_id}/cad-drafts/{draft_id}/svg")
def get_cad_draft_svg(
    project_id: str,
    draft_id: str,
    db: Session = Depends(get_db),
    ctx: dict[str, str] = Depends(get_actor_context),
):
    proj = _get_project_checked(db, project_id, ctx, "VIEW_CAD_DRAFT_SVG")
    rec = db.get(GeneratedDrawing, draft_id)
    if not rec or rec.project_id != proj.id:
        raise HTTPException(status_code=404, detail="Generated drawing not found.")
    svg_path = resolve_derived_path(rec.output_svg_key)
    if not svg_path.exists():
        raise HTTPException(status_code=404, detail="Draft SVG missing.")
    return Response(content=svg_path.read_text(encoding="utf-8"), media_type="image/svg+xml")


@app.get("/api/projects/{project_id}/cad-drafts/{draft_id}/dxf")
def download_cad_draft_dxf(
    project_id: str,
    draft_id: str,
    db: Session = Depends(get_db),
    ctx: dict[str, str] = Depends(get_actor_context),
):
    proj = _get_project_checked(db, project_id, ctx, "DOWNLOAD_CAD_DRAFT_DXF")
    rec = db.get(GeneratedDrawing, draft_id)
    if not rec or rec.project_id != proj.id:
        raise HTTPException(status_code=404, detail="Generated drawing not found.")
    dxf_path = resolve_derived_path(rec.output_dxf_key)
    if not dxf_path.exists():
        raise HTTPException(status_code=404, detail="Draft DXF missing.")
    record_audit(
        db,
        tenant_id=proj.tenant_id,
        project_id=proj.id,
        actor=ctx["actor"],
        actor_role=ctx["actor_role"],
        action="AU_FIRE_CAD_DRAFT_DOWNLOADED",
        object_type="GeneratedDrawing",
        object_id=rec.id,
        detail={"filename": dxf_path.name},
    )
    db.commit()
    return FileResponse(str(dxf_path), filename=dxf_path.name, media_type="application/dxf")


@app.get("/api/projects/{project_id}/revisions/{revision_id}/preview")
def get_revision_preview(
    project_id: str,
    revision_id: str,
    db: Session = Depends(get_db),
    ctx: dict[str, str] = Depends(get_actor_context),
):
    proj = _get_project_checked(db, project_id, ctx, "VIEW_PREVIEW")
    rev = db.get(DocumentRevision, revision_id)
    if not rev or rev.project_id != proj.id or not rev.preview_svg_key:
        raise HTTPException(status_code=404, detail="Preview not available for this revision.")
    svg_path = resolve_derived_path(rev.preview_svg_key)
    if not svg_path.exists():
        raise HTTPException(status_code=404, detail="Preview SVG file missing.")
    return Response(content=svg_path.read_text(encoding="utf-8"), media_type="image/svg+xml")


@app.get("/api/projects/{project_id}/revisions/{revision_id}/original")
def download_original_revision(
    project_id: str,
    revision_id: str,
    db: Session = Depends(get_db),
    ctx: dict[str, str] = Depends(get_actor_context),
):
    proj = _get_project_checked(db, project_id, ctx, "DOWNLOAD_ORIGINAL")
    rev = db.get(DocumentRevision, revision_id)
    if not rev or rev.project_id != proj.id:
        raise HTTPException(status_code=404, detail="Document revision not found.")
    orig_path = resolve_original_path(rev.storage_key)
    if not orig_path.exists():
        raise HTTPException(status_code=404, detail="Original immutable file missing.")
    record_audit(
        db,
        tenant_id=proj.tenant_id,
        project_id=proj.id,
        actor=ctx["actor"],
        actor_role=ctx["actor_role"],
        action="ORIGINAL_FILE_ACCESSED",
        object_type="DocumentRevision",
        object_id=rev.id,
        detail={"filename": rev.original_filename},
    )
    db.commit()
    return FileResponse(str(orig_path), filename=rev.original_filename, media_type=rev.media_type)


@app.get("/api/projects/{project_id}/evidence")
def list_evidence(
    project_id: str,
    q: str = Query(default="", max_length=200),
    revision_id: str | None = Query(default=None),
    source_type: str | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
    db: Session = Depends(get_db),
    ctx: dict[str, str] = Depends(get_actor_context),
):
    proj = _get_project_checked(db, project_id, ctx, "SEARCH_EVIDENCE")
    stmt = select(EvidenceItem).where(EvidenceItem.project_id == proj.id)
    if revision_id:
        stmt = stmt.where(EvidenceItem.document_revision_id == revision_id)
    if source_type:
        stmt = stmt.where(EvidenceItem.source_type == source_type)
    q_low = q.strip().lower()
    if q_low:
        like_pat = f"%{q_low}%"
        stmt = stmt.where(
            or_(
                func.lower(EvidenceItem.normalized_text).like(like_pat),
                func.lower(EvidenceItem.page_or_entity_ref).like(like_pat),
            )
        )

    rows = db.scalars(stmt.limit(limit)).all()
    rev_map = {
        r.id: r
        for r in db.scalars(select(DocumentRevision).where(DocumentRevision.project_id == proj.id)).all()
    }
    filtered = []
    for e in rows:
        rv = rev_map.get(e.document_revision_id)
        filtered.append(
            {
                "id": e.id,
                "extraction_run_id": e.extraction_run_id,
                "document_revision_id": e.document_revision_id,
                "filename": rv.original_filename if rv else "unknown",
                "revision_label": rv.revision_label if rv else "?",
                "is_current": rv.is_current if rv else False,
                "source_type": e.source_type,
                "page_or_entity_ref": e.page_or_entity_ref,
                "cad_layer": e.cad_layer,
                "cad_location": e.cad_location,
                "raw_text": e.raw_text,
                "normalized_text": e.normalized_text,
                "confidence": e.confidence,
                "flags": json.loads(e.flags_json or "[]"),
            }
        )
    return {"items": filtered, "returned": len(filtered)}


@app.post("/api/projects/{project_id}/requirements", status_code=201)
def create_requirement(
    project_id: str,
    body: RequirementCreate,
    db: Session = Depends(get_db),
    ctx: dict[str, str] = Depends(get_actor_context),
):
    proj = _get_project_checked(db, project_id, ctx, "CREATE_REQUIREMENT")
    valid_ev_ids: list[str] = []
    if body.evidence_ids:
        matched = db.scalars(
            select(EvidenceItem.id).where(
                EvidenceItem.project_id == proj.id,
                EvidenceItem.id.in_(body.evidence_ids),
            )
        ).all()
        valid_ev_ids = list(dict.fromkeys(matched))
        if not valid_ev_ids:
            raise HTTPException(
                status_code=400,
                detail="Provided evidence_ids do not exist in this project; cannot mark requirement VERIFIED.",
            )
    req = Requirement(
        project_id=proj.id,
        tenant_id=proj.tenant_id,
        category=body.category,
        title=body.title.strip(),
        statement=body.statement.strip(),
        proposed_value=body.proposed_value.strip(),
        evidence_ids_json=json.dumps(valid_ev_ids),
        origin="HUMAN_CREATED",
        status="VERIFIED" if valid_ev_ids else "UNRESOLVED",
        uncertainty_note=body.uncertainty_note.strip(),
        reviewer=ctx["actor"],
        reviewer_role=ctx["actor_role"],
        decision_rationale="Created manually by reviewer.",
    )
    db.add(req)
    db.flush()
    record_audit(
        db,
        tenant_id=proj.tenant_id,
        project_id=proj.id,
        actor=ctx["actor"],
        actor_role=ctx["actor_role"],
        action="REQUIREMENT_CREATED",
        object_type="Requirement",
        object_id=req.id,
        detail={"title": req.title, "status": req.status},
    )
    db.commit()
    db.refresh(req)
    return {"id": req.id, "status": req.status}


@app.post("/api/projects/{project_id}/requirements/{req_id}/decide")
def decide_requirement(
    project_id: str,
    req_id: str,
    body: RequirementDecisionRequest,
    db: Session = Depends(get_db),
    ctx: dict[str, str] = Depends(get_actor_context),
):
    proj = _get_project_checked(db, project_id, ctx, "DECIDE_REQUIREMENT")
    if body.action == "VERIFY":
        _require_roles(ctx, {"Fire-Protection Engineer", "Project Manager", "Administrator"}, "verifying requirements")
    req = db.get(Requirement, req_id)
    if not req or req.project_id != proj.id:
        raise HTTPException(status_code=404, detail="Requirement not found.")

    ev_ids = json.loads(req.evidence_ids_json or "[]")
    # Safety guardrail: prevent rubber-stamping non-gap items with zero evidence as VERIFIED
    if body.action == "VERIFY" and not ev_ids and req.category != "MISSING_INPUT" and req.origin != "HUMAN_CREATED":
        raise HTTPException(
            status_code=400,
            detail="Cannot verify a non-gap requirement that has no linked source evidence.",
        )

    status_map = {
        "VERIFY": "VERIFIED",
        "EDIT": "EDITED",
        "REJECT": "REJECTED",
        "MARK_CONFLICTING": "CONFLICTING",
        "MARK_UNRESOLVED": "UNRESOLVED",
    }
    req.status = status_map[body.action]
    if body.statement is not None:
        req.statement = body.statement.strip()
    if body.proposed_value is not None:
        req.proposed_value = body.proposed_value.strip()
    if body.uncertainty_note is not None:
        req.uncertainty_note = body.uncertainty_note.strip()
    req.reviewer = ctx["actor"]
    req.reviewer_role = ctx["actor_role"]
    req.decision_rationale = body.rationale.strip() or f"Action: {body.action}"

    db.add(
        ReviewDecision(
            project_id=proj.id,
            tenant_id=proj.tenant_id,
            target_type="REQUIREMENT",
            target_id=req.id,
            actor=ctx["actor"],
            actor_role=ctx["actor_role"],
            action=body.action,
            rationale=req.decision_rationale,
        )
    )
    record_audit(
        db,
        tenant_id=proj.tenant_id,
        project_id=proj.id,
        actor=ctx["actor"],
        actor_role=ctx["actor_role"],
        action=f"REQUIREMENT_{body.action}",
        object_type="Requirement",
        object_id=req.id,
        detail={"new_status": req.status, "title": req.title},
    )
    db.commit()
    db.refresh(req)
    return {"id": req.id, "status": req.status, "reviewer": req.reviewer}


@app.post("/api/projects/{project_id}/clarifications", status_code=201)
def create_clarification(
    project_id: str,
    body: ClarificationCreate,
    db: Session = Depends(get_db),
    ctx: dict[str, str] = Depends(get_actor_context),
):
    proj = _get_project_checked(db, project_id, ctx, "CREATE_CLARIFICATION")
    clr = Clarification(
        project_id=proj.id,
        tenant_id=proj.tenant_id,
        question=body.question.strip(),
        category=body.category.strip(),
        owner=body.owner.strip(),
        due_date=body.due_date,
        status="OPEN",
        linked_requirement_id=body.linked_requirement_id,
        evidence_ids_json=json.dumps(body.evidence_ids),
    )
    db.add(clr)
    db.flush()

    if body.linked_requirement_id:
        req = db.get(Requirement, body.linked_requirement_id)
        if req and req.project_id == proj.id and req.status == "PROPOSED":
            req.status = "UNRESOLVED"

    record_audit(
        db,
        tenant_id=proj.tenant_id,
        project_id=proj.id,
        actor=ctx["actor"],
        actor_role=ctx["actor_role"],
        action="CLARIFICATION_CREATED",
        object_type="Clarification",
        object_id=clr.id,
        detail={"owner": clr.owner, "linked_requirement_id": clr.linked_requirement_id},
    )
    db.commit()
    db.refresh(clr)
    return {"id": clr.id, "status": clr.status}


@app.patch("/api/projects/{project_id}/clarifications/{clr_id}")
def update_clarification(
    project_id: str,
    clr_id: str,
    body: ClarificationUpdate,
    db: Session = Depends(get_db),
    ctx: dict[str, str] = Depends(get_actor_context),
):
    proj = _get_project_checked(db, project_id, ctx, "UPDATE_CLARIFICATION")
    clr = db.get(Clarification, clr_id)
    if not clr or clr.project_id != proj.id:
        raise HTTPException(status_code=404, detail="Clarification not found.")

    clr.status = body.status
    if body.response_text is not None:
        clr.response_text = body.response_text.strip()
    if body.decision_summary is not None:
        clr.decision_summary = body.decision_summary.strip()
    if body.owner is not None:
        clr.owner = body.owner.strip()
    if body.due_date is not None:
        clr.due_date = body.due_date
    if body.status in ("ANSWERED", "CLOSED_SCOPE_CHANGED", "CLOSED_NO_CHANGE"):
        clr.decided_by = f"{ctx['actor']} ({ctx['actor_role']})"

    db.add(
        ReviewDecision(
            project_id=proj.id,
            tenant_id=proj.tenant_id,
            target_type="CLARIFICATION",
            target_id=clr.id,
            actor=ctx["actor"],
            actor_role=ctx["actor_role"],
            action=f"CLARIFICATION_{body.status}",
            rationale=body.rationale or body.decision_summary or "",
        )
    )
    record_audit(
        db,
        tenant_id=proj.tenant_id,
        project_id=proj.id,
        actor=ctx["actor"],
        actor_role=ctx["actor_role"],
        action="CLARIFICATION_UPDATED",
        object_type="Clarification",
        object_id=clr.id,
        detail={"status": clr.status},
    )
    db.commit()
    db.refresh(clr)
    return {"id": clr.id, "status": clr.status}


@app.get("/api/projects/{project_id}/export/{fmt}")
def export_handoff_pack(
    project_id: str,
    fmt: str,
    db: Session = Depends(get_db),
    ctx: dict[str, str] = Depends(get_actor_context),
):
    fmt_low = fmt.lower()
    if fmt_low not in ("json", "csv", "pdf"):
        raise HTTPException(status_code=400, detail="Unsupported export format. Use json, csv, or pdf.")

    proj = _get_project_checked(db, project_id, ctx, f"EXPORT_{fmt_low.upper()}")
    payload = build_handoff_payload(db, proj)

    record_audit(
        db,
        tenant_id=proj.tenant_id,
        project_id=proj.id,
        actor=ctx["actor"],
        actor_role=ctx["actor_role"],
        action="HANDOFF_PACK_EXPORTED",
        object_type="Project",
        object_id=proj.id,
        detail={"format": fmt_low},
        trace_id=uuid.uuid4().hex[:16],
    )
    db.commit()

    if fmt_low == "json":
        return JSONResponse(
            content=payload,
            headers={"Content-Disposition": f'attachment; filename="{proj.id}_handoff_pack.json"'},
        )
    if fmt_low == "csv":
        data = render_handoff_csv(payload)
        return Response(
            content=data,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{proj.id}_handoff_register.csv"'},
        )
    pdf_bytes = render_handoff_pdf(payload)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{proj.id}_handoff_review_pack.pdf"'},
    )
