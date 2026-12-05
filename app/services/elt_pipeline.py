from __future__ import annotations

import json
import time
import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import MAX_UPLOAD_BYTES, PARSER_VERSION
from app.models import (
    AuditEvent,
    Document,
    DocumentRevision,
    EvidenceItem,
    ExtractionRun,
    Project,
)
from app.services.dxf_extractor import extract_dxf_file
from app.services.pdf_text_extractor import extract_pdf_file, extract_plain_text_file
from app.services.requirement_proposer import _infer_doc_type, generate_proposals_for_project
from app.services.storage import (
    compute_sha256,
    get_extension,
    infer_media_type,
    is_supported_extension,
    preserve_original_bytes,
    resolve_original_path,
    sanitize_filename,
    save_derived_json,
    save_preview_svg,
)


class UploadValidationError(ValueError):
    pass


def record_audit(
    db: Session,
    *,
    tenant_id: str,
    project_id: str | None,
    actor: str,
    actor_role: str,
    action: str,
    object_type: str,
    object_id: str,
    detail: dict | None = None,
    trace_id: str | None = None,
) -> AuditEvent:
    ev = AuditEvent(
        tenant_id=tenant_id,
        project_id=project_id,
        actor=actor,
        actor_role=actor_role,
        action=action,
        object_type=object_type,
        object_id=object_id,
        detail_json=json.dumps(detail or {}, ensure_ascii=False),
        trace_id=trace_id or uuid.uuid4().hex[:16],
    )
    db.add(ev)
    return ev


def ingest_document_bytes(
    db: Session,
    *,
    project: Project,
    filename: str,
    data: bytes,
    actor: str,
    actor_role: str,
    revision_label: str = "Rev A",
    document_id: str | None = None,
) -> tuple[Document, DocumentRevision, ExtractionRun, int]:
    """Run full ELT pipeline: Receive -> Preserve -> Extract -> Load -> Transform -> Propose."""
    trace_id = uuid.uuid4().hex[:16]
    safe_name = sanitize_filename(filename)
    ext = get_extension(safe_name)

    if len(data) == 0:
        raise UploadValidationError("Uploaded file is empty (0 bytes).")
    if len(data) > MAX_UPLOAD_BYTES:
        raise UploadValidationError(
            f"File exceeds maximum allowed size of {MAX_UPLOAD_BYTES // (1024 * 1024)} MB."
        )
    if not is_supported_extension(ext):
        if ext == ".dwg":
            raise UploadValidationError(
                "Binary .dwg files require conversion to ASCII .dxf first (e.g., AutoCAD / Autodesk DWG TrueView 'Save As DXF') before extraction and fire-safety drafting."
            )
        raise UploadValidationError(
            f"Unsupported file extension '{ext or '(none)'}'. Supported: .dxf, .pdf, .txt, .md, .csv, .json"
        )

    sha256 = compute_sha256(data)
    media_type = infer_media_type(ext)

    # Locate or create logical Document (supports revision upload onto existing document_id or matching filename)
    doc: Document | None = None
    supersedes_id: str | None = None
    if document_id:
        doc = db.scalar(
            select(Document).where(
                Document.id == document_id,
                Document.project_id == project.id,
                Document.tenant_id == project.tenant_id,
            )
        )
        if not doc:
            raise UploadValidationError(f"Document '{document_id}' not found in project.")
    else:
        doc = db.scalar(
            select(Document).where(
                Document.project_id == project.id,
                Document.tenant_id == project.tenant_id,
                Document.logical_name == safe_name,
            )
        )

    if doc is None:
        doc = Document(
            project_id=project.id,
            tenant_id=project.tenant_id,
            logical_name=safe_name,
            document_type="PENDING_CLASSIFICATION",
        )
        db.add(doc)
        db.flush()
    else:
        # Mark prior current revisions as superseded
        prior_currents = db.scalars(
            select(DocumentRevision).where(
                DocumentRevision.document_id == doc.id,
                DocumentRevision.is_current.is_(True),
            )
        ).all()
        for prev in prior_currents:
            prev.is_current = False
            prev.review_status = "SUPERSEDED"
            supersedes_id = prev.id
        if revision_label == "Rev A":
            revision_label = f"Rev {chr(65 + len(doc.revisions))}" if len(doc.revisions) < 26 else f"Rev {len(doc.revisions) + 1}"

    # 2. Preserve immutable original bytes
    storage_key = preserve_original_bytes(project.tenant_id, project.id, sha256, safe_name, data)
    rev = DocumentRevision(
        document_id=doc.id,
        project_id=project.id,
        tenant_id=project.tenant_id,
        original_filename=safe_name,
        revision_label=revision_label,
        supersedes_revision_id=supersedes_id,
        is_current=True,
        sha256_checksum=sha256,
        media_type=media_type,
        extension=ext,
        file_size_bytes=len(data),
        storage_key=storage_key,
        uploader=actor,
        review_status="PROCESSING",
    )
    db.add(rev)
    db.flush()

    record_audit(
        db,
        tenant_id=project.tenant_id,
        project_id=project.id,
        actor=actor,
        actor_role=actor_role,
        action="DOCUMENT_UPLOADED",
        object_type="DocumentRevision",
        object_id=rev.id,
        detail={"filename": safe_name, "sha256": sha256, "revision": revision_label, "supersedes": supersedes_id},
        trace_id=trace_id,
    )

    # 3. Extract + 4. Load derived JSON + 5. Transform EvidenceItems
    t0 = time.perf_counter()
    orig_path = resolve_original_path(storage_key)

    run = ExtractionRun(
        document_revision_id=rev.id,
        project_id=project.id,
        tenant_id=project.tenant_id,
        parser_name="pending",
        parser_version=PARSER_VERSION,
        status="RUNNING",
        trace_id=trace_id,
    )
    db.add(run)
    db.flush()

    evidence_models: list[EvidenceItem] = []
    derived_payload: dict = {}

    if ext == ".dxf":
        res = extract_dxf_file(orig_path)
        run.parser_name = res.parser_name
        run.status = res.status
        run.page_or_layout_count = len(res.layouts)
        run.metadata_json = json.dumps(res.metadata, ensure_ascii=False)
        run.errors_json = json.dumps(res.errors, ensure_ascii=False)

        for item in res.items:
            evidence_models.append(
                EvidenceItem(
                    extraction_run_id=run.id,
                    document_revision_id=rev.id,
                    project_id=project.id,
                    tenant_id=project.tenant_id,
                    source_type=item.source_type,
                    page_or_entity_ref=item.page_or_entity_ref,
                    cad_layer=item.cad_layer,
                    cad_location=item.cad_location,
                    raw_text=item.raw_text,
                    normalized_text=item.normalized_text,
                    confidence=item.confidence,
                    flags_json=json.dumps(item.flags),
                )
            )
        if res.preview_svg:
            rev.preview_svg_key = save_preview_svg(project.tenant_id, project.id, run.id, res.preview_svg)

        derived_payload = {
            "trace_id": trace_id,
            "parser": res.parser_name,
            "parser_version": PARSER_VERSION,
            "dxf_version": res.dxf_version,
            "layouts": res.layouts,
            "layers": res.layers,
            "fire_layers": res.fire_layers,
            "xrefs": res.xrefs,
            "metadata": res.metadata,
            "errors": res.errors,
            "extracted_item_count": len(res.items),
        }
    elif ext == ".pdf":
        res = extract_pdf_file(orig_path)
        run.parser_name = res.parser_name
        run.status = res.status
        run.page_or_layout_count = res.page_count
        run.needs_ocr_pages_json = json.dumps(res.needs_ocr_pages)
        run.metadata_json = json.dumps(res.metadata, ensure_ascii=False)
        run.errors_json = json.dumps(res.errors, ensure_ascii=False)

        for item in res.items:
            evidence_models.append(
                EvidenceItem(
                    extraction_run_id=run.id,
                    document_revision_id=rev.id,
                    project_id=project.id,
                    tenant_id=project.tenant_id,
                    source_type=item.source_type,
                    page_or_entity_ref=item.page_or_entity_ref,
                    cad_layer=None,
                    cad_location=None,
                    raw_text=item.raw_text,
                    normalized_text=item.normalized_text,
                    confidence=item.confidence,
                    flags_json=json.dumps(item.flags),
                )
            )
        derived_payload = {
            "trace_id": trace_id,
            "parser": res.parser_name,
            "parser_version": PARSER_VERSION,
            "page_count": res.page_count,
            "needs_ocr_pages": res.needs_ocr_pages,
            "metadata": res.metadata,
            "errors": res.errors,
        }
    else:
        res = extract_plain_text_file(orig_path)
        run.parser_name = res.parser_name
        run.status = res.status
        run.page_or_layout_count = res.page_count
        run.metadata_json = json.dumps(res.metadata, ensure_ascii=False)
        run.errors_json = json.dumps(res.errors, ensure_ascii=False)

        for item in res.items:
            evidence_models.append(
                EvidenceItem(
                    extraction_run_id=run.id,
                    document_revision_id=rev.id,
                    project_id=project.id,
                    tenant_id=project.tenant_id,
                    source_type=item.source_type,
                    page_or_entity_ref=item.page_or_entity_ref,
                    cad_layer=None,
                    cad_location=None,
                    raw_text=item.raw_text,
                    normalized_text=item.normalized_text,
                    confidence=item.confidence,
                    flags_json=json.dumps(item.flags),
                )
            )
        derived_payload = {
            "trace_id": trace_id,
            "parser": res.parser_name,
            "parser_version": PARSER_VERSION,
            "metadata": res.metadata,
            "errors": res.errors,
        }

    for em in evidence_models:
        db.add(em)
    db.flush()

    rev.derived_storage_key = save_derived_json(project.tenant_id, project.id, run.id, derived_payload)
    rev.review_status = "EXTRACTED" if run.status in ("SUCCEEDED", "PARTIAL") else "EXTRACTION_FAILED"
    doc.document_type = _infer_doc_type(safe_name, evidence_models)

    run.evidence_count = len(evidence_models)
    run.latency_ms = max(1, int((time.perf_counter() - t0) * 1000))
    run.finished_at = datetime.now(timezone.utc)

    # 6. Propose candidate requirements and missing-input flags
    new_reqs = generate_proposals_for_project(db, project, latest_run=run)
    if project.workflow_state == "INTAKE":
        project.workflow_state = "IN_REVIEW"

    record_audit(
        db,
        tenant_id=project.tenant_id,
        project_id=project.id,
        actor=actor,
        actor_role=actor_role,
        action="EXTRACTION_COMPLETED",
        object_type="ExtractionRun",
        object_id=run.id,
        detail={
            "status": run.status,
            "evidence_count": run.evidence_count,
            "new_requirements_proposed": new_reqs,
            "latency_ms": run.latency_ms,
        },
        trace_id=trace_id,
    )

    db.commit()
    db.refresh(doc)
    db.refresh(rev)
    db.refresh(run)
    return doc, rev, run, new_reqs
