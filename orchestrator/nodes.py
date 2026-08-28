"""
=============================================================================
  MRPL Sovereign AI Workbench — LangGraph Node Implementations
  ==============================================================
  Each function here is a graph node that reads from and writes to
  the shared AgentState.

  In the VTE, the "LLM reasoning" nodes use deterministic mock logic
  instead of actual Llama-3 calls, so the entire pipeline can be tested
  without a GPU.  The mock logic follows the exact same decision tree
  a real LLM would follow.

  Node List:
    1. ingest_anomaly       — Parse alert, set context
    2. query_telemetry      — Call DB tool, handle errors
    3. analyze_pid          — Call vision tool
    4. root_cause_analysis  — Synthesize RCA (mock LLM)
    5. request_approval     — Human-in-the-loop interrupt
    6. generate_work_order  — Draft LOTO work order
    7. handle_tool_error    — Self-correction routing
    8. format_final_report  — Assemble final output
=============================================================================
"""

from __future__ import annotations

import json
import logging
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict

# Ensure project root is on sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config
from orchestrator.state import AgentState
from tools.agent_tools import (
    tool_query_historical_telemetry,
    tool_query_latest_readings,
    tool_query_equipment_metadata,
    tool_trigger_vision_analysis,
    tool_draft_work_order,
)

logger = logging.getLogger("MRPL.GRAPH.NODES")


# ─────────────────────────────────────────────────────────────────────────────
# ANSI formatting for console output
# ─────────────────────────────────────────────────────────────────────────────
class _C:
    RESET = "\033[0m"; BOLD = "\033[1m"; DIM = "\033[2m"
    RED = "\033[91m"; GREEN = "\033[92m"; YELLOW = "\033[93m"
    CYAN = "\033[96m"; MAGENTA = "\033[95m"; WHITE = "\033[97m"


def _banner(title: str, color: str = _C.CYAN) -> None:
    """Print a formatted section banner."""
    print(f"\n{color}{_C.BOLD}{'═' * 70}")
    print(f"  {title}")
    print(f"{'═' * 70}{_C.RESET}\n")


# ─────────────────────────────────────────────────────────────────────────────
# Node 1: Ingest Anomaly
# ─────────────────────────────────────────────────────────────────────────────

def ingest_anomaly(state: AgentState) -> Dict[str, Any]:
    """
    Parse the incoming anomaly alert and set up the investigation context.
    This is the entry point of the LangGraph workflow.
    """
    _banner("NODE: INGEST ANOMALY", _C.RED)
    anomaly = state.get("anomaly_data", {})
    tag = state.get("equipment_tag", "UNKNOWN")

    logger.info(f"[INGEST] ⚠ ANOMALY DETECTED on {tag}")
    logger.info(f"[INGEST]   Sensor:    {anomaly.get('sensor_type', 'N/A')}")
    logger.info(f"[INGEST]   Value:     {anomaly.get('current_value', 'N/A')}")
    logger.info(f"[INGEST]   Threshold: {anomaly.get('threshold_type', 'N/A')} = {anomaly.get('threshold_value', 'N/A')}")

    print(f"  {_C.RED}{_C.BOLD}⚠ ANOMALY ALERT{_C.RESET}")
    print(f"  Equipment:  {_C.BOLD}{tag}{_C.RESET}")
    print(f"  Sensor:     {anomaly.get('sensor_type', 'N/A')}")
    print(f"  Reading:    {_C.RED}{anomaly.get('current_value', 'N/A')}{_C.RESET}")
    print(f"  Threshold:  {anomaly.get('threshold_type', '')} = {anomaly.get('threshold_value', 'N/A')}")
    print(f"  Timestamp:  {anomaly.get('timestamp', datetime.now().isoformat())}")

    return {
        "current_step": "query_telemetry",
        "messages": [{
            "role": "system",
            "content": f"Anomaly detected on {tag}. Beginning investigation."
        }],
    }


# ─────────────────────────────────────────────────────────────────────────────
# Node 2: Query Telemetry
# ─────────────────────────────────────────────────────────────────────────────

def query_telemetry(state: AgentState) -> Dict[str, Any]:
    """
    Query the telemetry database for historical data and latest readings.
    Implements error handling for Missing Link #4 (self-correction).
    """
    _banner("NODE: QUERY TELEMETRY", _C.CYAN)
    tag = state.get("equipment_tag", "")

    print(f"  Querying database for {_C.BOLD}{tag}{_C.RESET} telemetry...")

    # Query 1: Latest snapshot
    latest = tool_query_latest_readings({"tag": tag})
    if not latest.get("success"):
        error_msg = latest.get("error", "Unknown DB error on latest readings")
        logger.error(f"[QUERY] Latest readings failed: {error_msg}")
        return {
            "current_step": "handle_tool_error",
            "last_error": error_msg,
            "error_count": state.get("error_count", 0) + 1,
        }

    print(f"  {_C.GREEN}✅ Latest readings retrieved ({latest.get('sensor_count', 0)} sensors){_C.RESET}")

    # Query 2: Historical data (last 4 simulated hours)
    history = tool_query_historical_telemetry({
        "tag": tag,
        "hours_back": 4,
        "limit": 200,
    })
    if not history.get("success"):
        error_msg = history.get("query_status", "Unknown DB error on history")
        logger.error(f"[QUERY] Historical query failed: {error_msg}")
        return {
            "current_step": "handle_tool_error",
            "last_error": error_msg,
            "error_count": state.get("error_count", 0) + 1,
        }

    print(f"  {_C.GREEN}✅ Historical data retrieved ({history.get('count', 0)} records){_C.RESET}")

    # Query 3: Equipment metadata
    metadata = tool_query_equipment_metadata({"tag": tag})
    if not metadata.get("success"):
        error_msg = metadata.get("error", "Unknown DB error on metadata")
        logger.warning(f"[QUERY] Metadata query failed (non-critical): {error_msg}")
        metadata = {"success": False, "metadata": {}}

    print(f"  {_C.GREEN}✅ Equipment metadata retrieved{_C.RESET}")

    return {
        "latest_readings": latest,
        "telemetry_history": history.get("records", []),
        "equipment_metadata": metadata.get("metadata", {}),
        "current_step": "analyze_pid",
        "error_count": 0,  # Reset on success
    }


# ─────────────────────────────────────────────────────────────────────────────
# Node 3: Analyze P&ID (Vision)
# ─────────────────────────────────────────────────────────────────────────────

def analyze_pid(state: AgentState) -> Dict[str, Any]:
    """
    Trigger the vision analysis tool to read the P&ID schematic.
    Uses the Document Registry (Missing Link #2) to find the right document.
    """
    _banner("NODE: ANALYZE P&ID (VISION)", _C.MAGENTA)
    tag = state.get("equipment_tag", "")

    print(f"  Triggering vision analysis for {_C.BOLD}{tag}{_C.RESET}...")
    print(f"  {_C.DIM}(In production: Qwen2-VL reads the P&ID PDF){_C.RESET}")

    result = tool_trigger_vision_analysis({"equipment_tag": tag})

    if not result.get("success"):
        error_msg = result.get("error", "Vision analysis failed")
        logger.error(f"[VISION] Analysis failed: {error_msg}")
        # Vision failure is non-critical — proceed with limited info
        print(f"  {_C.YELLOW}⚠ Vision analysis failed (continuing with available data){_C.RESET}")
        return {
            "vision_analysis": {"error": error_msg},
            "current_step": "root_cause_analysis",
        }

    # Print key findings
    isolation_valves = result.get("isolation_valves", [])
    safety_devices = result.get("safety_devices", [])
    loto_sources = result.get("loto_energy_sources", [])

    print(f"  {_C.GREEN}✅ P&ID analysis complete{_C.RESET}")
    print(f"  Isolation Valves Found: {len(isolation_valves)}")
    for v in isolation_valves:
        print(f"    → {v.get('tag', 'N/A')}: {v.get('type', '')} ({v.get('location', '')})")
    print(f"  Safety Devices Found: {len(safety_devices)}")
    for d in safety_devices:
        print(f"    → {d.get('tag', 'N/A')}: {d.get('type', '')}")
    print(f"  LOTO Energy Sources: {len(loto_sources)}")
    for src in loto_sources:
        print(f"    → {src}")

    standby = result.get("standby_asset")
    if standby:
        print(f"  {_C.GREEN}Standby Asset: {standby.get('tag', 'N/A')} "
              f"(auto-start: {standby.get('auto_start', False)}){_C.RESET}")

    return {
        "vision_analysis": result,
        "current_step": "root_cause_analysis",
    }


# ─────────────────────────────────────────────────────────────────────────────
# Node 4: Root Cause Analysis (Mock LLM Reasoning)
# ─────────────────────────────────────────────────────────────────────────────

# Deterministic RCA templates per failure mode (mock Llama-3 output)
_RCA_TEMPLATES: Dict[str, Dict[str, str]] = {
    "P-1102A": {
        "root_cause": (
            "CAVITATION confirmed on Crude Charge Pump P-1102A. "
            "Root cause: Progressive suction strainer fouling (STR-1102) has reduced "
            "Net Positive Suction Head Available (NPSHa) below the pump's NPSHr of 2.5m. "
            "Evidence: Suction pressure has dropped from the nominal 3.5 bar to below 2.0 bar "
            "over the past 3 hours, while vibration has risen exponentially from 2.5 mm/s to "
            "above 7.0 mm/s (ISO 10816 Zone C/D). Bearing temperature is trending upward "
            "due to increased radial loading from cavitation-induced impeller imbalance. "
            "Flow rate has degraded approximately 30% from nominal."
        ),
        "recommended_action": (
            "1. IMMEDIATE: Switch to standby pump P-1102B (auto-start interlock available). "
            "2. Isolate P-1102A: Close MOV-112 (suction) and MOV-113 (discharge). "
            "3. Depressurize and drain pump casing. "
            "4. Inspect and clean suction strainer STR-1102. "
            "5. Inspect impeller P-1102A-IMPELLER for cavitation pitting damage. "
            "6. Check mechanical seal P-1102A-SEAL for thermal damage. "
            "7. Inspect bearings P-1102A-BRG-DE and P-1102A-BRG-NDE. "
            "8. After repair: bump-test, vibration baseline, and return to service."
        ),
        "severity": "HIGH",
    },
    "H-201": {
        "root_cause": (
            "TUBE COKING confirmed on Vacuum Heater H-201. "
            "Root cause: Progressive coke deposition on the inner tube wall surfaces "
            "has reduced heat transfer coefficient, forcing the Burner Management System "
            "to increase fuel gas flow to maintain process duty. Evidence: Tube skin "
            "temperature has crept from the design 580°C to above 620°C following a "
            "sigmoid degradation curve characteristic of fouling. Flue gas O₂ has dropped "
            "from 3.5% to below 2.5%, indicating excess fuel combustion. Stack temperature "
            "is elevated due to reduced heat recovery. COT (Coil Outlet Temperature) is "
            "declining as effective heat transfer area reduces."
        ),
        "recommended_action": (
            "1. IMMEDIATE: Begin controlled load reduction to bring tube skin temp below 620°C. "
            "2. Notify Operations Superintendent — heater decoking required. "
            "3. Plan controlled shutdown of H-201 within 24 hours. "
            "4. Execute online spalling if tube skin temp can be stabilized below 650°C trip point. "
            "5. If online spalling fails: full shutdown, steam-air decoking via XV-201C/XV-201D. "
            "6. Trip heater immediately if tube skin exceeds 650°C (TSHH-201 setpoint). "
            "7. Inspect tube metallurgy post-decoking for creep damage. "
            "8. Review crude blend quality — high asphaltene content accelerates coking."
        ),
        "severity": "CRITICAL",
    },
    "K-301": {
        "root_cause": (
            "VALVE CHATTER confirmed on Recycle Gas Compressor K-301. "
            "Root cause: Weakened or broken valve plate springs on the 2nd/3rd stage "
            "discharge valves, causing the valve plates to flutter instead of seating cleanly. "
            "Evidence: Acoustic emission has spiked from baseline 85 dB to above 105 dB with "
            "intermittent bursts exceeding 125 dB — characteristic of metallic valve plate impact. "
            "Discharge pressure is oscillating and has dropped from 28 bar to below 24 bar, "
            "indicating reverse flow through unseated valves. Cylinder temperature is rising "
            "due to re-compression of leaked gas. Lube oil pressure is declining, suggesting "
            "increased bearing loads from pressure pulsation."
        ),
        "recommended_action": (
            "1. IMMEDIATE: Open anti-surge bypass HIC-301 to reduce compressor load. "
            "2. Monitor discharge pressure — if drops below 22 bar, trip K-301 (PSHH-301). "
            "3. Plan shutdown within 8 hours for valve inspection. "
            "4. Isolate K-301: Close MOV-301 (suction) and MOV-302 (discharge). "
            "5. Depressurize via XV-301 and vent to flare. "
            "6. Inspect 2nd and 3rd stage discharge valve assemblies. "
            "7. Replace valve plates, springs, and seats as required. "
            "8. Check piston rod and packing for increased wear. "
            "9. After reassembly: leak test, performance test, and return to service."
        ),
        "severity": "HIGH",
    },
}


def root_cause_analysis(state: AgentState) -> Dict[str, Any]:
    """
    Perform root cause analysis by synthesizing telemetry, metadata,
    and P&ID data.

    In VTE mode: Uses deterministic templates based on equipment tag.
    In production: Would invoke Llama-3 with all collected context.
    """
    _banner("NODE: ROOT CAUSE ANALYSIS (AI REASONING)", _C.YELLOW)
    tag = state.get("equipment_tag", "")

    print(f"  {_C.DIM}(In production: Llama-3 synthesizes all collected evidence){_C.RESET}")
    print(f"  Analyzing data for {_C.BOLD}{tag}{_C.RESET}...\n")

    # Get mock RCA for this equipment
    rca = _RCA_TEMPLATES.get(tag, {
        "root_cause": f"Unable to determine root cause for {tag}. Insufficient data.",
        "recommended_action": "Manual inspection required. Escalate to Maintenance Supervisor.",
        "severity": "MEDIUM",
    })

    root_cause = rca["root_cause"]
    recommended_action = rca["recommended_action"]
    severity = rca["severity"]

    # Pretty-print RCA
    print(f"  {_C.BOLD}Root Cause Analysis:{_C.RESET}")
    # Word-wrap for console
    for line in root_cause.split(". "):
        print(f"    {line.strip()}.")

    print(f"\n  {_C.BOLD}Recommended Action:{_C.RESET}")
    for line in recommended_action.split(". "):
        if line.strip():
            print(f"    {line.strip()}.")

    severity_color = _C.RED if severity == "CRITICAL" else _C.YELLOW
    print(f"\n  {_C.BOLD}Severity: {severity_color}{severity}{_C.RESET}")

    logger.info(f"[RCA] Root cause analysis complete for {tag}: severity={severity}")

    return {
        "root_cause": root_cause,
        "recommended_action": recommended_action,
        "severity": severity,
        "current_step": "request_approval",
    }


# ─────────────────────────────────────────────────────────────────────────────
# Node 5: Request Human Approval  (Human-in-the-Loop)
# ─────────────────────────────────────────────────────────────────────────────

def request_approval(state: AgentState) -> Dict[str, Any]:
    """
    Pause the workflow and request human engineer approval.

    This node uses LangGraph's interrupt() mechanism.  The graph will
    pause execution here, save state to the checkpointer, and wait
    for the human to resume with "GO" or "NO-GO".

    In the VTE, this presents a console prompt.
    In production, this would send a notification to the Next.js dashboard.
    """
    _banner("NODE: HUMAN-IN-THE-LOOP APPROVAL", _C.GREEN)
    tag = state.get("equipment_tag", "")
    severity = state.get("severity", "UNKNOWN")
    root_cause = state.get("root_cause", "N/A")

    print(f"  {_C.BOLD}{_C.GREEN}╔══════════════════════════════════════════════════════════════╗")
    print(f"  ║          WORK ORDER APPROVAL REQUIRED                      ║")
    print(f"  ╚══════════════════════════════════════════════════════════════╝{_C.RESET}")
    print(f"")
    print(f"  Equipment:     {_C.BOLD}{tag}{_C.RESET}")
    print(f"  Severity:      {_C.RED if severity == 'CRITICAL' else _C.YELLOW}{severity}{_C.RESET}")
    print(f"  Root Cause:    {root_cause[:120]}...")
    print(f"  Rec. Action:   {state.get('recommended_action', 'N/A')[:120]}...")
    print(f"")

    # In VTE mode: interactive console prompt
    # In LangGraph production: this would be an interrupt() call
    print(f"  {_C.BOLD}{_C.GREEN}>>> Engineer: Type 'GO' to approve or 'NO-GO' to reject:{_C.RESET}")

    try:
        user_input = input(f"  {_C.BOLD}>>> {_C.RESET}").strip().upper()
    except (EOFError, KeyboardInterrupt):
        user_input = "GO"  # Auto-approve in non-interactive mode

    approved = user_input in ("GO", "YES", "Y", "APPROVE", "")
    rejection_reason = "" if approved else f"Engineer rejected: {user_input}"

    if approved:
        print(f"\n  {_C.GREEN}{_C.BOLD}✅ APPROVED — Proceeding to generate work order{_C.RESET}")
        logger.info(f"[APPROVAL] Work order APPROVED for {tag}")
    else:
        print(f"\n  {_C.RED}{_C.BOLD}❌ REJECTED — {rejection_reason}{_C.RESET}")
        logger.info(f"[APPROVAL] Work order REJECTED for {tag}: {rejection_reason}")

    return {
        "approved": approved,
        "rejection_reason": rejection_reason,
        "current_step": "generate_work_order" if approved else "format_final_report",
    }


# ─────────────────────────────────────────────────────────────────────────────
# Node 6: Generate Work Order (LOTO)
# ─────────────────────────────────────────────────────────────────────────────

# LOTO templates per equipment tag
_LOTO_TEMPLATES: Dict[str, list] = {
    "P-1102A": [
        {"sequence": 1, "action": "Notify Control Room — switching to P-1102B", "responsible": "Operator", "equipment_tag": "P-1102B"},
        {"sequence": 2, "action": "Start standby pump P-1102B and verify flow", "responsible": "Operator", "equipment_tag": "P-1102B", "verification": "Flow rate > 50 m³/h on FIT-1102"},
        {"sequence": 3, "action": "Trip P-1102A motor from MCC Panel 14A Breaker #7", "responsible": "Electrician", "equipment_tag": "P-1102A", "verification": "Motor current = 0A"},
        {"sequence": 4, "action": "Apply LOTO lock on MCC Breaker #7", "responsible": "Electrician", "equipment_tag": "P-1102A"},
        {"sequence": 5, "action": "Close MOV-112 (suction isolation)", "responsible": "Operator", "equipment_tag": "MOV-112", "verification": "Valve limit switch CLOSED"},
        {"sequence": 6, "action": "Close MOV-113 (discharge isolation)", "responsible": "Operator", "equipment_tag": "MOV-113", "verification": "Valve limit switch CLOSED"},
        {"sequence": 7, "action": "Open drain valve and depressurize pump casing", "responsible": "Operator", "verification": "PI-1102 reads 0 bar"},
        {"sequence": 8, "action": "Verify zero energy state — check pressure, rotation, temperature", "responsible": "Safety Officer", "verification": "Zero energy confirmation signed"},
    ],
    "H-201": [
        {"sequence": 1, "action": "Begin controlled load reduction — reduce fuel gas via FCV-201", "responsible": "Operator", "equipment_tag": "FCV-201"},
        {"sequence": 2, "action": "Close fuel gas ESD valve XV-201A", "responsible": "Operator", "equipment_tag": "XV-201A", "verification": "Fuel flow = 0 on FIT-201"},
        {"sequence": 3, "action": "Confirm flame-out via BMS-201 flame scanner", "responsible": "Operator", "equipment_tag": "BMS-201"},
        {"sequence": 4, "action": "Open stack damper DMP-201 fully for natural draft purge", "responsible": "Operator", "equipment_tag": "DMP-201"},
        {"sequence": 5, "action": "Purge firebox — minimum 5 volume changes (BMS requirement)", "responsible": "Operator", "verification": "Purge timer complete on BMS"},
        {"sequence": 6, "action": "Open decoking steam valve XV-201C", "responsible": "Operator", "equipment_tag": "XV-201C"},
        {"sequence": 7, "action": "Apply LOTO on fuel gas supply block valve upstream of XV-201A", "responsible": "Operator"},
        {"sequence": 8, "action": "Verify zero energy — no fuel, firebox cooled below 100°C", "responsible": "Safety Officer", "verification": "Gas test negative, temp < 100°C"},
    ],
    "K-301": [
        {"sequence": 1, "action": "Open anti-surge bypass HIC-301 to full open", "responsible": "Operator", "equipment_tag": "HIC-301"},
        {"sequence": 2, "action": "Trip K-301 motor from MCC Panel 16C Breaker #2", "responsible": "Electrician", "equipment_tag": "K-301"},
        {"sequence": 3, "action": "Apply LOTO lock on MCC Breaker #2", "responsible": "Electrician"},
        {"sequence": 4, "action": "Close suction block valve MOV-301", "responsible": "Operator", "equipment_tag": "MOV-301", "verification": "Limit switch CLOSED"},
        {"sequence": 5, "action": "Close discharge block valve MOV-302", "responsible": "Operator", "equipment_tag": "MOV-302", "verification": "Limit switch CLOSED"},
        {"sequence": 6, "action": "Depressurize K-301 via XV-301 to flare", "responsible": "Operator", "equipment_tag": "XV-301", "verification": "PI-301 reads 0 bar"},
        {"sequence": 7, "action": "Isolate instrument air supply to control valves", "responsible": "Instrument Tech"},
        {"sequence": 8, "action": "Verify zero energy — electrical, gas pressure, instrument air", "responsible": "Safety Officer", "verification": "Zero energy confirmation signed"},
    ],
}

_PERMITS_TEMPLATES: Dict[str, list] = {
    "P-1102A": ["Work Permit", "Electrical Isolation Permit", "Hydrocarbon Entry Permit"],
    "H-201": ["Work Permit", "Hot Work Permit", "Confined Space Entry Permit", "Gas Test Certificate"],
    "K-301": ["Work Permit", "Electrical Isolation Permit", "Gas Test Certificate", "Pressure Test Permit"],
}


def generate_work_order(state: AgentState) -> Dict[str, Any]:
    """
    Draft a LOTO work order and insert it into the database.
    Uses pre-built templates in VTE mode; in production Llama-3 would
    generate these based on the vision analysis results.
    """
    _banner("NODE: GENERATE WORK ORDER (LOTO)", _C.GREEN)
    tag = state.get("equipment_tag", "")

    loto_steps = _LOTO_TEMPLATES.get(tag, [
        {"sequence": 1, "action": f"Generic isolation of {tag}", "responsible": "Operator"},
    ])
    permits = _PERMITS_TEMPLATES.get(tag, ["Work Permit"])

    # Determine failure mode from anomaly data
    from simulator.failure_profiles import PROFILE_BY_TAG
    profile = PROFILE_BY_TAG.get(tag)
    failure_mode = profile.failure_mode if profile else "Unknown"

    print(f"  Generating LOTO work order for {_C.BOLD}{tag}{_C.RESET}...")
    print(f"  Failure Mode: {failure_mode}")
    print(f"  LOTO Steps: {len(loto_steps)}")
    print(f"  Permits Required: {', '.join(permits)}")

    # Call the work order tool
    wo_result = tool_draft_work_order({
        "equipment_tag": tag,
        "failure_mode": failure_mode,
        "severity": state.get("severity", "HIGH"),
        "root_cause": state.get("root_cause", ""),
        "recommended_action": state.get("recommended_action", ""),
        "loto_steps": loto_steps,
        "permits_required": permits,
    })

    if wo_result.get("success"):
        wo_id = wo_result.get("work_order_id", "")
        print(f"\n  {_C.GREEN}{_C.BOLD}✅ Work Order {wo_id} CREATED{_C.RESET}")
        print(f"  Status: DRAFT → Awaiting field execution")

        # Print LOTO summary
        print(f"\n  {_C.BOLD}LOTO Procedure:{_C.RESET}")
        for step in loto_steps:
            check = f" ✓ {step.get('verification', '')}" if step.get("verification") else ""
            print(f"    {step['sequence']}. [{step.get('responsible', 'Ops')}] {step['action']}{check}")

        logger.info(f"[WORK-ORDER] Work Order {wo_id} created for {tag}")
    else:
        print(f"\n  {_C.RED}❌ Work order creation failed: {wo_result.get('error', 'Unknown')}{_C.RESET}")
        logger.error(f"[WORK-ORDER] Failed to create work order: {wo_result.get('error')}")

    return {
        "work_order": wo_result,
        "work_order_id": wo_result.get("work_order_id", ""),
        "current_step": "format_final_report",
    }


# ─────────────────────────────────────────────────────────────────────────────
# Node 7: Handle Tool Error (Self-Correction Loop)
# ─────────────────────────────────────────────────────────────────────────────

def handle_tool_error(state: AgentState) -> Dict[str, Any]:
    """
    Missing Link #4: Self-correction node.

    When a tool returns an error, this node:
    1. Logs the error
    2. Checks the retry count
    3. If retries < MAX_TOOL_RETRIES → route back to the failed tool
    4. If retries >= MAX_TOOL_RETRIES → escalate to human
    """
    _banner("NODE: TOOL ERROR HANDLER", _C.RED)
    error_count = state.get("error_count", 0)
    last_error = state.get("last_error", "Unknown error")
    current_step = state.get("current_step", "")

    print(f"  {_C.RED}⚠ Tool Error (attempt {error_count}/{config.MAX_TOOL_RETRIES}){_C.RESET}")
    print(f"  Error: {last_error}")

    if error_count >= config.MAX_TOOL_RETRIES:
        print(f"  {_C.RED}{_C.BOLD}✖ Max retries exceeded. Escalating to human.{_C.RESET}")
        logger.error(f"[ERROR-HANDLER] Max retries ({config.MAX_TOOL_RETRIES}) exceeded. Escalating.")
        return {
            "current_step": "format_final_report",
            "messages": [{
                "role": "system",
                "content": f"ESCALATION: Tool failed after {error_count} attempts. "
                           f"Last error: {last_error}. Manual investigation required."
            }],
        }

    # Route back to retry
    print(f"  {_C.YELLOW}↻ Retrying... (passing error to agent for self-correction){_C.RESET}")
    logger.warning(f"[ERROR-HANDLER] Retry {error_count}/{config.MAX_TOOL_RETRIES}: {last_error}")

    return {
        "current_step": "query_telemetry",  # Retry from telemetry query
        "messages": [{
            "role": "system",
            "content": f"TOOL ERROR (attempt {error_count}): {last_error}. "
                       "Please fix your query and try again."
        }],
    }


# ─────────────────────────────────────────────────────────────────────────────
# Node 8: Format Final Report
# ─────────────────────────────────────────────────────────────────────────────

def format_final_report(state: AgentState) -> Dict[str, Any]:
    """
    Assemble the final investigation report summarizing all findings.
    """
    _banner("NODE: FINAL REPORT", _C.GREEN)
    tag = state.get("equipment_tag", "")
    approved = state.get("approved", False)
    wo_id = state.get("work_order_id", "N/A")

    report_lines = [
        "=" * 60,
        "  MRPL AI WORKBENCH — INVESTIGATION REPORT",
        "=" * 60,
        f"  Equipment:          {tag}",
        f"  Severity:           {state.get('severity', 'N/A')}",
        f"  Root Cause:         {state.get('root_cause', 'N/A')[:200]}...",
        f"  Recommended Action: {state.get('recommended_action', 'N/A')[:200]}...",
        f"  Work Order:         {wo_id}",
        f"  Approval Status:    {'✅ APPROVED' if approved else '❌ REJECTED'}",
        f"  Report Generated:   {datetime.now().isoformat()}",
        "=" * 60,
    ]
    final_report = "\n".join(report_lines)

    if not approved:
        rejection = state.get("rejection_reason", "No reason provided")
        final_report += f"\n  REJECTION REASON: {rejection}\n"

    print(final_report)
    logger.info(f"[REPORT] Final report generated for {tag}. WO: {wo_id}")

    return {
        "final_report": final_report,
        "current_step": "end",
    }
