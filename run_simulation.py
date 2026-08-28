"""
=============================================================================
  MRPL Sovereign AI Workbench — Unified Simulation Launcher
  ===========================================================
  Single-command entry point that runs the ENTIRE Virtual Test Environment:

    1. Initializes the SQLite database (schema + seed data)
    2. Starts the virtual plant telemetry simulator (async background)
    3. Starts the alert engine monitoring loop
    4. When an anomaly is detected → triggers the LangGraph investigation
    5. Pauses at human approval → waits for console input
    6. Generates LOTO work order and final report

  Usage:
    python run_simulation.py                    # Full auto (first anomaly triggers investigation)
    python run_simulation.py --tag P-1102A      # Investigate specific equipment
    python run_simulation.py --sim-only         # Only run simulator (no agent)
    python run_simulation.py --agent-only       # Skip simulator, test agent directly
=============================================================================
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

# Ensure project root is on sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent))

import config
from database.init_db import initialize_database
from database.connection import close_all_connections

logger = logging.getLogger("MRPL.LAUNCHER")


def _print_banner() -> None:
    """Print the startup banner."""
    banner = """
\033[96m\033[1m
╔══════════════════════════════════════════════════════════════════════════╗
║                                                                          ║
║    ███╗   ███╗██████╗ ██████╗ ██╗         █████╗ ██╗                     ║
║    ████╗ ████║██╔══██╗██╔══██╗██║        ██╔══██╗██║                     ║
║    ██╔████╔██║██████╔╝██████╔╝██║        ███████║██║                     ║
║    ██║╚██╔╝██║██╔══██╗██╔═══╝ ██║        ██╔══██║██║                     ║
║    ██║ ╚═╝ ██║██║  ██║██║     ███████╗   ██║  ██║██║                     ║
║    ╚═╝     ╚═╝╚═╝  ╚═╝╚═╝     ╚══════╝   ╚═╝  ╚═╝╚═╝                     ║
║                                                                          ║
║    Sovereign On-Premise AI Workbench — Virtual Test Environment          ║
║    Smart India Hackathon 2026                                            ║
║                                                                          ║
╚══════════════════════════════════════════════════════════════════════════╝
\033[0m"""
    print(banner)


def _print_config_summary() -> None:
    """Print the active configuration."""
    print(f"\033[2m{'─' * 70}")
    print(f"  Configuration:")
    print(f"    Database Mode:       {config.DB_MODE.upper()}")
    if config.DB_MODE == "sqlite":
        print(f"    SQLite Path:         {config.SQLITE_PATH}")
    print(f"    Clock Multiplier:    {config.SIM_CLOCK_MULTIPLIER}x "
          f"(1 real sec = {config.SIM_CLOCK_MULTIPLIER / 60:.0f} sim min)")
    print(f"    Tick Interval:       {config.SIM_TICK_INTERVAL}s")
    print(f"    Alert Poll Interval: {config.ALERT_POLL_INTERVAL}s")
    print(f"    Max Tool Retries:    {config.MAX_TOOL_RETRIES}")
    print(f"{'─' * 70}\033[0m\n")


# ─────────────────────────────────────────────────────────────────────────────
# Mode 1: Full Simulation (Simulator + Alert Engine + Agent)
# ─────────────────────────────────────────────────────────────────────────────

def run_full_simulation() -> None:
    """
    Run the complete VTE pipeline:
    1. Start simulator in background thread
    2. Start alert engine in main thread
    3. On anomaly detection → run investigation pipeline
    """
    from simulator.virtual_plant import run_simulation as run_plant
    from simulator.simulation_clock import SimulationClock
    from alert_engine import AlertEngine
    from orchestrator.graph import investigate_anomaly
    from tools.schemas import AnomalyAlert

    # Initialize DB
    initialize_database()

    # Create shared simulation clock
    clock = SimulationClock(multiplier=config.SIM_CLOCK_MULTIPLIER)

    # Start virtual plant in background thread
    def _run_plant_thread():
        asyncio.run(run_plant(clock=clock))

    plant_thread = threading.Thread(target=_run_plant_thread, daemon=True)
    plant_thread.start()
    logger.info("[LAUNCHER] Virtual plant started in background thread")

    # Wait a few seconds for telemetry to accumulate
    print("\n\033[93m  Waiting 5 seconds for telemetry to accumulate...\033[0m\n")
    time.sleep(5)

    # Start alert engine
    detected_alert: list = []

    def on_anomaly_detected(alert: AnomalyAlert):
        detected_alert.append(alert)

    alert_engine = AlertEngine(on_anomaly=on_anomaly_detected)
    first_alert = alert_engine.run_polling_loop(max_scans=100)

    if first_alert:
        logger.info(f"[LAUNCHER] Anomaly detected! Triggering investigation for {first_alert.equipment_tag}")

        # Run the agent investigation
        result = investigate_anomaly(
            equipment_tag=first_alert.equipment_tag,
            anomaly_data=first_alert.model_dump(),
            use_langgraph=False,  # Use standalone mode for reliability
        )

        print(f"\n\033[92m\033[1m{'═' * 70}")
        print(f"  SIMULATION COMPLETE")
        print(f"  Equipment:    {first_alert.equipment_tag}")
        print(f"  Work Order:   {result.get('work_order_id', 'N/A')}")
        print(f"  Approved:     {result.get('approved', False)}")
        print(f"{'═' * 70}\033[0m\n")
    else:
        print("\n\033[93m  No anomalies detected within scan limit.\033[0m")


# ─────────────────────────────────────────────────────────────────────────────
# Mode 2: Simulator Only
# ─────────────────────────────────────────────────────────────────────────────

def run_simulator_only() -> None:
    """Run only the virtual plant telemetry simulator."""
    from simulator.virtual_plant import main as plant_main
    plant_main()


# ─────────────────────────────────────────────────────────────────────────────
# Mode 3: Agent Only (Direct Test)
# ─────────────────────────────────────────────────────────────────────────────

def run_agent_only(equipment_tag: str = "P-1102A") -> None:
    """
    Run the agent investigation directly without the simulator.
    Inserts some test telemetry data first, then triggers the pipeline.
    """
    from orchestrator.graph import investigate_anomaly
    from database.connection import db_session

    initialize_database()

    # Insert some test telemetry
    logger.info(f"[LAUNCHER] Inserting test telemetry for {equipment_tag}...")
    test_readings = {
        "P-1102A": [
            ("vibration_mm_s", 8.5, "mm/s"),
            ("suction_pressure_bar", 1.8, "bar"),
            ("discharge_pressure_bar", 9.5, "bar"),
            ("bearing_temp_c", 82.0, "°C"),
            ("motor_current_a", 118.0, "A"),
            ("flow_rate_m3h", 42.0, "m³/h"),
        ],
        "H-201": [
            ("tube_skin_temp_c", 635.0, "°C"),
            ("flue_gas_o2_pct", 2.3, "%"),
            ("firebox_pressure_mbar", -1.2, "mbar"),
            ("fuel_gas_flow_nm3h", 870.0, "Nm³/h"),
            ("stack_temp_c", 365.0, "°C"),
        ],
        "K-301": [
            ("acoustic_emission_db", 118.0, "dB"),
            ("discharge_pressure_bar", 23.5, "bar"),
            ("suction_pressure_bar", 5.5, "bar"),
            ("cylinder_temp_c", 148.0, "°C"),
            ("lube_oil_pressure_bar", 1.6, "bar"),
            ("vibration_mm_s", 7.2, "mm/s"),
        ],
    }

    readings = test_readings.get(equipment_tag, test_readings["P-1102A"])

    with db_session() as conn:
        cursor = conn.cursor()
        now = datetime.now().isoformat()
        for sensor_type, value, unit in readings:
            cursor.execute(
                """INSERT INTO telemetry_live
                   (timestamp, equipment_tag, sensor_type, value, unit, quality_flag, sim_tick)
                   VALUES (?, ?, ?, ?, ?, 'GOOD', 1)""",
                (now, equipment_tag, sensor_type, value, unit),
            )

    logger.info(f"[LAUNCHER] Inserted {len(readings)} test readings")

    # Determine anomaly data from thresholds
    thresholds = config.THRESHOLDS.get(equipment_tag, {})
    first_sensor = readings[0]
    anomaly_data = {
        "sensor_type": first_sensor[0],
        "current_value": first_sensor[1],
        "threshold_type": "high_warn",
        "threshold_value": 7.0,
        "timestamp": datetime.now().isoformat(),
    }

    # Run investigation
    result = investigate_anomaly(
        equipment_tag=equipment_tag,
        anomaly_data=anomaly_data,
        use_langgraph=False,
    )

    print(f"\n\033[92m\033[1m{'═' * 70}")
    print(f"  AGENT-ONLY TEST COMPLETE")
    print(f"  Equipment:    {equipment_tag}")
    print(f"  Work Order:   {result.get('work_order_id', 'N/A')}")
    print(f"  Approved:     {result.get('approved', False)}")
    print(f"{'═' * 70}\033[0m\n")


# ─────────────────────────────────────────────────────────────────────────────
# CLI Entry Point
# ─────────────────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(
        description="MRPL Sovereign AI Workbench — Virtual Test Environment Launcher",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python run_simulation.py                    Full simulation (auto-detect anomaly)
  python run_simulation.py --sim-only         Only run the telemetry simulator
  python run_simulation.py --agent-only       Test agent directly (no simulator)
  python run_simulation.py --tag H-201        Investigate specific equipment
  python run_simulation.py --tag K-301        Investigate compressor K-301
        """,
    )
    parser.add_argument(
        "--sim-only", action="store_true",
        help="Only run the virtual plant simulator (no agent)",
    )
    parser.add_argument(
        "--agent-only", action="store_true",
        help="Test the agent directly without the simulator",
    )
    parser.add_argument(
        "--tag", type=str, default="P-1102A",
        help="Equipment tag to investigate (default: P-1102A)",
    )
    args = parser.parse_args()

    config.configure_logging()
    _print_banner()
    _print_config_summary()

    try:
        if args.sim_only:
            run_simulator_only()
        elif args.agent_only:
            run_agent_only(equipment_tag=args.tag)
        else:
            run_full_simulation()
    except KeyboardInterrupt:
        print("\n\033[93m  Received SIGINT. Shutting down gracefully...\033[0m")
    finally:
        close_all_connections()
        logger.info("[LAUNCHER] All connections closed. Goodbye.")


if __name__ == "__main__":
    main()
