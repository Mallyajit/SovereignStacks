"""
=============================================================================
  MRPL Sovereign AI Workbench — Agent State Definition
  =====================================================
  Strictly typed LangGraph AgentState using TypedDict with Annotated
  fields.  This is the single source of truth for all data flowing
  through the graph.
=============================================================================
"""

from __future__ import annotations

from typing import Annotated, Any, Dict, List, Optional, TypedDict


def _merge_dict(existing: dict, new: dict) -> dict:
    """Reducer that merges new dict into existing dict."""
    merged = existing.copy()
    merged.update(new)
    return merged


def _append_list(existing: list, new: list) -> list:
    """Reducer that appends new items to existing list."""
    return existing + new


class AgentState(TypedDict, total=False):
    """
    The complete state object passed between all LangGraph nodes.

    Fields use Annotated types with reducers so that node outputs
    are merged correctly (rather than overwritten) during state updates.
    """

    # ── Anomaly Context (set by Ingest_Anomaly node) ──
    equipment_tag: str
    anomaly_data: Dict[str, Any]

    # ── Messages (LLM conversation history) ──
    messages: Annotated[List[Dict[str, str]], _append_list]

    # ── Tool Results (populated by tool-calling nodes) ──
    telemetry_history: List[Dict[str, Any]]
    latest_readings: Dict[str, Any]
    equipment_metadata: Dict[str, Any]
    vision_analysis: Dict[str, Any]

    # ── Analysis Results ──
    root_cause: str
    recommended_action: str
    severity: str

    # ── Work Order ──
    work_order: Dict[str, Any]
    work_order_id: str

    # ── Control Flow ──
    current_step: str           # Tracks which workflow step we're on
    error_count: int            # Number of consecutive tool errors (for retry logic)
    last_error: str             # Last error message (for LLM self-correction)
    approved: bool              # Human approval flag
    rejection_reason: str       # Reason if rejected

    # ── Final Output ──
    final_report: str


def initial_state(
    equipment_tag: str,
    anomaly_data: Dict[str, Any],
) -> AgentState:
    """
    Create a fresh AgentState with the anomaly that triggered the workflow.

    Args:
        equipment_tag: The equipment tag that has the anomaly.
        anomaly_data:  Dict with alert details (sensor, value, threshold, etc.)

    Returns:
        Initialized AgentState ready for the first graph node.
    """
    return AgentState(
        equipment_tag=equipment_tag,
        anomaly_data=anomaly_data,
        messages=[],
        telemetry_history=[],
        latest_readings={},
        equipment_metadata={},
        vision_analysis={},
        root_cause="",
        recommended_action="",
        severity="",
        work_order={},
        work_order_id="",
        current_step="ingest_anomaly",
        error_count=0,
        last_error="",
        approved=False,
        rejection_reason="",
        final_report="",
    )
