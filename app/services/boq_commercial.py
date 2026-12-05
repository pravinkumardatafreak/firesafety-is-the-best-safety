from __future__ import annotations

DEVICE_COUNT_KEYS: dict[str, str] = {
    "SPRINKLER": "Sprinkler Heads K5.6 68°C (FP-SPRK)",
    "PIPE_M": "Sized Sprinkler Pipework (FP-PIPE, m)",
    "SMOKE_DET": "Smoke Detectors (FA-SMOKE)",
    "HEAT_DET": "Heat Detectors (FA-SMOKE)",
    "FIP": "Fire Indicator Panel (FA-SMOKE)",
    "MCP": "Manual Call Points (FA-MCP)",
    "ALARM_LOOP_M": "Addressable Alarm Loop (m)",
    "VOICE_SPKR": "Voice Evac Speakers (VE-SPKR)",
    "HYDRANT": "Fire Hydrants (FH-HYD)",
    "HOSE_REEL": "Fire Hose Reels (FH-REEL)",
    "CA_CYL": "Clean Agent Cylinders (CA-AGENT)",
    "CA_NOZ": "Clean Agent Nozzles (CA-AGENT)",
    "EXIT_SIGN": "Exit Signs (EL-EXIT)",
    "EMERG_LIGHT": "Emergency Luminaires (EL-EXIT)",
    "TRAVEL_ALERTS": "NCC Travel-Distance Alerts",
}

NON_BILLABLE_COUNT_KEYS = {DEVICE_COUNT_KEYS["TRAVEL_ALERTS"]}

CONTRACTOR_CATALOGUE: list[dict] = [
    {
        "key": DEVICE_COUNT_KEYS["SPRINKLER"],
        "sku": "TYC-TY315-K56",
        "description": "Automatic Sprinkler Head K5.6, 68°C Bulb, Chrome (AS 2118.1 / UL)",
        "unit": "ea",
        "unit_cost": 18.50,
        "match_score": 98,
        "match_status": "Matched",
    },
    {
        "key": DEVICE_COUNT_KEYS["PIPE_M"],
        "sku": "PIPE-ERW-GALV",
        "description": "ERW Galvanized Steel Fire Pipework Ø25–Ø100 incl. fittings & hangers",
        "unit": "m",
        "unit_cost": 46.00,
        "match_score": 92,
        "match_status": "Matched",
    },
    {
        "key": DEVICE_COUNT_KEYS["SMOKE_DET"],
        "sku": "HOC-SOC-24V",
        "description": "Addressable Photoelectric Smoke Detector + Base (AS 1670.1)",
        "unit": "ea",
        "unit_cost": 74.00,
        "match_score": 96,
        "match_status": "Matched",
    },
    {
        "key": DEVICE_COUNT_KEYS["HEAT_DET"],
        "sku": "HOC-DCD-58C",
        "description": "Addressable Rate-of-Rise Heat Detector 58°C (Kitchen/Plant)",
        "unit": "ea",
        "unit_cost": 69.00,
        "match_score": 95,
        "match_status": "Matched",
    },
    {
        "key": DEVICE_COUNT_KEYS["FIP"],
        "sku": "AMP-FIP-4LOOP",
        "description": "4-Loop Addressable Fire Indicator Panel + Battery Backup (AS 7240.2)",
        "unit": "ea",
        "unit_cost": 4850.00,
        "match_score": 91,
        "match_status": "Matched",
    },
    {
        "key": DEVICE_COUNT_KEYS["MCP"],
        "sku": "KAC-MCP-RED",
        "description": "Addressable Resettable Manual Call Point (Red, Surface/Flush)",
        "unit": "ea",
        "unit_cost": 62.00,
        "match_score": 97,
        "match_status": "Matched",
    },
    {
        "key": DEVICE_COUNT_KEYS["ALARM_LOOP_M"],
        "sku": "CAB-FP200-2C",
        "description": "2-Core 1.5mm² Fire-Rated Screened Alarm Loop Cable",
        "unit": "m",
        "unit_cost": 9.80,
        "match_score": 90,
        "match_status": "Matched",
    },
    {
        "key": DEVICE_COUNT_KEYS["VOICE_SPKR"],
        "sku": "BOS-LBC-6W",
        "description": "Fire-Rated 6W Ceiling/Wall Voice Evacuation Speaker (100V Line)",
        "unit": "ea",
        "unit_cost": 58.00,
        "match_score": 89,
        "match_status": "Matched",
    },
    {
        "key": DEVICE_COUNT_KEYS["HYDRANT"],
        "sku": "DOB-HYD-LV65",
        "description": "DN65 Fire Hydrant Landing Valve + Storz Adaptor (AS 2419.1)",
        "unit": "ea",
        "unit_cost": 690.00,
        "match_score": 94,
        "match_status": "Matched",
    },
    {
        "key": DEVICE_COUNT_KEYS["HOSE_REEL"],
        "sku": "CHU-FHR-36M",
        "description": "36m x 19mm Fire Hose Reel + Cabinet + Isolation Valve (AS 2441)",
        "unit": "ea",
        "unit_cost": 540.00,
        "match_score": 96,
        "match_status": "Matched",
    },
    {
        "key": DEVICE_COUNT_KEYS["CA_CYL"],
        "sku": "KID-IG541-80L",
        "description": "IG-541 Clean Agent Cylinder Bank (2x80L, Server/IT Room)",
        "unit": "ea",
        "unit_cost": 2650.00,
        "match_score": 78,
        "match_status": "Held",
    },
    {
        "key": DEVICE_COUNT_KEYS["CA_NOZ"],
        "sku": "KID-NOZ-360",
        "description": "IG-541 360-deg Clean Agent Discharge Nozzle",
        "unit": "ea",
        "unit_cost": 420.00,
        "match_score": 90,
        "match_status": "Matched",
    },
    {
        "key": DEVICE_COUNT_KEYS["EXIT_SIGN"],
        "sku": "CLE-EXIT-LED",
        "description": "LED Illuminated Running-Man Exit Sign, Maintained (AS 2293.1)",
        "unit": "ea",
        "unit_cost": 145.00,
        "match_score": 95,
        "match_status": "Matched",
    },
    {
        "key": DEVICE_COUNT_KEYS["EMERG_LIGHT"],
        "sku": "CLE-EM-SPIT",
        "description": "D40 Recessed LED Emergency Spitfire Luminaire (AS 2293.1)",
        "unit": "ea",
        "unit_cost": 115.00,
        "match_score": 94,
        "match_status": "Matched",
    },
]

_LEGACY_ALIASES: dict[str, str] = {
    "Fire Hydrants (FH-REEL)": DEVICE_COUNT_KEYS["HYDRANT"],
    "Clean Agent Units (CA-AGENT)": DEVICE_COUNT_KEYS["CA_CYL"],
}


def build_estimator_boq(
    device_counts: dict,
    *,
    margin_pct: float = 22.0,
    margin_floor_pct: float = 18.0,
    value_limit: float = 150000.0,
) -> dict:
    """Convert CAD take-off counts into Contractor Catalogue BOQ + Commercial Guardrail evaluation."""
    items: list[dict] = []
    total_cost = 0.0
    matched_count = 0

    normalized_counts: dict[str, float] = {}
    for k, v in (device_counts or {}).items():
        canon = _LEGACY_ALIASES.get(k, k)
        normalized_counts[canon] = normalized_counts.get(canon, 0.0) + float(v or 0)

    known_keys = {entry["key"] for entry in CONTRACTOR_CATALOGUE} | NON_BILLABLE_COUNT_KEYS
    unmatched_keys = [k for k, v in normalized_counts.items() if v > 0 and k not in known_keys]

    clamped_margin = min(max(margin_pct, 0.0), 85.0)
    margin_div = max(1.0 - (clamped_margin / 100.0), 0.15)

    for entry in CONTRACTOR_CATALOGUE:
        raw_qty = float(normalized_counts.get(entry["key"], 0) or 0)
        if raw_qty <= 0:
            continue
        qty = round(raw_qty, 1)
        line_cost = round(qty * entry["unit_cost"], 2)
        line_sell = round(line_cost / margin_div, 2)
        total_cost += line_cost
        if entry["match_status"] == "Matched":
            matched_count += 1
        items.append(
            {
                "sku": entry["sku"],
                "item": entry["key"],
                "description": entry["description"],
                "unit": entry["unit"],
                "qty": qty,
                "unit_cost": entry["unit_cost"],
                "line_cost": line_cost,
                "line_sell": line_sell,
                "match_score": entry["match_score"],
                "match_status": entry["match_status"],
            }
        )

    sp_qty = float(normalized_counts.get(DEVICE_COUNT_KEYS["SPRINKLER"], 0) or 0)
    if sp_qty > 0:
        zcv_cost = 1890.00
        zcv_sell = round(zcv_cost / margin_div, 2)
        total_cost += zcv_cost
        matched_count += 1
        items.append(
            {
                "sku": "VIC-ZCV-OSY-100",
                "item": "Zone Control Valve Assembly (OS&Y + Waterflow Switch)",
                "description": "DN100 OS&Y Gate Valve, Waterflow Detector, Test & Drain Assembly",
                "unit": "set",
                "qty": 1,
                "unit_cost": zcv_cost,
                "line_cost": zcv_cost,
                "line_sell": zcv_sell,
                "match_score": 93,
                "match_status": "Matched",
            }
        )

    total_cost = round(total_cost, 2)
    total_bid = round(sum(i["line_sell"] for i in items), 2)
    gross_profit = round(total_bid - total_cost, 2)
    effective_margin = round((gross_profit / total_bid) * 100.0, 1) if total_bid > 0 else 0.0
    match_pct = round((matched_count / len(items)) * 100.0, 1) if items else 0.0

    guardrails: list[dict] = []
    if effective_margin < margin_floor_pct:
        guardrails.append(
            {
                "severity": "HIGH",
                "code": "MARGIN_BELOW_FLOOR",
                "message": f"Bid margin {effective_margin}% is below Commercial Floor ({margin_floor_pct}%). Commercial Manager approval required.",
            }
        )
    if total_bid > value_limit:
        guardrails.append(
            {
                "severity": "MEDIUM",
                "code": "VALUE_ABOVE_THRESHOLD",
                "message": f"Total bid value ${total_bid:,.2f} exceeds ${value_limit:,.2f} threshold. Commercial Manager sign-off required.",
            }
        )
    if match_pct < 85.0 and items:
        guardrails.append(
            {
                "severity": "MEDIUM",
                "code": "CATALOGUE_MATCH_LOW",
                "message": f"Catalogue auto-match {match_pct}% is below 85% target; review Held/Changed items.",
            }
        )
    if unmatched_keys:
        guardrails.append(
            {
                "severity": "HIGH",
                "code": "UNCATALOGUED_ITEMS",
                "message": f"Take-off items missing from Contractor Catalogue: {', '.join(unmatched_keys)}.",
            }
        )

    return {
        "items": items,
        "summary": {
            "line_count": len(items),
            "auto_match_pct": match_pct,
            "total_cost": total_cost,
            "total_bid": total_bid,
            "gross_profit": gross_profit,
            "margin_pct": effective_margin,
            "margin_floor_pct": margin_floor_pct,
            "value_limit": value_limit,
            "requires_commercial_signoff": len(guardrails) > 0,
            "pricing_basis_note": "Sample AUD contractor catalogue rates used across prototype packs.",
        },
        "guardrails": guardrails,
    }
