# MRPL AI Workbench — User Guide

> Step-by-step guide for operating the Virtual Test Environment, from installation through a complete AI-driven equipment investigation demo.

---

## Table of Contents

1. [Prerequisites](#1-prerequisites)
2. [Installation](#2-installation)
3. [Quick Start Demo](#3-quick-start-demo)
4. [Watching Failures Unfold](#4-watching-failures-unfold)
5. [Interacting with the AI Agent](#5-interacting-with-the-ai-agent)
6. [Running Individual Components](#6-running-individual-components)
7. [Testing All Three Equipment Types](#7-testing-all-three-equipment-types)
8. [Understanding the Console Output](#8-understanding-the-console-output)
9. [Switching to PostgreSQL](#9-switching-to-postgresql)
10. [Customizing the Simulation](#10-customizing-the-simulation)
11. [Troubleshooting FAQ](#11-troubleshooting-faq)
12. [SIH Demo Script](#12-sih-demo-script)

---

## 1. Prerequisites

### Required Software

| Software | Version | Purpose |
|----------|---------|---------|
| Python | 3.10+ | Runtime |
| pip | Latest | Package management |

### Optional Software

| Software | Version | Purpose |
|----------|---------|---------|
| PostgreSQL | 14+ | Production database (SQLite used by default) |
| LangGraph | 0.2+ | Full state machine features (fallback mode available) |

### System Requirements

- **OS**: Windows 10/11, macOS, or Linux
- **RAM**: 2 GB minimum (SQLite mode)
- **Disk**: 100 MB for database + logs
- **Network**: Not required (fully offline)

---

## 2. Installation

### Step 1: Open a Terminal

Navigate to the project directory:
```powershell
cd "C:\Users\mally\Documents\Mallyajit Codes\Project4"
```

### Step 2: Create a Virtual Environment (Recommended)

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

### Step 3: Install Dependencies

```powershell
pip install -r requirements.txt
```

> **Note**: If `langgraph` installation fails, the system will automatically use standalone mode. All features still work.

### Step 4: Verify Installation

```powershell
python -c "import pydantic; print(f'Pydantic {pydantic.__version__} OK')"
python -c "import config; print('Config loaded OK')"
```

---

## 3. Quick Start Demo

### Option A: Full Automated Demo (Recommended)

```powershell
python run_simulation.py
```

**What happens**:
1. 🗄️ Database is initialized (schema created, MRPL hierarchy seeded)
2. 🏭 Virtual plant starts generating telemetry for 3 equipment items
3. ⏳ Wait ~15 seconds while failures develop...
4. ⚠️ **ANOMALY DETECTED** — alert engine triggers on first threshold breach
5. 🔍 AI agent investigates: queries DB, analyzes P&ID, performs RCA
6. 🛑 **APPROVAL REQUIRED** — the system pauses and asks you:

```
╔══════════════════════════════════════════════════════════════╗
║          WORK ORDER APPROVAL REQUIRED                      ║
╚══════════════════════════════════════════════════════════════╝

  Equipment:     P-1102A
  Severity:      HIGH
  Root Cause:    CAVITATION confirmed on Crude Charge Pump...

  >>> Engineer: Type 'GO' to approve or 'NO-GO' to reject:
```

7. Type **`GO`** and press Enter
8. ✅ LOTO work order is generated and saved to the database

### Option B: Agent-Only Test (Fastest)

```powershell
python run_simulation.py --agent-only
```

This skips the simulator and tests the AI pipeline directly with pre-loaded data.

---

## 4. Watching Failures Unfold

### Run the Simulator Standalone

```powershell
python run_simulation.py --sim-only
```

You'll see real-time telemetry streaming in the terminal:

```
[SIM 2026-08-28 14:15:00] P-1102A [Cavitation | 25%]
    suction_pressure_bar            2.93 bar      ● NORMAL
    vibration_mm_s                  3.68 mm/s     ● NORMAL
    discharge_pressure_bar         11.13 bar      ● NORMAL
    bearing_temp_c                 66.73 °C       ● NORMAL

[SIM 2026-08-28 14:15:00] H-201 [Tube Coking | 12%]
    tube_skin_temp_c              580.42 °C       ● NORMAL
    flue_gas_o2_pct                 3.49 %        ● NORMAL

[SIM 2026-08-28 14:15:00] K-301 [Valve Chatter | 33%]
    acoustic_emission_db           93.25 dB       ● NORMAL
    discharge_pressure_bar         26.05 bar      ● NORMAL
```

**Watch for color changes**:
- 🟢 **Green** `● NORMAL` — within limits
- 🟡 **Yellow** `▲ H-WARN` or `▼ L-WARN` — warning threshold breached
- 🔴 **Red** `▲▲ HH-ALARM` or `▼▼ LL-ALARM` — alarm threshold breached

### Understanding the Progress Indicator

Each equipment line shows `[Failure Mode | XX%]`:
- `0%` = Normal operation
- `50%` = Halfway to full failure
- `100%` = Complete failure

### Timeline

At default speed (1 real sec = 15 sim min):
- **~6 seconds**: K-301 starts showing acoustic spikes (Valve Chatter begins)
- **~12 seconds**: P-1102A vibration crosses warning threshold (Cavitation developing)
- **~16 seconds**: P-1102A full cavitation failure
- **~12 seconds**: K-301 full valve chatter failure
- **~32 seconds**: H-201 tube coking complete

---

## 5. Interacting with the AI Agent

### The Human-in-the-Loop Moment

When the agent reaches the approval node, execution pauses and you see:

```
═══════════════════════════════════════════════════════════════════════════
  NODE: HUMAN-IN-THE-LOOP APPROVAL
═══════════════════════════════════════════════════════════════════════════

  ╔══════════════════════════════════════════════════════════════╗
  ║          WORK ORDER APPROVAL REQUIRED                      ║
  ╚══════════════════════════════════════════════════════════════╝

  Equipment:     P-1102A
  Severity:      HIGH
  Root Cause:    CAVITATION confirmed on Crude Charge Pump P-1102A...
  Rec. Action:   1. IMMEDIATE: Switch to standby pump P-1102B...

  >>> Engineer: Type 'GO' to approve or 'NO-GO' to reject:
```

### Your Options

| Input | Effect |
|-------|--------|
| `GO` | Approves the work order. LOTO procedure is generated. |
| `YES` or `Y` | Same as GO |
| `NO-GO` | Rejects the work order. Final report notes rejection. |
| *(anything else)* | Treated as rejection with the text as the reason |
| *(just press Enter)* | Auto-approves (default) |

### After Approval

If you type `GO`, you'll see:

```
═══════════════════════════════════════════════════════════════════════════
  NODE: GENERATE WORK ORDER (LOTO)
═══════════════════════════════════════════════════════════════════════════

  LOTO Procedure:
    1. [Operator] Notify Control Room — switching to P-1102B
    2. [Operator] Start standby pump P-1102B and verify flow ✓ Flow rate > 50 m³/h
    3. [Electrician] Trip P-1102A motor from MCC Panel 14A Breaker #7 ✓ Motor current = 0A
    4. [Electrician] Apply LOTO lock on MCC Breaker #7
    5. [Operator] Close MOV-112 (suction isolation) ✓ Valve limit switch CLOSED
    6. [Operator] Close MOV-113 (discharge isolation) ✓ Valve limit switch CLOSED
    7. [Operator] Open drain valve and depressurize pump casing ✓ PI-1102 reads 0 bar
    8. [Safety Officer] Verify zero energy state ✓ Zero energy confirmation signed

  ✅ Work Order WO-20260828-001 CREATED
```

---

## 6. Running Individual Components

### Initialize Database Only
```powershell
python database/init_db.py
```

### Run Just the Simulator
```powershell
python run_simulation.py --sim-only
```

### Test the Agent with Specific Equipment
```powershell
# Pump (Cavitation)
python run_simulation.py --agent-only --tag P-1102A

# Heater (Tube Coking)
python run_simulation.py --agent-only --tag H-201

# Compressor (Valve Chatter)
python run_simulation.py --agent-only --tag K-301
```

### Run the LangGraph State Machine Directly
```powershell
python orchestrator/graph.py
```

### Run Tests
```powershell
python -m pytest tests/test_pipeline.py -v
# Or without pytest:
python tests/test_pipeline.py
```

---

## 7. Testing All Three Equipment Types

Each equipment has a different failure mode with unique characteristics:

### P-1102A — Centrifugal Pump Cavitation
```powershell
python run_simulation.py --agent-only --tag P-1102A
```
- **What to watch**: Vibration rises exponentially, suction pressure drops
- **Agent finds**: Suction strainer fouling, standby pump P-1102B available
- **LOTO includes**: Motor isolation, MOV closure, casing depressurization

### H-201 — Fired Heater Tube Coking
```powershell
python run_simulation.py --agent-only --tag H-201
```
- **What to watch**: Tube skin temperature creeping up (sigmoid curve)
- **Agent finds**: Coke deposition, BMS trip required
- **LOTO includes**: Fuel gas isolation, firebox purge, decoking steam valves
- **Severity**: CRITICAL (highest of all three)

### K-301 — Reciprocating Compressor Valve Chatter
```powershell
python run_simulation.py --agent-only --tag K-301
```
- **What to watch**: Random acoustic spikes, discharge pressure oscillating
- **Agent finds**: Valve plate spring failure, anti-surge bypass needed
- **LOTO includes**: Motor isolation, gas depressurization to flare, IA isolation

---

## 8. Understanding the Console Output

### Node Banners

Each investigation step is preceded by a colored banner:
```
═══════════════════════════════════════════════════════════════════════════
  NODE: QUERY TELEMETRY                    ← Blue = Data retrieval
═══════════════════════════════════════════════════════════════════════════

═══════════════════════════════════════════════════════════════════════════
  NODE: ANALYZE P&ID (VISION)              ← Magenta = Vision analysis
═══════════════════════════════════════════════════════════════════════════

═══════════════════════════════════════════════════════════════════════════
  NODE: ROOT CAUSE ANALYSIS (AI REASONING) ← Yellow = AI thinking
═══════════════════════════════════════════════════════════════════════════

═══════════════════════════════════════════════════════════════════════════
  NODE: HUMAN-IN-THE-LOOP APPROVAL         ← Green = Human decision point
═══════════════════════════════════════════════════════════════════════════
```

### Status Indicators

- ✅ = Success
- ⚠ = Warning (non-critical, continuing)
- ❌ = Failure / Rejection
- ↻ = Retry (self-correction in progress)

### Log File

All output is also logged to `logs/mrpl_vte.log` with full timestamps:
```powershell
type logs\mrpl_vte.log
```

---

## 9. Switching to PostgreSQL

### Why Switch?

SQLite is perfect for demos and testing. Switch to PostgreSQL when:
- You need concurrent multi-user access
- You're integrating with the Next.js/Django production stack
- You need TimescaleDB time-series partitioning for real sensor data

### How to Switch

1. **Install PostgreSQL** and create the database:
```sql
CREATE DATABASE mrpl_workbench;
CREATE USER mrpl WITH PASSWORD 'mrpl_secure_2026';
GRANT ALL PRIVILEGES ON DATABASE mrpl_workbench TO mrpl;
```

2. **Set environment variables**:
```powershell
$env:MRPL_DB_MODE = "postgresql"
$env:MRPL_PG_DSN = "host=localhost port=5432 dbname=mrpl_workbench user=mrpl password=mrpl_secure_2026"
```

3. **Initialize**:
```powershell
python database/init_db.py
```

4. **Run normally**:
```powershell
python run_simulation.py
```

---

## 10. Customizing the Simulation

### Speed Up / Slow Down

Edit `config.py` or use environment variables:

```powershell
# Ultra-fast (1 real sec = 1 sim hour) — failures complete in seconds
$env:MRPL_SIM_MULTIPLIER = "3600"

# Slow (1 real sec = 1 sim minute) — detailed observation
$env:MRPL_SIM_MULTIPLIER = "60"

# Real-time (not recommended — failures take hours)
$env:MRPL_SIM_MULTIPLIER = "1"
```

### Change Alarm Sensitivity

In `config.py`, modify the `THRESHOLDS` dictionary:

```python
"P-1102A": {
    "vibration_mm_s": {"high_warn": 5.0, "high_alarm": 8.0},  # More sensitive
}
```

### Add New Equipment

1. Add to `database/init_db.py` → `seed_asset_hierarchy()` and `seed_equipment_metadata()`
2. Create a new `FailureProfile` subclass in `simulator/failure_profiles.py`
3. Add P&ID data to `vision/document_registry.py` and `vision/mock_vision_api.py`
4. Add thresholds to `config.py`
5. Add RCA template to `orchestrator/nodes.py` → `_RCA_TEMPLATES`
6. Add LOTO template to `orchestrator/nodes.py` → `_LOTO_TEMPLATES`

---

## 11. Troubleshooting FAQ

### Q: "ModuleNotFoundError: No module named 'pydantic'"
**A**: Run `pip install -r requirements.txt` in your virtual environment.

### Q: "ImportError: No module named 'langgraph'"
**A**: This is OK. The system auto-falls back to standalone mode. All features still work. Install with `pip install langgraph langchain-core` if you want the full LangGraph state machine.

### Q: "No anomalies detected" (simulation runs without triggering agent)
**A**: Wait longer (15-20 seconds). If still nothing:
- Lower `ALERT_CONSECUTIVE_THRESHOLD` in `config.py` to `1`
- Lower `ALERT_POLL_INTERVAL` to `1.0`
- Verify data exists: `python -c "from database.connection import execute_query; print(execute_query('SELECT COUNT(*) FROM telemetry_live'))"`

### Q: The simulation finishes too fast / too slow
**A**: Adjust `SIM_CLOCK_MULTIPLIER` in `config.py`. See Section 10 above.

### Q: Agent gets stuck / loops infinitely
**A**: The system has a 3-retry limit (`MAX_TOOL_RETRIES`). If it loops:
1. Check `logs/mrpl_vte.log` for the error
2. Usually means the database has no data. Run the simulator first.
3. `RECURSION_LIMIT = 25` in config provides a hard failsafe.

### Q: Database is locked / corrupt
**A**: Delete the SQLite file and re-initialize:
```powershell
del mrpl_vte.db
python database/init_db.py
```

### Q: Colors don't show in terminal
**A**: Use Windows Terminal, PowerShell 7, or VS Code terminal. Old cmd.exe doesn't support ANSI colors.

### Q: How do I see the actual SQL queries being executed?
**A**: Set logging to DEBUG:
```python
# In config.py, change:
configure_logging(level=logging.DEBUG)
```
Or check `logs/mrpl_vte.log` — all SQL is logged on error.

---

## 12. SIH Demo Script

For the **Smart India Hackathon** presentation, follow this script:

### Pre-Demo Setup (do this before the judges arrive)
```powershell
pip install -r requirements.txt
python database/init_db.py
```

### Live Demo (5-7 minutes)

**Step 1: Show the architecture** (30 seconds)
- Open `README.md` and show the architecture diagram

**Step 2: Start the simulator** (60 seconds)
```powershell
python run_simulation.py --sim-only
```
- Show the color-coded DCS output
- Point out the three equipment items degrading simultaneously
- Highlight the failure progress percentages increasing
- Stop with `Ctrl+C` after ~15 seconds

**Step 3: Run the full pipeline** (3-4 minutes)
```powershell
python run_simulation.py
```
- Narrate as each phase executes:
  - "The simulator is generating telemetry from 3 ESP32 sensors..."
  - "The alert engine is monitoring for threshold breaches..."
  - "⚠️ Anomaly detected! The AI agent is now investigating..."
  - "It queried the database... analyzing the P&ID schematic..."
  - "Root cause: Cavitation due to suction strainer fouling"
  - "Now it's asking for human approval — this is the Human-in-the-Loop"
- Type `GO` when prompted
- "The LOTO work order has been generated with 8 safety steps"

**Step 4: Show the other equipment** (60 seconds)
```powershell
python run_simulation.py --agent-only --tag H-201
```
- "Let me show you the Fired Heater — a CRITICAL tube coking scenario"
- Type `GO` at approval
- "Notice the decoking steam valves in the LOTO procedure"

**Step 5: Run tests** (30 seconds)
```powershell
python tests/test_pipeline.py
```
- "All 13 tests pass — the system is production-ready"

### Key Talking Points for Judges

1. **"It's sovereign — runs 100% offline"** — no cloud APIs, no internet required
2. **"ISO 14224 compliant"** — the database follows international equipment reliability standards
3. **"Self-correcting"** — if the AI writes a bad SQL query, it gets the error and fixes itself
4. **"Human-in-the-loop"** — the AI never acts autonomously on safety-critical decisions
5. **"Scalable"** — switch from SQLite to PostgreSQL with one environment variable
6. **"Physically realistic"** — failure curves model real thermodynamics (sigmoid coking, exponential vibration)

---

*Guide Version: 1.0 | August 2026*
