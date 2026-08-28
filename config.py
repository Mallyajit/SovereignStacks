"""
=============================================================================
  MRPL Sovereign AI Workbench — Central Configuration
  ====================================================
  All system-wide constants, thresholds, and toggles live here.
  Change DB_MODE to "postgresql" and fill PG_DSN to switch to production.
=============================================================================
"""

import os
import logging
from pathlib import Path

# ─────────────────────────────────────────────────────────────────────────────
# Project Paths
# ─────────────────────────────────────────────────────────────────────────────
PROJECT_ROOT: Path = Path(__file__).resolve().parent
DATABASE_DIR: Path = PROJECT_ROOT / "database"
LOGS_DIR: Path = PROJECT_ROOT / "logs"
LOGS_DIR.mkdir(exist_ok=True)

# ─────────────────────────────────────────────────────────────────────────────
# Database Configuration
# ─────────────────────────────────────────────────────────────────────────────
# "sqlite"  → zero-dependency local testing  (Virtual Test Environment)
# "postgresql" → production-grade deployment  (requires running PG instance)
DB_MODE: str = os.getenv("MRPL_DB_MODE", "sqlite")

SQLITE_PATH: Path = PROJECT_ROOT / "mrpl_vte.db"

PG_DSN: str = os.getenv(
    "MRPL_PG_DSN",
    "host=localhost port=5432 dbname=mrpl_workbench user=mrpl password=mrpl_secure_2026"
)

# ─────────────────────────────────────────────────────────────────────────────
# Simulation Clock
# ─────────────────────────────────────────────────────────────────────────────
# 1 real second = SIM_CLOCK_MULTIPLIER simulated seconds
# Default: 900 → 1 real second = 15 simulated minutes
#          So a 4-hour simulated failure completes in ~16 real seconds.
SIM_CLOCK_MULTIPLIER: int = int(os.getenv("MRPL_SIM_MULTIPLIER", "900"))

# How often (in real seconds) the simulator emits a telemetry tick
SIM_TICK_INTERVAL: float = float(os.getenv("MRPL_SIM_TICK", "1.0"))

# ─────────────────────────────────────────────────────────────────────────────
# Equipment Alarm Thresholds  (ISO 10816 / API 670 inspired)
# ─────────────────────────────────────────────────────────────────────────────
# Structure:  { sensor_type: { "high_warn": val, "high_alarm": val } }

THRESHOLDS: dict = {
    "P-1102A": {
        "vibration_mm_s":       {"high_warn": 7.0,   "high_alarm": 11.0},
        "suction_pressure_bar": {"low_warn":  2.0,   "low_alarm":  1.5},
        "discharge_pressure_bar": {"low_warn": 8.0,  "low_alarm":  6.0},
        "bearing_temp_c":       {"high_warn": 85.0,  "high_alarm": 95.0},
        "motor_current_a":      {"high_warn": 120.0, "high_alarm": 140.0},
        "flow_rate_m3h":        {"low_warn":  45.0,  "low_alarm":  30.0},
    },
    "H-201": {
        "tube_skin_temp_c":     {"high_warn": 620.0, "high_alarm": 650.0},
        "flue_gas_o2_pct":      {"low_warn":  2.5,   "low_alarm":  2.0},
        "firebox_pressure_mbar": {"high_warn": -1.0, "high_alarm": 0.5},
        "fuel_gas_flow_nm3h":   {"high_warn": 850.0, "high_alarm": 950.0},
        "stack_temp_c":         {"high_warn": 380.0, "high_alarm": 420.0},
    },
    "K-301": {
        "acoustic_emission_db": {"high_warn": 105.0, "high_alarm": 125.0},
        "discharge_pressure_bar": {"low_warn": 24.0, "low_alarm":  22.0},
        "suction_pressure_bar": {"low_warn":  4.5,   "low_alarm":  3.8},
        "cylinder_temp_c":      {"high_warn": 145.0, "high_alarm": 160.0},
        "lube_oil_pressure_bar": {"low_warn": 1.8,   "low_alarm":  1.2},
        "vibration_mm_s":       {"high_warn": 6.0,   "high_alarm": 10.0},
    },
}

# ─────────────────────────────────────────────────────────────────────────────
# Alert Engine Configuration
# ─────────────────────────────────────────────────────────────────────────────
ALERT_POLL_INTERVAL: float = 3.0   # seconds between anomaly scans
ALERT_CONSECUTIVE_THRESHOLD: int = 3  # consecutive breaches before triggering agent

# ─────────────────────────────────────────────────────────────────────────────
# LangGraph / Agent Configuration
# ─────────────────────────────────────────────────────────────────────────────
MAX_TOOL_RETRIES: int = 3          # self-correction attempts before escalation
LLM_MODEL_NAME: str = "llama-3-8b"  # placeholder for local model identifier
RECURSION_LIMIT: int = 25         # LangGraph max steps to prevent runaway loops

# ─────────────────────────────────────────────────────────────────────────────
# Logging — Industrial DCS-style format
# ─────────────────────────────────────────────────────────────────────────────
LOG_FORMAT: str = "[%(asctime)s] [%(name)-20s] [%(levelname)-7s] %(message)s"
LOG_DATE_FORMAT: str = "%Y-%m-%d %H:%M:%S"

def configure_logging(level: int = logging.INFO) -> None:
    """Apply the industrial logging format globally."""
    logging.basicConfig(
        level=level,
        format=LOG_FORMAT,
        datefmt=LOG_DATE_FORMAT,
        handlers=[
            logging.StreamHandler(),
            logging.FileHandler(LOGS_DIR / "mrpl_vte.log", encoding="utf-8"),
        ],
    )
