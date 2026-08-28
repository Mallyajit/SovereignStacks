# MRPL Sovereign On-Premise AI Workbench — Virtual Test Environment

> **Smart India Hackathon 2026** | Mangalore Refinery and Petrochemicals Limited  
> A fully self-contained virtual sandbox for testing the agentic AI pipeline without physical sensors, databases, or GPU workloads.

---

## 🏗️ Architecture Overview

```
┌─────────────────────────────────────────────────────────────────────┐
│                        run_simulation.py                            │
│                     (Unified Launcher / CLI)                        │
├────────────────┬──────────────────────┬────────────────────────────┤
│   SIMULATOR    │    ALERT ENGINE      │     ORCHESTRATOR           │
│                │                      │                            │
│ virtual_plant  │  alert_engine.py     │  graph.py (LangGraph)      │
│ sim_clock      │  (Threshold Monitor) │   ├── ingest_anomaly       │
│ failure_profiles│                     │   ├── query_telemetry      │
│                │                      │   ├── analyze_pid          │
│     ↓ writes   │    ↑ reads           │   ├── root_cause_analysis  │
│                │    │                  │   ├── request_approval     │
│     ┌──────────┴────┴──────────┐      │   ├── generate_work_order  │
│     │    SQLite Database       │◄─────┤   └── format_report        │
│     │    (telemetry_live)      │      │                            │
│     └──────────────────────────┘      │   TOOLS:                   │
│                                       │   ├── mcp_db_tool          │
│     ┌──────────────────────────┐      │   ├── mock_vision_api      │
│     │  Document Registry       │◄─────┤   └── agent_tools          │
│     │  (P&ID → Equipment Map)  │      │                            │
│     └──────────────────────────┘      │   SCHEMAS:                 │
│                                       │   └── Pydantic V2          │
└───────────────────────────────────────┴────────────────────────────┘
```

---

## ⚡ Quick Start (3 Commands)

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Initialize the database
python database/init_db.py

# 3. Run the full simulation
python run_simulation.py
```

That's it. The system will:
1. Create the SQLite database with ISO 14224 schema
2. Start generating telemetry for 3 equipment items
3. Detect the first anomaly within ~15 seconds
4. Run the full AI investigation pipeline
5. Pause for your approval (type `GO` or `NO-GO`)
6. Generate a LOTO work order

---

## 🎮 Running Modes

| Mode | Command | Description |
|------|---------|-------------|
| **Full Auto** | `python run_simulation.py` | Simulator + Alert Engine + Agent |
| **Simulator Only** | `python run_simulation.py --sim-only` | Watch telemetry stream |
| **Agent Only** | `python run_simulation.py --agent-only` | Test agent without simulator |
| **Specific Equipment** | `python run_simulation.py --agent-only --tag H-201` | Investigate heater |
| **Compressor** | `python run_simulation.py --agent-only --tag K-301` | Investigate compressor |

---

## 📁 Project Structure

```
Project4/
├── config.py                  # Central configuration (DB, clock, thresholds)
├── requirements.txt           # Python dependencies
├── run_simulation.py          # Unified CLI launcher
├── alert_engine.py            # Threshold anomaly detector
│
├── database/
│   ├── schema.sql             # ISO 14224 PostgreSQL/SQLite schema
│   ├── connection.py          # Dual-mode DB adapter
│   └── init_db.py             # Init & seed script
│
├── simulator/
│   ├── simulation_clock.py    # Virtual clock (1s real = 15 min sim)
│   ├── failure_profiles.py    # 3 failure degradation curves
│   └── virtual_plant.py       # Async telemetry daemon
│
├── vision/
│   ├── document_registry.py   # Equipment → P&ID mapping
│   └── mock_vision_api.py     # Qwen2-VL stub
│
├── tools/
│   ├── schemas.py             # Pydantic V2 schemas
│   ├── mcp_db_tool.py         # MCP database tool
│   └── agent_tools.py         # Tool registry
│
├── orchestrator/
│   ├── prompts.py             # Llama-3 system prompts
│   ├── state.py               # AgentState definition
│   ├── nodes.py               # Graph node implementations
│   └── graph.py               # LangGraph state machine
│
├── tests/
│   └── test_pipeline.py       # E2E smoke tests
│
└── docs/
    ├── TECHNICAL_DOCUMENTATION.md
    └── USER_GUIDE.md
```

---

## 🔧 Configuration

All configuration lives in `config.py`. Key settings:

| Setting | Default | Description |
|---------|---------|-------------|
| `DB_MODE` | `"sqlite"` | `"sqlite"` or `"postgresql"` |
| `SIM_CLOCK_MULTIPLIER` | `900` | 1 real sec = 15 sim minutes |
| `SIM_TICK_INTERVAL` | `1.0` | Seconds between telemetry ticks |
| `ALERT_POLL_INTERVAL` | `3.0` | Seconds between anomaly scans |
| `MAX_TOOL_RETRIES` | `3` | Self-correction attempts before escalation |

Override via environment variables:
```bash
set MRPL_DB_MODE=postgresql
set MRPL_SIM_MULTIPLIER=1800
set MRPL_SIM_TICK=0.5
```

---

## 🗄️ Database

### Switching to PostgreSQL

1. Install PostgreSQL and create a database:
   ```sql
   CREATE DATABASE mrpl_workbench;
   CREATE USER mrpl WITH PASSWORD 'mrpl_secure_2026';
   GRANT ALL PRIVILEGES ON DATABASE mrpl_workbench TO mrpl;
   ```

2. Set the environment variable:
   ```bash
   set MRPL_DB_MODE=postgresql
   set MRPL_PG_DSN=host=localhost port=5432 dbname=mrpl_workbench user=mrpl password=mrpl_secure_2026
   ```

3. Run init:
   ```bash
   python database/init_db.py
   ```

---

## 🧪 Running Tests

```bash
# Using pytest
python -m pytest tests/test_pipeline.py -v

# Or run directly
python tests/test_pipeline.py
```

---

## 🐛 Debugging Guide

### Problem: Agent gets stuck in an infinite retry loop

**Diagnosis:** Check the `error_count` in the agent state. The max is 3 retries.

**Fix:** The `handle_tool_error` node enforces `MAX_TOOL_RETRIES`. If you see more than 3 retries, check:
1. Is the database initialized? Run `python database/init_db.py`
2. Is `telemetry_live` populated? Run `python run_simulation.py --sim-only` first
3. Check `logs/mrpl_vte.log` for the exact SQL error being returned

### Problem: LangGraph import fails

**Diagnosis:** `ImportError: No module named 'langgraph'`

**Fix:** The system auto-falls back to standalone pipeline mode. To use LangGraph:
```bash
pip install langgraph langchain-core
```

### Problem: Simulation runs too fast / too slow

**Fix:** Adjust `SIM_CLOCK_MULTIPLIER` in `config.py`:
- `900` = 1 real sec = 15 sim min (default, good for demos)
- `3600` = 1 real sec = 1 sim hour (very fast)
- `60` = 1 real sec = 1 sim min (slow, for detailed observation)

### Problem: No anomalies detected

**Possible causes:**
1. Simulation hasn't run long enough. Wait 10-15 real seconds.
2. `ALERT_CONSECUTIVE_THRESHOLD` too high. Lower it in `config.py`.
3. Check that `telemetry_live` has data:
   ```bash
   python -c "from database.connection import execute_query; print(execute_query('SELECT COUNT(*) FROM telemetry_live'))"
   ```

### Reading Log Files

All logs are written to `logs/mrpl_vte.log` with timestamps:
```
[2026-08-28 14:32:00] [MRPL.SIMULATOR   ] [INFO   ] P-1102A | vibration: 7.82 mm/s
[2026-08-28 14:32:00] [MRPL.ALERT       ] [WARNING] CONFIRMED ANOMALY: P-1102A
[2026-08-28 14:32:01] [MRPL.GRAPH.NODES ] [INFO   ] Root cause analysis complete
```

---

## 📚 Documentation

- **[Technical Documentation](docs/TECHNICAL_DOCUMENTATION.md)** — Detailed code walkthrough for every file
- **[User Guide](docs/USER_GUIDE.md)** — Step-by-step operational guide

---

## 📋 Missing Links Addressed

| # | Problem | Solution | File |
|---|---------|----------|------|
| 1 | LLM outputs conversational text instead of JSON | Pydantic V2 schemas + strict system prompts | `tools/schemas.py`, `orchestrator/prompts.py` |
| 2 | Agent doesn't know which P&ID to look at | Document Registry maps tags → documents | `vision/document_registry.py` |
| 3 | Industrial failures take weeks in real time | Simulation Clock with configurable multiplier | `simulator/simulation_clock.py` |
| 4 | Bad SQL crashes the system | Error strings returned to LLM for self-correction | `tools/mcp_db_tool.py`, `orchestrator/nodes.py` |

---

## 🏭 Simulated Equipment Failures

| Equipment | Tag | Failure Mode | Duration (sim) | Key Sensors |
|-----------|-----|-------------|----------------|-------------|
| Crude Charge Pump | P-1102A | Cavitation | 4 hours | Vibration ↑, Suction P ↓ |
| Vacuum Heater | H-201 | Tube Coking | 8 hours | Tube Skin T ↑, Flue O₂ ↓ |
| Recycle Gas Compressor | K-301 | Valve Chatter | 3 hours | Acoustic ↑↑, Discharge P ↓ |

---

*Built for the Smart India Hackathon 2026 — MRPL Problem Statement*
