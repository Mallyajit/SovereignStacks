"""
=============================================================================
  MRPL Sovereign AI Workbench — Unified Agent Tool Registry
  ===========================================================
  All tools the LangGraph agent can call are registered here.

  Each tool:
    1. Uses Pydantic schemas for strict I/O validation (Missing Link #1)
    2. Returns raw error strings on failure for LLM self-correction (Missing Link #4)
    3. Routes through the document registry for vision (Missing Link #2)
    4. Is decorated for LangChain/LangGraph compatibility

  Tools available to the agent:
    - query_historical_telemetry  →  MCP DB tool
    - query_latest_readings       →  MCP DB tool (snapshot)
    - query_equipment_metadata    →  MCP DB tool
    - trigger_vision_analysis     →  Document Registry + Mock Vision API
    - draft_work_order            →  LOTO work order generator
=============================================================================
"""

from __future__ import annotations

import json
import logging
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

# Ensure project root is on sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tools.schemas import (
    WorkOrderInput,
    WorkOrderOutput,
    WorkOrderStatus,
    LOTOStep,
    SeverityLevel,
    VisionAnalysisInput,
    VisionAnalysisOutput,
    IsolationValve,
    SafetyDevice,
)
from tools.mcp_db_tool import (
    query_historical_telemetry as _query_telemetry,
    query_latest_readings as _query_latest,
    query_equipment_metadata as _query_metadata,
)
from vision.mock_vision_api import analyze_pid_schematic
from database.connection import execute_query

logger = logging.getLogger("MRPL.TOOLS")


# ─────────────────────────────────────────────────────────────────────────────
# Tool 1: Query Historical Telemetry
# ─────────────────────────────────────────────────────────────────────────────

def tool_query_historical_telemetry(args: Dict[str, Any]) -> dict:
    """
    Agent-callable wrapper for querying historical telemetry data.

    Expected args:
        tag (str): Equipment tag
        hours_back (int): Hours of history
        sensor_type (str, optional): Sensor filter
        limit (int, optional): Max records
    """
    logger.info(f"[TOOL] query_historical_telemetry called with: {args}")
    return _query_telemetry(
        tag=args.get("tag", ""),
        hours_back=args.get("hours_back", 4),
        sensor_type=args.get("sensor_type"),
        limit=args.get("limit", 100),
    )


# ─────────────────────────────────────────────────────────────────────────────
# Tool 2: Query Latest Readings (Snapshot)
# ─────────────────────────────────────────────────────────────────────────────

def tool_query_latest_readings(args: Dict[str, Any]) -> dict:
    """
    Agent-callable wrapper for getting the latest sensor snapshot.

    Expected args:
        tag (str): Equipment tag
    """
    logger.info(f"[TOOL] query_latest_readings called with: {args}")
    return _query_latest(tag=args.get("tag", ""))


# ─────────────────────────────────────────────────────────────────────────────
# Tool 3: Query Equipment Metadata
# ─────────────────────────────────────────────────────────────────────────────

def tool_query_equipment_metadata(args: Dict[str, Any]) -> dict:
    """
    Agent-callable wrapper for equipment metadata lookup.

    Expected args:
        tag (str): Equipment tag
    """
    logger.info(f"[TOOL] query_equipment_metadata called with: {args}")
    return _query_metadata(tag=args.get("tag", ""))


# ─────────────────────────────────────────────────────────────────────────────
# Tool 4: Trigger Vision Analysis
# ─────────────────────────────────────────────────────────────────────────────

def tool_trigger_vision_analysis(args: Dict[str, Any]) -> dict:
    """
    Agent-callable wrapper for P&ID vision analysis.
    Routes through the Document Registry (Missing Link #2) before
    invoking the mock vision API.

    Expected args:
        equipment_tag (str): Equipment tag to analyze
    """
    tag = args.get("equipment_tag", "")
    logger.info(f"[TOOL] trigger_vision_analysis called for: {tag}")

    try:
        validated = VisionAnalysisInput(equipment_tag=tag)
    except Exception as exc:
        error_msg = f"Input validation failed: {exc}"
        logger.error(f"[TOOL] {error_msg}")
        return VisionAnalysisOutput(
            success=False,
            error=error_msg,
        ).model_dump()

    result = analyze_pid_schematic(validated.equipment_tag)

    if not result.get("success"):
        return VisionAnalysisOutput(
            success=False,
            equipment_tag=validated.equipment_tag,
            error=result.get("error", "Unknown vision analysis error"),
        ).model_dump()

    analysis = result["analysis"]

    # Convert to validated output schema
    isolation_valves = [
        IsolationValve(**v) for v in analysis.get("isolation_valves", [])
    ]
    safety_devices = [
        SafetyDevice(**d) for d in analysis.get("safety_devices", [])
    ]

    output = VisionAnalysisOutput(
        success=True,
        equipment_tag=analysis.get("equipment_tag", ""),
        equipment_type=analysis.get("equipment_type", ""),
        service=analysis.get("service", ""),
        pid_reference=analysis.get("pid_reference", ""),
        isolation_valves=isolation_valves,
        safety_devices=safety_devices,
        standby_asset=analysis.get("standby_asset"),
        loto_energy_sources=analysis.get("loto_energy_sources", []),
        location=analysis.get("location", ""),
    )

    logger.info(f"[TOOL] ✅ Vision analysis complete for {tag}")
    return output.model_dump()


# ─────────────────────────────────────────────────────────────────────────────
# Tool 5: Draft Work Order (LOTO Procedure)
# ─────────────────────────────────────────────────────────────────────────────

_work_order_counter: int = 0


def tool_draft_work_order(args: Dict[str, Any]) -> dict:
    """
    Agent-callable wrapper for generating a LOTO work order.
    Validates input, generates a work order ID, inserts into the database.

    Expected args:
        equipment_tag (str): Equipment tag
        failure_mode (str): Identified failure
        severity (str): "CRITICAL", "HIGH", "MEDIUM", "LOW"
        root_cause (str): RCA summary
        recommended_action (str): Corrective action
        loto_steps (list[dict]): LOTO steps
        permits_required (list[str], optional): Required permits
    """
    global _work_order_counter
    logger.info(f"[TOOL] draft_work_order called for: {args.get('equipment_tag')}")

    # Validate input
    try:
        loto_steps = [
            LOTOStep(**step) if isinstance(step, dict) else step
            for step in args.get("loto_steps", [])
        ]
        validated = WorkOrderInput(
            equipment_tag=args.get("equipment_tag", ""),
            failure_mode=args.get("failure_mode", ""),
            severity=args.get("severity", "HIGH"),
            root_cause=args.get("root_cause", ""),
            recommended_action=args.get("recommended_action", ""),
            loto_steps=loto_steps,
            permits_required=args.get("permits_required", []),
        )
    except Exception as exc:
        error_msg = f"Work order validation failed: {exc}"
        logger.error(f"[TOOL] {error_msg}")
        return WorkOrderOutput(
            success=False,
            error=error_msg,
        ).model_dump()

    # Generate work order ID
    _work_order_counter += 1
    wo_id = f"WO-{datetime.now().strftime('%Y%m%d')}-{_work_order_counter:03d}"

    # Build LOTO JSON
    loto_json = json.dumps({
        "steps": [step.model_dump() for step in validated.loto_steps],
        "permits_required": validated.permits_required,
        "generated_by": "AI_AGENT",
        "generation_timestamp": datetime.now().isoformat(),
    })

    # Insert into database
    sql = """
        INSERT INTO work_orders
            (work_order_id, equipment_tag, failure_mode, severity,
             root_cause, recommended_action, loto_procedure, status, requested_by)
        VALUES (?, ?, ?, ?, ?, ?, ?, 'DRAFT', 'AI_AGENT')
    """
    params = (
        wo_id,
        validated.equipment_tag,
        validated.failure_mode,
        validated.severity.value,
        validated.root_cause,
        validated.recommended_action,
        loto_json,
    )

    result = execute_query(sql, params, fetch=False)

    if not result["success"]:
        return WorkOrderOutput(
            success=False,
            error=f"DATABASE_ERROR: {result['error']}",
        ).model_dump()

    logger.info(f"[TOOL] ✅ Work Order {wo_id} drafted for {validated.equipment_tag}")
    return WorkOrderOutput(
        success=True,
        work_order_id=wo_id,
        equipment_tag=validated.equipment_tag,
        status=WorkOrderStatus.DRAFT,
        message=f"Work order {wo_id} created. Severity: {validated.severity.value}. "
                f"Status: DRAFT — awaiting engineer approval.",
    ).model_dump()


# ─────────────────────────────────────────────────────────────────────────────
# Tool Registry  (maps tool names → callables)
# ─────────────────────────────────────────────────────────────────────────────

TOOL_REGISTRY: Dict[str, callable] = {
    "query_historical_telemetry": tool_query_historical_telemetry,
    "query_latest_readings": tool_query_latest_readings,
    "query_equipment_metadata": tool_query_equipment_metadata,
    "trigger_vision_analysis": tool_trigger_vision_analysis,
    "draft_work_order": tool_draft_work_order,
}


def execute_tool(tool_name: str, args: Dict[str, Any]) -> dict:
    """
    Execute a tool by name with the given arguments.
    Returns the tool output, or an error dict if the tool is not found.
    """
    tool_fn = TOOL_REGISTRY.get(tool_name)
    if tool_fn is None:
        available = ", ".join(TOOL_REGISTRY.keys())
        error_msg = (
            f"Unknown tool: '{tool_name}'. "
            f"Available tools: [{available}]"
        )
        logger.error(f"[TOOL] {error_msg}")
        return {"success": False, "error": error_msg}

    try:
        return tool_fn(args)
    except Exception as exc:
        error_msg = f"Tool execution failed: {type(exc).__name__}: {exc}"
        logger.error(f"[TOOL] {error_msg}")
        return {"success": False, "error": error_msg}


def get_tool_schemas() -> Dict[str, dict]:
    """
    Return JSON schemas for all tools.
    These are included in the system prompt to tell the LLM
    exactly what tools are available and what arguments they accept.
    """
    from tools.schemas import (
        TelemetryQueryInput,
        VisionAnalysisInput,
        WorkOrderInput,
    )

    return {
        "query_historical_telemetry": {
            "description": "Query historical sensor telemetry data from the refinery database",
            "parameters": TelemetryQueryInput.model_json_schema(),
        },
        "query_latest_readings": {
            "description": "Get the most recent sensor reading for each sensor type on an equipment tag",
            "parameters": {
                "type": "object",
                "properties": {
                    "tag": {"type": "string", "description": "Equipment tag (e.g., 'P-1102A')"}
                },
                "required": ["tag"],
            },
        },
        "query_equipment_metadata": {
            "description": "Retrieve equipment metadata, operational limits, and P&ID references",
            "parameters": {
                "type": "object",
                "properties": {
                    "tag": {"type": "string", "description": "Equipment tag (e.g., 'P-1102A')"}
                },
                "required": ["tag"],
            },
        },
        "trigger_vision_analysis": {
            "description": "Analyze the P&ID schematic for an equipment tag using the vision model "
                          "to identify isolation valves, safety devices, and LOTO energy sources",
            "parameters": VisionAnalysisInput.model_json_schema(),
        },
        "draft_work_order": {
            "description": "Draft a Lock-Out/Tag-Out (LOTO) work order for maintenance",
            "parameters": WorkOrderInput.model_json_schema(),
        },
    }
