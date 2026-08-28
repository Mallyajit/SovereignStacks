"""
=============================================================================
  MRPL Sovereign AI Workbench — Pydantic V2 Schemas for Tool I/O
  ================================================================
  Missing Link #1 Fix: Strict schema enforcement to prevent LLM
  hallucinations.  Every tool input and output is validated through
  these models before execution.

  These schemas serve dual purposes:
    1. Runtime validation of LLM-generated tool calls.
    2. Schema generation for the system prompt (forces JSON-only output).
=============================================================================
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, field_validator


# ─────────────────────────────────────────────────────────────────────────────
# Enums
# ─────────────────────────────────────────────────────────────────────────────

class SeverityLevel(str, Enum):
    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class WorkOrderStatus(str, Enum):
    DRAFT = "DRAFT"
    PENDING_APPROVAL = "PENDING_APPROVAL"
    APPROVED = "APPROVED"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"


class QualityFlag(str, Enum):
    GOOD = "GOOD"
    SUSPECT = "SUSPECT"
    BAD = "BAD"
    STALE = "STALE"


# ─────────────────────────────────────────────────────────────────────────────
# Telemetry Query Tool — Input / Output
# ─────────────────────────────────────────────────────────────────────────────

class TelemetryQueryInput(BaseModel):
    """
    Input schema for the query_historical_telemetry tool.
    The LLM must produce a JSON object matching this schema exactly.
    """
    tag: str = Field(
        ...,
        description="Equipment tag to query (e.g., 'P-1102A', 'H-201', 'K-301')",
        min_length=1,
        max_length=50,
    )
    hours_back: int = Field(
        ...,
        description="Number of simulated hours of historical data to retrieve",
        ge=1,
        le=720,  # Max 30 days
    )
    sensor_type: Optional[str] = Field(
        None,
        description="Optional specific sensor type to filter (e.g., 'vibration_mm_s'). "
                    "If null, returns all sensor types.",
    )
    limit: int = Field(
        100,
        description="Maximum number of records to return",
        ge=1,
        le=5000,
    )

    @field_validator("tag")
    @classmethod
    def validate_tag_format(cls, v: str) -> str:
        """Ensure the tag is uppercase and stripped."""
        return v.strip().upper()


class TelemetryRecord(BaseModel):
    """A single telemetry data point returned from the database."""
    timestamp: str
    equipment_tag: str
    sensor_type: str
    value: float
    unit: str
    quality_flag: str = "GOOD"


class TelemetryQueryOutput(BaseModel):
    """Output schema for the query_historical_telemetry tool."""
    success: bool
    records: List[TelemetryRecord] = Field(default_factory=list)
    count: int = 0
    query_status: str = Field(
        "OK",
        description="'OK' on success, or the raw DB error string on failure "
                    "(allows LLM to self-correct its query)",
    )
    sql_executed: str = Field(
        "",
        description="The actual SQL that was executed (for debugging)",
    )


# ─────────────────────────────────────────────────────────────────────────────
# Vision Analysis Tool — Input / Output
# ─────────────────────────────────────────────────────────────────────────────

class VisionAnalysisInput(BaseModel):
    """Input schema for the trigger_vision_analysis tool."""
    equipment_tag: str = Field(
        ...,
        description="Equipment tag whose P&ID schematic should be analyzed",
        min_length=1,
        max_length=50,
    )

    @field_validator("equipment_tag")
    @classmethod
    def validate_tag(cls, v: str) -> str:
        return v.strip().upper()


class IsolationValve(BaseModel):
    """An isolation valve identified on the P&ID."""
    tag: str
    type: str
    location: str
    size: Optional[str] = None
    norm_state: Optional[str] = None


class SafetyDevice(BaseModel):
    """A safety device identified on the P&ID."""
    tag: str
    type: str
    action: Optional[str] = None


class VisionAnalysisOutput(BaseModel):
    """Output schema for the trigger_vision_analysis tool."""
    success: bool
    equipment_tag: str = ""
    equipment_type: str = ""
    service: str = ""
    pid_reference: str = ""
    isolation_valves: List[IsolationValve] = Field(default_factory=list)
    safety_devices: List[SafetyDevice] = Field(default_factory=list)
    standby_asset: Optional[Dict[str, Any]] = None
    loto_energy_sources: List[str] = Field(default_factory=list)
    location: str = ""
    error: Optional[str] = None


# ─────────────────────────────────────────────────────────────────────────────
# Work Order Drafting Tool — Input / Output
# ─────────────────────────────────────────────────────────────────────────────

class LOTOStep(BaseModel):
    """A single step in a Lock-Out/Tag-Out procedure."""
    sequence: int = Field(..., ge=1)
    action: str
    responsible: str = "Operations"
    equipment_tag: Optional[str] = None
    verification: Optional[str] = None


class WorkOrderInput(BaseModel):
    """Input schema for the draft_work_order tool."""
    equipment_tag: str = Field(..., description="Equipment requiring maintenance")
    failure_mode: str = Field(..., description="Identified failure mode (e.g., 'Cavitation')")
    severity: SeverityLevel = Field(..., description="Severity classification")
    root_cause: str = Field(..., description="Root cause analysis summary")
    recommended_action: str = Field(..., description="Recommended corrective action")
    loto_steps: List[LOTOStep] = Field(
        ...,
        description="Ordered list of LOTO procedure steps",
        min_length=1,
    )
    permits_required: List[str] = Field(
        default_factory=list,
        description="List of permits (e.g., 'Hot Work Permit', 'Confined Space Entry')",
    )


class WorkOrderOutput(BaseModel):
    """Output schema for the draft_work_order tool."""
    success: bool
    work_order_id: str = ""
    equipment_tag: str = ""
    status: WorkOrderStatus = WorkOrderStatus.DRAFT
    message: str = ""
    error: Optional[str] = None


# ─────────────────────────────────────────────────────────────────────────────
# Anomaly Alert Schema  (from alert_engine → orchestrator)
# ─────────────────────────────────────────────────────────────────────────────

class AnomalyAlert(BaseModel):
    """Schema for an anomaly alert that triggers the LangGraph workflow."""
    equipment_tag: str
    sensor_type: str
    current_value: float
    threshold_type: str  # "high_warn", "high_alarm", "low_warn", "low_alarm"
    threshold_value: float
    breach_count: int = 1
    timestamp: str = ""
    message: str = ""


# ─────────────────────────────────────────────────────────────────────────────
# Tool Call Schemas  (for LLM structured output)
# ─────────────────────────────────────────────────────────────────────────────

class ToolCall(BaseModel):
    """
    Schema the LLM must produce when it wants to call a tool.
    System prompt enforces: Output ONLY {"tool": "...", "args": {...}}
    """
    tool: str = Field(
        ...,
        description="Name of the tool to call: 'query_historical_telemetry', "
                    "'trigger_vision_analysis', or 'draft_work_order'",
    )
    args: Dict[str, Any] = Field(
        ...,
        description="Arguments matching the tool's input schema",
    )


class FinalAnswer(BaseModel):
    """
    Schema the LLM must produce when it has a final answer.
    System prompt enforces: Output ONLY {"answer": "..."}
    """
    answer: str = Field(..., description="The agent's final response text")
