from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timezone
from xml.sax.saxutils import escape as _xml_escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import SAFETY_DISCLAIMER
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
)
from app.services.boq_commercial import build_estimator_boq


def _esc(val: object) -> str:
    return _xml_escape(str(val or ""))


def _resolve_citations(
    ev_ids: list[str],
    evidence_map: dict[str, EvidenceItem],
    revision_map: dict[str, DocumentRevision],
) -> list[dict]:
    citations = []
    for eid in ev_ids:
        ev = evidence_map.get(eid)
        if not ev:
            continue
        rev = revision_map.get(ev.document_revision_id)
        citations.append(
            {
                "evidence_id": ev.id,
                "filename": rev.original_filename if rev else "unknown",
                "revision": rev.revision_label if rev else "?",
                "is_current_revision": rev.is_current if rev else False,
                "source_type": ev.source_type,
                "location": ev.page_or_entity_ref,
                "excerpt": ev.normalized_text[:240],
            }
        )
    return citations


def build_handoff_payload(db: Session, project: Project) -> dict:
    docs = db.scalars(
        select(Document).where(Document.project_id == project.id).order_by(Document.created_at)
    ).all()
    revisions = db.scalars(
        select(DocumentRevision).where(DocumentRevision.project_id == project.id).order_by(DocumentRevision.uploaded_at)
    ).all()
    runs = db.scalars(
        select(ExtractionRun).where(ExtractionRun.project_id == project.id)
    ).all()
    evidences = db.scalars(
        select(EvidenceItem).where(EvidenceItem.project_id == project.id)
    ).all()
    reqs = db.scalars(
        select(Requirement).where(Requirement.project_id == project.id).order_by(Requirement.created_at)
    ).all()
    clars = db.scalars(
        select(Clarification).where(Clarification.project_id == project.id).order_by(Clarification.created_at)
    ).all()
    audits = db.scalars(
        select(AuditEvent).where(AuditEvent.project_id == project.id).order_by(AuditEvent.created_at.desc()).limit(50)
    ).all()
    drawings = db.scalars(
        select(GeneratedDrawing).where(GeneratedDrawing.project_id == project.id).order_by(GeneratedDrawing.created_at.desc())
    ).all()

    rev_map = {r.id: r for r in revisions}
    ev_map = {e.id: e for e in evidences}
    runs_by_rev: dict[str, ExtractionRun] = {}
    for run in runs:
        runs_by_rev[run.document_revision_id] = run

    doc_register = []
    for doc in docs:
        doc_revs = [r for r in revisions if r.document_id == doc.id]
        for rev in doc_revs:
            run = runs_by_rev.get(rev.id)
            doc_register.append(
                {
                    "document_id": doc.id,
                    "revision_id": rev.id,
                    "filename": rev.original_filename,
                    "document_type": doc.document_type,
                    "revision_label": rev.revision_label,
                    "is_current": rev.is_current,
                    "supersedes_revision_id": rev.supersedes_revision_id,
                    "sha256_checksum": rev.sha256_checksum,
                    "file_size_bytes": rev.file_size_bytes,
                    "uploader": rev.uploader,
                    "uploaded_at": rev.uploaded_at.isoformat(),
                    "extraction_status": run.status if run else "NOT_RUN",
                    "parser": f"{run.parser_name} ({run.parser_version})" if run else "",
                    "evidence_count": run.evidence_count if run else 0,
                    "needs_ocr_pages": json.loads(run.needs_ocr_pages_json) if run else [],
                }
            )

    req_rows = []
    for req in reqs:
        ev_ids = json.loads(req.evidence_ids_json or "[]")
        req_rows.append(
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
                "citations": _resolve_citations(ev_ids, ev_map, rev_map),
            }
        )

    clar_rows = []
    for clr in clars:
        ev_ids = json.loads(clr.evidence_ids_json or "[]")
        clar_rows.append(
            {
                "id": clr.id,
                "category": clr.category,
                "question": clr.question,
                "owner": clr.owner,
                "due_date": clr.due_date,
                "status": clr.status,
                "linked_requirement_id": clr.linked_requirement_id,
                "response_text": clr.response_text,
                "decision_summary": clr.decision_summary,
                "decided_by": clr.decided_by,
                "citations": _resolve_citations(ev_ids, ev_map, rev_map),
            }
        )

    return {
        "pack_type": "CONTROLLED_HANDOFF_REVIEW_PACK",
        "scope_notice": SAFETY_DISCLAIMER,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "project": {
            "id": project.id,
            "tenant_id": project.tenant_id,
            "name": project.name,
            "client_name": project.client_name,
            "enquiry_reference": project.enquiry_reference,
            "owner": project.owner,
            "due_date": project.due_date,
            "workflow_state": project.workflow_state,
            "context_verified": project.context_verified,
            "context_verified_by": project.context_verified_by,
            "country_jurisdiction": project.country_jurisdiction,
            "state_territory": project.state_territory,
            "building_use_classification": project.building_use_classification,
            "applicable_code_edition": project.applicable_code_edition,
            "fire_strategy_status": project.fire_strategy_status,
            "stage_number": project.stage_number,
            "jurisdiction_pack": project.jurisdiction_pack,
            "engineer_approved_by": project.engineer_approved_by,
            "engineer_approved_at": project.engineer_approved_at.isoformat() if project.engineer_approved_at else None,
            "commercial_approved_by": project.commercial_approved_by,
            "commercial_approved_at": project.commercial_approved_at.isoformat() if project.commercial_approved_at else None,
        },
        "readiness_summary": {
            "total_documents": len(docs),
            "current_revisions": sum(1 for r in revisions if r.is_current),
            "superseded_revisions": sum(1 for r in revisions if not r.is_current),
            "total_requirements": len(reqs),
            "verified_requirements": sum(1 for r in reqs if r.status in ("VERIFIED", "EDITED")),
            "unresolved_or_proposed": sum(1 for r in reqs if r.status in ("PROPOSED", "UNRESOLVED", "CONFLICTING")),
            "open_clarifications": sum(1 for c in clars if c.status in ("OPEN", "AWAITING_RESPONSE")),
        },
        "document_register": doc_register,
        "requirements_matrix": req_rows,
        "clarifications_log": clar_rows,
        "generated_drawings": [
            {
                "id": dr.id,
                "source_filename": dr.source_filename,
                "ncc_class": dr.ncc_class,
                "hazard_class": dr.hazard_class,
                "engineer_signed_by": dr.engineer_signed_by,
                "engineer_signed_at": dr.engineer_signed_at.isoformat() if dr.engineer_signed_at else None,
                "signoff_notes": dr.signoff_notes,
                "summary": json.loads(dr.summary_json or "{}"),
            }
            for dr in drawings
        ],
        "latest_estimator_boq": (
            build_estimator_boq(json.loads(drawings[0].summary_json or "{}").get("device_counts", {}))
            if drawings
            else None
        ),
        "recent_audit_events": [
            {
                "id": a.id,
                "timestamp": a.created_at.isoformat(),
                "actor": a.actor,
                "role": a.actor_role,
                "action": a.action,
                "object": f"{a.object_type}:{a.object_id}",
                "trace_id": a.trace_id,
            }
            for a in audits
        ],
    }


def render_handoff_csv(payload: dict) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["NOTICE", payload["scope_notice"]])
    writer.writerow(["Project", payload["project"]["name"], "Context Verified", payload["project"]["context_verified"]])
    writer.writerow([])
    writer.writerow([
        "RecordType",
        "ID",
        "Category",
        "TitleOrQuestion",
        "Status",
        "OwnerOrReviewer",
        "StatementOrResponse",
        "EvidenceCitations",
        "UncertaintyOrDecision",
    ])
    for r in payload["requirements_matrix"]:
        cites = "; ".join(f"{c['filename']} ({c['revision']}) @ {c['location']}" for c in r["citations"])
        writer.writerow([
            "REQUIREMENT",
            r["id"],
            r["category"],
            r["title"],
            r["status"],
            r["reviewer"] or "Unassigned",
            r["statement"],
            cites or "NO_SOURCE_EVIDENCE",
            r["decision_rationale"] or r["uncertainty_note"],
        ])
    for c in payload["clarifications_log"]:
        cites = "; ".join(f"{ci['filename']} ({ci['revision']}) @ {ci['location']}" for ci in c["citations"])
        writer.writerow([
            "CLARIFICATION",
            c["id"],
            c["category"],
            c["question"],
            c["status"],
            c["owner"],
            c["response_text"] or "Awaiting response",
            cites or "None",
            c["decision_summary"],
        ])
    return buf.getvalue().encode("utf-8-sig")


def render_handoff_pdf(payload: dict) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=14 * mm,
        rightMargin=14 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "PyrovaTitle", parent=styles["Heading1"], fontSize=15, textColor=colors.HexColor("#0f172a"), spaceAfter=4
    )
    sub_style = ParagraphStyle(
        "PyrovaSub", parent=styles["Normal"], fontSize=8.5, textColor=colors.HexColor("#475569"), spaceAfter=8
    )
    warn_style = ParagraphStyle(
        "PyrovaWarn",
        parent=styles["Normal"],
        fontSize=8.5,
        textColor=colors.HexColor("#991b1b"),
        backColor=colors.HexColor("#fef2f2"),
        borderPadding=6,
        spaceAfter=10,
    )
    h2_style = ParagraphStyle(
        "PyrovaH2", parent=styles["Heading2"], fontSize=11, textColor=colors.HexColor("#1e293b"), spaceBefore=10, spaceAfter=4
    )
    cell_style = ParagraphStyle("PyrovaCell", parent=styles["Normal"], fontSize=7.5, leading=9.5)

    p = payload["project"]
    summary = payload["readiness_summary"]
    story = [
        Paragraph("Pyrova Project Readiness Copilot — Controlled Handoff Review Pack", title_style),
        Paragraph(
            f"Project: <b>{_esc(p['name'])}</b> | Client: {_esc(p['client_name'])} | Owner: {_esc(p['owner'])} | "
            f"Stage: {p.get('stage_number', 1)}/11 | Jurisdiction: {_esc(p.get('jurisdiction_pack', '-'))} | "
            f"Generated: {_esc(payload['generated_at'][:19])}Z",
            sub_style,
        ),
        Paragraph(f"<b>SCOPE &amp; SAFETY NOTICE:</b> {_esc(payload['scope_notice'])}", warn_style),
        Paragraph("1. Project Context &amp; Governance Sign-Off Status", h2_style),
    ]

    ctx_data = [
        ["Field", "Value", "Verification"],
        ["Country / Jurisdiction", _esc(p["country_jurisdiction"]), "VERIFIED" if p["context_verified"] else "UNVERIFIED"],
        ["State / Territory", _esc(p["state_territory"]), "VERIFIED" if p["context_verified"] else "UNVERIFIED"],
        ["Building Use / Classification", _esc(p["building_use_classification"]), "VERIFIED" if p["context_verified"] else "UNVERIFIED"],
        ["Applicable Code Edition", _esc(p["applicable_code_edition"]), "VERIFIED" if p["context_verified"] else "UNVERIFIED"],
        ["Approved Fire Strategy Status", _esc(p["fire_strategy_status"]), _esc(p["context_verified_by"] or "Pending human sign-off")],
        ["Engineer CAD Sign-Off", _esc(p.get("engineer_approved_by") or "Pending"), _esc((p.get("engineer_approved_at") or "-")[:19])],
        ["Commercial Manager Approval", _esc(p.get("commercial_approved_by") or "Pending"), _esc((p.get("commercial_approved_at") or "-")[:19])],
    ]
    ctx_table = Table(ctx_data, colWidths=[52 * mm, 82 * mm, 46 * mm])
    ctx_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
            ]
        )
    )
    story.append(ctx_table)
    story.append(Spacer(1, 6))
    story.append(
        Paragraph(
            f"Summary: {summary['total_documents']} document(s), {summary['current_revisions']} current / "
            f"{summary['superseded_revisions']} superseded revision(s), {summary['verified_requirements']} verified "
            f"requirement(s), {summary['unresolved_or_proposed']} proposed/unresolved item(s), "
            f"{summary['open_clarifications']} open clarification(s).",
            sub_style,
        )
    )

    story.append(Paragraph("2. Document & Revision Register", h2_style))
    doc_rows = [["File", "Rev", "Current", "Extraction", "SHA-256 (prefix)"]]
    for d in payload["document_register"]:
        doc_rows.append([
            Paragraph(_esc(d["filename"]), cell_style),
            _esc(d["revision_label"]),
            "Yes" if d["is_current"] else "SUPERSEDED",
            f"{_esc(d['extraction_status'])} ({d['evidence_count']} items)",
            _esc(d["sha256_checksum"][:16]),
        ])
    if len(doc_rows) == 1:
        doc_rows.append(["No documents uploaded", "-", "-", "-", "-"])
    doc_table = Table(doc_rows, colWidths=[64 * mm, 18 * mm, 24 * mm, 42 * mm, 32 * mm])
    doc_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTSIZE", (0, 0), (-1, -1), 7.5),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    story.append(doc_table)

    story.append(Paragraph("3. Evidence-Linked Requirements &amp; Gaps", h2_style))
    req_rows = [["Category / Status", "Title & Statement", "Source Evidence", "Reviewer"]]
    for r in payload["requirements_matrix"]:
        cites = "; ".join(f"{_esc(c['filename'])} ({_esc(c['revision'])}) @ {_esc(c['location'])}" for c in r["citations"][:3])
        req_rows.append([
            Paragraph(f"<b>{_esc(r['category'])}</b><br/>{_esc(r['status'])}", cell_style),
            Paragraph(f"<b>{_esc(r['title'])}</b><br/>{_esc(r['statement'])}", cell_style),
            Paragraph(cites or "<i>No source evidence (gap item)</i>", cell_style),
            Paragraph(f"{_esc(r['reviewer'] or 'Unreviewed')}<br/>{_esc((r['decision_rationale'] or '')[:80])}", cell_style),
        ])
    if len(req_rows) == 1:
        req_rows.append(["-", "No requirements recorded", "-", "-"])
    req_table = Table(req_rows, colWidths=[34 * mm, 64 * mm, 52 * mm, 30 * mm])
    req_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
            ]
        )
    )
    story.append(req_table)

    story.append(Paragraph("4. Clarifications &amp; Decision Log", h2_style))
    clr_rows = [["Status", "Question", "Owner / Due", "Response & Decision"]]
    for c in payload["clarifications_log"]:
        clr_rows.append([
            Paragraph(_esc(c["status"]), cell_style),
            Paragraph(_esc(c["question"]), cell_style),
            Paragraph(f"{_esc(c['owner'])}<br/>{_esc(c['due_date'] or 'No due date')}", cell_style),
            Paragraph(f"{_esc(c['response_text'] or 'Pending')}<br/><i>{_esc(c['decision_summary'])}</i>", cell_style),
        ])
    if len(clr_rows) == 1:
        clr_rows.append(["-", "No clarifications logged", "-", "-"])
    clr_table = Table(clr_rows, colWidths=[28 * mm, 62 * mm, 32 * mm, 58 * mm])
    clr_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    story.append(clr_table)

    story.append(Paragraph("5. Concept CAD Drafts &amp; Commercial Summary", h2_style))
    dr_rows = [["Source File", "Class / Hazard", "Total Devices", "Engineer Sign-Off"]]
    for dr in payload.get("generated_drawings") or []:
        dr_rows.append([
            Paragraph(_esc(dr["source_filename"]), cell_style),
            Paragraph(f"{_esc(dr['ncc_class'])} ({_esc(dr['hazard_class'])})", cell_style),
            str(dr["summary"].get("total_devices", 0)),
            Paragraph(_esc(dr.get("engineer_signed_by") or "Awaiting engineer"), cell_style),
        ])
    if len(dr_rows) == 1:
        dr_rows.append(["-", "No CAD concept drafts generated", "-", "-"])
    dr_table = Table(dr_rows, colWidths=[60 * mm, 52 * mm, 24 * mm, 44 * mm])
    dr_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    story.append(dr_table)
    boq = payload.get("latest_estimator_boq")
    if boq and boq.get("summary"):
        bs = boq["summary"]
        cost_str = f"{bs['total_cost']:,.2f}"
        bid_str = f"{bs['total_bid']:,.2f}"
        story.append(
            Paragraph(
                f"Latest Concept BOQ: {bs['line_count']} line(s), Cost ${_esc(cost_str)}, "
                f"Bid ${_esc(bid_str)} (Margin {_esc(bs['margin_pct'])}%).",
                sub_style,
            )
        )

    doc.build(story)
    return buf.getvalue()
