from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

from app.config import ALLOWED_EXTENSIONS, DERIVED_DIR, EXPORTS_DIR, ORIGINALS_DIR, ensure_directories

_SAFE_CHAR_RE = re.compile(r"[^A-Za-z0-9._-]+")


def sanitize_filename(filename: str) -> str:
    base = Path(filename).name.strip()
    if not base:
        return "uploaded_file"
    cleaned = _SAFE_CHAR_RE.sub("_", base)
    return cleaned[:180] or "uploaded_file"


def get_extension(filename: str) -> str:
    return Path(filename).suffix.lower()


def is_supported_extension(ext: str) -> bool:
    return ext.lower() in ALLOWED_EXTENSIONS


def infer_media_type(ext: str) -> str:
    mapping = {
        ".dxf": "application/dxf",
        ".pdf": "application/pdf",
        ".txt": "text/plain",
        ".md": "text/markdown",
        ".csv": "text/csv",
        ".json": "application/json",
    }
    return mapping.get(ext.lower(), "application/octet-stream")


def compute_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def preserve_original_bytes(
    tenant_id: str, project_id: str, sha256_hex: str, original_filename: str, data: bytes
) -> str:
    """Write immutable original bytes keyed by SHA-256 and return relative storage key."""
    ensure_directories()
    safe_name = sanitize_filename(original_filename)
    rel_path = Path(tenant_id) / project_id / f"{sha256_hex[:16]}_{safe_name}"
    abs_path = ORIGINALS_DIR / rel_path
    abs_path.parent.mkdir(parents=True, exist_ok=True)
    if not abs_path.exists():
        abs_path.write_bytes(data)
        try:
            os.chmod(abs_path, 0o444)
        except OSError:
            pass
    return rel_path.as_posix()


def resolve_original_path(storage_key: str) -> Path:
    return ORIGINALS_DIR / storage_key


def save_derived_json(tenant_id: str, project_id: str, run_id: str, payload: dict) -> str:
    ensure_directories()
    rel_path = Path(tenant_id) / project_id / f"{run_id}_derived.json"
    abs_path = DERIVED_DIR / rel_path
    abs_path.parent.mkdir(parents=True, exist_ok=True)
    abs_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return rel_path.as_posix()


def save_preview_svg(tenant_id: str, project_id: str, run_id: str, svg_content: str) -> str:
    ensure_directories()
    rel_path = Path(tenant_id) / project_id / f"{run_id}_preview.svg"
    abs_path = DERIVED_DIR / rel_path
    abs_path.parent.mkdir(parents=True, exist_ok=True)
    abs_path.write_text(svg_content, encoding="utf-8")
    return rel_path.as_posix()


def resolve_derived_path(derived_key: str) -> Path:
    return DERIVED_DIR / derived_key


def save_export_file(tenant_id: str, project_id: str, filename: str, data: bytes) -> Path:
    ensure_directories()
    safe_name = sanitize_filename(filename)
    abs_path = EXPORTS_DIR / tenant_id / project_id / safe_name
    abs_path.parent.mkdir(parents=True, exist_ok=True)
    abs_path.write_bytes(data)
    return abs_path


def allocate_generated_dxf_path(tenant_id: str, project_id: str, draft_id: str, source_name: str) -> tuple[str, Path]:
    ensure_directories()
    stem = sanitize_filename(Path(source_name).stem)
    rel = Path(tenant_id) / project_id / f"{draft_id}_{stem}_AU_FIRE_DRAFT.dxf"
    abs_path = DERIVED_DIR / rel
    abs_path.parent.mkdir(parents=True, exist_ok=True)
    return rel.as_posix(), abs_path
