"""
=============================================================================
  MRPL Sovereign AI Workbench — LangGraph State Machine (graph.py)
  =================================================================
  The complete ReAct workflow orchestrator.

  This is the brain of the system — it assembles all nodes into a
  directed graph with conditional edges, self-correction loops,
  and human-in-the-loop interrupts.

  Graph Flow:
    START → ingest_anomaly → query_telemetry ─┬─→ analyze_pid
                                               │      ↓
                               handle_error ←──┘  root_cause_analysis
                                (retry ≤ 3)           ↓
                                                 request_approval
                                                   ↓         ↓
                                            (Approved)  (Rejected)
                                                   ↓         ↓
                                          generate_work_order │
                                                   ↓         │
                                          format_final_report ←┘
                                                   ↓
                                                  END
=============================================================================
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Any, Dict, Literal

# Ensure project root is on sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config
from orchestrator.state import AgentState, initial_state
from orchestrator.nodes import (
    ingest_anomaly,
    query_telemetry,
    analyze_pid,
    root_cause_analysis,
    request_approval,
    generate_work_order,
    handle_tool_error,
    format_final_report,
)

logger = logging.getLogger("MRPL.GRAPH")


# ─────────────────────────────────────────────────────────────────────────────
# Conditional Edge Routing Functions
# ─────────────────────────────────────────────────────────────────────────────

def route_after_telemetry(state: AgentState) -> str:
    """Route after query_telemetry: either analyze_pid or handle_error."""
    step = state.get("current_step", "")
    if step == "handle_tool_error":
        return "handle_tool_error"
    return "analyze_pid"


def route_after_error(state: AgentState) -> str:
    """Route after error handler: retry or escalate."""
    step = state.get("current_step", "")
    if step == "format_final_report":
        return "format_final_report"  # Max retries exceeded
    return "query_telemetry"  # Retry


def route_after_approval(state: AgentState) -> str:
    """Route after human approval: generate work order or skip to report."""
    if state.get("approved", False):
        return "generate_work_order"
    return "format_final_report"


# ─────────────────────────────────────────────────────────────────────────────
# Graph Builder
# ─────────────────────────────────────────────────────────────────────────────

def build_graph():
    """
    Build and compile the LangGraph StateGraph.

    Returns a compiled graph with an InMemorySaver checkpointer
    for state persistence and interrupt/resume capability.

    The graph implements:
        - Linear workflow:  ingest → query → vision → RCA → approval → LOTO
        - Self-correction:  query_telemetry errors → handle_error → retry
        - Human-in-loop:    request_approval pauses for engineer input
        - Error budget:     Max 3 retries before escalation
    """
    try:
        from langgraph.graph import StateGraph, START, END
        from langgraph.checkpoint.memory import MemorySaver

        logger.info("[GRAPH] Building LangGraph state machine with LangGraph library...")

        builder = StateGraph(AgentState)

        # ── Add Nodes ──
        builder.add_node("ingest_anomaly", ingest_anomaly)
        builder.add_node("query_telemetry", query_telemetry)
        builder.add_node("analyze_pid", analyze_pid)
        builder.add_node("root_cause_analysis", root_cause_analysis)
        builder.add_node("request_approval", request_approval)
        builder.add_node("generate_work_order", generate_work_order)
        builder.add_node("handle_tool_error", handle_tool_error)
        builder.add_node("format_final_report", format_final_report)

        # ── Add Edges ──
        builder.add_edge(START, "ingest_anomaly")
        builder.add_edge("ingest_anomaly", "query_telemetry")

        # Conditional: after telemetry query → success (analyze_pid) or error
        builder.add_conditional_edges(
            "query_telemetry",
            route_after_telemetry,
            {
                "analyze_pid": "analyze_pid",
                "handle_tool_error": "handle_tool_error",
            },
        )

        # Conditional: after error handler → retry or escalate
        builder.add_conditional_edges(
            "handle_tool_error",
            route_after_error,
            {
                "query_telemetry": "query_telemetry",
                "format_final_report": "format_final_report",
            },
        )

        builder.add_edge("analyze_pid", "root_cause_analysis")
        builder.add_edge("root_cause_analysis", "request_approval")

        # Conditional: after approval → generate LOTO or reject
        builder.add_conditional_edges(
            "request_approval",
            route_after_approval,
            {
                "generate_work_order": "generate_work_order",
                "format_final_report": "format_final_report",
            },
        )

        builder.add_edge("generate_work_order", "format_final_report")
        builder.add_edge("format_final_report", END)

        # ── Compile with Checkpointer ──
        memory = MemorySaver()
        graph = builder.compile(
            checkpointer=memory,
            interrupt_before=["request_approval"],  # HITL interrupt point
        )

        logger.info("[GRAPH] ✅ LangGraph compiled successfully (with LangGraph library)")
        return graph, memory

    except ImportError:
        logger.warning("[GRAPH] LangGraph library not installed. Using standalone execution mode.")
        return None, None


# ─────────────────────────────────────────────────────────────────────────────
# Standalone Execution Engine (no LangGraph dependency)
# ─────────────────────────────────────────────────────────────────────────────

def run_standalone_pipeline(
    equipment_tag: str,
    anomaly_data: Dict[str, Any],
) -> AgentState:
    """
    Execute the full investigation pipeline without the LangGraph library.

    This is the fallback execution mode that runs the same nodes in
    sequence, with the same self-correction and HITL logic, but
    without the LangGraph state machine infrastructure.

    Useful for:
        - Environments where langgraph is not installed
        - Testing individual node logic
        - Debugging the pipeline step-by-step
    """
    logger.info(f"[GRAPH] Starting standalone pipeline for {equipment_tag}")

    state = initial_state(equipment_tag, anomaly_data)

    # Node execution order
    pipeline = [
        ("ingest_anomaly", ingest_anomaly),
        ("query_telemetry", query_telemetry),
        ("analyze_pid", analyze_pid),
        ("root_cause_analysis", root_cause_analysis),
        ("request_approval", request_approval),
    ]

    # Execute pipeline with error handling
    for node_name, node_fn in pipeline:
        logger.info(f"[GRAPH] Executing node: {node_name}")
        try:
            updates = node_fn(state)
            state.update(updates)

            # Check for self-correction loop
            if state.get("current_step") == "handle_tool_error":
                for retry in range(config.MAX_TOOL_RETRIES):
                    error_updates = handle_tool_error(state)
                    state.update(error_updates)
                    if state.get("current_step") != "query_telemetry":
                        break
                    retry_updates = query_telemetry(state)
                    state.update(retry_updates)
                    if state.get("current_step") != "handle_tool_error":
                        break

        except Exception as exc:
            logger.error(f"[GRAPH] Node {node_name} raised exception: {exc}")
            state["last_error"] = str(exc)
            state["error_count"] = state.get("error_count", 0) + 1

    # Conditional: generate work order if approved
    if state.get("approved", False):
        updates = generate_work_order(state)
        state.update(updates)

    # Final report
    updates = format_final_report(state)
    state.update(updates)

    logger.info(f"[GRAPH] ✅ Pipeline complete for {equipment_tag}")
    return state


# ─────────────────────────────────────────────────────────────────────────────
# LangGraph Execution (with library)
# ─────────────────────────────────────────────────────────────────────────────

def run_langgraph_pipeline(
    equipment_tag: str,
    anomaly_data: Dict[str, Any],
    thread_id: str = "mrpl-investigation-001",
) -> AgentState:
    """
    Execute the investigation using the compiled LangGraph state machine.

    This uses proper LangGraph streaming with checkpointing and
    interrupt_before for human-in-the-loop approval.
    """
    graph, memory = build_graph()

    if graph is None:
        logger.info("[GRAPH] Falling back to standalone pipeline")
        return run_standalone_pipeline(equipment_tag, anomaly_data)

    state = initial_state(equipment_tag, anomaly_data)
    run_config = {
        "configurable": {"thread_id": thread_id},
        "recursion_limit": config.RECURSION_LIMIT,
    }

    logger.info(f"[GRAPH] Starting LangGraph pipeline for {equipment_tag}")

    # Phase 1: Run until interrupt (before request_approval)
    final_state = None
    for event in graph.stream(state, run_config):
        logger.debug(f"[GRAPH] Event: {event}")
        # Capture the last state
        for node_name, node_output in event.items():
            if isinstance(node_output, dict):
                final_state = node_output

    # Check if we're at the interrupt point
    graph_state = graph.get_state(run_config)
    if graph_state.next:
        logger.info(f"[GRAPH] Interrupted at: {graph_state.next}")
        # The request_approval node handles the console prompt internally
        # Resume the graph
        for event in graph.stream(None, run_config):
            logger.debug(f"[GRAPH] Resumed event: {event}")
            for node_name, node_output in event.items():
                if isinstance(node_output, dict):
                    final_state = node_output

    logger.info(f"[GRAPH] ✅ LangGraph pipeline complete for {equipment_tag}")
    return final_state or state


# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

def investigate_anomaly(
    equipment_tag: str,
    anomaly_data: Dict[str, Any],
    use_langgraph: bool = True,
) -> AgentState:
    """
    Main entry point: investigate an equipment anomaly.

    Args:
        equipment_tag:  The equipment tag with the anomaly.
        anomaly_data:   Dict with sensor_type, current_value, threshold info.
        use_langgraph:  If True, try LangGraph; fallback to standalone.

    Returns:
        Final AgentState with all investigation results.
    """
    if use_langgraph:
        return run_langgraph_pipeline(equipment_tag, anomaly_data)
    else:
        return run_standalone_pipeline(equipment_tag, anomaly_data)


# ─────────────────────────────────────────────────────────────────────────────
# Standalone Test
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    config.configure_logging()

    # Initialize database
    from database.init_db import initialize_database
    initialize_database()

    # Run a test investigation for P-1102A
    test_anomaly = {
        "sensor_type": "vibration_mm_s",
        "current_value": 8.5,
        "threshold_type": "high_warn",
        "threshold_value": 7.0,
        "timestamp": "2026-08-28T14:30:00",
    }

    print("\n" + "=" * 70)
    print("  MRPL AI WORKBENCH — Test Investigation: P-1102A Cavitation")
    print("=" * 70)

    result = investigate_anomaly("P-1102A", test_anomaly, use_langgraph=False)

    print("\n" + "=" * 70)
    print("  INVESTIGATION COMPLETE")
    print(f"  Work Order: {result.get('work_order_id', 'N/A')}")
    print(f"  Approved:   {result.get('approved', False)}")
    print("=" * 70)
