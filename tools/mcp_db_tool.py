"""
=============================================================================
  MRPL Sovereign AI Workbench — MCP Database Tool
  =================================================
  Missing Link #4 Fix: Error-resilient database querying tool.

  This tool is compatible with the Model Context Protocol (MCP) and
  LangChain tool-calling conventions.  When the database returns an
  error (bad SQL, missing table, etc.), the raw error string is passed
  back to the LLM so it can self-correct its query.
=============================================================================
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Optional

# Ensure project root is on sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from database.connection import execute_query
from tools.schemas import (
    TelemetryQueryInput,
    TelemetryQueryOutput,
    TelemetryRecord,
)

logger = logging.getLogger("MRPL.MCP.DB")


# ─────────────────────────────────────────────────────────────────────────────
# MCP Tool: query_historical_telemetry
# ─────────────────────────────────────────────────────────────────────────────

def query_historical_telemetry(
    tag: str,
    hours_back: int,
    sensor_type: Optional[str] = None,
    limit: int = 100,
) -> dict:
    """
    Query historical telemetry data from the database.

    This function is designed to be called by the LangGraph agent via
    tool-calling.  It accepts natural-language-friendly parameters,
    builds a safe parameterized SQL query, and returns structured output.

    CRITICAL: On database error, the raw error string is returned in
    query_status so the LLM agent can diagnose and self-correct.

    Args:
        tag:         Equipment tag (e.g., "P-1102A")
        hours_back:  Number of simulated hours of history to retrieve
        sensor_type: Optional sensor filter (e.g., "vibration_mm_s")
        limit:       Max records to return (default 100)

    Returns:
        dict matching TelemetryQueryOutput schema
    """
    # Step 1: Validate input using Pydantic
    try:
        validated_input = TelemetryQueryInput(
            tag=tag,
            hours_back=hours_back,
            sensor_type=sensor_type,
            limit=limit,
        )
    except Exception as exc:
        error_msg = f"Input validation failed: {exc}"
        logger.error(f"[MCP-DB] {error_msg}")
        return TelemetryQueryOutput(
            success=False,
            query_status=error_msg,
        ).model_dump()

    logger.info(
        f"[MCP-DB] Querying telemetry: tag={validated_input.tag}, "
        f"hours_back={validated_input.hours_back}, "
        f"sensor_type={validated_input.sensor_type or 'ALL'}"
    )

    # Step 2: Build parameterized SQL query
    sql = """
        SELECT timestamp, equipment_tag, sensor_type, value, unit, quality_flag
        FROM telemetry_live
        WHERE equipment_tag = ?
          AND timestamp >= datetime('now', ?)
    """
    params = [
        validated_input.tag,
        f"-{validated_input.hours_back} hours",
    ]

    if validated_input.sensor_type:
        sql += "  AND sensor_type = ?\n"
        params.append(validated_input.sensor_type)

    sql += "ORDER BY timestamp DESC\nLIMIT ?"
    params.append(validated_input.limit)

    # Step 3: Execute with error capture
    result = execute_query(sql, tuple(params), fetch=True)

    # Step 4: Format output
    if not result["success"]:
        # Missing Link #4: Return raw DB error to LLM for self-correction
        logger.warning(f"[MCP-DB] Query failed. Returning error to agent: {result['error']}")
        return TelemetryQueryOutput(
            success=False,
            query_status=f"DATABASE_ERROR: {result['error']}",
            sql_executed=result.get("sql", ""),
        ).model_dump()

    # Convert rows to TelemetryRecord objects
    records = [
        TelemetryRecord(
            timestamp=str(row.get("timestamp", "")),
            equipment_tag=str(row.get("equipment_tag", "")),
            sensor_type=str(row.get("sensor_type", "")),
            value=float(row.get("value", 0.0)),
            unit=str(row.get("unit", "")),
            quality_flag=str(row.get("quality_flag", "GOOD")),
        ).model_dump()
        for row in result["data"]
    ]

    logger.info(f"[MCP-DB] ✅ Query returned {len(records)} records for {validated_input.tag}")

    return TelemetryQueryOutput(
        success=True,
        records=records,
        count=len(records),
        query_status="OK",
        sql_executed=result.get("sql", ""),
    ).model_dump()


# ─────────────────────────────────────────────────────────────────────────────
# MCP Tool: query_latest_readings
# ─────────────────────────────────────────────────────────────────────────────

def query_latest_readings(tag: str) -> dict:
    """
    Get the most recent reading for each sensor type on an equipment tag.
    Useful for the agent to get a quick snapshot of current equipment state.

    Args:
        tag: Equipment tag (e.g., "P-1102A")

    Returns:
        dict with latest readings keyed by sensor_type
    """
    tag = tag.strip().upper()
    logger.info(f"[MCP-DB] Fetching latest readings for {tag}")

    sql = """
        SELECT sensor_type, value, unit, timestamp, quality_flag
        FROM telemetry_live
        WHERE equipment_tag = ?
          AND id IN (
              SELECT MAX(id)
              FROM telemetry_live
              WHERE equipment_tag = ?
              GROUP BY sensor_type
          )
        ORDER BY sensor_type
    """

    result = execute_query(sql, (tag, tag), fetch=True)

    if not result["success"]:
        return {
            "success": False,
            "error": f"DATABASE_ERROR: {result['error']}",
            "tag": tag,
        }

    readings = {
        row["sensor_type"]: {
            "value": row["value"],
            "unit": row["unit"],
            "timestamp": row["timestamp"],
            "quality_flag": row["quality_flag"],
        }
        for row in result["data"]
    }

    logger.info(f"[MCP-DB] ✅ Got {len(readings)} latest sensor readings for {tag}")
    return {
        "success": True,
        "tag": tag,
        "readings": readings,
        "sensor_count": len(readings),
    }


# ─────────────────────────────────────────────────────────────────────────────
# MCP Tool: query_equipment_metadata
# ─────────────────────────────────────────────────────────────────────────────

def query_equipment_metadata(tag: str) -> dict:
    """
    Retrieve equipment metadata and operational limits from the database.

    Args:
        tag: Equipment tag (e.g., "P-1102A")

    Returns:
        dict with equipment class, criticality, operating limits, and P&ID reference
    """
    tag = tag.strip().upper()
    logger.info(f"[MCP-DB] Fetching equipment metadata for {tag}")

    sql = """
        SELECT em.equipment_tag, em.equipment_class, em.criticality_rank,
               em.operating_limits, em.mtbf_hours, em.mttr_hours,
               em.pid_document, em.pid_page,
               ah.name, ah.description, ah.manufacturer, ah.model_number
        FROM equipment_metadata em
        JOIN asset_hierarchy ah ON ah.id = em.equipment_id
        WHERE em.equipment_tag = ?
    """

    result = execute_query(sql, (tag,), fetch=True)

    if not result["success"]:
        return {
            "success": False,
            "error": f"DATABASE_ERROR: {result['error']}",
            "tag": tag,
        }

    if not result["data"]:
        return {
            "success": False,
            "error": f"No metadata found for equipment tag: {tag}",
            "tag": tag,
        }

    row = result["data"][0]
    logger.info(f"[MCP-DB] ✅ Found metadata for {tag}: class={row.get('equipment_class')}")
    return {
        "success": True,
        "metadata": row,
    }
