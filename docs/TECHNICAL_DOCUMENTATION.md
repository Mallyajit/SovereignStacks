# MRPL AI Workbench — Technical Documentation

> Complete file-by-file code walkthrough, architecture deep-dive, and system design reference.

---

## Table of Contents

1. [System Architecture](#1-system-architecture)
2. [Configuration Layer](#2-configuration-layer)
3. [Database Layer](#3-database-layer)
4. [Simulator Layer](#4-simulator-layer)
5. [Vision Layer](#5-vision-layer)
6. [Tools Layer](#6-tools-layer)
7. [Orchestrator Layer](#7-orchestrator-layer)
8. [Alert Engine](#8-alert-engine)
9. [Unified Launcher](#9-unified-launcher)
10. [Data Flow & Sequence Diagrams](#10-data-flow--sequence-diagrams)
11. [Error Handling Architecture](#11-error-handling-architecture)
12. [Testing Strategy](#12-testing-strategy)

---

## 1. System Architecture

The MRPL AI Workbench follows a **layered architecture** where each layer has a single responsibility:

```
┌───────────────────────────────────────────────────────────────────┐
│                     PRESENTATION LAYER                           │
│  run_simulation.py (CLI) │ Next.js Dashboard (future)            │
├───────────────────────────────────────────────────────────────────┤
│                     ORCHESTRATION LAYER                          │
│  graph.py ─── nodes.py ─── state.py ─── prompts.py              │
│  (LangGraph StateGraph with conditional edges & HITL)            │
├───────────────────────────────────────────────────────────────────┤
│                     TOOLS LAYER                                  │
│  agent_tools.py ─── mcp_db_tool.py ─── schemas.py               │
│  (Pydantic-validated, error-resilient tool registry)             │
├───────────────────────────────────────────────────────────────────┤
│                     DOMAIN LAYER                                 │
│  mock_vision_api.py ─── document_registry.py                     │
│  alert_engine.py ─── failure_profiles.py                         │
├───────────────────────────────────────────────────────────────────┤
│                     DATA LAYER                                   │
│  connection.py ─── schema.sql ─── init_db.py                     │
│  (Dual-mode: SQLite VTE / PostgreSQL production)                 │
├───────────────────────────────────────────────────────────────────┤
│                     INFRASTRUCTURE                               │
│  config.py ─── simulation_clock.py ─── virtual_plant.py          │
└───────────────────────────────────────────────────────────────────┘
```

### Design Principles

1. **Separation of Concerns**: Each file does one thing well
2. **Dependency Inversion**: Tools depend on schemas, not on the orchestrator
3. **Error Propagation**: DB errors flow UP as strings, not exceptions
4. **Pluggability**: Swap SQLite→PostgreSQL or Mock→Real LLM by changing config

---

## 2. Configuration Layer

### `config.py`

**Purpose**: Single source of truth for all system-wide constants.

**Key Design Decisions**:
- All values can be overridden via environment variables (`os.getenv`)
- Thresholds are per-equipment, per-sensor dictionaries matching ISO 10816 / API 670 alarm conventions
- Logging uses an industrial DCS-style format with 20-char padded logger names

**Critical Constants**:

| Constant | Value | Rationale |
|----------|-------|-----------|
| `SIM_CLOCK_MULTIPLIER` | 900 | 1 real sec = 15 sim min. Pump cavitation (4h) completes in ~16s |
| `MAX_TOOL_RETRIES` | 3 | Prevents infinite self-correction loops while allowing recovery |
| `RECURSION_LIMIT` | 25 | LangGraph safety net — kills runaway graph execution |
| `ALERT_CONSECUTIVE_THRESHOLD` | 3 | Requires 3 consecutive breaches to filter out sensor noise |

---

## 3. Database Layer

### `database/schema.sql`

**Purpose**: ISO 14224:2016 compliant relational schema.

**Tables**:

#### `asset_hierarchy` — Plant Taxonomy Tree
```sql
-- Implements ISO 14224 5-level hierarchy:
-- Plant → Unit → System → Equipment → Component
-- Self-referencing foreign key (parent_id) creates the tree.
-- Example path: MRPL-MANGALORE → CDU-14 → SYS-CDU14-FEED → P-1102A → P-1102A-BRG-DE
```

#### `equipment_metadata` — Operational Envelope
- `operating_limits` is stored as a JSON string (compatible with both SQLite and PostgreSQL JSONB)
- Contains alarm setpoints, rated values, and design parameters
- `criticality_rank` uses A/B/C/D classification (A = safety-critical)

#### `telemetry_live` — Time-Series Sensor Data
- Composite index `(equipment_tag, timestamp)` optimizes the most common query pattern
- `quality_flag` tracks sensor health (GOOD/SUSPECT/BAD/STALE)
- `sim_tick` enables debugging correlation with the simulation clock
- In production PostgreSQL: would be a TimescaleDB hypertable for partitioning

#### `work_orders` — AI-Generated LOTO Procedures
- Status state machine: `DRAFT → PENDING_APPROVAL → APPROVED → IN_PROGRESS → COMPLETED`
- `loto_procedure` is structured JSON with sequenced steps, responsible parties, and verifications

#### `anomaly_log` — Audit Trail
- Records every threshold breach and subsequent agent action
- Critical for post-incident review and regulatory compliance

### `database/connection.py`

**Purpose**: Dual-mode database abstraction.

**Key Function — `execute_query()`**:
This is the most important function in the data layer. It wraps ALL database interactions and has a critical design property:

```python
# On success:
{"success": True, "data": [...], "count": N, "sql": "..."}

# On failure (Missing Link #4):
{"success": False, "error": "OperationalError: no such table: telemetry_livee", "sql": "..."}
```

The error string is **intentionally** returned (not raised) so it can flow back to the LLM agent for self-correction. This is the core of the self-healing architecture.

**Thread Safety**: SQLite connections are stored in `threading.local()` so each thread gets its own connection with WAL journal mode enabled for concurrent reads.

### `database/init_db.py`

**Purpose**: Schema creation and MRPL-specific seed data.

**Key Feature — `_convert_pg_to_sqlite()`**: Automatically converts PostgreSQL DDL syntax (SERIAL, BOOLEAN, JSONB) to SQLite equivalents. This lets us maintain a single schema.sql that works for both backends.

**Seed Data**: Populates the full MRPL hierarchy:
- 1 Plant (MRPL-Mangalore)
- 3 Units (CDU-14, VDU-15, CCR-16)
- 3 Systems (Feed, Heating, Compression)
- 4 Equipment (P-1102A, P-1102B, H-201, K-301)
- 4 Components (bearings, seal, impeller on P-1102A)

---

## 4. Simulator Layer

### `simulator/simulation_clock.py`

**Purpose**: Decouples simulated time from wall-clock time (Missing Link #3).

**Formula**:
```
sim_now = sim_start + (real_elapsed × multiplier)
```

At multiplier=900 and tick_interval=1.0s:
- Each tick advances 15 simulated minutes
- A 4-hour pump failure takes ~16 ticks (16 real seconds)
- An 8-hour heater coking takes ~32 ticks (32 real seconds)

**Thread Safety**: All state access is protected by `threading.Lock()` since the clock is shared between the simulator thread and the main thread.

### `simulator/failure_profiles.py`

**Purpose**: Physics-based degradation curves for three failure modes.

**Design Pattern**: Abstract base class `FailureProfile` with a `get_readings(elapsed_hours)` method. Each subclass implements a specific degradation model:

#### Pump Cavitation (P-1102A)
| Sensor | Model | Start → End |
|--------|-------|-------------|
| Suction Pressure | Linear decay | 3.5 → 1.2 bar |
| Vibration | Exponential rise `2.5 × e^(1.57t)` | 2.5 → 12 mm/s |
| Bearing Temp | Power curve `t^1.5` | 62 → 92 °C |
| Flow Rate | Sublinear decay `t^0.8` | 65 → 35 m³/h |

#### Heater Tube Coking (H-201)
| Sensor | Model | Start → End |
|--------|-------|-------------|
| Tube Skin Temp | Sigmoid `1/(1+e^(-12(t-0.5)))` | 580 → 680 °C |
| Flue Gas O₂ | Inverse sigmoid | 3.5 → 1.8 % |
| Fuel Gas Flow | Sigmoid (compensating) | 750 → 920 Nm³/h |

The sigmoid curve is physically accurate — coking starts slowly, accelerates as the insulating layer builds, and plateaus as the remaining heat transfer area limits further deposition.

#### Compressor Valve Chatter (K-301)
| Sensor | Model | Start → End |
|--------|-------|-------------|
| Acoustic Emission | Base rise + random spikes | 85 → 110 dB (+bursts to 140) |
| Discharge Pressure | Oscillating decay `sin(8t) × 1.5t` | 28 → 22 bar |
| Cylinder Temp | Power curve `t^1.3` | 120 → 158 °C |

The random spike behavior (probability increases with progression) models real valve chatter — intermittent metallic impacts as valve plates fail to seat cleanly.

**Noise Injection**: All readings pass through `.with_noise(pct)` which applies Gaussian noise at ±pct of the value.

### `simulator/virtual_plant.py`

**Purpose**: Async telemetry daemon that drives the simulation.

**Main Loop (`run_simulation()`)**:
1. Advance simulation clock tick
2. Evaluate all 3 failure profiles at current `elapsed_sim_hours`
3. Insert readings into `telemetry_live` via `db_session()`
4. Print color-coded DCS-style console output
5. Sleep for `SIM_TICK_INTERVAL` real seconds

**Console Output Format**:
```
[SIM 2026-08-28 14:32:00] P-1102A [Cavitation | 45%]
    suction_pressure_bar            1.83 bar      ▼ L-WARN
    vibration_mm_s                  7.82 mm/s     ▲ H-WARN
    discharge_pressure_bar          9.41 bar      ● NORMAL
    bearing_temp_c                 78.50 °C       ● NORMAL
```

Color codes:  🟢 NORMAL | 🟡 WARN | 🔴 ALARM

---

## 5. Vision Layer

### `vision/document_registry.py`

**Purpose**: Solves Missing Link #2 — the vision routing trigger.

When the agent detects a fault on `P-1102A`, it queries this registry to discover:
- The P&ID document is `CDU_PID_Sheet_14A.pdf`
- The equipment is on page 3
- Drawing number: `MRPL-CDU14-PID-003 Rev.7`
- Related tags: `P-1102B`, `MOV-112`, `FCV-115`, etc.

This information is passed to the vision API so it knows which document and page to analyze.

### `vision/mock_vision_api.py`

**Purpose**: Simulates Qwen2-VL reading a P&ID diagram.

**Production Flow** (what this mocks):
1. Load PDF → render page as image
2. Send image to Qwen2-VL with prompt: "Identify isolation valves, safety devices, and LOTO energy sources for {tag}"
3. Parse structured JSON from vision model output

**Mock Data Includes**:
- Isolation valves with tag, type, size, location, normal state
- Safety devices (PSVs, interlocks, BMS)
- Standby assets and auto-start interlocks
- LOTO energy sources (Electrical, Mechanical, Chemical, Thermal, Stored)
- Connected equipment (upstream/downstream)

---

## 6. Tools Layer

### `tools/schemas.py`

**Purpose**: Pydantic V2 models that enforce structured I/O (Missing Link #1).

**Key Schemas**:
- `TelemetryQueryInput` — validates tag format (uppercase, stripped), hours_back range (1-720)
- `TelemetryQueryOutput` — includes `query_status` for error propagation
- `VisionAnalysisOutput` — typed `IsolationValve` and `SafetyDevice` objects
- `WorkOrderInput` — requires `loto_steps` with sequence, action, responsible party
- `ToolCall` / `FinalAnswer` — the two JSON formats the LLM must produce

### `tools/mcp_db_tool.py`

**Purpose**: MCP-compatible database query tool with error recovery (Missing Link #4).

**Error Handling Design**:
```python
try:
    result = execute_query(sql, params)
    if not result["success"]:
        # Return error string to LLM instead of crashing
        return TelemetryQueryOutput(
            success=False,
            query_status=f"DATABASE_ERROR: {result['error']}",
        )
except Exception as exc:
    return TelemetryQueryOutput(
        success=False,
        query_status=f"EXCEPTION: {exc}",
    )
```

The LLM receives the exact error string (e.g., "no such column: vibration") and can fix its query on the next attempt.

### `tools/agent_tools.py`

**Purpose**: Unified tool registry mapping tool names to callables.

**`TOOL_REGISTRY`**: A flat dictionary that the graph nodes use to dispatch tool calls:
```python
{"query_historical_telemetry": tool_query_historical_telemetry, ...}
```

**`get_tool_schemas()`**: Returns JSON Schema for each tool, which is embedded in the system prompt to tell the LLM exactly what arguments are valid.

---

## 7. Orchestrator Layer

### `orchestrator/prompts.py`

**Purpose**: System prompts engineered for local Llama-3.

**Critical Design**: The prompt begins with:
```
OUTPUT ONLY VALID JSON. NOTHING ELSE.
- No preamble. No "Sure!", No "I will now..."
- No markdown. No ```json blocks.
- Every response must be EXACTLY ONE of these two JSON formats:
```

This is aggressive but necessary — open-weight models routinely wrap tool calls in conversational text, breaking the Python backend.

### `orchestrator/state.py`

**Purpose**: `AgentState` TypedDict with type annotations.

**Key Fields**:
- `error_count` / `last_error`: Enable the self-correction loop
- `approved`: Set by the HITL node, controls work order generation
- `messages`: Uses `_append_list` reducer so new messages are appended, not overwritten

### `orchestrator/nodes.py`

**Purpose**: All 8 graph node implementations.

**Node Execution Contract**: Each node:
1. Receives the full `AgentState`
2. Performs its work (tool calls, reasoning, I/O)
3. Returns a `Dict[str, Any]` with state updates
4. Never raises exceptions (catches and routes to error handler)

**Root Cause Analysis Node**: Uses deterministic templates in VTE mode (one per equipment tag). In production, this would invoke Llama-3 with all collected context (latest readings, historical trends, equipment metadata, P&ID analysis) and parse its structured JSON response.

### `orchestrator/graph.py`

**Purpose**: LangGraph StateGraph assembly.

**Graph Topology**:
```
START → ingest_anomaly → query_telemetry ──┬── analyze_pid
                                           │        ↓
                        handle_tool_error ←─┘  root_cause_analysis
                          (retry ≤ 3)              ↓
                                             request_approval
                                              ↓           ↓
                                        (Approved)   (Rejected)
                                              ↓           ↓
                                     generate_work_order  │
                                              ↓           │
                                     format_final_report ←┘
                                              ↓
                                             END
```

**Dual Execution Modes**:
- `run_langgraph_pipeline()`: Uses the full LangGraph library with `MemorySaver` checkpointer and `interrupt_before=["request_approval"]`
- `run_standalone_pipeline()`: Fallback mode that executes the same nodes sequentially without LangGraph, for environments where the library isn't installed

---

## 8. Alert Engine

### `alert_engine.py`

**Purpose**: Bridges passive telemetry and active investigation.

**Algorithm**:
1. Every `ALERT_POLL_INTERVAL` seconds, query latest readings from DB
2. Compare each reading against `config.THRESHOLDS`
3. If breached: increment `_breach_counts[(tag, sensor)]`
4. If `breach_count >= ALERT_CONSECUTIVE_THRESHOLD`: confirm anomaly
5. Call `on_anomaly` callback (triggers the LangGraph pipeline)
6. Add tag to `_triggered_tags` (deduplication — don't re-trigger)

**False Alarm Prevention**: The consecutive threshold (default 3) ensures that random noise spikes don't trigger investigations.

---

## 9. Unified Launcher

### `run_simulation.py`

**Purpose**: Single CLI entry point for the entire VTE.

**Full Simulation Mode Threading Model**:
```
Main Thread                    Background Thread
│                              │
├─ initialize_database()       │
├─ create SimulationClock      │
├─ start plant_thread ────────→├─ asyncio.run(run_plant())
├─ sleep(5s)                   │  (writing telemetry)
├─ AlertEngine.run_polling_loop│  │
│  (reading telemetry) ←───────│──┘
├─ investigate_anomaly()       │
│  (runs graph pipeline)       │
└─ print results               │
```

---

## 10. Data Flow & Sequence Diagrams

### Anomaly Detection → Investigation Flow

```
virtual_plant.py                 SQLite                alert_engine.py              graph.py
      │                            │                         │                        │
      │──INSERT telemetry_live────→│                         │                        │
      │                            │←──SELECT latest────────│                         │
      │                            │───return readings──────→│                        │
      │                            │                         │──threshold check        │
      │                            │                         │──breach confirmed!      │
      │                            │                         │──────────────────────→ │
      │                            │                         │                        │──ingest_anomaly
      │                            │←──SELECT history───────────────────────────────│
      │                            │───return data──────────────────────────────────→│──query_telemetry
      │                            │                         │                        │──analyze_pid (mock)
      │                            │                         │                        │──root_cause_analysis
      │                            │                         │                        │──request_approval
      │                            │                         │                        │   (WAIT for human)
      │                            │                         │                        │──generate_work_order
      │                            │←──INSERT work_orders──────────────────────────│
      │                            │                         │                        │──format_report
```

---

## 11. Error Handling Architecture

### Self-Correction Loop (Missing Link #4)

```
query_telemetry ──error──→ handle_tool_error ──retry──→ query_telemetry
                              │                              ↓
                              │ (error_count >= 3)      (success)
                              ↓                              ↓
                      format_final_report            analyze_pid
                      (ESCALATION msg)
```

The error handler:
1. Receives the raw DB error string in `state["last_error"]`
2. Increments `state["error_count"]`
3. If under retry limit: appends the error as a system message and routes back
4. If over limit: generates an ESCALATION message and skips to the final report

### Error Hierarchy

| Layer | Error Type | Handling |
|-------|-----------|----------|
| DB Connection | Connection refused | Logged + returned as error dict |
| SQL Execution | Syntax error, missing table | Error string returned to LLM |
| Tool Input | Pydantic validation failure | Descriptive error returned |
| Tool Execution | Runtime exception | Caught, logged, error dict returned |
| Graph Node | Unexpected exception | Caught in node, state updated |
| Graph Level | Recursion limit | LangGraph auto-terminates |

---

## 12. Testing Strategy

### Test Coverage

| Test | Covers | Type |
|------|--------|------|
| `test_01-04` | Database schema, seeding, table existence | Integration |
| `test_05` | Simulation clock fast-forward | Unit |
| `test_06` | Failure profile output validation | Unit |
| `test_07-08` | Document registry, vision API | Unit |
| `test_09` | Pydantic schema validation/rejection | Unit |
| `test_10-12` | MCP tools, error handling, registry | Integration |
| `test_13` | Full standalone pipeline (E2E) | End-to-End |

### Running Tests
```bash
python -m pytest tests/test_pipeline.py -v --tb=short
```

---

*Document Version: 1.0 | Last Updated: August 2026*
