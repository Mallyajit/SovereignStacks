-- =============================================================================
--  MRPL Sovereign AI Workbench — ISO 14224 Compliant Database Schema
-- =============================================================================
--  Standard: ISO 14224:2016 (Petroleum & natural gas — Collection and exchange
--            of reliability and maintenance data for equipment)
--
--  This schema supports both PostgreSQL (production) and SQLite (VTE mode).
--  The init_db.py script auto-converts PG-specific syntax for SQLite.
-- =============================================================================

-- ─────────────────────────────────────────────────────────────────────────────
-- 1. ASSET HIERARCHY  (ISO 14224 Taxonomy: Plant → Unit → System → Equipment → Component)
-- ─────────────────────────────────────────────────────────────────────────────
-- Represents the full physical hierarchy of the refinery.
-- Each row is a node in the tree; parent_id links to the parent node.

CREATE TABLE IF NOT EXISTS asset_hierarchy (
    id              SERIAL PRIMARY KEY,
    parent_id       INTEGER REFERENCES asset_hierarchy(id) ON DELETE CASCADE,
    level           VARCHAR(20) NOT NULL CHECK (level IN ('plant', 'unit', 'system', 'equipment', 'component')),
    tag             VARCHAR(50) NOT NULL UNIQUE,        -- e.g., "P-1102A", "CDU-14"
    name            VARCHAR(200) NOT NULL,              -- Human-readable name
    description     TEXT,                               -- Extended description
    iso_class       VARCHAR(50),                        -- ISO 14224 equipment class code
    install_date    DATE,                               -- Commissioning date
    manufacturer    VARCHAR(100),                       -- OEM
    model_number    VARCHAR(100),                       -- OEM model
    is_active       BOOLEAN DEFAULT TRUE,               -- Operational status
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_asset_hierarchy_tag ON asset_hierarchy(tag);
CREATE INDEX IF NOT EXISTS idx_asset_hierarchy_parent ON asset_hierarchy(parent_id);
CREATE INDEX IF NOT EXISTS idx_asset_hierarchy_level ON asset_hierarchy(level);


-- ─────────────────────────────────────────────────────────────────────────────
-- 2. EQUIPMENT METADATA  (Operational Limits & Criticality)
-- ─────────────────────────────────────────────────────────────────────────────
-- Stores operational envelopes, alarm setpoints, and maintenance parameters
-- for each piece of equipment.  Links 1:1 with equipment-level asset_hierarchy rows.

CREATE TABLE IF NOT EXISTS equipment_metadata (
    id                  SERIAL PRIMARY KEY,
    equipment_id        INTEGER NOT NULL REFERENCES asset_hierarchy(id) ON DELETE CASCADE,
    equipment_tag       VARCHAR(50) NOT NULL,            -- Denormalized for fast joins
    equipment_class     VARCHAR(30) NOT NULL CHECK (equipment_class IN (
                            'centrifugal_pump', 'reciprocating_pump',
                            'reciprocating_compressor', 'centrifugal_compressor',
                            'fired_heater', 'heat_exchanger',
                            'pressure_vessel', 'rotating_machinery', 'other'
                        )),
    criticality_rank    VARCHAR(5) NOT NULL DEFAULT 'B' CHECK (criticality_rank IN ('A', 'B', 'C', 'D')),
                        -- A = Safety-critical, B = Production-critical, C = Important, D = Non-critical

    -- Operational Limits stored as JSON (flexible per equipment class)
    -- Example for pump: {"max_vibration_mm_s": 11.0, "min_suction_bar": 1.5, ...}
    operating_limits    TEXT NOT NULL,                   -- JSON string (compatible with both PG & SQLite)

    -- Maintenance Parameters
    mtbf_hours          REAL,                           -- Mean Time Between Failures
    mttr_hours          REAL,                           -- Mean Time To Repair
    last_overhaul       DATE,
    next_scheduled_pm   DATE,                           -- Preventive Maintenance date
    design_life_years   INTEGER,

    -- P&ID Reference
    pid_document        VARCHAR(200),                   -- P&ID document filename
    pid_page            INTEGER,                        -- Page number on the P&ID

    created_at          TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at          TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

    UNIQUE(equipment_tag)
);

CREATE INDEX IF NOT EXISTS idx_equip_meta_tag ON equipment_metadata(equipment_tag);
CREATE INDEX IF NOT EXISTS idx_equip_meta_class ON equipment_metadata(equipment_class);


-- ─────────────────────────────────────────────────────────────────────────────
-- 3. TELEMETRY_LIVE  (Hyper-Optimized Time-Series Sensor Data)
-- ─────────────────────────────────────────────────────────────────────────────
-- This table receives high-frequency INSERT traffic from the ESP32 simulators.
-- Designed for append-only workloads with indexed range scans.
--
-- In PostgreSQL production: would use TimescaleDB hypertable or native partitioning.
-- In SQLite VTE mode: standard table with composite indexes.

CREATE TABLE IF NOT EXISTS telemetry_live (
    id              SERIAL PRIMARY KEY,
    timestamp       TIMESTAMP NOT NULL,                 -- Simulated timestamp
    equipment_tag   VARCHAR(50) NOT NULL,               -- e.g., "P-1102A"
    sensor_type     VARCHAR(50) NOT NULL,               -- e.g., "vibration_mm_s"
    value           REAL NOT NULL,                      -- Sensor reading
    unit            VARCHAR(20) NOT NULL,               -- Engineering unit (mm/s, bar, °C, etc.)
    quality_flag    VARCHAR(10) DEFAULT 'GOOD' CHECK (quality_flag IN ('GOOD', 'SUSPECT', 'BAD', 'STALE')),
    sim_tick        INTEGER,                            -- Simulation tick counter for debugging
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Composite index for the most common query pattern:
--   SELECT * FROM telemetry_live WHERE equipment_tag = ? AND timestamp >= ? ORDER BY timestamp
CREATE INDEX IF NOT EXISTS idx_telemetry_tag_time ON telemetry_live(equipment_tag, timestamp);
CREATE INDEX IF NOT EXISTS idx_telemetry_sensor ON telemetry_live(equipment_tag, sensor_type, timestamp);


-- ─────────────────────────────────────────────────────────────────────────────
-- 4. WORK ORDERS  (AI-Drafted LOTO & Repair Procedures)
-- ─────────────────────────────────────────────────────────────────────────────
-- Each row represents a work order generated by the agentic AI system.
-- Status flow:  DRAFT → PENDING_APPROVAL → APPROVED → IN_PROGRESS → COMPLETED / REJECTED

CREATE TABLE IF NOT EXISTS work_orders (
    id              SERIAL PRIMARY KEY,
    work_order_id   VARCHAR(30) NOT NULL UNIQUE,        -- e.g., "WO-20260828-001"
    equipment_tag   VARCHAR(50) NOT NULL,
    failure_mode    VARCHAR(100) NOT NULL,               -- e.g., "Cavitation", "Tube Coking"
    severity        VARCHAR(20) NOT NULL CHECK (severity IN ('CRITICAL', 'HIGH', 'MEDIUM', 'LOW')),
    root_cause      TEXT,                               -- AI-generated root cause analysis
    recommended_action TEXT,                            -- AI-recommended corrective action

    -- LOTO Procedure stored as structured JSON
    -- Example: {"steps": [{"seq": 1, "action": "Close MOV-112", ...}], "permits_required": [...]}
    loto_procedure  TEXT,                               -- JSON string

    -- Approval Workflow
    status          VARCHAR(20) DEFAULT 'DRAFT' CHECK (status IN (
                        'DRAFT', 'PENDING_APPROVAL', 'APPROVED',
                        'IN_PROGRESS', 'COMPLETED', 'REJECTED', 'CANCELLED'
                    )),
    requested_by    VARCHAR(100) DEFAULT 'AI_AGENT',
    approved_by     VARCHAR(100),
    approval_time   TIMESTAMP,
    rejection_reason TEXT,

    -- Timestamps
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    completed_at    TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_wo_equipment ON work_orders(equipment_tag);
CREATE INDEX IF NOT EXISTS idx_wo_status ON work_orders(status);
CREATE INDEX IF NOT EXISTS idx_wo_severity ON work_orders(severity);


-- ─────────────────────────────────────────────────────────────────────────────
-- 5. ANOMALY LOG  (Agent Decision Audit Trail)
-- ─────────────────────────────────────────────────────────────────────────────
-- Records every anomaly detection event and the agent's subsequent actions.
-- Critical for post-incident review and SIH demo.

CREATE TABLE IF NOT EXISTS anomaly_log (
    id              SERIAL PRIMARY KEY,
    timestamp       TIMESTAMP NOT NULL,
    equipment_tag   VARCHAR(50) NOT NULL,
    sensor_type     VARCHAR(50) NOT NULL,
    sensor_value    REAL NOT NULL,
    threshold_type  VARCHAR(20) NOT NULL,               -- "high_warn", "high_alarm", "low_warn", "low_alarm"
    threshold_value REAL NOT NULL,
    agent_action    VARCHAR(50),                        -- "INVESTIGATING", "RCA_COMPLETE", "WORK_ORDER_DRAFTED"
    work_order_id   VARCHAR(30),                        -- FK to work_orders if generated
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_anomaly_tag ON anomaly_log(equipment_tag, timestamp);
