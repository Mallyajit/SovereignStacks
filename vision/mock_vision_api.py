"""
=============================================================================
  MRPL Sovereign AI Workbench — Mock Vision API (Qwen2-VL Stub)
  ===============================================================
  Simulates the Qwen2-VL multimodal model reading P&ID diagrams.

  In production, this module would:
    1. Load the specified PDF page as an image.
    2. Pass it to Qwen2-VL with a prompt like:
       "Identify all isolation valves, control valves, and standby equipment
        connected to {equipment_tag} on this P&ID diagram."
    3. Return structured JSON from the vision model's output.

  For the VTE, we return hardcoded but realistic P&ID analysis results
  for each of the three target equipment items.
=============================================================================
"""

from __future__ import annotations

import json
import logging
from typing import Optional

from vision.document_registry import lookup_pid_document

logger = logging.getLogger("MRPL.VISION")


# ─────────────────────────────────────────────────────────────────────────────
# Hardcoded P&ID Analysis Results  (mocks Qwen2-VL output)
# ─────────────────────────────────────────────────────────────────────────────

_PID_ANALYSIS_CACHE: dict[str, dict] = {
    # ── P-1102A: Centrifugal Pump (Crude Charge) ──
    "P-1102A": {
        "equipment_tag": "P-1102A",
        "equipment_type": "Centrifugal Pump",
        "service": "Crude Oil Charge — CDU-14 Feed",
        "pid_reference": "MRPL-CDU14-PID-003 Rev.7",
        "isolation_valves": [
            {"tag": "MOV-112", "type": "Motor Operated Valve", "location": "Suction", "size": "12\"", "norm_state": "OPEN"},
            {"tag": "MOV-113", "type": "Motor Operated Valve", "location": "Discharge", "size": "10\"", "norm_state": "OPEN"},
            {"tag": "FCV-115", "type": "Flow Control Valve", "location": "Discharge header", "size": "10\"", "norm_state": "THROTTLED"},
        ],
        "safety_devices": [
            {"tag": "PSV-1102", "type": "Pressure Safety Valve", "set_pressure_bar": 16.0},
            {"tag": "LSHH-1102", "type": "Level Switch High-High", "action": "Trip pump on seal pot high level"},
        ],
        "standby_asset": {
            "tag": "P-1102B",
            "type": "Identical standby pump",
            "auto_start": True,
            "interlock": "Auto-start on P-1102A trip",
        },
        "connected_equipment": [
            {"tag": "STR-1102", "type": "Suction Strainer", "location": "Upstream of MOV-112"},
            {"tag": "HX-1101", "type": "Crude/Residue Heat Exchanger", "location": "Downstream pre-heat train"},
        ],
        "location": "Unit 14, Ground Floor, Pump House PH-14A",
        "loto_energy_sources": [
            "Electrical: 6.6kV Motor — MCC Panel 14A, Breaker #7",
            "Mechanical: Suction/Discharge piping — crude oil, 3.5 bar",
            "Stored Energy: Pump casing pressure residual",
        ],
    },

    # ── H-201: Fired Heater ──
    "H-201": {
        "equipment_tag": "H-201",
        "equipment_type": "Fired Heater (Vertical Cylindrical)",
        "service": "Vacuum Residue Heating — VDU-15",
        "pid_reference": "MRPL-VDU15-PID-007 Rev.5",
        "isolation_valves": [
            {"tag": "XV-201A", "type": "Emergency Shutdown Valve", "location": "Fuel gas supply", "size": "6\"", "norm_state": "OPEN"},
            {"tag": "XV-201B", "type": "Emergency Shutdown Valve", "location": "Fuel oil supply", "size": "4\"", "norm_state": "CLOSED"},
            {"tag": "FCV-201", "type": "Fuel Gas Control Valve", "location": "Burner manifold", "size": "6\"", "norm_state": "THROTTLED"},
        ],
        "safety_devices": [
            {"tag": "BMS-201", "type": "Burner Management System", "action": "Auto fuel trip on tube skin HH"},
            {"tag": "TSHH-201", "type": "Tube Skin Temp Switch HH", "set_temp_c": 660.0, "action": "Trip heater"},
            {"tag": "FSL-201", "type": "Fuel Gas Flow Switch Low", "action": "Trip heater on flame-out"},
        ],
        "decoking_valves": [
            {"tag": "XV-201C", "type": "Decoking Steam Valve", "size": "4\""},
            {"tag": "XV-201D", "type": "Decoking Steam Vent", "size": "3\""},
        ],
        "standby_asset": None,  # Fired heaters typically have no standby
        "stack_damper": {"tag": "DMP-201", "type": "Stack Damper", "norm_state": "OPEN"},
        "connected_equipment": [
            {"tag": "COL-201", "type": "Vacuum Column", "location": "Downstream — transfer line"},
            {"tag": "APH-201", "type": "Air Pre-Heater", "location": "Flue gas ducting"},
        ],
        "location": "Unit 15, Heater Structure HS-15, Elevation +8.0m",
        "loto_energy_sources": [
            "Chemical: Fuel gas (NG) — 4.0 bar supply header",
            "Thermal: Firebox temperature — up to 900°C",
            "Mechanical: Process piping — vacuum residue, 380°C, 2.5 bar",
            "Electrical: BMS panel, FD/ID fan motors",
        ],
    },

    # ── K-301: Reciprocating Compressor ──
    "K-301": {
        "equipment_tag": "K-301",
        "equipment_type": "Reciprocating Compressor (4-Stage)",
        "service": "Hydrogen Recycle Gas — CCR-16",
        "pid_reference": "MRPL-CCR16-PID-002 Rev.4",
        "isolation_valves": [
            {"tag": "MOV-301", "type": "Motor Operated Valve", "location": "Suction", "size": "8\"", "norm_state": "OPEN"},
            {"tag": "MOV-302", "type": "Motor Operated Valve", "location": "Discharge", "size": "6\"", "norm_state": "OPEN"},
            {"tag": "XV-301", "type": "Emergency Shutdown Valve", "location": "Suction header", "size": "8\"", "norm_state": "OPEN"},
        ],
        "safety_devices": [
            {"tag": "PSV-301", "type": "Pressure Safety Valve", "set_pressure_bar": 35.0},
            {"tag": "PSHH-301", "type": "Discharge Pressure Switch HH", "set_pressure_bar": 32.0, "action": "Trip compressor"},
            {"tag": "TSHH-301", "type": "Cylinder Temp Switch HH", "set_temp_c": 165.0, "action": "Trip compressor"},
            {"tag": "LSLL-KO301", "type": "KO Drum Level Switch LL", "action": "Trip on liquid carryover"},
        ],
        "standby_asset": None,  # Single compressor with bypass
        "bypass_line": {"tag": "HIC-301", "type": "Anti-Surge Bypass", "size": "6\""},
        "lube_oil_system": {
            "pump_tag": "P-301-LO",
            "cooler_tag": "HX-301-LO",
            "min_pressure_bar": 1.2,
        },
        "connected_equipment": [
            {"tag": "KO-301", "type": "Suction Knockout Drum", "location": "Upstream"},
            {"tag": "HX-301A/B", "type": "Interstage Coolers", "location": "Between stages"},
        ],
        "location": "Unit 16, Compressor House CH-16, Ground Floor",
        "loto_energy_sources": [
            "Electrical: 6.6kV Synchronous Motor — MCC Panel 16C, Breaker #2",
            "Mechanical: H₂-rich gas — 28 bar discharge, flammable",
            "Pneumatic: Instrument air to control valves",
            "Stored Energy: Interstage gas pockets",
        ],
    },
}


# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

def analyze_pid_schematic(equipment_tag: str) -> dict:
    """
    Simulate Qwen2-VL analyzing a P&ID diagram for the given equipment.

    In the VTE, this returns hardcoded analysis.  In production, it would:
      1. Resolve the PDF path via document_registry.
      2. Render the relevant page as an image.
      3. Pass image + prompt to Qwen2-VL.
      4. Parse the vision model's structured output.

    Args:
        equipment_tag: Equipment tag to analyze (e.g., "P-1102A").

    Returns:
        dict with P&ID analysis including isolation valves, safety devices,
        standby assets, LOTO energy sources, and connected equipment.

    Raises:
        ValueError: If the equipment tag is not found in the mock cache.
    """
    # Step 1: Look up document in registry (Missing Link #2)
    doc_info = lookup_pid_document(equipment_tag)
    if doc_info is None:
        logger.error(
            f"[VISION-API] Cannot analyze P&ID: no document registered for {equipment_tag}"
        )
        return {
            "success": False,
            "error": f"No P&ID document found in registry for tag: {equipment_tag}",
        }

    logger.info(
        f"[VISION-API] Loading P&ID: {doc_info['document']} page {doc_info['page']}"
    )
    logger.info(
        f"[VISION-API] Running Qwen2-VL analysis on {equipment_tag}... (MOCK)"
    )

    # Step 2: Return mock analysis
    analysis = _PID_ANALYSIS_CACHE.get(equipment_tag)
    if analysis is None:
        return {
            "success": False,
            "error": f"Vision analysis not available for tag: {equipment_tag}",
        }

    logger.info(
        f"[VISION-API] ✅ P&ID analysis complete for {equipment_tag}: "
        f"found {len(analysis.get('isolation_valves', []))} isolation valves, "
        f"{len(analysis.get('safety_devices', []))} safety devices"
    )

    return {
        "success": True,
        "source_document": doc_info,
        "analysis": analysis,
    }


def get_available_tags() -> list[str]:
    """Return tags for which mock vision analysis is available."""
    return list(_PID_ANALYSIS_CACHE.keys())
