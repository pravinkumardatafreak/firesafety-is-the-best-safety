from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class ProjectCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=240)
    client_name: str = Field(default="Unconfirmed", max_length=240)
    enquiry_reference: str = Field(default="", max_length=120)
    owner: str = Field(..., min_length=1, max_length=120)
    due_date: str | None = Field(default=None, max_length=32)


class ProjectContextUpdate(BaseModel):
    country_jurisdiction: str = Field(..., min_length=1, max_length=120)
    state_territory: str = Field(..., min_length=1, max_length=120)
    building_use_classification: str = Field(..., min_length=1, max_length=160)
    applicable_code_edition: str = Field(..., min_length=1, max_length=160)
    fire_strategy_status: Literal[
        "UNVERIFIED", "NOT_SUPPLIED", "DRAFT_SUPPLIED", "APPROVED_SUPPLIED"
    ]
    mark_verified: bool = True
    rationale: str = Field(default="", max_length=1000)


class RequirementCreate(BaseModel):
    category: Literal[
        "SYSTEM_SCOPE",
        "CODE_REFERENCE",
        "OCCUPANCY_CONTEXT",
        "PERFORMANCE_INPUT",
        "MISSING_INPUT",
        "CONFLICT",
    ] = "SYSTEM_SCOPE"
    title: str = Field(..., min_length=2, max_length=200)
    statement: str = Field(..., min_length=2, max_length=2000)
    proposed_value: str = Field(default="", max_length=240)
    evidence_ids: list[str] = Field(default_factory=list)
    uncertainty_note: str = Field(default="", max_length=1000)


class RequirementDecisionRequest(BaseModel):
    action: Literal["VERIFY", "EDIT", "REJECT", "MARK_CONFLICTING", "MARK_UNRESOLVED"]
    statement: str | None = Field(default=None, max_length=2000)
    proposed_value: str | None = Field(default=None, max_length=240)
    uncertainty_note: str | None = Field(default=None, max_length=1000)
    rationale: str = Field(default="", max_length=1000)


class ClarificationCreate(BaseModel):
    question: str = Field(..., min_length=3, max_length=2000)
    category: str = Field(default="MISSING_INPUT", max_length=64)
    owner: str = Field(..., min_length=1, max_length=120)
    due_date: str | None = Field(default=None, max_length=32)
    linked_requirement_id: str | None = None
    evidence_ids: list[str] = Field(default_factory=list)


class ClarificationUpdate(BaseModel):
    status: Literal[
        "OPEN",
        "AWAITING_RESPONSE",
        "ANSWERED",
        "CLOSED_SCOPE_CHANGED",
        "CLOSED_NO_CHANGE",
    ]
    response_text: str | None = Field(default=None, max_length=2000)
    decision_summary: str | None = Field(default=None, max_length=2000)
    owner: str | None = Field(default=None, max_length=120)
    due_date: str | None = Field(default=None, max_length=32)
    rationale: str = Field(default="", max_length=1000)


class SampleLoadRequest(BaseModel):
    include_architectural_sources: bool = False
    include_massive_oab: bool = False
    project_name: str = Field(
        default="Demo Intake — Supplied Fire Safety Coordination Pack",
        max_length=240,
    )


class DraftFireSafetyRequest(BaseModel):
    revision_id: str | None = None
    workspace_sample_path: str | None = None
    jurisdiction_pack: str = "NCC / AS (Australia)"
    ncc_class: str = "Class 9a (Healthcare / Clinic)"
    hazard_class: Literal["LH", "OH1", "OH2", "OH3", "HHP"] = "LH"
    unit_mode: Literal["AUTO", "MM", "M"] = "AUTO"
    sprinkler_spacing_m: float = Field(default=3.6, ge=1.5, le=10.0)
    detector_spacing_m: float = Field(default=7.5, ge=2.0, le=15.0)
    hydrant_radius_m: float = Field(default=36.0, ge=10.0, le=60.0)
    hose_reel_radius_m: float = Field(default=36.0, ge=10.0, le=60.0)
    emergency_light_spacing_m: float = Field(default=14.0, ge=4.0, le=30.0)
    max_travel_distance_m: float = Field(default=30.0, ge=6.0, le=80.0)
    include_sprinklers: bool = True
    include_detection: bool = True
    include_hydrants: bool = True
    include_hose_reels: bool = True
    include_egress: bool = True
    include_voice_evac: bool = True
    include_clean_agent: bool = True


class StageUpdateRequest(BaseModel):
    stage_number: int = Field(..., ge=1, le=11)
    jurisdiction_pack: str | None = None


class EngineerSignoffRequest(BaseModel):
    engineer_name: str = Field(..., min_length=2, max_length=120)
    license_or_pin: str = Field(..., min_length=3, max_length=40)
    rationale: str = Field(default="Reviewed CAD layout, grid spacing, and hydraulic check.", max_length=1000)


class CommercialApproveRequest(BaseModel):
    margin_pct: float = Field(default=22.0, ge=0.0, le=80.0)
    margin_floor_pct: float = Field(default=18.0, ge=0.0, le=60.0)
    value_limit: float = Field(default=150000.0, ge=1000.0, le=10000000.0)
    rationale: str = Field(default="Commercial margin and bid terms approved.", max_length=1000)


class ProjectSummaryOut(BaseModel):
    id: str
    tenant_id: str
    name: str
    client_name: str
    enquiry_reference: str
    owner: str
    due_date: str | None
    country_jurisdiction: str
    state_territory: str
    building_use_classification: str
    applicable_code_edition: str
    fire_strategy_status: str
    context_verified: bool
    context_verified_by: str | None
    context_verified_at: datetime | None
    workflow_state: str
    created_at: datetime
    updated_at: datetime
