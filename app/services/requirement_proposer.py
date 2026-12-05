from __future__ import annotations

import json
import re
from dataclasses import dataclass

from sqlalchemy import false as sql_false, select
from sqlalchemy.orm import Session

from app.models import DocumentRevision, EvidenceItem, ExtractionRun, Project, Requirement

_SYSTEM_PATTERNS: list[tuple[str, re.Pattern[str], str]] = [
    (
        "Sprinkler / Fire-Main System Reference",
        re.compile(r"\b(sprinkler|fire[\s_-]*main|wet[\s_-]*pipe|pre[\s_-]*action|deluge)\b", re.I),
        "Source evidence mentions sprinkler or fire-main terminology. Confirm scope, hazard class, and water supply basis.",
    ),
    (
        "Fire Detection & Alarm System Reference",
        re.compile(r"\b(fire[\s_-]*alarm|smoke[\s_-]*detect|heat[\s_-]*detect|fip|fire[\s_-]*indicator|detection)\b", re.I),
        "Source evidence references fire detection/alarm elements. Confirm detection class and monitoring requirements.",
    ),
    (
        "Voice Evacuation / EWIS Reference",
        re.compile(r"\b(voice[\s_-]*evac|ewis|occupant[\s_-]*warning|pa[\s_-]*system|intercom)\b", re.I),
        "Source evidence references voice evacuation / occupant warning. Confirm building threshold applicability.",
    ),
    (
        "Hydrant & Hose Reel Reference",
        re.compile(r"\b(hydrant|hose[\s_-]*reel|booster[\s_-]*connection|landing[\s_-]*valve)\b", re.I),
        "Source evidence references hydrant or hose-reel provisions. Confirm internal/external coverage basis.",
    ),
    (
        "Fire Pump / Water Storage Reference",
        re.compile(r"\b(fire[\s_-]*pump|jockey[\s_-]*pump|pump[\s_-]*room|fire[\s_-]*tank)\b", re.I),
        "Source evidence mentions fire pumps or water storage. Confirm duty, power supply, and standards.",
    ),
    (
        "Clean Agent / Gaseous Suppression Reference",
        re.compile(r"\b(clean[\s_-]*agent|fm[\s_-]*200|novec|inert[\s_-]*gas|co2[\s_-]*suppression|gaseous)\b", re.I),
        "Source evidence mentions clean-agent or special-hazard suppression. Confirm protected enclosure boundaries.",
    ),
    (
        "Emergency Lighting & Exit Signage Reference",
        re.compile(r"\b(emergency[\s_-]*light|exit[\s_-]*sign|egress[\s_-]*light)\b", re.I),
        "Source evidence references emergency lighting or exit signage. Confirm illumination & circuit basis.",
    ),
    (
        "Egress / Fire Travel Distance Reference",
        re.compile(r"\b(travel[\s_-]*distance|egress|fire[\s_-]*exit|staircase|escape[\s_-]*route)\b", re.I),
        "Source evidence contains egress or travel-distance annotations. Verify against approved fire strategy.",
    ),
]

_CODE_PATTERN = re.compile(
    r"\b((?:AS|AS/NZS)\s*\d{4}(?:\.\d+)?|NCC(?:\s*Vol(?:ume)?\s*[123])?|BCA|NFPA\s*\d{1,4}|BS\s*\d{4}|EN\s*\d{2,5})\b",
    re.I,
)

_OCCUPANCY_PATTERNS: list[tuple[str, re.Pattern[str], str]] = [
    (
        "Healthcare / Clinic Occupancy Indicators",
        re.compile(r"\b(triage|consultation|procedure\s*room|ecg|hospital|clinic|patient|ward)\b", re.I),
        "Room labels suggest healthcare/clinic use. Official building classification and patient-care class remain unverified.",
    ),
    (
        "Industrial / Workshop Occupancy Indicators",
        re.compile(r"\b(workshop|warehouse|factory|industrial|plant\s*room|loading\s*bay)\b", re.I),
        "Labels suggest industrial/workshop occupancy. Hazard classification and storage heights require confirmation.",
    ),
    (
        "Commercial / Hospitality / Kitchen Indicators",
        re.compile(r"\b(kitchen|pantry|back\s*office|discharge\s*lounge|office|reception)\b", re.I),
        "Ancillary commercial/kitchen spaces identified; confirm suppression or hood/compartmentation boundaries.",
    ),
]

_PERFORMANCE_PATTERN = re.compile(
    r"\b(\d+(?:\.\d+)?\s*(?:kpa|l/min|l/s|mm/min|m2|m²|min|mins|minutes|hours|hr|db|lux|f\.?r\.?l\.?|frl))\b",
    re.I,
)

_STATUS_GAP_PATTERN = re.compile(
    r"\b(not\s+designed|use\s+unconfirmed|not\s+verified|unverified|not\s+identifiable|not\s+for\s+construction)\b",
    re.I,
)


@dataclass
class CandidateProposal:
    category: str
    title: str
    statement: str
    proposed_value: str
    evidence_ids: list[str]
    status: str
    uncertainty_note: str


def _infer_doc_type(filename: str, evidence_items: list[EvidenceItem]) -> str:
    low = filename.lower()
    joined = " ".join(e.normalized_text.lower() for e in evidence_items[:25])
    if low.endswith(".dxf"):
        if "mvp" in low or "coordination" in joined:
            return "CAD_COORDINATION_SHEET"
        return "CAD_DRAWING"
    if "strategy" in low or "fire engineering" in joined:
        return "FIRE_STRATEGY"
    if "spec" in low or "specification" in low:
        return "SPECIFICATION"
    if "enquiry" in low or "rfq" in low or "tender" in low:
        return "ENQUIRY_BRIEF"
    if low.endswith(".pdf"):
        return "PDF_DOCUMENT"
    return "TEXT_DOCUMENT"


def generate_proposals_for_project(db: Session, project: Project, latest_run: ExtractionRun | None = None) -> int:
    """Analyze extracted evidence and project state to propose requirements & gaps without duplication."""
    existing = db.scalars(select(Requirement).where(Requirement.project_id == project.id)).all()
    existing_by_title = {r.title: r for r in existing}

    # Fetch evidence only from current revisions
    current_rev_ids = set(
        db.scalars(
            select(DocumentRevision.id).where(
                DocumentRevision.project_id == project.id,
                DocumentRevision.is_current.is_(True),
            )
        ).all()
    )
    all_evidence = db.scalars(
        select(EvidenceItem).where(
            EvidenceItem.project_id == project.id,
            EvidenceItem.document_revision_id.in_(current_rev_ids) if current_rev_ids else sql_false(),
        )
    ).all()

    proposals: list[CandidateProposal] = []

    # 1. System scope proposals (grouped by system type)
    for title, pattern, note in _SYSTEM_PATTERNS:
        matched_ids = [e.id for e in all_evidence if pattern.search(e.normalized_text)]
        if matched_ids:
            proposals.append(
                CandidateProposal(
                    category="SYSTEM_SCOPE",
                    title=title,
                    statement=f"Source documents reference {title.replace(' Reference', '').lower()} across {len(matched_ids)} extracted evidence item(s).",
                    proposed_value="Referenced in source — scope & design basis unconfirmed",
                    evidence_ids=matched_ids[:10],
                    status="PROPOSED",
                    uncertainty_note=note,
                )
            )

    # 2. Code / standard references
    code_hits: dict[str, list[str]] = {}
    for ev in all_evidence:
        for m in _CODE_PATTERN.finditer(ev.normalized_text):
            code_str = re.sub(r"\s+", " ", m.group(1).upper()).strip()
            code_hits.setdefault(code_str, [])
            if ev.id not in code_hits[code_str]:
                code_hits[code_str].append(ev.id)
    for code_str, ev_ids in code_hits.items():
        proposals.append(
            CandidateProposal(
                category="CODE_REFERENCE",
                title=f"Code / Standard Cited: {code_str}",
                statement=f"Standard or code '{code_str}' appears in uploaded project evidence. Applicable edition and jurisdictional adoption require confirmation.",
                proposed_value=code_str,
                evidence_ids=ev_ids[:8],
                status="PROPOSED",
                uncertainty_note="Presence of a code citation does not confirm edition, jurisdiction, or compliance.",
            )
        )

    # 3. Occupancy / room context indicators
    for title, pattern, note in _OCCUPANCY_PATTERNS:
        matched = [e for e in all_evidence if pattern.search(e.normalized_text)]
        if matched:
            sample_terms = ", ".join(sorted({m.normalized_text.splitlines()[0][:36] for m in matched})[:4])
            proposals.append(
                CandidateProposal(
                    category="OCCUPANCY_CONTEXT",
                    title=title,
                    statement=f"Room/space labels observed ({sample_terms}).",
                    proposed_value="Candidate occupancy clue — classification unverified",
                    evidence_ids=[m.id for m in matched[:10]],
                    status="PROPOSED",
                    uncertainty_note=note,
                )
            )

    # 4. Performance / numeric criteria mentions
    perf_hits: list[tuple[str, str]] = []
    for ev in all_evidence:
        for m in _PERFORMANCE_PATTERN.finditer(ev.normalized_text):
            perf_hits.append((m.group(1), ev.id))
            if len(perf_hits) >= 8:
                break
        if len(perf_hits) >= 8:
            break
    if perf_hits:
        unique_vals = ", ".join(dict.fromkeys(v for v, _ in perf_hits))
        proposals.append(
            CandidateProposal(
                category="PERFORMANCE_INPUT",
                title="Quantitative Parameters / Criteria Cited",
                statement=f"Numeric engineering values/units detected in source text: {unique_vals}.",
                proposed_value=unique_vals[:200],
                evidence_ids=list(dict.fromkeys(eid for _, eid in perf_hits)),
                status="PROPOSED",
                uncertainty_note="Verify exact context, units, and applicable clause before design use.",
            )
        )

    # 4b. Spec vs Addendum / Hazard Class Conflict Detection
    hazard_mentions: dict[str, list[str]] = {}
    hazard_re = re.compile(r"\b(light\s*hazard|ordinary\s*hazard\s*[123]?|high\s*hazard(?:\s*process)?|LH|OH[123]|HHP)\b", re.I)
    for ev in all_evidence:
        for hm in hazard_re.finditer(ev.normalized_text):
            norm_h = re.sub(r"\s+", " ", hm.group(1).upper())
            if norm_h in ("LIGHT HAZARD", "LH"):
                norm_h = "Light Hazard (LH)"
            elif "ORDINARY HAZARD 3" in norm_h or norm_h == "OH3":
                norm_h = "Ordinary Hazard 3 (OH3)"
            elif "ORDINARY HAZARD 2" in norm_h or norm_h == "OH2":
                norm_h = "Ordinary Hazard 2 (OH2)"
            elif "ORDINARY HAZARD 1" in norm_h or norm_h == "OH1":
                norm_h = "Ordinary Hazard 1 (OH1)"
            elif "HIGH HAZARD" in norm_h or norm_h == "HHP":
                norm_h = "High Hazard (HHP)"
            hazard_mentions.setdefault(norm_h, [])
            if ev.id not in hazard_mentions[norm_h]:
                hazard_mentions[norm_h].append(ev.id)
    if len(hazard_mentions) >= 2:
        conflict_ids = [eid for ids in hazard_mentions.values() for eid in ids[:4]]
        proposals.append(
            CandidateProposal(
                category="CONFLICT",
                title="Conflicting Hazard Classifications Across Specs / Addenda",
                statement=f"Multiple hazard classifications detected across project evidence: {', '.join(hazard_mentions.keys())}. Reconcile spec vs addendum before pricing.",
                proposed_value=" / ".join(hazard_mentions.keys()),
                evidence_ids=list(dict.fromkeys(conflict_ids)),
                status="CONFLICTING",
                uncertainty_note="Spec-vs-addendum hazard conflict flagged automatically; raise RFI before BOQ finalization.",
            )
        )

    # 5. Uncertainty / Status Gaps from source documents
    gap_ev_ids = [e.id for e in all_evidence if _STATUS_GAP_PATTERN.search(e.normalized_text)]
    if gap_ev_ids:
        proposals.append(
            CandidateProposal(
                category="MISSING_INPUT",
                title="Unconfirmed Design / Use Status in Drawings",
                statement="Uploaded coordination sheet(s) explicitly indicate unconfirmed use, unverified approvals, or 'NOT DESIGNED' system status.",
                proposed_value="Requires clarification & engineering confirmation",
                evidence_ids=gap_ev_ids[:10],
                status="UNRESOLVED",
                uncertainty_note="Flagged directly from CAD status/snapshot annotations.",
            )
        )

    # 6. External XREF dependencies
    xref_evs = [e for e in all_evidence if e.source_type == "DXF_XREF"]
    if xref_evs:
        uploaded_names = {
            r.original_filename.lower()
            for r in db.scalars(
                select(DocumentRevision).where(
                    DocumentRevision.project_id == project.id,
                    DocumentRevision.is_current.is_(True),
                )
            ).all()
        }
        missing_xrefs = []
        missing_ids = []
        for xev in xref_evs:
            ref_name = xev.raw_text.replace("\\", "/").split("/")[-1].lower()
            if ref_name and ref_name not in uploaded_names:
                missing_xrefs.append(xev.raw_text)
                missing_ids.append(xev.id)
        if missing_xrefs:
            proposals.append(
                CandidateProposal(
                    category="MISSING_INPUT",
                    title="Unresolved External CAD References (XREFs)",
                    statement=f"CAD drawing(s) reference external file(s) not yet uploaded to this project: {', '.join(missing_xrefs)}.",
                    proposed_value=f"{len(missing_xrefs)} missing XREF(s)",
                    evidence_ids=missing_ids,
                    status="UNRESOLVED",
                    uncertainty_note="Upload referenced architectural source DXF/DWGs to inspect underlying room/wall geometry.",
                )
            )

    # 7. Sparse / OCR-needed extraction gaps
    if latest_run is not None:
        needs_ocr = json.loads(latest_run.needs_ocr_pages_json or "[]")
        if needs_ocr:
            ocr_ev_ids = [
                e.id
                for e in all_evidence
                if e.extraction_run_id == latest_run.id and "NEEDS_OCR" in (e.flags_json or "")
            ]
            proposals.append(
                CandidateProposal(
                    category="MISSING_INPUT",
                    title=f"Scanned / Non-Text PDF Pages Detected ({len(needs_ocr)} page(s))",
                    statement=f"Pages {needs_ocr} yielded no native PDF text and require OCR or manual inspection.",
                    proposed_value=f"Pages {needs_ocr}",
                    evidence_ids=ocr_ev_ids[:8],
                    status="UNRESOLVED",
                    uncertainty_note="Never assume empty PDF pages contain no requirements.",
                )
            )

    # 8. Unverified project context gaps (always visible until human confirms)
    unverified_fields = []
    if project.country_jurisdiction == "UNVERIFIED":
        unverified_fields.append("Country/Jurisdiction")
    if project.state_territory == "UNVERIFIED":
        unverified_fields.append("State/Territory")
    if project.building_use_classification == "UNVERIFIED":
        unverified_fields.append("Building Use / Classification")
    if project.applicable_code_edition == "UNVERIFIED":
        unverified_fields.append("Applicable Code Edition")
    if project.fire_strategy_status in ("UNVERIFIED", "NOT_SUPPLIED"):
        unverified_fields.append(f"Approved Fire Strategy ({project.fire_strategy_status})")

    if unverified_fields and not project.context_verified:
        proposals.append(
            CandidateProposal(
                category="MISSING_INPUT",
                title="Project Regulatory & Fire-Strategy Context Unverified",
                statement=f"Required project basis fields remain unverified: {', '.join(unverified_fields)}.",
                proposed_value="Human confirmation required",
                evidence_ids=[],
                status="UNRESOLVED",
                uncertainty_note="Prototype never guesses jurisdiction, code edition, or building class from file names.",
            )
        )

    created_count = 0
    for prop in proposals:
        existing_req = existing_by_title.get(prop.title)
        if existing_req:
            # Update evidence list if item is still unreviewed (PROPOSED/UNRESOLVED)
            if existing_req.status in ("PROPOSED", "UNRESOLVED") and prop.evidence_ids:
                merged_ids = list(dict.fromkeys(json.loads(existing_req.evidence_ids_json or "[]") + prop.evidence_ids))
                existing_req.evidence_ids_json = json.dumps(merged_ids)
                existing_req.statement = prop.statement
            continue
        req = Requirement(
            project_id=project.id,
            tenant_id=project.tenant_id,
            category=prop.category,
            title=prop.title,
            statement=prop.statement,
            proposed_value=prop.proposed_value,
            evidence_ids_json=json.dumps(prop.evidence_ids),
            origin="EXTRACTED_PROPOSAL",
            status=prop.status,
            uncertainty_note=prop.uncertainty_note,
        )
        db.add(req)
        created_count += 1

    db.flush()
    return created_count
