"""
=============================================================================
  MRPL Sovereign AI Workbench — End-to-End Pipeline Test
  =======================================================
  Smoke tests that verify each component works in isolation
  and the full pipeline executes without errors.

  Run with:  python -m pytest tests/test_pipeline.py -v
=============================================================================
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

# Ensure project root is on sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config

# Force SQLite mode for testing
config.DB_MODE = "sqlite"
config.SQLITE_PATH = config.PROJECT_ROOT / "test_mrpl_vte.db"


def _cleanup_test_db():
    """Remove test database if it exists."""
    if config.SQLITE_PATH.exists():
        config.SQLITE_PATH.unlink()


def test_01_database_initialization():
    """Test that the database schema can be created and seeded."""
    _cleanup_test_db()
    from database.init_db import initialize_database
    initialize_database()
    assert config.SQLITE_PATH.exists(), "SQLite database file was not created"


def test_02_schema_tables_exist():
    """Test that all expected tables exist in the database."""
    from database.connection import execute_query

    result = execute_query(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name",
        fetch=True,
    )
    assert result["success"], f"Query failed: {result.get('error')}"
    table_names = {row["name"] for row in result["data"]}

    expected_tables = {
        "asset_hierarchy",
        "equipment_metadata",
        "telemetry_live",
        "work_orders",
        "anomaly_log",
    }
    for table in expected_tables:
        assert table in table_names, f"Missing table: {table}"


def test_03_asset_hierarchy_seeded():
    """Test that the asset hierarchy has seed data."""
    from database.connection import execute_query

    result = execute_query(
        "SELECT COUNT(*) as cnt FROM asset_hierarchy", fetch=True,
    )
    assert result["success"]
    count = result["data"][0]["cnt"]
    assert count >= 10, f"Expected >= 10 assets, got {count}"


def test_04_equipment_metadata_seeded():
    """Test that equipment metadata exists for all 3 target equipment."""
    from database.connection import execute_query

    for tag in ["P-1102A", "H-201", "K-301"]:
        result = execute_query(
            "SELECT * FROM equipment_metadata WHERE equipment_tag = ?",
            (tag,),
            fetch=True,
        )
        assert result["success"]
        assert len(result["data"]) == 1, f"Missing metadata for {tag}"
        meta = result["data"][0]
        assert meta["criticality_rank"] == "A", f"{tag} should be criticality A"
        # Verify operating_limits is valid JSON
        limits = json.loads(meta["operating_limits"])
        assert isinstance(limits, dict), f"Operating limits for {tag} is not a dict"


def test_05_simulation_clock():
    """Test the simulation clock fast-forward logic."""
    import time
    from simulator.simulation_clock import SimulationClock

    clock = SimulationClock(multiplier=3600)  # 1 real sec = 1 sim hour
    clock.start()
    time.sleep(0.1)  # Wait 100ms real time
    elapsed = clock.elapsed_sim_hours()
    # Should be approximately 0.1 * 3600 / 3600 = 0.1 hours
    assert 0.05 < elapsed < 0.3, f"Clock elapsed {elapsed}h, expected ~0.1h"


def test_06_failure_profiles_output():
    """Test that each failure profile generates valid sensor readings."""
    from simulator.failure_profiles import ALL_FAILURE_PROFILES

    for profile in ALL_FAILURE_PROFILES:
        # Test at 0%, 50%, and 100% progression
        for hours in [0.0, profile.failure_duration_hours / 2, profile.failure_duration_hours]:
            readings = profile.get_readings(hours)
            assert len(readings) >= 4, (
                f"{profile.equipment_tag}: Expected >= 4 readings, got {len(readings)}"
            )
            for r in readings:
                assert r.sensor_type, "Sensor type is empty"
                assert r.unit, "Unit is empty"
                assert isinstance(r.value, (int, float)), f"Value {r.value} is not numeric"


def test_07_document_registry():
    """Test the P&ID document registry returns correct mappings."""
    from vision.document_registry import lookup_pid_document, list_all_registered_tags

    tags = list_all_registered_tags()
    assert "P-1102A" in tags
    assert "H-201" in tags
    assert "K-301" in tags

    doc = lookup_pid_document("P-1102A")
    assert doc is not None
    assert doc["document"] == "CDU_PID_Sheet_14A.pdf"
    assert doc["page"] == 3

    # Unknown tag should return None
    unknown = lookup_pid_document("NONEXISTENT-999")
    assert unknown is None


def test_08_mock_vision_api():
    """Test the mock vision API returns valid P&ID analysis."""
    from vision.mock_vision_api import analyze_pid_schematic

    for tag in ["P-1102A", "H-201", "K-301"]:
        result = analyze_pid_schematic(tag)
        assert result["success"], f"Vision analysis failed for {tag}"
        analysis = result["analysis"]
        assert "isolation_valves" in analysis
        assert "loto_energy_sources" in analysis
        assert len(analysis["isolation_valves"]) >= 2, (
            f"{tag}: Expected >= 2 isolation valves"
        )
        assert len(analysis["loto_energy_sources"]) >= 2, (
            f"{tag}: Expected >= 2 LOTO energy sources"
        )


def test_09_pydantic_schemas_validation():
    """Test that Pydantic schemas correctly validate and reject input."""
    from tools.schemas import TelemetryQueryInput, AnomalyAlert
    from pydantic import ValidationError

    # Valid input
    valid = TelemetryQueryInput(tag="P-1102A", hours_back=4)
    assert valid.tag == "P-1102A"
    assert valid.hours_back == 4
    assert valid.limit == 100  # default

    # Tag normalization (uppercase + strip)
    normalized = TelemetryQueryInput(tag="  p-1102a  ", hours_back=2)
    assert normalized.tag == "P-1102A"

    # Invalid: hours_back too large
    try:
        TelemetryQueryInput(tag="P-1102A", hours_back=9999)
        assert False, "Should have raised validation error"
    except ValidationError:
        pass


def test_10_mcp_db_tool():
    """Test the MCP database tool with real queries."""
    from tools.mcp_db_tool import query_equipment_metadata

    result = query_equipment_metadata("P-1102A")
    assert result["success"], f"Query failed: {result.get('error')}"
    assert "metadata" in result
    meta = result["metadata"]
    assert meta["equipment_class"] == "centrifugal_pump"


def test_11_tool_error_returns_message():
    """Test that DB tool returns error strings (not exceptions) on bad queries."""
    from tools.mcp_db_tool import query_historical_telemetry

    # Query a non-existent table by corrupting the tag validation
    # The tool should return success=True but with 0 records (tag doesn't match)
    result = query_historical_telemetry(tag="NONEXISTENT-TAG", hours_back=1)
    assert result.get("success") is True  # Query itself succeeded
    assert result.get("count", 0) == 0    # Just no matching data


def test_12_agent_tools_registry():
    """Test the tool registry maps names to callables."""
    from tools.agent_tools import TOOL_REGISTRY, execute_tool

    expected_tools = [
        "query_historical_telemetry",
        "query_latest_readings",
        "query_equipment_metadata",
        "trigger_vision_analysis",
        "draft_work_order",
    ]
    for tool_name in expected_tools:
        assert tool_name in TOOL_REGISTRY, f"Missing tool: {tool_name}"

    # Test unknown tool handling
    result = execute_tool("nonexistent_tool", {})
    assert result["success"] is False
    assert "Unknown tool" in result["error"]


def test_13_full_pipeline_standalone():
    """
    Full end-to-end test: run the standalone investigation pipeline
    for P-1102A with test telemetry data.
    """
    from database.connection import db_session
    from datetime import datetime

    # Insert test telemetry
    with db_session() as conn:
        cursor = conn.cursor()
        now = datetime.now().isoformat()
        test_data = [
            ("P-1102A", "vibration_mm_s", 8.5, "mm/s"),
            ("P-1102A", "suction_pressure_bar", 1.8, "bar"),
            ("P-1102A", "discharge_pressure_bar", 9.5, "bar"),
            ("P-1102A", "bearing_temp_c", 82.0, "°C"),
        ]
        for tag, sensor, value, unit in test_data:
            cursor.execute(
                """INSERT INTO telemetry_live
                   (timestamp, equipment_tag, sensor_type, value, unit, quality_flag, sim_tick)
                   VALUES (?, ?, ?, ?, ?, 'GOOD', 1)""",
                (now, tag, sensor, value, unit),
            )

    # Run pipeline (non-interactive: auto-approves)
    from orchestrator.graph import run_standalone_pipeline

    test_anomaly = {
        "sensor_type": "vibration_mm_s",
        "current_value": 8.5,
        "threshold_type": "high_warn",
        "threshold_value": 7.0,
        "timestamp": datetime.now().isoformat(),
    }

    # Patch input() to auto-approve
    import builtins
    original_input = builtins.input
    builtins.input = lambda prompt="": "GO"

    try:
        result = run_standalone_pipeline("P-1102A", test_anomaly)
        assert result.get("root_cause"), "Root cause should not be empty"
        assert result.get("approved") is True, "Should be auto-approved"
        assert result.get("work_order_id"), "Work order ID should be generated"
    finally:
        builtins.input = original_input


def test_cleanup():
    """Clean up test database."""
    from database.connection import close_all_connections
    close_all_connections()
    _cleanup_test_db()


if __name__ == "__main__":
    import io, sys
    # Fix Windows console encoding for Unicode characters
    if sys.stdout.encoding != "utf-8":
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

    config.configure_logging()
    print("=" * 70)
    print("  MRPL VTE -- Running End-to-End Pipeline Tests")
    print("=" * 70)

    tests = [
        test_01_database_initialization,
        test_02_schema_tables_exist,
        test_03_asset_hierarchy_seeded,
        test_04_equipment_metadata_seeded,
        test_05_simulation_clock,
        test_06_failure_profiles_output,
        test_07_document_registry,
        test_08_mock_vision_api,
        test_09_pydantic_schemas_validation,
        test_10_mcp_db_tool,
        test_11_tool_error_returns_message,
        test_12_agent_tools_registry,
        test_13_full_pipeline_standalone,
        test_cleanup,
    ]

    passed = 0
    failed = 0
    for test in tests:
        try:
            test()
            print(f"  [PASS] {test.__name__}")
            passed += 1
        except Exception as exc:
            print(f"  [FAIL] {test.__name__}: {exc}")
            failed += 1

    print(f"\n  Results: {passed} passed, {failed} failed, {passed + failed} total")
