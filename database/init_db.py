"""
=============================================================================
  MRPL Sovereign AI Workbench — Database Initializer & Seed Script
  =================================================================
  Creates all tables and seeds the asset hierarchy with MRPL plant data.
  Supports both PostgreSQL (raw DDL) and SQLite (auto-converted DDL).
=============================================================================
"""

from __future__ import annotations

import json
import logging
import re
import sys
from datetime import date
from pathlib import Path

# Ensure project root is on sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config
from database.connection import get_connection, db_session

logger = logging.getLogger("MRPL.DB.INIT")


# ─────────────────────────────────────────────────────────────────────────────
# Schema Conversion (PostgreSQL → SQLite)
# ─────────────────────────────────────────────────────────────────────────────

def _convert_pg_to_sqlite(ddl: str) -> str:
    """
    Convert PostgreSQL-specific DDL to SQLite-compatible syntax.
    Handles SERIAL, BOOLEAN, TIMESTAMP defaults, etc.
    """
    converted = ddl
    # SERIAL → INTEGER (SQLite auto-increments INTEGER PRIMARY KEY)
    converted = re.sub(r'\bSERIAL\b', 'INTEGER', converted, flags=re.IGNORECASE)
    # BOOLEAN → INTEGER in SQLite
    converted = re.sub(r'\bBOOLEAN\b', 'INTEGER', converted, flags=re.IGNORECASE)
    # DEFAULT TRUE/FALSE → 1/0
    converted = re.sub(r'DEFAULT\s+TRUE', 'DEFAULT 1', converted, flags=re.IGNORECASE)
    converted = re.sub(r'DEFAULT\s+FALSE', 'DEFAULT 0', converted, flags=re.IGNORECASE)
    # JSONB → TEXT (SQLite stores JSON as text)
    converted = re.sub(r'\bJSONB\b', 'TEXT', converted, flags=re.IGNORECASE)
    return converted


# ─────────────────────────────────────────────────────────────────────────────
# Schema Creation
# ─────────────────────────────────────────────────────────────────────────────

def create_schema() -> None:
    """
    Read schema.sql and execute it against the configured database.
    Auto-converts syntax for SQLite when in VTE mode.
    """
    schema_path = config.DATABASE_DIR / "schema.sql"
    logger.info(f"[DB-INIT] Reading schema from {schema_path}")

    ddl = schema_path.read_text(encoding="utf-8")

    if config.DB_MODE == "sqlite":
        ddl = _convert_pg_to_sqlite(ddl)
        logger.info("[DB-INIT] Converted PostgreSQL DDL → SQLite syntax")

    with db_session() as conn:
        conn.executescript(ddl) if config.DB_MODE == "sqlite" else conn.cursor().execute(ddl)

    logger.info("[DB-INIT] ✅ Schema created successfully")


# ─────────────────────────────────────────────────────────────────────────────
# Seed Data — MRPL Asset Hierarchy
# ─────────────────────────────────────────────────────────────────────────────

def seed_asset_hierarchy() -> None:
    """
    Populate the asset_hierarchy with MRPL's refinery structure.
    ISO 14224 Levels: Plant → Unit → System → Equipment → Component
    """
    logger.info("[DB-INIT] Seeding asset hierarchy...")

    hierarchy = [
        # ── PLANT ──
        {
            "id": 1, "parent_id": None, "level": "plant",
            "tag": "MRPL-MANGALORE",
            "name": "Mangalore Refinery and Petrochemicals Limited",
            "description": "15.0 MMTPA integrated refinery complex at Mangalore, Karnataka",
            "iso_class": "REFINERY",
        },
        # ── UNITS ──
        {
            "id": 10, "parent_id": 1, "level": "unit",
            "tag": "CDU-14",
            "name": "Crude Distillation Unit 14",
            "description": "Atmospheric crude distillation — 210 KBPSD capacity",
            "iso_class": "DISTILLATION",
        },
        {
            "id": 11, "parent_id": 1, "level": "unit",
            "tag": "VDU-15",
            "name": "Vacuum Distillation Unit 15",
            "description": "Vacuum distillation of atmospheric residue",
            "iso_class": "DISTILLATION",
        },
        {
            "id": 12, "parent_id": 1, "level": "unit",
            "tag": "CCR-16",
            "name": "Continuous Catalytic Reformer 16",
            "description": "Naphtha reforming for high-octane gasoline and aromatics",
            "iso_class": "REACTOR",
        },
        # ── SYSTEMS ──
        {
            "id": 100, "parent_id": 10, "level": "system",
            "tag": "SYS-CDU14-FEED",
            "name": "CDU-14 Feed System",
            "description": "Crude oil feed pumping and pre-heat train",
            "iso_class": "PUMPING_SYSTEM",
        },
        {
            "id": 101, "parent_id": 11, "level": "system",
            "tag": "SYS-VDU15-HEAT",
            "name": "VDU-15 Fired Heating System",
            "description": "Vacuum heater and transfer line system",
            "iso_class": "HEATING_SYSTEM",
        },
        {
            "id": 102, "parent_id": 12, "level": "system",
            "tag": "SYS-CCR16-COMP",
            "name": "CCR-16 Recycle Gas Compression",
            "description": "Hydrogen recycle gas compression system",
            "iso_class": "COMPRESSION_SYSTEM",
        },
        # ── EQUIPMENT ──
        {
            "id": 1000, "parent_id": 100, "level": "equipment",
            "tag": "P-1102A",
            "name": "Crude Charge Pump A",
            "description": "Centrifugal pump — Sulzer MSD 150-300, 450 kW motor, crude oil service",
            "iso_class": "CENTRIFUGAL_PUMP",
            "manufacturer": "Sulzer",
            "model_number": "MSD 150-300",
            "install_date": "2018-03-15",
        },
        {
            "id": 1001, "parent_id": 100, "level": "equipment",
            "tag": "P-1102B",
            "name": "Crude Charge Pump B (Standby)",
            "description": "Standby centrifugal pump — identical to P-1102A",
            "iso_class": "CENTRIFUGAL_PUMP",
            "manufacturer": "Sulzer",
            "model_number": "MSD 150-300",
            "install_date": "2018-03-15",
        },
        {
            "id": 1010, "parent_id": 101, "level": "equipment",
            "tag": "H-201",
            "name": "Vacuum Heater",
            "description": "Fired heater — vertical cylindrical, 85 MW duty, reduced crude service",
            "iso_class": "FIRED_HEATER",
            "manufacturer": "Thermax",
            "model_number": "VCH-85",
            "install_date": "2017-11-20",
        },
        {
            "id": 1020, "parent_id": 102, "level": "equipment",
            "tag": "K-301",
            "name": "Recycle Gas Compressor",
            "description": "Reciprocating compressor — 4-stage, 2200 kW, H₂-rich gas service",
            "iso_class": "RECIPROCATING_COMPRESSOR",
            "manufacturer": "Dresser-Rand",
            "model_number": "HHE-VL-4",
            "install_date": "2019-06-10",
        },
        # ── COMPONENTS (examples for P-1102A) ──
        {
            "id": 10000, "parent_id": 1000, "level": "component",
            "tag": "P-1102A-BRG-DE",
            "name": "Drive-End Bearing",
            "description": "Radial tilting-pad bearing, drive end",
            "iso_class": "BEARING",
        },
        {
            "id": 10001, "parent_id": 1000, "level": "component",
            "tag": "P-1102A-BRG-NDE",
            "name": "Non-Drive-End Bearing",
            "description": "Radial tilting-pad bearing, non-drive end",
            "iso_class": "BEARING",
        },
        {
            "id": 10002, "parent_id": 1000, "level": "component",
            "tag": "P-1102A-SEAL",
            "name": "Mechanical Seal",
            "description": "Double mechanical seal with barrier fluid system",
            "iso_class": "SEAL",
        },
        {
            "id": 10003, "parent_id": 1000, "level": "component",
            "tag": "P-1102A-IMPELLER",
            "name": "Impeller",
            "description": "Closed impeller, 310mm diameter, duplex stainless steel",
            "iso_class": "IMPELLER",
        },
    ]

    with db_session() as conn:
        cursor = conn.cursor()
        for asset in hierarchy:
            cursor.execute(
                """INSERT OR REPLACE INTO asset_hierarchy
                   (id, parent_id, level, tag, name, description, iso_class,
                    manufacturer, model_number, install_date)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    asset["id"],
                    asset.get("parent_id"),
                    asset["level"],
                    asset["tag"],
                    asset["name"],
                    asset.get("description"),
                    asset.get("iso_class"),
                    asset.get("manufacturer"),
                    asset.get("model_number"),
                    asset.get("install_date"),
                ),
            )

    logger.info(f"[DB-INIT] ✅ Seeded {len(hierarchy)} asset hierarchy nodes")


def seed_equipment_metadata() -> None:
    """
    Populate equipment_metadata with operational limits and P&ID references
    for the three target equipment items.
    """
    logger.info("[DB-INIT] Seeding equipment metadata...")

    metadata = [
        {
            "equipment_id": 1000,
            "equipment_tag": "P-1102A",
            "equipment_class": "centrifugal_pump",
            "criticality_rank": "A",
            "operating_limits": json.dumps({
                "max_vibration_mm_s": 11.0,
                "warn_vibration_mm_s": 7.0,
                "min_suction_pressure_bar": 1.5,
                "warn_suction_pressure_bar": 2.0,
                "nominal_suction_pressure_bar": 3.5,
                "max_bearing_temp_c": 95.0,
                "warn_bearing_temp_c": 85.0,
                "max_motor_current_a": 140.0,
                "nominal_flow_m3h": 65.0,
                "min_flow_m3h": 30.0,
                "rated_speed_rpm": 2970,
                "rated_power_kw": 450,
            }),
            "mtbf_hours": 26000,
            "mttr_hours": 12,
            "pid_document": "CDU_PID_Sheet_14A.pdf",
            "pid_page": 3,
        },
        {
            "equipment_id": 1010,
            "equipment_tag": "H-201",
            "equipment_class": "fired_heater",
            "criticality_rank": "A",
            "operating_limits": json.dumps({
                "max_tube_skin_temp_c": 650.0,
                "warn_tube_skin_temp_c": 620.0,
                "design_tube_skin_temp_c": 580.0,
                "min_flue_gas_o2_pct": 2.0,
                "warn_flue_gas_o2_pct": 2.5,
                "nominal_flue_gas_o2_pct": 3.5,
                "max_firebox_draft_mbar": 0.5,
                "design_duty_mw": 85.0,
                "max_fuel_gas_flow_nm3h": 950.0,
                "max_stack_temp_c": 420.0,
            }),
            "mtbf_hours": 35000,
            "mttr_hours": 168,
            "pid_document": "VDU_PID_Sheet_15B.pdf",
            "pid_page": 7,
        },
        {
            "equipment_id": 1020,
            "equipment_tag": "K-301",
            "equipment_class": "reciprocating_compressor",
            "criticality_rank": "A",
            "operating_limits": json.dumps({
                "max_acoustic_emission_db": 125.0,
                "warn_acoustic_emission_db": 105.0,
                "min_discharge_pressure_bar": 22.0,
                "warn_discharge_pressure_bar": 24.0,
                "nominal_discharge_pressure_bar": 28.0,
                "max_cylinder_temp_c": 160.0,
                "warn_cylinder_temp_c": 145.0,
                "min_lube_oil_pressure_bar": 1.2,
                "warn_lube_oil_pressure_bar": 1.8,
                "max_vibration_mm_s": 10.0,
                "rated_power_kw": 2200,
                "stages": 4,
            }),
            "mtbf_hours": 18000,
            "mttr_hours": 48,
            "pid_document": "CCR_PID_Sheet_16C.pdf",
            "pid_page": 2,
        },
    ]

    with db_session() as conn:
        cursor = conn.cursor()
        for meta in metadata:
            cursor.execute(
                """INSERT OR REPLACE INTO equipment_metadata
                   (equipment_id, equipment_tag, equipment_class, criticality_rank,
                    operating_limits, mtbf_hours, mttr_hours, pid_document, pid_page)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    meta["equipment_id"],
                    meta["equipment_tag"],
                    meta["equipment_class"],
                    meta["criticality_rank"],
                    meta["operating_limits"],
                    meta.get("mtbf_hours"),
                    meta.get("mttr_hours"),
                    meta.get("pid_document"),
                    meta.get("pid_page"),
                ),
            )

    logger.info(f"[DB-INIT] ✅ Seeded {len(metadata)} equipment metadata records")


# ─────────────────────────────────────────────────────────────────────────────
# Main Entry Point
# ─────────────────────────────────────────────────────────────────────────────

def initialize_database() -> None:
    """Full database initialization: create schema + seed data."""
    config.configure_logging()
    logger.info("=" * 70)
    logger.info("[DB-INIT] MRPL Virtual Test Environment — Database Initialization")
    logger.info(f"[DB-INIT] Mode: {config.DB_MODE.upper()}")
    if config.DB_MODE == "sqlite":
        logger.info(f"[DB-INIT] Database path: {config.SQLITE_PATH}")
    logger.info("=" * 70)

    create_schema()
    seed_asset_hierarchy()
    seed_equipment_metadata()

    logger.info("=" * 70)
    logger.info("[DB-INIT] ✅ Database initialization complete")
    logger.info("=" * 70)


if __name__ == "__main__":
    initialize_database()
