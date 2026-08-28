"""
=============================================================================
  MRPL Sovereign AI Workbench — Virtual Plant Telemetry Simulator
  ================================================================
  Async daemon that mocks ESP32 sensors for three equipment items.

  Uses the SimulationClock to fast-forward time so multi-hour industrial
  failures (cavitation, tube coking, valve chatter) complete in under
  a minute of real time.

  Telemetry is written to the `telemetry_live` table on every tick.
=============================================================================
"""

from __future__ import annotations

import asyncio
import logging
import signal
import sys
from pathlib import Path
from datetime import datetime
from typing import List, Optional

# Ensure project root is on sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config
from simulator.simulation_clock import SimulationClock
from simulator.failure_profiles import (
    ALL_FAILURE_PROFILES,
    FailureProfile,
    SensorReading,
)
from database.connection import get_connection, db_session

logger = logging.getLogger("MRPL.SIMULATOR")


# ─────────────────────────────────────────────────────────────────────────────
# ANSI Color Codes for Console Output
# ─────────────────────────────────────────────────────────────────────────────
class _C:
    """Terminal color codes for industrial-style DCS console output."""
    RESET  = "\033[0m"
    GREEN  = "\033[92m"
    YELLOW = "\033[93m"
    RED    = "\033[91m"
    CYAN   = "\033[96m"
    DIM    = "\033[2m"
    BOLD   = "\033[1m"


def _severity_indicator(tag: str, sensor_type: str, value: float) -> str:
    """Return a colored severity indicator based on alarm thresholds."""
    thresholds = config.THRESHOLDS.get(tag, {}).get(sensor_type)
    if not thresholds:
        return f"{_C.GREEN}● NORMAL{_C.RESET}"

    if "high_alarm" in thresholds and value >= thresholds["high_alarm"]:
        return f"{_C.RED}▲▲ HH-ALARM{_C.RESET}"
    if "high_warn" in thresholds and value >= thresholds["high_warn"]:
        return f"{_C.YELLOW}▲ H-WARN{_C.RESET}"
    if "low_alarm" in thresholds and value <= thresholds["low_alarm"]:
        return f"{_C.RED}▼▼ LL-ALARM{_C.RESET}"
    if "low_warn" in thresholds and value <= thresholds["low_warn"]:
        return f"{_C.YELLOW}▼ L-WARN{_C.RESET}"

    return f"{_C.GREEN}● NORMAL{_C.RESET}"


# ─────────────────────────────────────────────────────────────────────────────
# Telemetry Writer
# ─────────────────────────────────────────────────────────────────────────────

def _write_readings_to_db(
    readings: List[SensorReading],
    equipment_tag: str,
    sim_time: datetime,
    tick: int,
) -> None:
    """Insert a batch of sensor readings into telemetry_live."""
    try:
        with db_session() as conn:
            cursor = conn.cursor()
            for r in readings:
                cursor.execute(
                    """INSERT INTO telemetry_live
                       (timestamp, equipment_tag, sensor_type, value, unit, quality_flag, sim_tick)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (
                        sim_time.isoformat(),
                        equipment_tag,
                        r.sensor_type,
                        r.value,
                        r.unit,
                        r.quality_flag,
                        tick,
                    ),
                )
    except Exception as exc:
        logger.error(f"[SIMULATOR] DB write failed for {equipment_tag}: {exc}")


# ─────────────────────────────────────────────────────────────────────────────
# Console Printer
# ─────────────────────────────────────────────────────────────────────────────

def _print_readings(
    readings: List[SensorReading],
    equipment_tag: str,
    sim_time_str: str,
    profile: FailureProfile,
    elapsed_h: float,
) -> None:
    """Print a formatted DCS-style console line for each sensor reading."""
    progress_pct = min(profile.progress(elapsed_h) * 100, 100)
    header = (
        f"{_C.BOLD}{_C.CYAN}[SIM {sim_time_str}]{_C.RESET} "
        f"{_C.BOLD}{equipment_tag}{_C.RESET} "
        f"{_C.DIM}[{profile.failure_mode} | {progress_pct:.0f}%]{_C.RESET}"
    )
    print(header)

    for r in readings:
        indicator = _severity_indicator(equipment_tag, r.sensor_type, r.value)
        print(
            f"    {r.sensor_type:<30s} {r.value:>10.2f} {r.unit:<8s}  {indicator}"
        )
    print()


# ─────────────────────────────────────────────────────────────────────────────
# Main Simulation Loop
# ─────────────────────────────────────────────────────────────────────────────

async def run_simulation(
    clock: Optional[SimulationClock] = None,
    max_ticks: Optional[int] = None,
) -> None:
    """
    Main async loop that drives the virtual plant simulation.

    Args:
        clock:     Optional pre-configured SimulationClock.
                   If None, creates one from config.SIM_CLOCK_MULTIPLIER.
        max_ticks: Optional hard stop after N ticks (for testing).
                   If None, runs until all failures complete or SIGINT.
    """
    if clock is None:
        clock = SimulationClock(multiplier=config.SIM_CLOCK_MULTIPLIER)

    clock.start()
    profiles = ALL_FAILURE_PROFILES

    # Determine max simulation duration (longest failure + 10% buffer)
    max_duration_h = max(p.failure_duration_hours for p in profiles) * 1.1

    logger.info("=" * 70)
    logger.info(f"[SIMULATOR] MRPL Virtual Plant — Starting telemetry generation")
    logger.info(f"[SIMULATOR] Clock multiplier: {clock.multiplier}x "
                f"(1 real second = {clock.multiplier / 60:.1f} simulated minutes)")
    logger.info(f"[SIMULATOR] Tick interval: {config.SIM_TICK_INTERVAL}s real time")
    logger.info(f"[SIMULATOR] Max sim duration: {max_duration_h:.1f} hours")
    logger.info(f"[SIMULATOR] Equipment under simulation:")
    for p in profiles:
        logger.info(f"    → {p.equipment_tag}: {p.failure_mode} "
                     f"({p.failure_duration_hours}h to failure)")
    logger.info("=" * 70)

    tick = 0
    try:
        while True:
            tick = clock.tick()
            elapsed_h = clock.elapsed_sim_hours()
            sim_time = clock.now()
            sim_time_str = clock.format_sim_time()

            # Check if all failures have completed
            all_complete = all(
                elapsed_h >= p.failure_duration_hours for p in profiles
            )
            if all_complete:
                logger.info("[SIMULATOR] ✅ All failure profiles completed.")
                break

            if max_ticks and tick > max_ticks:
                logger.info(f"[SIMULATOR] Reached max_ticks ({max_ticks}). Stopping.")
                break

            # Generate and write telemetry for each equipment item
            for profile in profiles:
                readings = profile.get_readings(elapsed_h)
                _write_readings_to_db(readings, profile.equipment_tag, sim_time, tick)
                _print_readings(readings, profile.equipment_tag, sim_time_str, profile, elapsed_h)

            # Separator between ticks
            print(f"{_C.DIM}{'─' * 70} tick #{tick} | "
                  f"sim elapsed: {elapsed_h:.2f}h{_C.RESET}\n")

            await asyncio.sleep(config.SIM_TICK_INTERVAL)

    except asyncio.CancelledError:
        logger.info("[SIMULATOR] Simulation cancelled.")
    except KeyboardInterrupt:
        logger.info("[SIMULATOR] Received SIGINT. Shutting down gracefully.")

    logger.info(f"[SIMULATOR] Final tick: #{tick} | "
                f"Simulated hours elapsed: {clock.elapsed_sim_hours():.2f}h")


# ─────────────────────────────────────────────────────────────────────────────
# Standalone Entry Point
# ─────────────────────────────────────────────────────────────────────────────

def main() -> None:
    """Run the virtual plant as a standalone daemon."""
    config.configure_logging()

    # Initialize DB if needed
    from database.init_db import initialize_database
    initialize_database()

    logger.info("[SIMULATOR] Starting Virtual Plant daemon...")
    asyncio.run(run_simulation())


if __name__ == "__main__":
    main()
