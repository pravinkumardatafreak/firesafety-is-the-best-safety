from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from pathlib import Path

import ezdxf

from app.config import LARGE_DXF_THRESHOLD_BYTES

_FIRE_KEYWORDS = (
    "fire",
    "sprink",
    "hydrant",
    "hose",
    "alarm",
    "smoke",
    "egress",
    "travel",
    "pump",
    "extinguish",
    "suppression",
    "ewis",
    "mvp-sheet",
    "fp-",
    "fa-",
    "ve-",
    "fh-",
    "ca-",
    "el-",
)

_ROOM_KEYWORDS = ("room", "label", "text", "anno", "title", "door", "wall", "stair")

_MTEXT_FORMAT_RE = re.compile(r"\\[A-Za-z][^;]*;|\\P|\{|\}")


@dataclass
class ExtractedDxfItem:
    source_type: str
    page_or_entity_ref: str
    cad_layer: str | None
    cad_location: str | None
    raw_text: str
    normalized_text: str
    confidence: float = 0.95
    flags: list[str] = field(default_factory=list)


@dataclass
class DxfExtractionResult:
    status: str  # SUCCEEDED, PARTIAL, FAILED
    parser_name: str
    dxf_version: str
    layouts: list[str]
    layers: list[str]
    fire_layers: list[str]
    xrefs: list[str]
    block_count: int
    entity_count: int
    items: list[ExtractedDxfItem]
    metadata: dict
    errors: list[str]
    preview_svg: str | None = None


def _clean_mtext(text: str) -> str:
    cleaned = text.replace("\\P", "\n")
    cleaned = _MTEXT_FORMAT_RE.sub(" ", cleaned)
    cleaned = re.sub(r"[ \t]+", " ", cleaned)
    lines = [ln.strip() for ln in cleaned.splitlines() if ln.strip()]
    return "\n".join(lines)


def _categorize_layers(layers: list[str]) -> tuple[list[str], list[str]]:
    fire = [l for l in layers if any(k in l.lower() for k in _FIRE_KEYWORDS)]
    arch = [l for l in layers if any(k in l.lower() for k in _ROOM_KEYWORDS)]
    return fire, arch


def _build_svg_preview(doc: ezdxf.document.Drawing, max_segments: int = 2500) -> str | None:
    """Build a lightweight normalized SVG preview from modelspace or first paper-space layout."""
    segments: list[tuple[float, float, float, float, str]] = []
    text_markers: list[tuple[float, float, str, str]] = []

    target_space = doc.modelspace()
    space_label = "Model"
    if len(target_space) <= 2:
        for lay in doc.layouts:
            if lay.name != "Model" and len(lay) > len(target_space):
                target_space = lay
                space_label = lay.name

    for entity in target_space:
        etype = entity.dxftype()
        layer = getattr(entity.dxf, "layer", "0")
        is_fire = any(k in layer.lower() for k in _FIRE_KEYWORDS)
        color = "#d9534f" if is_fire else "#4b647d"

        if etype == "LINE" and len(segments) < max_segments:
            s = entity.dxf.start
            e = entity.dxf.end
            segments.append((float(s.x), float(s.y), float(e.x), float(e.y), color))
        elif etype in ("LWPOLYLINE", "POLYLINE") and len(segments) < max_segments:
            try:
                pts = list(entity.get_points("xy")) if etype == "LWPOLYLINE" else [
                    (float(v.dxf.location.x), float(v.dxf.location.y)) for v in entity.vertices
                ]
                for idx in range(len(pts) - 1):
                    if len(segments) >= max_segments:
                        break
                    segments.append((pts[idx][0], pts[idx][1], pts[idx + 1][0], pts[idx + 1][1], color))
                if getattr(entity, "closed", False) and len(pts) > 2 and len(segments) < max_segments:
                    segments.append((pts[-1][0], pts[-1][1], pts[0][0], pts[0][1], color))
            except Exception:
                continue
        elif etype in ("TEXT", "MTEXT") and len(text_markers) < 160:
            try:
                ins = entity.dxf.insert
                raw = entity.dxf.text if etype == "TEXT" else entity.plain_text()
                txt = " ".join(raw.split())[:42]
                if txt:
                    text_markers.append((float(ins.x), float(ins.y), txt, color))
            except Exception:
                continue

    xs = [s[0] for s in segments] + [s[2] for s in segments] + [t[0] for t in text_markers]
    ys = [s[1] for s in segments] + [s[3] for s in segments] + [t[1] for t in text_markers]
    if not xs or not ys:
        return None

    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    span_x = max(max_x - min_x, 1.0)
    span_y = max(max_y - min_y, 1.0)
    width, height, pad = 900.0, 560.0, 28.0
    scale = min((width - 2 * pad) / span_x, (height - 2 * pad) / span_y)

    def tx(x: float) -> float:
        return pad + (x - min_x) * scale

    def ty(y: float) -> float:
        return height - pad - (y - min_y) * scale

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {int(width)} {int(height)}" '
        f'style="background:#0f172a;font-family:Inter,Segoe UI,sans-serif;">',
        f'<text x="16" y="20" fill="#94a3b8" font-size="11">'
        f'Preview space: {html.escape(space_label)} | Segments: {len(segments)} | Text pins: {len(text_markers)} (non-authoritative preview)</text>',
    ]
    for x1, y1, x2, y2, color in segments:
        parts.append(
            f'<line x1="{tx(x1):.1f}" y1="{ty(y1):.1f}" x2="{tx(x2):.1f}" y2="{ty(y2):.1f}" '
            f'stroke="{color}" stroke-width="1" stroke-opacity="0.82"/>'
        )
    for x, y, txt, color in text_markers:
        px, py = tx(x), ty(y)
        parts.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="2.5" fill="#f59e0b"/>')
        parts.append(
            f'<text x="{px + 4:.1f}" y="{py - 3:.1f}" fill="{color}" font-size="9">'
            f"{html.escape(txt)}</text>"
        )
    parts.append("</svg>")
    return "\n".join(parts)


def _extract_streaming_large_dxf(path: Path) -> DxfExtractionResult:
    """Fast group-code scanner for oversized DXFs (>25 MB) to extract layers, XREFs, and text safely."""
    dxf_version = "UNKNOWN"
    layers: list[str] = []
    xrefs: list[str] = []
    items: list[ExtractedDxfItem] = []
    entity_count = 0

    section = ""
    table_name = ""
    in_entity: str | None = None
    cur: dict[str, str] = {}

    def flush_entity() -> None:
        nonlocal entity_count
        if not in_entity:
            return
        entity_count += 1
        if in_entity in ("TEXT", "MTEXT") and len(items) < 2500:
            raw = cur.get("3", "") + cur.get("1", "")
            norm = _clean_mtext(raw) if in_entity == "MTEXT" else " ".join(raw.split())
            if norm:
                layer = cur.get("8", "0")
                handle = cur.get("5", "?")
                x = cur.get("10", "?")
                y = cur.get("20", "?")
                items.append(
                    ExtractedDxfItem(
                        source_type="DXF_TEXT",
                        page_or_entity_ref=f"Model | Layer: {layer} | Handle: {handle}",
                        cad_layer=layer,
                        cad_location=f"({x}, {y})",
                        raw_text=raw,
                        normalized_text=norm,
                        confidence=0.92,
                        flags=["STREAMING_LARGE_DXF"],
                    )
                )

    with path.open("r", encoding="latin-1", errors="replace") as fh:
        while True:
            code_line = fh.readline()
            if not code_line:
                break
            val_line = fh.readline()
            if not val_line:
                break
            code = code_line.strip()
            val = val_line.rstrip("\r\n")

            if code == "0" and val == "SECTION":
                in_entity = None
                cur = {}
                continue
            if code == "2" and section == "" and val in ("HEADER", "TABLES", "BLOCKS", "ENTITIES", "OBJECTS"):
                section = val
                continue
            if code == "0" and val == "ENDSEC":
                flush_entity()
                in_entity = None
                section = ""
                table_name = ""
                continue

            if section == "HEADER":
                if code == "9" and val == "$ACADVER":
                    cur["_expect_ver"] = "1"
                elif code == "1" and cur.pop("_expect_ver", None):
                    dxf_version = val.strip()
            elif section == "TABLES":
                if code == "0" and val == "TABLE":
                    table_name = ""
                elif code == "2" and not table_name:
                    table_name = val.strip()
                elif table_name == "LAYER" and code == "2":
                    if val.strip() and val.strip() not in layers:
                        layers.append(val.strip())
            elif section == "BLOCKS":
                if code == "1" and val.strip() and (".dwg" in val.lower() or ".dxf" in val.lower()):
                    if val.strip() not in xrefs:
                        xrefs.append(val.strip())
            elif section == "ENTITIES":
                if code == "0":
                    flush_entity()
                    in_entity = val.strip()
                    cur = {}
                elif in_entity in ("TEXT", "MTEXT") and code in ("1", "3", "5", "8", "10", "20"):
                    if code == "3":
                        cur["3"] = cur.get("3", "") + val
                    else:
                        cur[code] = val.strip()

    fire_layers, arch_layers = _categorize_layers(layers)
    summary_items: list[ExtractedDxfItem] = []
    if fire_layers:
        summary_items.append(
            ExtractedDxfItem(
                source_type="DXF_LAYER",
                page_or_entity_ref="Layer Table (Fire/Safety-named layers)",
                cad_layer=", ".join(fire_layers[:12]),
                cad_location="TABLES/LAYER",
                raw_text=", ".join(fire_layers),
                normalized_text=f"Fire/safety-related CAD layers present: {', '.join(fire_layers)}",
                confidence=0.98,
                flags=["STREAMING_LARGE_DXF"],
            )
        )
    for x in xrefs:
        summary_items.append(
            ExtractedDxfItem(
                source_type="DXF_XREF",
                page_or_entity_ref="External Reference (XREF)",
                cad_layer=None,
                cad_location="BLOCKS",
                raw_text=x,
                normalized_text=f"External drawing reference detected: {x}",
                confidence=0.98,
            )
        )
    all_items = summary_items + items
    metadata = {
        "dxf_version": dxf_version,
        "layouts": ["Model (streamed)"],
        "layer_count": len(layers),
        "fire_layers": fire_layers,
        "arch_layers": arch_layers[:30],
        "xrefs": xrefs,
        "entity_count": entity_count,
        "streaming_mode": True,
        "note": "Large DXF (>25 MB) scanned with streaming group-code extractor; geometry SVG omitted.",
    }
    status = "SUCCEEDED" if (entity_count > 0 and (layers or all_items)) else "PARTIAL"
    errors = [] if status == "SUCCEEDED" else ["Streaming DXF scan found 0 usable entities or layers."]
    return DxfExtractionResult(
        status=status,
        parser_name="streaming-dxf-scanner",
        dxf_version=dxf_version,
        layouts=["Model"],
        layers=layers,
        fire_layers=fire_layers,
        xrefs=xrefs,
        block_count=len(xrefs),
        entity_count=entity_count,
        items=all_items,
        metadata=metadata,
        errors=errors,
        preview_svg=None,
    )


def extract_dxf_file(path: Path) -> DxfExtractionResult:
    try:
        size_bytes = path.stat().st_size
        if size_bytes > LARGE_DXF_THRESHOLD_BYTES:
            return _extract_streaming_large_dxf(path)

        doc = ezdxf.readfile(str(path))
        layers = [layer.dxf.name for layer in doc.layers]
        layouts = [lay.name for lay in doc.layouts]
        fire_layers, arch_layers = _categorize_layers(layers)

        xrefs: list[str] = []
        block_count = 0
        for blk in doc.blocks:
            block_count += 1
            if blk.block.is_xref:
                xref_path = getattr(blk.block.dxf, "xref_path", blk.name)
                xrefs.append(str(xref_path))

        items: list[ExtractedDxfItem] = []
        if fire_layers:
            items.append(
                ExtractedDxfItem(
                    source_type="DXF_LAYER",
                    page_or_entity_ref="Layer Table (Fire/Safety-named layers)",
                    cad_layer=", ".join(fire_layers[:12]),
                    cad_location="TABLES/LAYER",
                    raw_text=", ".join(fire_layers),
                    normalized_text=f"Fire/safety-related CAD layers present: {', '.join(fire_layers)}",
                    confidence=0.98,
                )
            )
        for xref in xrefs:
            items.append(
                ExtractedDxfItem(
                    source_type="DXF_XREF",
                    page_or_entity_ref="External Reference (XREF)",
                    cad_layer=None,
                    cad_location="BLOCKS",
                    raw_text=xref,
                    normalized_text=f"External drawing reference: {xref}",
                    confidence=0.99,
                )
            )

        entity_count = 0
        for lay in doc.layouts:
            for entity in lay:
                entity_count += 1
                etype = entity.dxftype()
                if etype in ("TEXT", "MTEXT") and len(items) < 2000:
                    raw = entity.dxf.text if etype == "TEXT" else entity.plain_text()
                    norm = _clean_mtext(raw) if etype == "MTEXT" else " ".join(raw.split())
                    if not norm:
                        continue
                    layer = getattr(entity.dxf, "layer", "0")
                    handle = getattr(entity.dxf, "handle", "?")
                    ins = getattr(entity.dxf, "insert", None)
                    loc = f"({ins.x:.1f}, {ins.y:.1f})" if ins is not None else None
                    items.append(
                        ExtractedDxfItem(
                            source_type="DXF_TEXT",
                            page_or_entity_ref=f"Layout: {lay.name} | Layer: {layer} | Handle: {handle}",
                            cad_layer=layer,
                            cad_location=loc,
                            raw_text=raw,
                            normalized_text=norm,
                            confidence=0.96,
                        )
                    )

        svg = _build_svg_preview(doc)
        metadata = {
            "dxf_version": doc.dxfversion,
            "layouts": layouts,
            "layer_count": len(layers),
            "fire_layers": fire_layers,
            "arch_layers": arch_layers[:30],
            "xrefs": xrefs,
            "block_count": block_count,
            "entity_count": entity_count,
            "streaming_mode": False,
        }
        status = "SUCCEEDED" if items or entity_count > 0 else "PARTIAL"
        return DxfExtractionResult(
            status=status,
            parser_name="ezdxf",
            dxf_version=doc.dxfversion,
            layouts=layouts,
            layers=layers,
            fire_layers=fire_layers,
            xrefs=xrefs,
            block_count=block_count,
            entity_count=entity_count,
            items=items,
            metadata=metadata,
            errors=[],
            preview_svg=svg,
        )
    except Exception as exc:
        return DxfExtractionResult(
            status="FAILED",
            parser_name="ezdxf",
            dxf_version="UNKNOWN",
            layouts=[],
            layers=[],
            fire_layers=[],
            xrefs=[],
            block_count=0,
            entity_count=0,
            items=[],
            metadata={},
            errors=[f"DXF parsing failed: {type(exc).__name__}: {exc}"],
            preview_svg=None,
        )
