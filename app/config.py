from __future__ import annotations

from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
ORIGINALS_DIR = DATA_DIR / "storage" / "originals"
DERIVED_DIR = DATA_DIR / "storage" / "derived"
EXPORTS_DIR = DATA_DIR / "storage" / "exports"
DB_PATH = DATA_DIR / "pyrova_copilot.db"
DELIVERABLES_DIR = BASE_DIR / "deliverables"
STATIC_DIR = BASE_DIR / "static"

ALLOWED_EXTENSIONS = {".dxf", ".pdf", ".txt", ".md", ".csv", ".json"}
MAX_UPLOAD_BYTES = 200 * 1024 * 1024  # 200 MB
LARGE_DXF_THRESHOLD_BYTES = 25 * 1024 * 1024  # Use streaming DXF scanner above 25 MB

PARSER_VERSION = "pyrova-elt-0.1.0"

SAFETY_DISCLAIMER = (
    "PROTOTYPE REVIEW WORKSPACE ONLY — Organizes project evidence and supports early review. "
    "Does NOT determine code compliance, create an engineered fire-protection design, or replace "
    "a licensed engineer, fire-safety professional, authority, or approved fire strategy. "
    "NOT FOR CONSTRUCTION, PROCUREMENT, OR AUTHORITY SUBMISSION."
)

ROLES = [
    "Enquiry Coordinator",
    "Estimator",
    "Fire-Protection Engineer",
    "Project Manager",
    "Document Controller",
    "Commercial Manager",
    "Administrator",
]


def ensure_directories() -> None:
    for path in (DATA_DIR, ORIGINALS_DIR, DERIVED_DIR, EXPORTS_DIR):
        path.mkdir(parents=True, exist_ok=True)
