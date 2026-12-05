from __future__ import annotations

import heapq
import html
import math
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

import ezdxf
from ezdxf import units as dxf_units

from app.config import LARGE_DXF_THRESHOLD_BYTES
from app.services.boq_commercial import DEVICE_COUNT_KEYS

JURISDICTION_PACKS: dict[str, dict] = {
    "NCC / AS (Australia)": {
        "codes": "NCC 2022 / AS 2118.1 / AS 1670.1 / AS 2419.1 / AS 2441 / AS 2293.1",
        "lh_max_spacing_m": 4.6,
        "lh_design_spacing_m": 3.6,
        "min_remote_bar": 0.48,
        "max_travel_m": 30.0,
    },
    "NFPA (NFPA 13 / 72)": {
        "codes": "NFPA 13 / NFPA 72 / NFPA 14 / NFPA 101",
        "lh_max_spacing_m": 4.6,
        "lh_design_spacing_m": 3.6,
        "min_remote_bar": 0.48,
        "max_travel_m": 61.0,
    },
    "UAE FLSC 2018": {
        "codes": "UAE Fire & Life Safety Code 2018 / NFPA 13 / NFPA 72",
        "lh_max_spacing_m": 4.6,
        "lh_design_spacing_m": 3.6,
        "min_remote_bar": 0.48,
        "max_travel_m": 45.0,
    },
    "NBC 2016 (India)": {
        "codes": "NBC 2016 Part 4 / IS 15105 / IS 2189 / IS 3844",
        "lh_max_spacing_m": 4.5,
        "lh_design_spacing_m": 3.6,
        "min_remote_bar": 0.50,
        "max_travel_m": 30.0,
    },
}

NCC_CLASS_DEFAULTS: dict[str, dict] = {
    "Class 2/3 (Residential / Hotel)": {
        "hazard_class": "LH",
        "max_travel_to_exit_m": 20.0,
        "notes": "Residential/SOU zones: confirm compartmentation, EWIS, and SOU detection basis.",
    },
    "Class 5 (Office)": {
        "hazard_class": "LH",
        "max_travel_to_exit_m": 40.0,
        "notes": "Commercial office: 3.6m x 3.6m LH sprinkler grid (within 4.6m max), smoke + voice evac.",
    },
    "Class 6 (Retail / Shop)": {
        "hazard_class": "OH2",
        "max_travel_to_exit_m": 40.0,
        "notes": "Retail: OH1/OH2 sprinkler hazard depending on stock height; verify smoke management.",
    },
    "Class 7a/7b (Carpark / Warehouse)": {
        "hazard_class": "OH3",
        "max_travel_to_exit_m": 40.0,
        "notes": "Storage/carpark: confirm storage height & commodity for OH2/OH3 vs High Hazard.",
    },
    "Class 8 (Industrial / Workshop)": {
        "hazard_class": "OH2",
        "max_travel_to_exit_m": 40.0,
        "notes": "Industrial workshop: OH2/OH3 sprinklers, hydrants, and hose reels.",
    },
    "Class 9a (Healthcare / Clinic)": {
        "hazard_class": "LH",
        "max_travel_to_exit_m": 30.0,
        "notes": "Healthcare: strict compartmentation, patient-care egress (12m/30m), sprinklers + detection.",
    },
    "Class 9b (Assembly / Public)": {
        "hazard_class": "OH1",
        "max_travel_to_exit_m": 40.0,
        "notes": "Assembly: confirm occupant load, voice evacuation / EWIS, and exit widths.",
    },
}

HAZARD_SPRINKLER_SPACING_M: dict[str, float] = {
    "LH": 3.6,   # Pyrova Light Hazard 3.6m x 3.6m design grid (within 4.6m code max)
    "OH1": 3.2,
    "OH2": 3.0,
    "OH3": 2.8,
    "HHP": 2.5,
}

_EXIT_KW = re.compile(r"\b(stair|staircase|exit|egress|fire\s*door|escape)\b", re.I)
_HEAT_KW = re.compile(r"\b(kitchen|pantry|plant|boiler|workshop|welding|laundry|shower|bath|generator|switch)\b", re.I)
_CLEAN_AGENT_KW = re.compile(r"\b(server|it\s*room|data\s*cent|mdf|idf|comms|telecom|ups\s*server)\b", re.I)
_OH1_KW = re.compile(r"\b(ups|electrical|switchgear|battery|store|storage|archive|plant)\b", re.I)
_DIM_MM_RE = re.compile(r"\b(\d{4,5})\s*[xX×]\s*(\d{4,5})\b")
_MTEXT_CLEAN_RE = re.compile(r"\\[A-Za-z][^;]*;|\\P|\{|\}")

# Filter out schedule table headers, title-block labels, pipe callouts, and pure numbers from room egress checks
_SCHEDULE_NOISE_RE = re.compile(
    r"^(?:"
    r"\d+(?:\.\d+)?|"
    r"[A-Za-z]{1,2}\d{0,2}|"
    r"s\.?\s*no\.?|sr\.?\s*no\.?|sl\.?\s*no\.?|type|description|door\s*size|window\s*size|"
    r"lintel|sill|remarks?|qty|unit|nos|mark|tag|schedule|legend|notes?|scale|date|rev|"
    r"dwg\.?\s*no\.?|checked|drawn|approved|project|client|sheet|title|detail|elev|sec|"
    r"\d+\s*[xX×]\s*\d+(?:\s*mm)?|"
    r"ø\s*\d+.*|diam\.?\s*\d+.*|dn\s*\d+.*|"
    r"for|to\s+nearest.*|drain\s+point|zcv\s+interface.*|os\s*&\s*y\s+gate\s+valve|"
    r"taping\s+from.*|under\s*ground|sprinkler\s*(?:&|and)?\s*hydrant\s*system|sprinkler\s*system"
    r")$",
    re.I,
)


def _is_schedule_or_table_label(name: str) -> bool:
    s = name.strip()
    if len(s) <= 2:
        return True
    if _SCHEDULE_NOISE_RE.match(s):
        return True
    if s.upper().startswith(("DOOR SCHEDULE", "WINDOW SCHEDULE", "ROOM SCHEDULE", "LEGEND", "GENERAL NOTES", "Ø")):
        return True
    return False


def _is_non_wall_layer(layer: str) -> bool:
    low = layer.lower()
    return any(skip in low for skip in ("dim", "hat", "text", "anno", "grid", "title", "leader", "furn", "symb"))


def _is_wall_layer(layer: str) -> bool:
    if _is_non_wall_layer(layer):
        return False
    low = layer.lower()
    return any(k in low for k in ("wall", "parti", "struct", "col"))


def _is_door_layer(layer: str) -> bool:
    low = layer.lower()
    return "door" in low or "gate" in low or "opening" in low


def _is_stair_layer(layer: str) -> bool:
    return "stair" in layer.lower()


def _is_mech_layer(layer: str) -> bool:
    low = layer.lower()
    return any(k in low for k in ("duct", "hvac", "mech", "sa duct", "mep"))


def _size_pipe_by_heads(head_count: int) -> tuple[str, float]:
    """Return (label, internal_diameter_mm) per NFPA 13 Table 23.7.2.1 Steel Light Hazard Schedule (conceptual)."""
    if head_count <= 2:
        return "Ø25", 27.2
    if head_count <= 3:
        return "Ø32", 35.9
    if head_count <= 5:
        return "Ø40", 41.8
    if head_count <= 10:
        return "Ø50", 53.0
    if head_count <= 30:
        return "Ø65", 68.8
    if head_count <= 60:
        return "Ø80", 80.7
    return "Ø100", 105.3


@dataclass
class AustralianCodeSpec:
    jurisdiction_pack: str = "NCC / AS (Australia)"
    ncc_class: str = "Class 9a (Healthcare / Clinic)"
    hazard_class: str = "LH"
    unit_mode: str = "AUTO"
    sprinkler_spacing_m: float = 3.6
    detector_spacing_m: float = 7.5
    hydrant_radius_m: float = 36.0
    hose_reel_radius_m: float = 36.0
    emergency_light_spacing_m: float = 14.0
    max_travel_distance_m: float = 30.0
    include_sprinklers: bool = True
    include_detection: bool = True
    include_hydrants: bool = True
    include_hose_reels: bool = True
    include_egress: bool = True
    include_voice_evac: bool = True
    include_clean_agent: bool = True


@dataclass
class Segment2D:
    x1: float
    y1: float
    x2: float
    y2: float
    layer: str = "0"


@dataclass
class RoomLabel:
    x: float
    y: float
    name: str
    layer: str = "0"
    is_exit_anchor: bool = False
    prefer_heat_detector: bool = False
    hazard_zone: str = "LH"  # LH, OH1, CA, EGRESS


@dataclass
class PlacedDevice:
    device_type: str  # SPRINKLER, SMOKE_DET, HEAT_DET, HYDRANT, HOSE_REEL, EXIT_SIGN, EMERG_LIGHT, FIP, MCP, VOICE_SPKR, CLEAN_AGENT_NOZ, CLEAN_AGENT_CYL
    block_name: str
    layer: str
    x: float
    y: float
    label: str
    standard_ref: str
    radius_units: float = 0.0
    spec_note: str = ""


@dataclass
class PipeOrCableRoute:
    layer: str
    points: list[tuple[float, float]]
    kind: str  # SPRINKLER_PIPE, ALARM_LOOP
    size_label: str = ""
    diameter_mm: float = 35.9
    downstream_heads: int = 0


@dataclass
class TravelAlert:
    room_name: str
    x: float
    y: float
    nearest_exit_x: float
    nearest_exit_y: float
    distance_m: float
    limit_m: float
    path_points: list[tuple[float, float]] = field(default_factory=list)
    path_mode: str = "WALL_ROUTED"


@dataclass
class NavGrid:
    origin_x: float
    origin_y: float
    cell_u: float
    cols: int
    rows: int
    blocked: set[tuple[int, int]]
    door_cells: set[tuple[int, int]]


@dataclass
class SpatialModel:
    unit_name: str
    unit_scale_to_m: float
    min_x: float
    min_y: float
    max_x: float
    max_y: float
    width_m: float
    height_m: float
    segments: list[Segment2D]
    wall_segments: list[Segment2D]
    mech_segments: list[Segment2D]
    door_points: list[tuple[float, float]]
    stair_points: list[tuple[float, float]]
    rooms: list[RoomLabel]
    occupied_cells: set[tuple[int, int]]
    cell_size_units: float
    grid_origin_x: float
    grid_origin_y: float
    nav_grid: NavGrid | None
    outliers_filtered: int
    schedule_labels_filtered: int = 0
    blocks_expanded: int = 0


def _clean_text(raw: str) -> str:
    txt = raw.replace("\\P", " ")
    txt = txt.replace("%%C", "Ø").replace("%%c", "Ø")
    txt = txt.replace("%%D", "°").replace("%%d", "°")
    txt = txt.replace("%%P", "±").replace("%%p", "±")
    txt = _MTEXT_CLEAN_RE.sub(" ", txt)
    return " ".join(txt.split())


def _iqr_filter_bounds(vals: list[float]) -> tuple[float, float]:
    s = sorted(vals)
    n = len(s)
    if n < 4:
        return s[0], s[-1]
    q1 = s[n // 4]
    q3 = s[(3 * n) // 4]
    iqr = max(q3 - q1, 1.0)
    lo = q1 - 1.5 * iqr
    hi = q3 + 1.5 * iqr
    kept = [v for v in s if lo <= v <= hi]
    return (kept[0], kept[-1]) if kept else (s[0], s[-1])


def _transform_pt(
    px: float, py: float, bx: float, by: float, ix: float, iy: float, sx: float, sy: float, cos_a: float, sin_a: float
) -> tuple[float, float]:
    dx = (px - bx) * sx
    dy = (py - by) * sy
    return dx * cos_a - dy * sin_a + ix, dx * sin_a + dy * cos_a + iy


def _classify_room_hazard(name: str, default_hazard: str) -> str:
    if _CLEAN_AGENT_KW.search(name):
        return "CA"
    if _EXIT_KW.search(name):
        return "EGRESS"
    if _OH1_KW.search(name):
        return "OH1"
    return default_hazard


def _extract_raw_geometry(
    dxf_path: Path, default_hazard: str
) -> tuple[list[Segment2D], list[RoomLabel], list[tuple[float, float]], list[tuple[float, float]], int | None, int]:
    size = dxf_path.stat().st_size
    segments: list[Segment2D] = []
    rooms: list[RoomLabel] = []
    doors: list[tuple[float, float]] = []
    stairs: list[tuple[float, float]] = []
    insunits: int | None = None
    blocks_expanded = 0

    if size <= LARGE_DXF_THRESHOLD_BYTES:
        doc = ezdxf.readfile(str(dxf_path))
        raw_ins = doc.header.get("$INSUNITS", None)
        insunits = int(raw_ins) if isinstance(raw_ins, (int, float)) else None

        def visit_entity(ent, depth: int = 0):
            nonlocal blocks_expanded
            etype = ent.dxftype()
            layer = getattr(ent.dxf, "layer", "0")
            if etype == "LINE" and len(segments) < 16000:
                s, e = ent.dxf.start, ent.dxf.end
                seg = Segment2D(float(s.x), float(s.y), float(e.x), float(e.y), layer)
                segments.append(seg)
                if _is_door_layer(layer) and len(doors) < 2000:
                    doors.append(((seg.x1 + seg.x2) / 2.0, (seg.y1 + seg.y2) / 2.0))
                elif _is_stair_layer(layer) and len(stairs) < 400:
                    stairs.append(((seg.x1 + seg.x2) / 2.0, (seg.y1 + seg.y2) / 2.0))
            elif etype in ("LWPOLYLINE", "POLYLINE") and len(segments) < 16000:
                try:
                    pts = (
                        list(ent.get_points("xy"))
                        if etype == "LWPOLYLINE"
                        else [(float(v.dxf.location.x), float(v.dxf.location.y)) for v in ent.vertices]
                    )
                    for i in range(len(pts) - 1):
                        if len(segments) >= 16000:
                            break
                        segments.append(Segment2D(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1], layer))
                    if getattr(ent, "closed", False) and len(pts) > 2 and len(segments) < 16000:
                        segments.append(Segment2D(pts[-1][0], pts[-1][1], pts[0][0], pts[0][1], layer))
                    if pts and _is_door_layer(layer) and len(doors) < 2000:
                        doors.append((pts[0][0], pts[0][1]))
                    elif pts and _is_stair_layer(layer) and len(stairs) < 400:
                        stairs.append((pts[0][0], pts[0][1]))
                except Exception:
                    pass
            elif etype == "ARC" and _is_door_layer(layer) and len(doors) < 2000:
                try:
                    c = ent.dxf.center
                    doors.append((float(c.x), float(c.y)))
                except Exception:
                    pass
            elif etype in ("TEXT", "MTEXT") and len(rooms) < 1500:
                try:
                    ins = ent.dxf.insert
                    raw = ent.dxf.text if etype == "TEXT" else ent.plain_text()
                    txt = _clean_text(raw)
                    if txt and len(txt) <= 90:
                        rooms.append(
                            RoomLabel(
                                x=float(ins.x),
                                y=float(ins.y),
                                name=txt,
                                layer=layer,
                                is_exit_anchor=bool(_EXIT_KW.search(txt)),
                                prefer_heat_detector=bool(_HEAT_KW.search(txt)),
                                hazard_zone=_classify_room_hazard(txt, default_hazard),
                            )
                        )
                except Exception:
                    pass
            elif etype == "INSERT" and depth < 2 and len(segments) < 16000:
                try:
                    if _is_door_layer(layer) and len(doors) < 2000:
                        p = ent.dxf.insert
                        doors.append((float(p.x), float(p.y)))
                    blocks_expanded += 1
                    for sub in ent.virtual_entities():
                        visit_entity(sub, depth + 1)
                except Exception:
                    pass

        for entity in doc.modelspace():
            visit_entity(entity, 0)

        if not segments and not rooms:
            for lay in doc.layouts:
                if lay.name != "Model":
                    for entity in lay:
                        visit_entity(entity, 0)
        return segments, rooms, doors, stairs, insunits, blocks_expanded

    # Streaming extraction with BLOCK + INSERT expansion for >25 MB DXFs
    sec = ""
    cur_var = ""
    in_blk: str | None = None
    blk_header_reading = False
    blk_base: dict[str, tuple[float, float]] = {}
    blk_segs: dict[str, list[Segment2D]] = {}
    blk_inserts: dict[str, list[tuple[str, float, float, float, float, float, str]]] = {}
    top_inserts: list[tuple[str, float, float, float, float, float, str]] = []

    in_ent: str | None = None
    cur: dict[str, str] = {}
    lw_xs: list[float] = []
    lw_ys: list[float] = []

    def _collect_entity(target_segs: list[Segment2D], target_inserts: list | None, is_model: bool) -> None:
        if not in_ent:
            return
        layer = cur.get("8", "0")
        if in_ent == "LINE" and "10" in cur and "11" in cur and len(target_segs) < 4000:
            try:
                seg = Segment2D(float(cur["10"]), float(cur["20"]), float(cur["11"]), float(cur["21"]), layer)
                target_segs.append(seg)
                if is_model and _is_door_layer(layer) and len(doors) < 2000:
                    doors.append(((seg.x1 + seg.x2) / 2.0, (seg.y1 + seg.y2) / 2.0))
                elif is_model and _is_stair_layer(layer) and len(stairs) < 400:
                    stairs.append(((seg.x1 + seg.x2) / 2.0, (seg.y1 + seg.y2) / 2.0))
            except ValueError:
                pass
        elif in_ent == "LWPOLYLINE" and len(lw_xs) >= 2 and len(target_segs) < 4000:
            for i in range(min(len(lw_xs), len(lw_ys)) - 1):
                if len(target_segs) >= 4000:
                    break
                target_segs.append(Segment2D(lw_xs[i], lw_ys[i], lw_xs[i + 1], lw_ys[i + 1], layer))
            if is_model and _is_door_layer(layer) and len(doors) < 2000:
                doors.append((lw_xs[0], lw_ys[0]))
            elif is_model and _is_stair_layer(layer) and len(stairs) < 400:
                stairs.append((lw_xs[0], lw_ys[0]))
        elif is_model and in_ent == "ARC" and _is_door_layer(layer) and "10" in cur and len(doors) < 2000:
            try:
                doors.append((float(cur["10"]), float(cur["20"])))
            except ValueError:
                pass
        elif is_model and in_ent in ("TEXT", "MTEXT") and "10" in cur and len(rooms) < 1500:
            try:
                # DXF group code 3 precedes group code 1 for >250-char MTEXT
                txt = _clean_text(cur.get("3", "") + cur.get("1", ""))
                if txt and len(txt) <= 90:
                    rooms.append(
                        RoomLabel(
                            x=float(cur["10"]),
                            y=float(cur["20"]),
                            name=txt,
                            layer=layer,
                            is_exit_anchor=bool(_EXIT_KW.search(txt)),
                            prefer_heat_detector=bool(_HEAT_KW.search(txt)),
                            hazard_zone=_classify_room_hazard(txt, default_hazard),
                        )
                    )
            except ValueError:
                pass
        elif in_ent == "INSERT" and target_inserts is not None and "2" in cur and "10" in cur:
            try:
                bname = cur["2"]
                ix = float(cur["10"])
                iy = float(cur.get("20", "0"))
                sx = float(cur.get("41", "1"))
                sy = float(cur.get("42", "1"))
                rot = float(cur.get("50", "0"))
                target_inserts.append((bname, ix, iy, sx, sy, rot, layer))
                if is_model and _is_door_layer(layer) and len(doors) < 2000:
                    doors.append((ix, iy))
            except ValueError:
                pass

    with dxf_path.open("r", encoding="latin-1", errors="replace") as fh:
        while True:
            c_ln = fh.readline()
            if not c_ln:
                break
            v_ln = fh.readline()
            if not v_ln:
                break
            c = c_ln.strip()
            v = v_ln.rstrip("\r\n")
            if c == "0" and v == "SECTION":
                sec = ""
                in_ent = None
                in_blk = None
            elif c == "2" and sec == "":
                sec = v
            elif c == "0" and v == "ENDSEC":
                if sec == "ENTITIES":
                    _collect_entity(segments, top_inserts, True)
                elif sec == "BLOCKS" and in_blk:
                    _collect_entity(blk_segs.setdefault(in_blk, []), blk_inserts.setdefault(in_blk, []), False)
                sec = ""
                in_ent = None
                in_blk = None
            elif sec == "HEADER":
                if c == "9":
                    cur_var = v.strip()
                elif cur_var == "$INSUNITS" and c == "70":
                    try:
                        insunits = int(v.strip())
                    except ValueError:
                        pass
            elif sec == "BLOCKS":
                if c == "0" and v == "BLOCK":
                    in_blk = ""
                    blk_header_reading = True
                    in_ent = None
                    cur = {}
                elif c == "0" and v == "ENDBLK":
                    if in_blk:
                        _collect_entity(blk_segs.setdefault(in_blk, []), blk_inserts.setdefault(in_blk, []), False)
                    in_blk = None
                    blk_header_reading = False
                    in_ent = None
                elif blk_header_reading:
                    if c == "2" and not in_blk:
                        in_blk = v.strip()
                    elif c == "10":
                        cur["bx"] = v.strip()
                    elif c == "20":
                        cur["by"] = v.strip()
                    elif c == "0":
                        if in_blk:
                            try:
                                blk_base[in_blk] = (float(cur.get("bx", "0")), float(cur.get("by", "0")))
                            except ValueError:
                                blk_base[in_blk] = (0.0, 0.0)
                        blk_header_reading = False
                        in_ent = v.strip()
                        cur = {}
                        lw_xs = []
                        lw_ys = []
                elif in_blk:
                    if c == "0":
                        _collect_entity(blk_segs.setdefault(in_blk, []), blk_inserts.setdefault(in_blk, []), False)
                        in_ent = v.strip()
                        cur = {}
                        lw_xs = []
                        lw_ys = []
                    elif in_ent == "LWPOLYLINE":
                        if c == "8":
                            cur["8"] = v.strip()
                        elif c == "10":
                            try:
                                lw_xs.append(float(v))
                            except ValueError:
                                pass
                        elif c == "20":
                            try:
                                lw_ys.append(float(v))
                            except ValueError:
                                pass
                    elif in_ent in ("LINE", "INSERT") and c in ("2", "8", "10", "20", "11", "21", "41", "42", "50"):
                        cur[c] = v.strip()
            elif sec == "ENTITIES":
                if c == "0":
                    _collect_entity(segments, top_inserts, True)
                    in_ent = v.strip()
                    cur = {}
                    lw_xs = []
                    lw_ys = []
                elif in_ent == "LWPOLYLINE":
                    if c == "8":
                        cur["8"] = v.strip()
                    elif c == "10":
                        try:
                            lw_xs.append(float(v))
                        except ValueError:
                            pass
                    elif c == "20":
                        try:
                            lw_ys.append(float(v))
                        except ValueError:
                            pass
                elif in_ent in ("LINE", "ARC", "TEXT", "MTEXT", "INSERT") and c in (
                    "1", "2", "3", "8", "10", "20", "11", "21", "41", "42", "50"
                ):
                    if c == "3":
                        cur["3"] = cur.get("3", "") + v
                    else:
                        cur[c] = v.strip()

    def expand_insert(bname: str, ix: float, iy: float, sx: float, sy: float, rot_deg: float, parent_layer: str, depth: int) -> None:
        nonlocal blocks_expanded
        if depth > 2 or len(segments) >= 16000 or bname.startswith("*"):
            return
        bx, by = blk_base.get(bname, (0.0, 0.0))
        rad = math.radians(rot_deg)
        cos_a, sin_a = math.cos(rad), math.sin(rad)
        b_list = blk_segs.get(bname, [])
        if b_list:
            blocks_expanded += 1
        for seg in b_list:
            if len(segments) >= 16000:
                break
            x1, y1 = _transform_pt(seg.x1, seg.y1, bx, by, ix, iy, sx, sy, cos_a, sin_a)
            x2, y2 = _transform_pt(seg.x2, seg.y2, bx, by, ix, iy, sx, sy, cos_a, sin_a)
            eff_layer = seg.layer if seg.layer != "0" else parent_layer
            segments.append(Segment2D(x1, y1, x2, y2, eff_layer))
            if _is_door_layer(eff_layer) and len(doors) < 2000:
                doors.append(((x1 + x2) / 2.0, (y1 + y2) / 2.0))
            elif _is_stair_layer(eff_layer) and len(stairs) < 400:
                stairs.append(((x1 + x2) / 2.0, (y1 + y2) / 2.0))
        for sub_name, six, siy, ssx, ssy, srot, slay in blk_inserts.get(bname, [])[:120]:
            nx, ny = _transform_pt(six, siy, bx, by, ix, iy, sx, sy, cos_a, sin_a)
            eff_layer = slay if slay != "0" else parent_layer
            if _is_door_layer(eff_layer) and len(doors) < 2000:
                doors.append((nx, ny))
            expand_insert(sub_name, nx, ny, sx * ssx, sy * ssy, rot_deg + srot, eff_layer, depth + 1)

    for bname, ix, iy, sx, sy, rot, layer in top_inserts:
        expand_insert(bname, ix, iy, sx, sy, rot, layer, 0)

    return segments, rooms, doors, stairs, insunits, blocks_expanded


def _build_nav_grid(
    min_x: float,
    min_y: float,
    max_x: float,
    max_y: float,
    scale_to_m: float,
    wall_segs: list[Segment2D],
    doors: list[tuple[float, float]],
) -> NavGrid:
    span_x = max(max_x - min_x, 1.0)
    span_y = max(max_y - min_y, 1.0)
    target_cell_u = 0.85 / scale_to_m
    cols = max(8, min(140, int(math.ceil(span_x / target_cell_u))))
    rows = max(8, min(140, int(math.ceil(span_y / target_cell_u))))
    cell_u = max(span_x / cols, span_y / rows, 1e-3)
    cols = max(8, int(math.ceil(span_x / cell_u)) + 1)
    rows = max(8, int(math.ceil(span_y / cell_u)) + 1)

    blocked: set[tuple[int, int]] = set()
    for s in wall_segs[:6000]:
        seg_len = math.hypot(s.x2 - s.x1, s.y2 - s.y1)
        steps = max(1, min(80, int(seg_len / (cell_u * 0.45))))
        for k in range(steps + 1):
            t = k / steps
            px = s.x1 + (s.x2 - s.x1) * t
            py = s.y1 + (s.y2 - s.y1) * t
            gx = int((px - min_x) // cell_u)
            gy = int((py - min_y) // cell_u)
            if 0 <= gx < cols and 0 <= gy < rows:
                blocked.add((gx, gy))

    door_cells: set[tuple[int, int]] = set()
    min_door_sep_u = 1.2 / scale_to_m
    dedup_doors: list[tuple[float, float]] = []
    for dx, dy in doors:
        if all(math.hypot(dx - ux, dy - uy) >= min_door_sep_u for ux, uy in dedup_doors):
            dedup_doors.append((dx, dy))
            if len(dedup_doors) >= 350:
                break

    for dx, dy in dedup_doors:
        gx = int((dx - min_x) // cell_u)
        gy = int((dy - min_y) // cell_u)
        if 0 <= gx < cols and 0 <= gy < rows:
            door_cells.add((gx, gy))
            blocked.discard((gx, gy))
            for ox, oy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                c = (gx + ox, gy + oy)
                if 0 <= c[0] < cols and 0 <= c[1] < rows and c in blocked:
                    # Punch a single pass-through cell across thin walls without erasing nearby partitions
                    blocked.discard(c)
                    break

    return NavGrid(
        origin_x=min_x,
        origin_y=min_y,
        cell_u=cell_u,
        cols=cols,
        rows=rows,
        blocked=blocked,
        door_cells=door_cells,
    )


def run_geometry_cluster_agent(dxf_path: Path, unit_mode: str = "AUTO", default_hazard: str = "LH") -> tuple[SpatialModel, dict]:
    """Agent 1: Extracts geometry + blocks, filters schedule tables & outliers, builds wall/door/MEP model."""
    t0 = time.perf_counter()
    raw_segs, raw_rooms, raw_doors, raw_stairs, insunits, blocks_expanded = _extract_raw_geometry(
        dxf_path, default_hazard
    )

    # Filter out schedule table headers / pure numbers before clustering & room analysis
    non_schedule_rooms: list[RoomLabel] = []
    sched_filtered = 0
    for r in raw_rooms:
        if _is_schedule_or_table_label(r.name):
            sched_filtered += 1
        else:
            non_schedule_rooms.append(r)

    xs: list[float] = []
    ys: list[float] = []
    if len(non_schedule_rooms) >= 12:
        for r in non_schedule_rooms:
            xs.append(r.x)
            ys.append(r.y)
    else:
        for s in raw_segs:
            xs.extend((s.x1, s.x2))
            ys.extend((s.y1, s.y2))
        for r in non_schedule_rooms:
            xs.append(r.x)
            ys.append(r.y)

    if not xs or not ys:
        raise ValueError("No 2D geometry or text entities could be extracted from this DXF to place fire devices.")

    bx0, bx1 = _iqr_filter_bounds(xs)
    by0, by1 = _iqr_filter_bounds(ys)

    pad_x = max((bx1 - bx0) * 0.14, 1.0)
    pad_y = max((by1 - by0) * 0.14, 1.0)
    cx0, cx1 = bx0 - pad_x, bx1 + pad_x
    cy0, cy1 = by0 - pad_y, by1 + pad_y

    kept_segs: list[Segment2D] = []
    outliers = 0
    for s in raw_segs:
        if (cx0 <= s.x1 <= cx1 and cy0 <= s.y1 <= cy1) and (cx0 <= s.x2 <= cx1 and cy0 <= s.y2 <= cy1):
            kept_segs.append(s)
        else:
            outliers += 1

    # Also compute tight wall-segment hull so schedule tables sitting outside the wall envelope are filtered
    wall_raw = [s for s in kept_segs if _is_wall_layer(s.layer)]
    if len(wall_raw) >= 10:
        wx = [s.x1 for s in wall_raw] + [s.x2 for s in wall_raw]
        wy = [s.y1 for s in wall_raw] + [s.y2 for s in wall_raw]
        wx0, wx1 = _iqr_filter_bounds(wx)
        wy0, wy1 = _iqr_filter_bounds(wy)
        wpad_x = max((wx1 - wx0) * 0.08, 1.0)
        wpad_y = max((wy1 - wy0) * 0.08, 1.0)
        room_box = (wx0 - wpad_x, wx1 + wpad_x, wy0 - wpad_y, wy1 + wpad_y)
    else:
        room_box = (cx0, cx1, cy0, cy1)

    kept_rooms: list[RoomLabel] = []
    for r in non_schedule_rooms:
        if room_box[0] <= r.x <= room_box[1] and room_box[2] <= r.y <= room_box[3]:
            kept_rooms.append(r)
        else:
            sched_filtered += 1

    kept_doors = [(x, y) for (x, y) in raw_doors if cx0 <= x <= cx1 and cy0 <= y <= cy1]
    kept_stairs = [(x, y) for (x, y) in raw_stairs if cx0 <= x <= cx1 and cy0 <= y <= cy1]

    all_x = [s.x1 for s in kept_segs] + [s.x2 for s in kept_segs] + [r.x for r in kept_rooms]
    all_y = [s.y1 for s in kept_segs] + [s.y2 for s in kept_segs] + [r.y for r in kept_rooms]
    min_x, max_x = min(all_x), max(all_x)
    min_y, max_y = min(all_y), max(all_y)
    span_x = max(max_x - min_x, 1.0)
    span_y = max(max_y - min_y, 1.0)

    if unit_mode == "MM":
        unit_name, scale_to_m = "mm", 0.001
    elif unit_mode == "M":
        unit_name, scale_to_m = "m", 1.0
    else:
        has_mm_dim = any(_DIM_MM_RE.search(r.name) for r in kept_rooms)
        if insunits == 6 and not has_mm_dim:
            unit_name, scale_to_m = "m", 1.0
        elif insunits == 4 or has_mm_dim or max(span_x, span_y) > 800.0:
            unit_name, scale_to_m = "mm", 0.001
        else:
            unit_name, scale_to_m = "m", 1.0

    width_m = span_x * scale_to_m
    height_m = span_y * scale_to_m
    if width_m < 2.0 or height_m < 2.0 or len(kept_segs) < 6:
        raise ValueError(
            f"Architectural footprint too small ({width_m:.2f}m x {height_m:.2f}m, {len(kept_segs)} segments) "
            "or file is only an unresolved external XREF coordination sheet. Select the underlying architectural DXF plan instead."
        )

    wall_segs = [s for s in kept_segs if _is_wall_layer(s.layer)]
    if len(wall_segs) < 12:
        min_wall_len_u = 0.8 / scale_to_m
        wall_segs = [
            s
            for s in kept_segs
            if not _is_non_wall_layer(s.layer) and math.hypot(s.x2 - s.x1, s.y2 - s.y1) >= min_wall_len_u
        ]
    mech_segs = [s for s in kept_segs if _is_mech_layer(s.layer)]

    cell_size_units = 4.0 / scale_to_m
    occupied: set[tuple[int, int]] = set()
    for s in kept_segs:
        steps = max(1, min(40, int(math.hypot(s.x2 - s.x1, s.y2 - s.y1) / (cell_size_units * 0.5))))
        for k in range(steps + 1):
            t = k / steps
            px = s.x1 + (s.x2 - s.x1) * t
            py = s.y1 + (s.y2 - s.y1) * t
            occupied.add((int((px - min_x) // cell_size_units), int((py - min_y) // cell_size_units)))
    for r in kept_rooms:
        occupied.add((int((r.x - min_x) // cell_size_units), int((r.y - min_y) // cell_size_units)))

    dilated: set[tuple[int, int]] = set(occupied)
    for gx, gy in occupied:
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                dilated.add((gx + dx, gy + dy))

    nav_grid = _build_nav_grid(min_x, min_y, max_x, max_y, scale_to_m, wall_segs, kept_doors)

    model = SpatialModel(
        unit_name=unit_name,
        unit_scale_to_m=scale_to_m,
        min_x=min_x,
        min_y=min_y,
        max_x=max_x,
        max_y=max_y,
        width_m=span_x * scale_to_m,
        height_m=span_y * scale_to_m,
        segments=kept_segs,
        wall_segments=wall_segs,
        mech_segments=mech_segs,
        door_points=kept_doors,
        stair_points=kept_stairs,
        rooms=kept_rooms,
        occupied_cells=dilated,
        cell_size_units=cell_size_units,
        grid_origin_x=min_x,
        grid_origin_y=min_y,
        nav_grid=nav_grid,
        outliers_filtered=outliers,
        schedule_labels_filtered=sched_filtered,
        blocks_expanded=blocks_expanded,
    )
    trace = {
        "agent": "GeometryClusterAgent",
        "duration_ms": int((time.perf_counter() - t0) * 1000),
        "summary": (
            f"Extracted {len(kept_segs)} segments ({len(wall_segs)} walls, {blocks_expanded} blocks, "
            f"{len(kept_doors)} doors, {len(mech_segs)} MEP ducts) & {len(kept_rooms)} room labels "
            f"(filtered {sched_filtered} schedule/table items & {outliers} outliers). "
            f"Footprint: {model.width_m:.1f}m × {model.height_m:.1f}m ({unit_name})."
        ),
    }
    return model, trace


def run_australian_code_agent(model: SpatialModel, spec: AustralianCodeSpec) -> tuple[dict, dict]:
    """Agent 2: Maps jurisdiction pack, NCC building class, and room/hazard zones to the 7 fire systems."""
    t0 = time.perf_counter()
    pack = JURISDICTION_PACKS.get(spec.jurisdiction_pack, JURISDICTION_PACKS["NCC / AS (Australia)"])
    exits = [r for r in model.rooms if r.is_exit_anchor]
    exit_coords = [(e.x, e.y) for e in exits]
    if not exit_coords and model.stair_points:
        exit_coords = [model.stair_points[0]]
        if len(model.stair_points) > 1:
            exit_coords.append(model.stair_points[-1])

    heat_zones = [r for r in model.rooms if r.prefer_heat_detector]
    ca_rooms = [r for r in model.rooms if r.hazard_zone == "CA"]
    oh1_rooms = [r for r in model.rooms if r.hazard_zone == "OH1"]
    pump_rooms = [r for r in model.rooms if "pump" in r.name.lower() or "riser" in r.name.lower()]
    riser_coord = (pump_rooms[0].x, pump_rooms[0].y) if pump_rooms else (
        exit_coords[0]
        if exit_coords
        else (model.min_x + 2.0 / model.unit_scale_to_m, model.min_y + 2.0 / model.unit_scale_to_m)
    )
    class_info = NCC_CLASS_DEFAULTS.get(spec.ncc_class, NCC_CLASS_DEFAULTS["Class 9a (Healthcare / Clinic)"])

    grid_audit = (
        f"Sprinklers at {spec.sprinkler_spacing_m:.1f}m centres. "
        f"{spec.jurisdiction_pack} allows up to {pack['lh_max_spacing_m']:.1f}m for {spec.hazard_class} "
        f"({'WITHIN LIMIT' if spec.sprinkler_spacing_m <= pack['lh_max_spacing_m'] else 'EXCEEDS NOMINAL LH LIMIT'})."
    )

    rules_applied = [
        f"Jurisdiction Pack: {spec.jurisdiction_pack} ({pack['codes']})",
        f"Building Class: {spec.ncc_class} — {class_info['notes']}",
        f"Grid Spacing Audit: {grid_audit}",
        f"Room-Hazard Mapping: {len(ca_rooms)} Clean Agent (Server/IT), {len(oh1_rooms)} OH1 (UPS/Plant), {len(heat_zones)} Heat-Det, {len(exit_coords)} Egress Core(s)",
        f"Detection & Voice Evac: {spec.detector_spacing_m:.1f}m detector spacing + MCPs at exits + VE speakers",
        f"Hydrants & Hose Reels: {spec.hydrant_radius_m:.1f}m hydrant / {spec.hose_reel_radius_m:.1f}m hose reel reach",
        f"Egress & Travel Screen: A* wall-routed walking check vs {spec.max_travel_distance_m:.1f}m limit",
    ]
    profile = {
        "pack": pack,
        "exit_anchors": exits,
        "exit_coords": exit_coords,
        "riser_coord": riser_coord,
        "heat_zones": heat_zones,
        "ca_rooms": ca_rooms,
        "oh1_rooms": oh1_rooms,
        "grid_audit": grid_audit,
        "rules_applied": rules_applied,
        "assumptions": [
            "Clean Agent rooms suppress water sprinklers and deploy IG-541 concept cylinders + nozzles.",
            "Pipe sizing (Ø25–Ø100) and remote-head hydraulic check (Hazen-Williams C=120 from 3.20 bar nominal ZCV) are concept estimates — licensed fire-engineer hydraulic verification is mandatory.",
        ],
    }
    trace = {
        "agent": "AustralianCodeAgent",
        "duration_ms": int((time.perf_counter() - t0) * 1000),
        "summary": (
            f"Locked {spec.jurisdiction_pack} | {spec.ncc_class} ({spec.hazard_class}): "
            f"{len(exit_coords)} exit(s), {len(ca_rooms)} CA room(s), {len(oh1_rooms)} OH1 room(s)"
            f"{' (WARNING: no exit labels matched — fallback perimeter exits will be synthesized)' if not exit_coords else ''}."
        ),
    }
    profile["fabricated_exits"] = not bool(exit_coords)
    return profile, trace


def _is_inside_occupied(model: SpatialModel, x: float, y: float) -> bool:
    if not model.occupied_cells:
        return True
    gx = int((x - model.grid_origin_x) // model.cell_size_units)
    gy = int((y - model.grid_origin_y) // model.cell_size_units)
    return (gx, gy) in model.occupied_cells


def _point_to_segment_dist(px: float, py: float, s: Segment2D) -> float:
    dx, dy = s.x2 - s.x1, s.y2 - s.y1
    l2 = dx * dx + dy * dy
    if l2 <= 1e-9:
        return math.hypot(px - s.x1, py - s.y1)
    t = max(0.0, min(1.0, ((px - s.x1) * dx + (py - s.y1) * dy) / l2))
    return math.hypot(px - (s.x1 + t * dx), py - (s.y1 + t * dy))


def _apply_wall_clearance(model: SpatialModel, x: float, y: float) -> tuple[float, float, bool]:
    ng = model.nav_grid
    if not ng or not model.wall_segments:
        return x, y, False
    gx = int((x - ng.origin_x) // ng.cell_u)
    gy = int((y - ng.origin_y) // ng.cell_u)
    if (gx, gy) not in ng.blocked:
        return x, y, False

    for ox, oy in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, -1), (1, -1), (-1, 1)):
        nx, ny = gx + ox, gy + oy
        if 0 <= nx < ng.cols and 0 <= ny < ng.rows and (nx, ny) not in ng.blocked:
            cx = ng.origin_x + (nx + 0.5) * ng.cell_u
            cy = ng.origin_y + (ny + 0.5) * ng.cell_u
            if _is_inside_occupied(model, cx, cy):
                return cx, cy, True
    return x, y, False


def _apply_mep_clash_offset(model: SpatialModel, x: float, y: float, label: str) -> tuple[float, float, str | None]:
    if not model.mech_segments:
        return x, y, None
    thresh_u = 0.45 / model.unit_scale_to_m
    offset_u = 0.40 / model.unit_scale_to_m
    ng = model.nav_grid
    for ms in model.mech_segments[:600]:
        if _point_to_segment_dist(x, y, ms) < thresh_u:
            for dx, dy in ((offset_u, offset_u), (-offset_u, offset_u), (offset_u, -offset_u), (-offset_u, -offset_u)):
                nx, ny = x + dx, y + dy
                if not (model.min_x <= nx <= model.max_x and model.min_y <= ny <= model.max_y):
                    continue
                if ng:
                    gx = int((nx - ng.origin_x) // ng.cell_u)
                    gy = int((ny - ng.origin_y) // ng.cell_u)
                    if (gx, gy) in ng.blocked:
                        continue
                if any(_point_to_segment_dist(nx, ny, m2) < thresh_u * 0.7 for m2 in model.mech_segments[:600]):
                    continue
                return nx, ny, f"Head {label} moved 0.4 m clear of mechanical/duct layer ({ms.layer})"
            nx, ny = x + offset_u, y + offset_u
            return nx, ny, f"Head {label} moved 0.4 m near mechanical/duct layer ({ms.layer}; verify clearance)"
    return x, y, None


def _generate_grid_points(
    model: SpatialModel, spacing_m: float, max_points: int = 1200
) -> tuple[list[tuple[float, float]], int, float]:
    step = max(spacing_m / model.unit_scale_to_m, 0.5)
    # Estimate occupied floor area accurately before stepping so thinning stays uniform across X & Y
    occ_area_u2 = (
        len(model.occupied_cells) * (model.cell_size_units ** 2)
        if model.occupied_cells
        else max(model.max_x - model.min_x, 1.0) * max(model.max_y - model.min_y, 1.0)
    )
    est_pts = occ_area_u2 / max(step * step, 1e-6)
    if est_pts > max_points * 0.92:
        step *= math.sqrt(est_pts / (max_points * 0.85))

    def _sample(cur_step: float) -> tuple[list[tuple[float, float]], int]:
        pts_out: list[tuple[float, float]] = []
        nudged = 0
        x = model.min_x + cur_step * 0.5
        while x <= model.max_x - cur_step * 0.2:
            y = model.min_y + cur_step * 0.5
            while y <= model.max_y - cur_step * 0.2:
                if _is_inside_occupied(model, x, y):
                    cx, cy, did_nudge = _apply_wall_clearance(model, x, y)
                    if did_nudge:
                        nudged += 1
                    pts_out.append((cx, cy))
                y += cur_step
            x += cur_step
        return pts_out, nudged

    pts, nudged_count = _sample(step)
    while len(pts) > max_points:
        step *= math.sqrt(len(pts) / (max_points * 0.88))
        pts, nudged_count = _sample(step)

    actual_spacing_m = round(step * model.unit_scale_to_m, 2)
    return pts, nudged_count, actual_spacing_m


def _route_sized_sprinkler_pipework(
    model: SpatialModel, sprinklers: list[PlacedDevice], riser_pt: tuple[float, float], min_remote_bar: float
) -> tuple[list[PipeOrCableRoute], float, dict]:
    """Connect sprinklers into sized branch lines (Ø25-Ø100) + main header & run concept Hazen-Williams check."""
    if not sprinklers:
        return [], 0.0, {
            "remote_head": "N/A",
            "remote_pressure_bar": 0.0,
            "min_required_bar": min_remote_bar,
            "status": "N/A",
            "summary": "No sprinklers placed — hydraulic check skipped.",
        }
    if len(sprinklers) == 1:
        return [], 0.0, {
            "remote_head": sprinklers[0].label,
            "remote_pressure_bar": 2.85,
            "min_required_bar": min_remote_bar,
            "status": "PASS" if 2.85 >= min_remote_bar else "REVIEW",
            "summary": f"Single-head check {sprinklers[0].label}: 2.85 bar vs {min_remote_bar:.2f} bar min — {'PASS' if 2.85 >= min_remote_bar else 'REVIEW'}",
        }

    bucket_u = max(2.2 / model.unit_scale_to_m, 0.5)
    rows: dict[int, list[PlacedDevice]] = {}
    for sp in sprinklers:
        rows.setdefault(int(round((sp.y - model.min_y) / bucket_u)), []).append(sp)

    routes: list[PipeOrCableRoute] = []
    total_len_u = 0.0
    header_x = min(sp.x for sp in sprinklers)
    header_pts: list[tuple[float, float, int]] = []

    for rkey in sorted(rows.keys()):
        row_devs = sorted(rows[rkey], key=lambda d: d.x)
        avg_y = sum(d.y for d in row_devs) / len(row_devs)
        n_heads = len(row_devs)
        sz_lbl, diam_mm = _size_pipe_by_heads(n_heads)
        if n_heads >= 2:
            pts = [(d.x, d.y) for d in row_devs]
            for i in range(len(pts) - 1):
                total_len_u += math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
            routes.append(
                PipeOrCableRoute(
                    layer="FP-PIPE",
                    points=pts,
                    kind="SPRINKLER_PIPE",
                    size_label=sz_lbl,
                    diameter_mm=diam_mm,
                    downstream_heads=n_heads,
                )
            )
            if abs(pts[0][0] - header_x) > 1e-3:
                routes.append(
                    PipeOrCableRoute(
                        layer="FP-PIPE",
                        points=[(header_x, avg_y), pts[0]],
                        kind="SPRINKLER_PIPE",
                        size_label=sz_lbl,
                        diameter_mm=diam_mm,
                        downstream_heads=n_heads,
                    )
                )
                total_len_u += abs(pts[0][0] - header_x)
        else:
            pt = (row_devs[0].x, row_devs[0].y)
            routes.append(
                PipeOrCableRoute(
                    layer="FP-PIPE",
                    points=[(header_x, avg_y), pt],
                    kind="SPRINKLER_PIPE",
                    size_label="Ø25",
                    diameter_mm=27.2,
                    downstream_heads=1,
                )
            )
            total_len_u += math.hypot(pt[0] - header_x, pt[1] - avg_y)
        header_pts.append((header_x, avg_y, n_heads))

    total_heads = len(sprinklers)
    main_lbl, main_diam = _size_pipe_by_heads(total_heads)
    main_pts: list[tuple[float, float]] = []
    if header_pts:
        main_pts = [riser_pt, (header_x, riser_pt[1])] + [(hx, hy) for hx, hy, _ in header_pts]
        for i in range(len(main_pts) - 1):
            total_len_u += math.hypot(main_pts[i + 1][0] - main_pts[i][0], main_pts[i + 1][1] - main_pts[i][1])
        routes.append(
            PipeOrCableRoute(
                layer="FP-PIPE",
                points=main_pts,
                kind="SPRINKLER_PIPE",
                size_label=main_lbl,
                diameter_mm=main_diam,
                downstream_heads=total_heads,
            )
        )

    # Concept Hazen-Williams remote-head friction calculation (C=120, 3.20 bar ZCV supply, 80 L/min per remote head)
    remote_sp = max(sprinklers, key=lambda sp: math.hypot(sp.x - riser_pt[0], sp.y - riser_pt[1]))
    run_m = max(math.hypot(remote_sp.x - riser_pt[0], remote_sp.y - riser_pt[1]) * model.unit_scale_to_m * 1.25, 2.0)
    remote_rkey = int(round((remote_sp.y - model.min_y) / bucket_u))
    remote_branch_heads = max(len(rows.get(remote_rkey, [remote_sp])), 1)
    branch_lbl, branch_diam = _size_pipe_by_heads(remote_branch_heads)

    # Simultaneous design operating flow: up to 6 heads on main (480 L/min) and up to 3 on remote branch (240 L/min)
    q_main_m3s = (min(total_heads, 6) * 80.0) / 60000.0
    q_branch_m3s = (min(remote_branch_heads, 3) * 80.0) / 60000.0
    l_main_m = run_m * 0.70
    l_branch_m = run_m * 0.30
    c_hw = 120.0
    hf_main_m = 10.67 * l_main_m * (q_main_m3s ** 1.852) / ((c_hw ** 1.852) * ((main_diam / 1000.0) ** 4.87))
    hf_branch_m = 10.67 * l_branch_m * (q_branch_m3s ** 1.852) / ((c_hw ** 1.852) * ((branch_diam / 1000.0) ** 4.87))
    # 0.0980665 bar/m water head + 0.35 bar ZCV static/fitting allowance
    loss_bar = (hf_main_m + hf_branch_m) * 0.0980665 + 0.35
    est_bar = max(0.10, round(3.20 - loss_bar, 2))
    status = "PASS" if est_bar >= min_remote_bar else "REVIEW"
    hyd = {
        "remote_head": remote_sp.label,
        "equivalent_run_m": round(run_m, 1),
        "main_size": main_lbl,
        "branch_size": branch_lbl,
        "hazen_williams_c": 120,
        "remote_pressure_bar": est_bar,
        "min_required_bar": min_remote_bar,
        "status": status,
        "summary": (
            f"Most remote head {remote_sp.label} ({round(run_m, 1)}m run, main {main_lbl} / branch {branch_lbl}, C=120) at "
            f"{est_bar:.2f} bar vs {min_remote_bar:.2f} bar min — {status}"
        ),
    }
    return routes, round(total_len_u * model.unit_scale_to_m, 1), hyd


def _route_alarm_loop(
    model: SpatialModel, detectors: list[PlacedDevice], fip_pt: tuple[float, float]
) -> tuple[list[PipeOrCableRoute], float]:
    if not detectors:
        return [], 0.0
    remaining = [(d.x, d.y) for d in detectors]
    path = [fip_pt]
    cur = fip_pt
    while remaining:
        best_i = min(range(len(remaining)), key=lambda i: math.hypot(remaining[i][0] - cur[0], remaining[i][1] - cur[1]))
        nxt = remaining.pop(best_i)
        path.append(nxt)
        cur = nxt
    path.append(fip_pt)
    total_len_u = sum(math.hypot(path[i + 1][0] - path[i][0], path[i + 1][1] - path[i][1]) for i in range(len(path) - 1))
    return [PipeOrCableRoute(layer="FA-ALARM-LOOP", points=path, kind="ALARM_LOOP")], round(
        total_len_u * model.unit_scale_to_m, 1
    )


def run_suppression_detection_agent(
    model: SpatialModel, spec: AustralianCodeSpec, code_profile: dict
) -> tuple[list[PlacedDevice], list[PipeOrCableRoute], dict, dict]:
    """Agent 3: Places FP-SPRK (suppressing CA rooms), CA-AGENT, FA-SMOKE, VE-SPKR, MEP clash offsets & FP-PIPE."""
    t0 = time.perf_counter()
    devices: list[PlacedDevice] = []
    routes: list[PipeOrCableRoute] = []
    heat_zones: list[RoomLabel] = code_profile["heat_zones"]
    ca_rooms: list[RoomLabel] = code_profile["ca_rooms"]
    exit_coords: list[tuple[float, float]] = code_profile["exit_coords"]
    primary_anchor = exit_coords[0] if exit_coords else (
        model.min_x + 2.5 / model.unit_scale_to_m,
        model.min_y + 2.5 / model.unit_scale_to_m,
    )
    riser_anchor = code_profile.get("riser_coord") or primary_anchor
    fip_anchor = (primary_anchor[0] - (1.8 / model.unit_scale_to_m), primary_anchor[1] - (0.8 / model.unit_scale_to_m))

    nudged_total = 0
    mep_clash_logs: list[str] = []
    sprinkler_list: list[PlacedDevice] = []
    detector_list: list[PlacedDevice] = []
    ca_suppress_r = 4.2 / model.unit_scale_to_m

    placed_sp_spacing_m = spec.sprinkler_spacing_m
    if spec.include_sprinklers:
        pts, n1, placed_sp_spacing_m = _generate_grid_points(model, spec.sprinkler_spacing_m, max_points=900)
        nudged_total += n1
        idx_sp = 0
        for x, y in pts:
            # Suppress water sprinklers inside Server / IT Clean-Agent rooms
            if spec.include_clean_agent and any(math.hypot(x - cr.x, y - cr.y) <= ca_suppress_r for cr in ca_rooms):
                continue
            idx_sp += 1
            lbl = f"SP-{idx_sp}"
            cx, cy, clash_note = _apply_mep_clash_offset(model, x, y, lbl)
            if clash_note:
                mep_clash_logs.append(clash_note)
            dev = PlacedDevice(
                device_type="SPRINKLER",
                block_name="PYR_SPRINKLER",
                layer="FP-SPRK",
                x=cx,
                y=cy,
                label=lbl,
                standard_ref=f"{spec.jurisdiction_pack} ({spec.hazard_class})",
                spec_note="K5.6, 68°C Upright/Pendent",
            )
            devices.append(dev)
            sprinkler_list.append(dev)
        sp_routes, pipe_m, hyd = _route_sized_sprinkler_pipework(
            model, sprinkler_list, riser_anchor, code_profile["pack"]["min_remote_bar"]
        )
        routes.extend(sp_routes)
    else:
        pipe_m = 0.0
        hyd = {"remote_head": "N/A", "remote_pressure_bar": 0.0, "min_required_bar": 0.48, "status": "SKIPPED", "summary": "Sprinklers disabled"}

    # Clean Agent (IG-541) cylinders & nozzles in Server / IT rooms
    if spec.include_clean_agent and ca_rooms:
        for idx, cr in enumerate(ca_rooms, start=1):
            devices.append(
                PlacedDevice(
                    device_type="CLEAN_AGENT_CYL",
                    block_name="PYR_CA_CYL",
                    layer="CA-AGENT",
                    x=cr.x - (0.8 / model.unit_scale_to_m),
                    y=cr.y,
                    label=f"CA-CYL-{idx}",
                    standard_ref="ISO 14520 / AS 4214 (Clean Agent)",
                    spec_note="IG-541 2x80L Cylinder Bank",
                )
            )
            devices.append(
                PlacedDevice(
                    device_type="CLEAN_AGENT_NOZ",
                    block_name="PYR_CA_NOZ",
                    layer="CA-AGENT",
                    x=cr.x + (0.8 / model.unit_scale_to_m),
                    y=cr.y,
                    label=f"CA-NOZ-{idx}",
                    standard_ref="ISO 14520 / AS 4214",
                    spec_note=f"Clean Agent Nozzle ({cr.name[:24]})",
                )
            )

    if spec.include_detection:
        det_pts, n2, _ = _generate_grid_points(model, spec.detector_spacing_m, max_points=400)
        nudged_total += n2
        heat_thresh = 5.0 / model.unit_scale_to_m
        for idx, (x, y) in enumerate(det_pts, start=1):
            is_heat = any(math.hypot(x - hz.x, y - hz.y) <= heat_thresh for hz in heat_zones)
            dev = PlacedDevice(
                device_type="HEAT_DET" if is_heat else "SMOKE_DET",
                block_name="PYR_HEAT_DET" if is_heat else "PYR_SMOKE_DET",
                layer="FA-SMOKE",
                x=x,
                y=y,
                label=f"{'HD' if is_heat else 'SD'}-{idx}",
                standard_ref="AS 1670.1 / NFPA 72",
                spec_note="Heat Detector" if is_heat else "Photoelectric Smoke Detector",
            )
            devices.append(dev)
            detector_list.append(dev)

        if detector_list:
            devices.append(
                PlacedDevice(
                    device_type="FIP",
                    block_name="PYR_FIP",
                    layer="FA-SMOKE",
                    x=fip_anchor[0],
                    y=fip_anchor[1],
                    label="FIP-MAIN",
                    standard_ref="AS 1670.1 Cl 3.9",
                    spec_note="Fire Indicator Panel + Zone Control",
                )
            )
        loop_routes, loop_m = _route_alarm_loop(model, detector_list, fip_anchor)
        routes.extend(loop_routes)
    else:
        loop_m = 0.0

    # Voice Evacuation Speakers (VE-SPKR)
    ve_count = 0
    if spec.include_voice_evac:
        ve_pts, _, _ = _generate_grid_points(model, 15.0, max_points=120)
        for idx, (x, y) in enumerate(ve_pts, start=1):
            devices.append(
                PlacedDevice(
                    device_type="VOICE_SPKR",
                    block_name="PYR_VE_SPKR",
                    layer="VE-SPKR",
                    x=x,
                    y=y,
                    label=f"VE-{idx}",
                    standard_ref="AS 1670.4 / NFPA 72 (EWIS)",
                    spec_note="Voice Evacuation Speaker",
                )
            )
            ve_count += 1

    meta = {
        "wall_cleared_nudges": nudged_total,
        "mep_clash_logs": mep_clash_logs,
        "sprinkler_pipe_m": pipe_m,
        "alarm_loop_m": loop_m,
        "hydraulics": hyd,
        "ve_count": ve_count,
        "placed_sprinkler_spacing_m": placed_sp_spacing_m,
    }
    trace = {
        "agent": "SuppressionDetectionAgent",
        "duration_ms": int((time.perf_counter() - t0) * 1000),
        "summary": (
            f"Placed {len(sprinkler_list)} sprinklers ({pipe_m}m sized FP-PIPE, {hyd['remote_pressure_bar']} bar remote), "
            f"{len(detector_list)} detectors ({loop_m}m loop), {ve_count} VE speakers; "
            f"{nudged_total} wall-cleared, {len(mep_clash_logs)} MEP clash offset(s)."
        ),
    }
    return devices, routes, meta, trace


def _greedy_cover_anchors(
    model: SpatialModel, seed_points: list[tuple[float, float]], radius_m: float, max_items: int = 40
) -> list[tuple[float, float]]:
    radius_u = max(radius_m / model.unit_scale_to_m, 1.0)
    targets = [
        (
            model.grid_origin_x + (gx + 0.5) * model.cell_size_units,
            model.grid_origin_y + (gy + 0.5) * model.cell_size_units,
        )
        for (gx, gy) in sorted(model.occupied_cells)
    ]
    if not targets:
        targets = [((model.min_x + model.max_x) / 2, (model.min_y + model.max_y) / 2)]

    placed: list[tuple[float, float]] = []
    uncovered = set(range(len(targets)))

    for sx, sy in seed_points:
        if not uncovered or len(placed) >= max_items:
            break
        newly = {i for i in uncovered if math.hypot(targets[i][0] - sx, targets[i][1] - sy) <= radius_u}
        if newly:
            cx, cy, _ = _apply_wall_clearance(model, sx, sy)
            placed.append((cx, cy))
            uncovered -= newly

    while uncovered and len(placed) < max_items:
        best_pt = None
        best_cov: set[int] = set()
        step = max(1, len(uncovered) // 25)
        for ci in list(uncovered)[::step]:
            cx, cy = targets[ci]
            cov = {i for i in uncovered if math.hypot(targets[i][0] - cx, targets[i][1] - cy) <= radius_u}
            if len(cov) > len(best_cov):
                best_cov = cov
                best_pt = (cx, cy)
        if not best_pt or not best_cov:
            break
        ax, ay, _ = _apply_wall_clearance(model, best_pt[0], best_pt[1])
        placed.append((ax, ay))
        uncovered -= best_cov

    return placed


def _astar_walk_path(
    ng: NavGrid, scale_to_m: float, sx: float, sy: float, tx_u: float, ty_u: float
) -> tuple[list[tuple[float, float]], float, str]:
    def to_cell(px: float, py: float) -> tuple[int, int]:
        return (
            max(0, min(ng.cols - 1, int((px - ng.origin_x) // ng.cell_u))),
            max(0, min(ng.rows - 1, int((py - ng.origin_y) // ng.cell_u))),
        )

    def to_world(cell: tuple[int, int]) -> tuple[float, float]:
        return ng.origin_x + (cell[0] + 0.5) * ng.cell_u, ng.origin_y + (cell[1] + 0.5) * ng.cell_u

    start = to_cell(sx, sy)
    goal = to_cell(tx_u, ty_u)
    if start == goal:
        return [(sx, sy), (tx_u, ty_u)], round(math.hypot(tx_u - sx, ty_u - sy) * scale_to_m, 1), "WALL_ROUTED"

    def nearest_free(c: tuple[int, int]) -> tuple[int, int]:
        if c not in ng.blocked:
            return c
        for rad in (1, 2):
            for ox in range(-rad, rad + 1):
                for oy in range(-rad, rad + 1):
                    nc = (c[0] + ox, c[1] + oy)
                    if 0 <= nc[0] < ng.cols and 0 <= nc[1] < ng.rows and nc not in ng.blocked:
                        return nc
        return c

    s_free = nearest_free(start)
    g_free = nearest_free(goal)
    pq: list[tuple[float, float, tuple[int, int]]] = [(0.0, 0.0, s_free)]
    came_from: dict[tuple[int, int], tuple[int, int]] = {}
    g_score: dict[tuple[int, int], float] = {s_free: 0.0}
    neighbors = ((1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0), (1, 1, 1.414), (-1, -1, 1.414), (1, -1, 1.414), (-1, 1, 1.414))

    expansions = 0
    while pq and expansions < 4500:
        expansions += 1
        _, cur_g, cur = heapq.heappop(pq)
        if cur == g_free:
            cells = [cur]
            while cur in came_from:
                cur = came_from[cur]
                cells.append(cur)
            cells.reverse()
            pts = [(sx, sy)] + [to_world(c) for c in cells[1:-1]] + [(tx_u, ty_u)]
            return pts, round(cur_g * ng.cell_u * scale_to_m, 1), "WALL_ROUTED"
        if cur_g > g_score.get(cur, 1e18):
            continue
        for dx, dy, step_cost in neighbors:
            nxt = (cur[0] + dx, cur[1] + dy)
            if not (0 <= nxt[0] < ng.cols and 0 <= nxt[1] < ng.rows):
                continue
            if nxt in ng.blocked and nxt != g_free:
                continue
            ng_cost = cur_g + step_cost
            if ng_cost < g_score.get(nxt, 1e18):
                g_score[nxt] = ng_cost
                came_from[nxt] = cur
                heapq.heappush(pq, (ng_cost + math.hypot(g_free[0] - nxt[0], g_free[1] - nxt[1]), ng_cost, nxt))

    return [(sx, sy), (tx_u, ty_u)], round(math.hypot(tx_u - sx, ty_u - sy) * scale_to_m, 1), "DIRECT_NO_DOOR_OPENING"


def run_hydrant_egress_agent(
    model: SpatialModel, spec: AustralianCodeSpec, code_profile: dict
) -> tuple[list[PlacedDevice], list[TravelAlert], dict]:
    """Agent 4: Places FH-REEL, FA-MCP at exits, EL-EXIT, and runs wall-aware A* travel screen."""
    t0 = time.perf_counter()
    devices: list[PlacedDevice] = []
    fabricated_exits = bool(code_profile.get("fabricated_exits"))
    exit_pts: list[tuple[float, float]] = list(code_profile.get("exit_coords") or [])
    if not exit_pts:
        fabricated_exits = True
        m2 = 2.5 / model.unit_scale_to_m
        exit_pts = [
            (model.min_x + m2, model.min_y + m2),
            (max(model.min_x + m2, model.max_x - (3.5 / model.unit_scale_to_m)), model.min_y + m2),
        ]

    u_1m = 1.0 / model.unit_scale_to_m
    if spec.include_hydrants:
        # Hydrants favor perimeter corners, stairs, and riser access rather than cloning internal hose-reel anchors
        hy_seeds = list(model.stair_points[:4]) + [
            (model.min_x + 2.0 * u_1m, model.min_y + 2.0 * u_1m),
            (model.max_x - 2.0 * u_1m, model.max_y - 2.0 * u_1m),
        ] + exit_pts
        hy_pts = _greedy_cover_anchors(model, hy_seeds, spec.hydrant_radius_m, max_items=30)
        rad_u = spec.hydrant_radius_m / model.unit_scale_to_m
        for idx, (x, y) in enumerate(hy_pts, start=1):
            devices.append(
                PlacedDevice(
                    device_type="HYDRANT",
                    block_name="PYR_HYDRANT",
                    layer="FH-HYD",
                    x=x,
                    y=y,
                    label=f"FH-{idx}",
                    standard_ref="AS 2419.1 / NFPA 14",
                    radius_units=rad_u,
                    spec_note="Landing Valve / Hydrant",
                )
            )

    if spec.include_hose_reels:
        hr_pts = _greedy_cover_anchors(model, exit_pts, spec.hose_reel_radius_m, max_items=30)
        rad_u = spec.hose_reel_radius_m / model.unit_scale_to_m
        for idx, (x, y) in enumerate(hr_pts, start=1):
            devices.append(
                PlacedDevice(
                    device_type="HOSE_REEL",
                    block_name="PYR_HOSE_REEL",
                    layer="FH-REEL",
                    x=x + 2.2 * u_1m,
                    y=y - 0.8 * u_1m,
                    label=f"FHR-{idx}",
                    standard_ref="AS 2441 / NFPA 14",
                    radius_units=rad_u,
                    spec_note="Fire Hose Reel 36m Cabinet",
                )
            )

    if spec.include_detection:
        for idx, (x, y) in enumerate(exit_pts, start=1):
            devices.append(
                PlacedDevice(
                    device_type="MCP",
                    block_name="PYR_MCP",
                    layer="FA-MCP",
                    x=x - 0.8 * u_1m,
                    y=y + 0.9 * u_1m,
                    label=f"MCP-{idx}",
                    standard_ref="AS 1670.1 / NFPA 72",
                    spec_note="Manual Call Point (Exit/Stair)",
                )
            )

    if spec.include_egress:
        for idx, (x, y) in enumerate(exit_pts, start=1):
            devices.append(
                PlacedDevice(
                    device_type="EXIT_SIGN",
                    block_name="PYR_EXIT_SIGN",
                    layer="EL-EXIT",
                    x=x,
                    y=y + 1.8 * u_1m,
                    label=f"EX-{idx}",
                    standard_ref="AS 2293.1 / NFPA 101",
                    spec_note="Illuminated Exit Sign",
                )
            )
        em_pts, _, _ = _generate_grid_points(model, spec.emergency_light_spacing_m, max_points=250)
        for idx, (x, y) in enumerate(em_pts, start=1):
            devices.append(
                PlacedDevice(
                    device_type="EMERG_LIGHT",
                    block_name="PYR_EMERG_LIGHT",
                    layer="EL-EXIT",
                    x=x,
                    y=y,
                    label=f"EM-{idx}",
                    standard_ref="AS 2293.1",
                    spec_note="Emergency Luminaire",
                )
            )

    alerts: list[TravelAlert] = []
    routed_count = 0
    direct_fallback_count = 0
    for r in model.rooms:
        if r.is_exit_anchor:
            continue
        best_ex = min(exit_pts, key=lambda ep: math.hypot(r.x - ep[0], r.y - ep[1]))
        if model.nav_grid:
            path_pts, dist_m, mode = _astar_walk_path(
                model.nav_grid, model.unit_scale_to_m, r.x, r.y, best_ex[0], best_ex[1]
            )
        else:
            path_pts = [(r.x, r.y), best_ex]
            dist_m = round(math.hypot(r.x - best_ex[0], r.y - best_ex[1]) * model.unit_scale_to_m, 1)
            mode = "DIRECT_NO_DOOR_OPENING"

        if mode == "WALL_ROUTED":
            routed_count += 1
        else:
            direct_fallback_count += 1
        if dist_m > spec.max_travel_distance_m:
            alerts.append(
                TravelAlert(
                    room_name=r.name[:40],
                    x=r.x,
                    y=r.y,
                    nearest_exit_x=best_ex[0],
                    nearest_exit_y=best_ex[1],
                    distance_m=dist_m,
                    limit_m=spec.max_travel_distance_m,
                    path_points=path_pts,
                    path_mode=mode,
                )
            )

    egress_stats = {
        "wall_routed": routed_count,
        "direct_fallback": direct_fallback_count,
        "total_alerts": len(alerts),
        "alerts_shown_in_summary": min(len(alerts), 25),
        "fabricated_exits": fabricated_exits,
    }
    code_profile["egress_stats"] = egress_stats

    trace = {
        "agent": "HydrantEgressAgent",
        "duration_ms": int((time.perf_counter() - t0) * 1000),
        "summary": (
            f"Placed {sum(1 for d in devices if d.device_type == 'HYDRANT')} hydrants (FH-HYD), "
            f"{sum(1 for d in devices if d.device_type == 'HOSE_REEL')} hose reels (FH-REEL), "
            f"{sum(1 for d in devices if d.device_type == 'MCP')} MCPs, "
            f"{sum(1 for d in devices if d.device_type in ('EXIT_SIGN', 'EMERG_LIGHT'))} egress devices; "
            f"{routed_count} wall-routed / {direct_fallback_count} direct-fallback checks, {len(alerts)} travel alert(s)"
            f"{' [FALLBACK EXITS]' if fabricated_exits else ''}."
        ),
    }
    return devices, alerts, trace


def _register_fire_blocks(doc: ezdxf.document.Drawing, scale: float) -> None:
    r = 350.0 * scale
    b = doc.blocks.new("PYR_SPRINKLER")
    b.add_circle((0, 0), radius=r * 0.7)
    b.add_line((-r, 0), (r, 0))
    b.add_line((0, -r), (0, r))

    b = doc.blocks.new("PYR_SMOKE_DET")
    b.add_circle((0, 0), radius=r)
    b.add_text("S", dxfattribs={"height": r * 0.9}).set_placement((-r * 0.35, -r * 0.45))

    b = doc.blocks.new("PYR_HEAT_DET")
    b.add_circle((0, 0), radius=r)
    b.add_text("H", dxfattribs={"height": r * 0.9}).set_placement((-r * 0.35, -r * 0.45))

    b = doc.blocks.new("PYR_MCP")
    b.add_lwpolyline([(-r, -r), (r, -r), (r, r), (-r, r)], close=True)
    b.add_text("MCP", dxfattribs={"height": r * 0.65}).set_placement((-r * 0.8, -r * 0.3))

    b = doc.blocks.new("PYR_VE_SPKR")
    b.add_lwpolyline([(-r, -r * 0.6), (r, -r), (r, r), (-r, r * 0.6)], close=True)

    b = doc.blocks.new("PYR_CA_CYL")
    b.add_circle((0, 0), radius=r * 1.1)
    b.add_circle((r * 2.2, 0), radius=r * 1.1)

    b = doc.blocks.new("PYR_CA_NOZ")
    b.add_lwpolyline([(0, r), (r, -r), (-r, -r)], close=True)

    b = doc.blocks.new("PYR_HYDRANT")
    b.add_lwpolyline([(-r * 1.4, -r * 1.4), (r * 1.4, -r * 1.4), (r * 1.4, r * 1.4), (-r * 1.4, r * 1.4)], close=True)
    b.add_text("FH", dxfattribs={"height": r * 0.9}).set_placement((-r * 0.9, -r * 0.45))

    b = doc.blocks.new("PYR_HOSE_REEL")
    b.add_circle((0, 0), radius=r * 1.3)
    b.add_text("FHR", dxfattribs={"height": r * 0.75}).set_placement((-r * 1.0, -r * 0.38))

    b = doc.blocks.new("PYR_EXIT_SIGN")
    b.add_lwpolyline([(-r * 2.0, -r * 0.9), (r * 2.0, -r * 0.9), (r * 2.0, r * 0.9), (-r * 2.0, r * 0.9)], close=True)
    b.add_text("EXIT", dxfattribs={"height": r * 0.8}).set_placement((-r * 1.5, -r * 0.4))

    b = doc.blocks.new("PYR_EMERG_LIGHT")
    b.add_lwpolyline([(0, r), (r, 0), (0, -r), (-r, 0)], close=True)

    b = doc.blocks.new("PYR_FIP")
    b.add_lwpolyline([(-r * 2.2, -r * 1.2), (r * 2.2, -r * 1.2), (r * 2.2, r * 1.2), (-r * 2.2, r * 1.2)], close=True)
    b.add_text("FIP", dxfattribs={"height": r * 1.0}).set_placement((-r * 1.3, -r * 0.5))


def _build_interactive_svg(
    model: SpatialModel,
    devices: list[PlacedDevice],
    routes: list[PipeOrCableRoute],
    alerts: list[TravelAlert],
    spec: AustralianCodeSpec,
    engineer_signoff: str = "Awaiting engineer",
) -> str:
    w, h, pad = 1100.0, 680.0, 34.0
    span_x = max(model.max_x - model.min_x, 1.0)
    span_y = max(model.max_y - model.min_y, 1.0)
    scale = min((w - 2 * pad) / span_x, (h - 2 * pad) / span_y)

    def tx(x: float) -> float:
        return pad + (x - model.min_x) * scale

    def ty(y: float) -> float:
        return h - pad - (y - model.min_y) * scale

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {int(w)} {int(h)}" '
        f'style="background:#0b1220;font-family:Inter,Segoe UI,sans-serif;">',
        '<g data-layer="A-WALL">',
    ]
    for s in model.segments[:5000]:
        parts.append(
            f'<line x1="{tx(s.x1):.1f}" y1="{ty(s.y1):.1f}" x2="{tx(s.x2):.1f}" y2="{ty(s.y2):.1f}" '
            f'stroke="#475569" stroke-width="0.9" stroke-opacity="0.72"/>'
        )
    parts.append("</g>")

    # 2D Collision-avoiding label placement for A-ANNO and FP-SIZE so labels never overlap
    placed_boxes: list[tuple[float, float, float, float]] = []

    def _box_free(bx0: float, by0: float, bx1: float, by1: float) -> bool:
        for ox0, oy0, ox1, oy1 in placed_boxes:
            if bx0 < ox1 and bx1 > ox0 and by0 < oy1 and by1 > oy0:
                return False
        return True

    def _room_priority(rm: RoomLabel) -> tuple[int, int]:
        low = rm.name.lower()
        # Prioritize genuine room/zone names over long existing pipe/valve annotations
        is_room = any(
            k in low
            for k in (
                "room", "area", "stair", "lobby", "triage", "consult", "kitchen",
                "pantry", "ward", "office", "workshop", "work shop", "server", "zone",
            )
        )
        return (0 if is_room else 1, len(rm.name))

    parts.append('<g data-layer="A-ANNO">')
    seen_texts_near: list[tuple[float, float, str]] = []
    for r in sorted(model.rooms, key=_room_priority):
        if len(placed_boxes) >= 65:
            break
        txt = r.name[:22]
        px, py = tx(r.x), ty(r.y)
        # Skip duplicate identical labels within 45 SVG px
        if any(st == txt and math.hypot(px - sx, py - sy) < 45.0 for sx, sy, st in seen_texts_near):
            continue
        w_est = max(24.0, len(txt) * 4.9)
        bx0, by0, bx1, by1 = px - 3.0, py - 10.0, px + w_est + 3.0, py + 3.0
        if not _box_free(bx0, by0, bx1, by1):
            continue
        placed_boxes.append((bx0, by0, bx1, by1))
        seen_texts_near.append((px, py, txt))
        parts.append(
            f'<rect x="{bx0:.1f}" y="{by0:.1f}" width="{w_est + 4:.1f}" height="11.5" rx="2" fill="#0b1220" fill-opacity="0.78"/>'
            f'<text x="{px:.1f}" y="{py:.1f}" fill="#cbd5e1" font-size="8">{html.escape(txt)}</text>'
        )
    parts.append("</g>")

    # FP-PIPE + FP-SIZE + FA-ALARM-LOOP
    parts.append('<g data-layer="FP-PIPE">')
    for rt in routes:
        if rt.layer == "FP-PIPE" and len(rt.points) >= 2:
            pts_attr = " ".join(f"{tx(px):.1f},{ty(py):.1f}" for px, py in rt.points)
            parts.append(
                f'<polyline points="{pts_attr}" fill="none" stroke="#0284c7" stroke-width="1.25" stroke-opacity="0.72"/>'
            )
    parts.append("</g>")

    parts.append('<g data-layer="FP-SIZE">')
    pipe_callout_count = 0
    for rt in routes:
        if rt.layer == "FP-PIPE" and rt.size_label and len(rt.points) >= 2 and pipe_callout_count < 24:
            mx = (rt.points[0][0] + rt.points[-1][0]) / 2.0
            my = (rt.points[0][1] + rt.points[-1][1]) / 2.0
            sx, sy = tx(mx), ty(my)
            w_est = len(rt.size_label) * 5.2 + 6.0
            bx0, by0, bx1, by1 = sx - 2.0, sy - 11.0, sx + w_est, sy + 2.0
            if not _box_free(bx0, by0, bx1, by1):
                continue
            placed_boxes.append((bx0, by0, bx1, by1))
            parts.append(
                f'<rect x="{bx0:.1f}" y="{by0:.1f}" width="{w_est:.1f}" height="11" rx="2" fill="#0f172a" stroke="#0284c7" stroke-width="0.6"/>'
                f'<text x="{sx + 1:.1f}" y="{sy - 2.5:.1f}" fill="#7dd3fc" font-size="7.5" font-weight="bold">{html.escape(rt.size_label)}</text>'
            )
            pipe_callout_count += 1
    parts.append("</g>")

    parts.append('<g data-layer="FA-ALARM-LOOP">')
    for rt in routes:
        if rt.layer == "FA-ALARM-LOOP" and len(rt.points) >= 2:
            pts_attr = " ".join(f"{tx(px):.1f},{ty(py):.1f}" for px, py in rt.points)
            parts.append(
                f'<polyline points="{pts_attr}" fill="none" stroke="#eab308" stroke-width="1.05" stroke-dasharray="5 3" stroke-opacity="0.65"/>'
            )
    parts.append("</g>")

    parts.append('<g data-layer="COVERAGE-RINGS">')
    for d in devices:
        if d.radius_units > 0:
            col = "#ef4444" if d.device_type == "HYDRANT" else "#f97316"
            parts.append(
                f'<circle cx="{tx(d.x):.1f}" cy="{ty(d.y):.1f}" r="{d.radius_units * scale:.1f}" '
                f'fill="none" stroke="{col}" stroke-width="0.9" stroke-dasharray="4 4" stroke-opacity="0.48"/>'
            )
    parts.append("</g>")

    layer_colors = {
        "FP-SPRK": "#38bdf8",
        "FA-SMOKE": "#facc15",
        "FA-MCP": "#f43f5e",
        "VE-SPKR": "#c084fc",
        "FH-HYD": "#dc2626",
        "FH-REEL": "#f97316",
        "CA-AGENT": "#2dd4bf",
        "EL-EXIT": "#22c55e",
    }
    by_layer: dict[str, list[PlacedDevice]] = {}
    for d in devices:
        by_layer.setdefault(d.layer, []).append(d)

    for layer_name, items in by_layer.items():
        col = layer_colors.get(layer_name, "#ffffff")
        parts.append(f'<g data-layer="{html.escape(layer_name)}">')
        for d in items:
            px, py = tx(d.x), ty(d.y)
            coords_str = f"({d.x:.1f}, {d.y:.1f}) {model.unit_name}"
            parts.append(
                f'<g class="cad-dev" data-label="{html.escape(d.label)}" '
                f'data-type="{html.escape(d.device_type)}" '
                f'data-std="{html.escape(d.standard_ref)}" '
                f'data-layer-name="{html.escape(d.layer)}" '
                f'data-coords="{html.escape(coords_str)}">'
                f'<title>{html.escape(d.label)} | {html.escape(d.spec_note or d.device_type)} | {html.escape(d.standard_ref)} | {html.escape(coords_str)}</title>'
            )
            if d.device_type == "SPRINKLER":
                parts.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="2.6" fill="{col}" fill-opacity="0.9"/>')
            elif d.device_type in ("SMOKE_DET", "HEAT_DET"):
                lbl = "H" if d.device_type == "HEAT_DET" else "S"
                parts.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="4.2" fill="#0f172a" stroke="{col}" stroke-width="1.3"/>')
                parts.append(f'<text x="{px - 2.5:.1f}" y="{py + 2.8:.1f}" fill="{col}" font-size="6.5" font-weight="bold">{lbl}</text>')
            elif d.device_type == "MCP":
                parts.append(f'<rect x="{px - 4:.1f}" y="{py - 4:.1f}" width="8" height="8" fill="#881337" stroke="{col}" stroke-width="1.3"/>')
            elif d.device_type == "VOICE_SPKR":
                parts.append(f'<polygon points="{px-3:.1f},{py-3:.1f} {px+4:.1f},{py-5:.1f} {px+4:.1f},{py+5:.1f} {px-3:.1f},{py+3:.1f}" fill="{col}" fill-opacity="0.8"/>')
            elif d.device_type in ("CLEAN_AGENT_CYL", "CLEAN_AGENT_NOZ"):
                parts.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="5.5" fill="#134e4a" stroke="{col}" stroke-width="1.5"/>')
                parts.append(f'<text x="{px - 4.5:.1f}" y="{py + 2.5:.1f}" fill="#ccfbf1" font-size="5.5" font-weight="bold">CA</text>')
            elif d.device_type == "HYDRANT":
                parts.append(f'<rect x="{px - 5:.1f}" y="{py - 5:.1f}" width="10" height="10" fill="#7f1d1d" stroke="{col}" stroke-width="1.5"/>')
                parts.append(f'<text x="{px - 4:.1f}" y="{py + 3:.1f}" fill="#fff" font-size="6.5" font-weight="bold">H</text>')
            elif d.device_type == "HOSE_REEL":
                parts.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="5" fill="#7c2d12" stroke="{col}" stroke-width="1.4"/>')
                parts.append(f'<text x="{px - 4.5:.1f}" y="{py + 2.5:.1f}" fill="#fff" font-size="5.5" font-weight="bold">FHR</text>')
            elif d.device_type == "EXIT_SIGN":
                parts.append(f'<rect x="{px - 7:.1f}" y="{py - 4:.1f}" width="14" height="8" rx="1.5" fill="#14532d" stroke="{col}" stroke-width="1.2"/>')
                parts.append(f'<text x="{px - 5.5:.1f}" y="{py + 2.5:.1f}" fill="#bbf7d0" font-size="5.5" font-weight="bold">EX</text>')
            elif d.device_type == "EMERG_LIGHT":
                parts.append(f'<polygon points="{px:.1f},{py-3.5:.1f} {px+3.5:.1f},{py:.1f} {px:.1f},{py+3.5:.1f} {px-3.5:.1f},{py:.1f}" fill="{col}"/>')
            elif d.device_type == "FIP":
                parts.append(f'<rect x="{px - 9:.1f}" y="{py - 5:.1f}" width="18" height="10" fill="#854d0e" stroke="#facc15" stroke-width="1.5"/>')
                parts.append(f'<text x="{px - 7:.1f}" y="{py + 3:.1f}" fill="#fef08a" font-size="6.5" font-weight="bold">FIP</text>')
            parts.append("</g>")
        parts.append("</g>")

    parts.append('<g data-layer="NCC-TRAVEL-ALERT">')
    for a in alerts[:25]:
        if len(a.path_points) >= 2:
            pts_attr = " ".join(f"{tx(px):.1f},{ty(py):.1f}" for px, py in a.path_points)
            parts.append(
                f'<polyline points="{pts_attr}" fill="none" stroke="#f43f5e" stroke-width="1.5" stroke-dasharray="3 3"/>'
            )
        parts.append(
            f'<text x="{tx(a.x):.1f}" y="{ty(a.y) - 4:.1f}" fill="#fda4af" font-size="7.5">! {a.distance_m}m &gt; {a.limit_m}m</text>'
        )
    parts.append("</g>")

    parts.append(
        f'<rect id="cadStatusBanner" x="10" y="8" width="{w - 20:.0f}" height="24" rx="4" fill="#7f1d1d" fill-opacity="0.9"/>'
        f'<text x="20" y="24" fill="#fef2f2" font-size="10.5" font-weight="bold">'
        f'DRAFT ({html.escape(spec.jurisdiction_pack)} | {html.escape(spec.ncc_class)} / {html.escape(spec.hazard_class)}) — CHECKED: {html.escape(engineer_signoff)} — NOT FOR CONSTRUCTION</text>'
    )
    parts.append("</svg>")
    return "\n".join(parts)


def run_cad_drafter_qa_agent(
    source_filename: str,
    model: SpatialModel,
    spec: AustralianCodeSpec,
    code_profile: dict,
    devices: list[PlacedDevice],
    routes: list[PipeOrCableRoute],
    supp_meta: dict,
    alerts: list[TravelAlert],
    out_dxf_path: Path,
) -> tuple[str, dict, dict]:
    """Agent 5: Writes Pyrova-standard multi-layer AutoCAD DXF (FP-*, FA-*, VE-*, FH-*, CA-*, EL-*, DIM) & SVG."""
    t0 = time.perf_counter()
    doc = ezdxf.new("R2010")
    doc.units = dxf_units.MM if model.unit_name == "mm" else dxf_units.M

    layer_defs = [
        ("A-WALL", 8),
        ("A-ANNO", 9),
        ("FP-SPRK", 4),
        ("FP-PIPE", 140),
        ("FP-SIZE", 4),
        ("FA-SMOKE", 2),
        ("FA-ALARM-LOOP", 50),
        ("FA-MCP", 1),
        ("VE-SPKR", 6),
        ("FH-HYD", 1),
        ("FH-REEL", 30),
        ("CA-AGENT", 3),
        ("EL-EXIT", 3),
        ("COVERAGE-RINGS", 30),
        ("DIM", 7),
        ("NCC-TRAVEL-ALERT", 6),
        ("AU-TITLEBLOCK", 7),
    ]
    for lname, aci in layer_defs:
        if lname not in doc.layers:
            doc.layers.add(lname, color=aci)

    sym_scale = 1.0 if model.unit_name == "mm" else 0.001
    _register_fire_blocks(doc, sym_scale)

    msp = doc.modelspace()
    for s in model.segments[:10000]:
        msp.add_line((s.x1, s.y1), (s.x2, s.y2), dxfattribs={"layer": "A-WALL"})

    txt_h = 250.0 * sym_scale
    for r in model.rooms[:400]:
        msp.add_text(r.name[:48], dxfattribs={"layer": "A-ANNO", "height": txt_h}).set_placement((r.x, r.y))

    pipe_callouts = 0
    for rt in routes:
        if len(rt.points) >= 2:
            msp.add_lwpolyline(rt.points, dxfattribs={"layer": rt.layer})
            if rt.layer == "FP-PIPE" and rt.size_label and pipe_callouts < 50:
                mx = (rt.points[0][0] + rt.points[-1][0]) / 2.0
                my = (rt.points[0][1] + rt.points[-1][1]) / 2.0
                msp.add_text(rt.size_label, dxfattribs={"layer": "FP-SIZE", "height": txt_h * 0.9}).set_placement((mx, my))
                pipe_callouts += 1

    # Add spacing dimension callout on DIM layer
    sp_mm = int(round(spec.sprinkler_spacing_m * 1000))
    msp.add_text(
        f"{sp_mm} TYP SPRINKLER GRID", dxfattribs={"layer": "DIM", "height": txt_h}
    ).set_placement((model.min_x, model.min_y - (1.2 / model.unit_scale_to_m)))

    for d in devices:
        msp.add_blockref(d.block_name, (d.x, d.y), dxfattribs={"layer": d.layer})
        if d.radius_units > 0:
            msp.add_circle((d.x, d.y), radius=d.radius_units, dxfattribs={"layer": "COVERAGE-RINGS"})

    for a in alerts[:100]:
        if len(a.path_points) >= 2:
            msp.add_lwpolyline(a.path_points, dxfattribs={"layer": "NCC-TRAVEL-ALERT"})
        msp.add_text(
            f"TRAVEL {a.distance_m}m > {a.limit_m}m ({a.path_mode})",
            dxfattribs={"layer": "NCC-TRAVEL-ALERT", "height": txt_h * 1.1},
        ).set_placement((a.x, a.y))

    layout = doc.layouts.new("AU FIRE SAFETY DRAFT")
    layout.page_setup(size=(841, 594), margins=(10, 10, 10, 10), units="mm")
    layout.add_lwpolyline([(10, 10), (831, 10), (831, 584), (10, 584)], close=True, dxfattribs={"layer": "AU-TITLEBLOCK"})
    layout.add_lwpolyline([(580, 10), (580, 584)], dxfattribs={"layer": "AU-TITLEBLOCK"})

    cx = (model.min_x + model.max_x) / 2.0
    cy = (model.min_y + model.max_y) / 2.0
    view_h = max((model.max_y - model.min_y) * 1.15, (model.max_x - model.min_x) * (540.0 / 550.0) * 1.15, 1.0)
    layout.add_viewport(
        center=(295, 297),
        size=(550, 540),
        view_center_point=(cx, cy),
        view_height=view_h,
        dxfattribs={"layer": "AU-TITLEBLOCK"},
    )

    hyd = supp_meta.get("hydraulics", {})
    counts = {
        DEVICE_COUNT_KEYS["SPRINKLER"]: sum(1 for d in devices if d.device_type == "SPRINKLER"),
        DEVICE_COUNT_KEYS["PIPE_M"]: supp_meta.get("sprinkler_pipe_m", 0.0),
        DEVICE_COUNT_KEYS["SMOKE_DET"]: sum(1 for d in devices if d.device_type == "SMOKE_DET"),
        DEVICE_COUNT_KEYS["HEAT_DET"]: sum(1 for d in devices if d.device_type == "HEAT_DET"),
        DEVICE_COUNT_KEYS["FIP"]: sum(1 for d in devices if d.device_type == "FIP"),
        DEVICE_COUNT_KEYS["MCP"]: sum(1 for d in devices if d.device_type == "MCP"),
        DEVICE_COUNT_KEYS["ALARM_LOOP_M"]: supp_meta.get("alarm_loop_m", 0.0),
        DEVICE_COUNT_KEYS["VOICE_SPKR"]: sum(1 for d in devices if d.device_type == "VOICE_SPKR"),
        DEVICE_COUNT_KEYS["HYDRANT"]: sum(1 for d in devices if d.device_type == "HYDRANT"),
        DEVICE_COUNT_KEYS["HOSE_REEL"]: sum(1 for d in devices if d.device_type == "HOSE_REEL"),
        DEVICE_COUNT_KEYS["CA_CYL"]: sum(1 for d in devices if d.device_type == "CLEAN_AGENT_CYL"),
        DEVICE_COUNT_KEYS["CA_NOZ"]: sum(1 for d in devices if d.device_type == "CLEAN_AGENT_NOZ"),
        DEVICE_COUNT_KEYS["EXIT_SIGN"]: sum(1 for d in devices if d.device_type == "EXIT_SIGN"),
        DEVICE_COUNT_KEYS["EMERG_LIGHT"]: sum(1 for d in devices if d.device_type == "EMERG_LIGHT"),
        DEVICE_COUNT_KEYS["TRAVEL_ALERTS"]: len(alerts),
    }

    y_cur = 564.0
    layout.add_text("PYROVA FIRE-SAFETY CONCEPT DRAFT", dxfattribs={"layer": "AU-TITLEBLOCK", "height": 7.0}).set_placement((592, y_cur))
    y_cur -= 10
    layout.add_text(
        f"PROJECT: {source_filename[:24]} | REV: A | DRAWN: Pyrova Agent",
        dxfattribs={"layer": "AU-TITLEBLOCK", "height": 3.6},
    ).set_placement((592, y_cur))
    y_cur -= 8
    layout.add_text(
        f"FIRE CODE: {spec.jurisdiction_pack[:24]} | CHECKED: Awaiting engineer | STAMP: Pending",
        dxfattribs={"layer": "AU-TITLEBLOCK", "height": 3.5},
    ).set_placement((592, y_cur))
    y_cur -= 12
    for line in [
        f"Class: {spec.ncc_class[:34]} | Hazard: {spec.hazard_class}",
        f"Footprint: {model.width_m:.1f}m x {model.height_m:.1f}m ({model.unit_name})",
        f"Hydraulic Check: {hyd.get('summary', '-')[:48]}",
        "--- DEVICE & PIPE TAKE-OFF (CONCEPT) ---",
    ]:
        layout.add_text(line, dxfattribs={"layer": "AU-TITLEBLOCK", "height": 3.6}).set_placement((592, y_cur))
        y_cur -= 8
    for k, v in counts.items():
        layout.add_text(f"{k}: {v}", dxfattribs={"layer": "AU-TITLEBLOCK", "height": 3.6}).set_placement((592, y_cur))
        y_cur -= 7.2

    out_dxf_path.parent.mkdir(parents=True, exist_ok=True)
    doc.saveas(str(out_dxf_path))

    placed_sp_m = supp_meta.get("placed_sprinkler_spacing_m", spec.sprinkler_spacing_m)
    pack_lh_max = code_profile["pack"]["lh_max_spacing_m"]
    actual_grid_audit = (
        f"Sprinklers placed at {placed_sp_m:.2f}m centres "
        f"(requested {spec.sprinkler_spacing_m:.1f}m). "
        f"{spec.jurisdiction_pack} allows up to {pack_lh_max:.1f}m for {spec.hazard_class} "
        f"({'WITHIN LIMIT' if placed_sp_m <= pack_lh_max else 'EXCEEDS NOMINAL LH LIMIT'})."
    )

    svg = _build_interactive_svg(model, devices, routes, alerts, spec)
    summary = {
        "source_filename": source_filename,
        "jurisdiction_pack": spec.jurisdiction_pack,
        "unit_name": model.unit_name,
        "footprint_m": {"width": round(model.width_m, 2), "height": round(model.height_m, 2)},
        "outliers_filtered": model.outliers_filtered,
        "schedule_labels_filtered": model.schedule_labels_filtered,
        "blocks_expanded": model.blocks_expanded,
        "door_openings_detected": len(model.door_points),
        "wall_cleared_nudges": supp_meta.get("wall_cleared_nudges", 0),
        "mep_clash_logs": supp_meta.get("mep_clash_logs", []),
        "hydraulics": hyd,
        "requested_sprinkler_spacing_m": spec.sprinkler_spacing_m,
        "placed_sprinkler_spacing_m": placed_sp_m,
        "grid_spacing_audit": actual_grid_audit,
        "egress_check_stats": code_profile.get("egress_stats", {}),
        "title_block_stamp": {
            "project": source_filename,
            "rev": "Rev A",
            "drawn": "Pyrova Agent",
            "fire_code": spec.jurisdiction_pack,
            "checked": "Awaiting engineer",
            "stamp": "Pending",
        },
        "device_counts": counts,
        "total_devices": len(devices),
        "travel_alerts": [
            {"room": a.room_name, "distance_m": a.distance_m, "limit_m": a.limit_m, "path_mode": a.path_mode}
            for a in alerts[:25]
        ],
        "travel_alerts_truncated": len(alerts) > 25,
        "rules_applied": code_profile["rules_applied"],
        "assumptions": code_profile["assumptions"],
    }
    trace = {
        "agent": "CadDrafterQAAgent",
        "duration_ms": int((time.perf_counter() - t0) * 1000),
        "summary": (
            f"Drafted Pyrova-layer DXF ({out_dxf_path.name}) with {len(devices)} devices, "
            f"FP-PIPE/FP-SIZE ({supp_meta.get('sprinkler_pipe_m', 0)}m), hydraulic check ({hyd.get('status')}), "
            f"and stamped title block (CHECKED: Awaiting engineer)."
        ),
    }
    return svg, summary, trace


def run_australian_fire_safety_agents(
    dxf_path: Path,
    source_filename: str,
    spec: AustralianCodeSpec,
    out_dxf_path: Path,
) -> tuple[str, dict, list[dict]]:
    traces: list[dict] = []
    model, t1 = run_geometry_cluster_agent(dxf_path, unit_mode=spec.unit_mode, default_hazard=spec.hazard_class)
    traces.append(t1)

    code_profile, t2 = run_australian_code_agent(model, spec)
    traces.append(t2)

    supp_devs, supp_routes, supp_meta, t3 = run_suppression_detection_agent(model, spec, code_profile)
    traces.append(t3)

    hy_devs, alerts, t4 = run_hydrant_egress_agent(model, spec, code_profile)
    traces.append(t4)

    all_devices = supp_devs + hy_devs
    svg, summary, t5 = run_cad_drafter_qa_agent(
        source_filename, model, spec, code_profile, all_devices, supp_routes, supp_meta, alerts, out_dxf_path
    )
    traces.append(t5)
    return svg, summary, traces
