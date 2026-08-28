"""
=============================================================================
  MRPL Sovereign AI Workbench — Equipment Failure Profiles
  =========================================================
  Three realistic industrial failure degradation curves.

  Each profile is a class that accepts simulated elapsed hours and returns
  a dict of sensor readings.  Gaussian noise is injected for realism.

  Failure Scenarios:
    1. Centrifugal Pump P-1102A  →  Cavitation  (~4 sim-hours)
    2. Fired Heater H-201        →  Tube Coking (~8 sim-hours)
    3. Reciprocating Compressor K-301 → Valve Chatter (~3 sim-hours)
=============================================================================
"""

from __future__ import annotations

import math
import random
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Dict, List


@dataclass
class SensorReading:
    """A single sensor measurement at a point in time."""
    sensor_type: str
    value: float
    unit: str
    quality_flag: str = "GOOD"

    def with_noise(self, noise_pct: float = 0.02) -> "SensorReading":
        """Return a copy with ±noise_pct Gaussian noise applied."""
        noisy_value = self.value * (1.0 + random.gauss(0, noise_pct))
        return SensorReading(
            sensor_type=self.sensor_type,
            value=round(noisy_value, 4),
            unit=self.unit,
            quality_flag=self.quality_flag,
        )


class FailureProfile(ABC):
    """Base class for all equipment failure degradation profiles."""

    @property
    @abstractmethod
    def equipment_tag(self) -> str:
        ...

    @property
    @abstractmethod
    def failure_mode(self) -> str:
        ...

    @property
    @abstractmethod
    def failure_duration_hours(self) -> float:
        """How many simulated hours until full failure."""
        ...

    @abstractmethod
    def get_readings(self, elapsed_hours: float) -> List[SensorReading]:
        """
        Generate sensor readings at the given simulated elapsed time.

        Args:
            elapsed_hours: Simulated hours since simulation start.

        Returns:
            List of SensorReading objects for this equipment.
        """
        ...

    def progress(self, elapsed_hours: float) -> float:
        """Return failure progress as 0.0 (normal) to 1.0 (full failure)."""
        return min(elapsed_hours / self.failure_duration_hours, 1.0)


# ─────────────────────────────────────────────────────────────────────────────
# Failure 1: Centrifugal Pump Cavitation
# ─────────────────────────────────────────────────────────────────────────────

class PumpCavitationProfile(FailureProfile):
    """
    P-1102A — Centrifugal Pump experiencing progressive cavitation.

    Physics:
        - Suction strainer fouling reduces NPSH available.
        - As NPSH drops below NPSH required, vapor bubbles form and collapse.
        - Vibration increases exponentially; discharge pressure and flow drop.
        - Bearing temperature rises due to increased radial loads.
    """

    @property
    def equipment_tag(self) -> str:
        return "P-1102A"

    @property
    def failure_mode(self) -> str:
        return "Cavitation"

    @property
    def failure_duration_hours(self) -> float:
        return 4.0

    def get_readings(self, elapsed_hours: float) -> List[SensorReading]:
        t = self.progress(elapsed_hours)

        # Suction pressure: linear drop from 3.5 → 1.2 bar
        suction_p = 3.5 - (2.3 * t)

        # Vibration: exponential rise from 2.5 → 12 mm/s
        vibration = 2.5 * math.exp(1.57 * t)

        # Discharge pressure: gradual drop from 12.0 → 8.5 bar
        discharge_p = 12.0 - (3.5 * t)

        # Bearing temperature: rises from 62 → 92 °C (accelerates late)
        bearing_temp = 62.0 + (30.0 * (t ** 1.5))

        # Motor current: increases from 95 → 135 A (pump works harder)
        motor_current = 95.0 + (40.0 * t)

        # Flow rate: drops from 65 → 35 m³/h
        flow_rate = 65.0 - (30.0 * (t ** 0.8))

        return [
            SensorReading("suction_pressure_bar", suction_p, "bar").with_noise(),
            SensorReading("vibration_mm_s", vibration, "mm/s").with_noise(0.05),
            SensorReading("discharge_pressure_bar", discharge_p, "bar").with_noise(),
            SensorReading("bearing_temp_c", bearing_temp, "°C").with_noise(0.01),
            SensorReading("motor_current_a", motor_current, "A").with_noise(0.02),
            SensorReading("flow_rate_m3h", flow_rate, "m³/h").with_noise(0.03),
        ]


# ─────────────────────────────────────────────────────────────────────────────
# Failure 2: Fired Heater Tube Coking
# ─────────────────────────────────────────────────────────────────────────────

class HeaterTubeCokingProfile(FailureProfile):
    """
    H-201 — Fired Heater experiencing progressive tube coking.

    Physics:
        - Coke deposits form on tube inner walls, reducing heat transfer.
        - Firebox must work harder → tube skin temperature creeps up.
        - Flue gas O₂ drops as burners increase fuel to compensate.
        - Process follows a sigmoid curve (slow start, rapid middle, plateaus).
    """

    @property
    def equipment_tag(self) -> str:
        return "H-201"

    @property
    def failure_mode(self) -> str:
        return "Tube Coking"

    @property
    def failure_duration_hours(self) -> float:
        return 8.0

    def get_readings(self, elapsed_hours: float) -> List[SensorReading]:
        t = self.progress(elapsed_hours)

        # Sigmoid curve for coking progression (slow → rapid → plateau)
        sigmoid = 1.0 / (1.0 + math.exp(-12 * (t - 0.5)))

        # Tube skin temperature: creeps from 580 → 680 °C  (sigmoid)
        tube_skin_temp = 580.0 + (100.0 * sigmoid)

        # Flue gas O₂: drops from 3.5 → 1.8 %  (inverse sigmoid)
        flue_o2 = 3.5 - (1.7 * sigmoid)

        # Firebox pressure: drifts from -2.5 → -0.5 mbar (loss of draft)
        firebox_pressure = -2.5 + (2.0 * t)

        # Fuel gas flow: increases from 750 → 920 Nm³/h
        fuel_flow = 750.0 + (170.0 * sigmoid)

        # Stack temperature: rises from 320 → 400 °C
        stack_temp = 320.0 + (80.0 * sigmoid)

        # COT (Coil Outlet Temperature): drops as heat transfer degrades
        cot = 370.0 - (15.0 * sigmoid)

        return [
            SensorReading("tube_skin_temp_c", tube_skin_temp, "°C").with_noise(0.01),
            SensorReading("flue_gas_o2_pct", flue_o2, "%").with_noise(0.03),
            SensorReading("firebox_pressure_mbar", firebox_pressure, "mbar").with_noise(0.05),
            SensorReading("fuel_gas_flow_nm3h", fuel_flow, "Nm³/h").with_noise(0.02),
            SensorReading("stack_temp_c", stack_temp, "°C").with_noise(0.01),
            SensorReading("cot_c", cot, "°C").with_noise(0.01),
        ]


# ─────────────────────────────────────────────────────────────────────────────
# Failure 3: Reciprocating Compressor Valve Chatter
# ─────────────────────────────────────────────────────────────────────────────

class CompressorValveChatterProfile(FailureProfile):
    """
    K-301 — Reciprocating Compressor experiencing valve chatter.

    Physics:
        - Suction/discharge valve plate springs weaken or break.
        - Valve plates flutter instead of seating cleanly.
        - Acoustic emission spikes with random high-frequency bursts.
        - Discharge pressure oscillates and progressively drops.
        - Cylinder temperature rises due to reverse flow re-compression.
    """

    @property
    def equipment_tag(self) -> str:
        return "K-301"

    @property
    def failure_mode(self) -> str:
        return "Valve Chatter"

    @property
    def failure_duration_hours(self) -> float:
        return 3.0

    def get_readings(self, elapsed_hours: float) -> List[SensorReading]:
        t = self.progress(elapsed_hours)

        # Acoustic emission: base rises from 85 → 110 dB, with random spikes to 140 dB
        base_acoustic = 85.0 + (25.0 * t)
        # Random burst probability increases with progression
        if random.random() < (0.1 + 0.5 * t):
            acoustic = base_acoustic + random.uniform(15.0, 30.0 * t + 10.0)
        else:
            acoustic = base_acoustic

        # Discharge pressure: oscillates and drops from 28 → 22 bar
        oscillation = math.sin(elapsed_hours * 8.0) * (1.5 * t)
        discharge_p = 28.0 - (6.0 * t) + oscillation

        # Suction pressure: slight increase from 5.2 → 5.8 bar (reverse flow)
        suction_p = 5.2 + (0.6 * t) + random.gauss(0, 0.1)

        # Cylinder temperature: rises from 120 → 158 °C
        cylinder_temp = 120.0 + (38.0 * (t ** 1.3))

        # Lube oil pressure: drops from 2.5 → 1.4 bar (bearing load increase)
        lube_oil_p = 2.5 - (1.1 * t)

        # Vibration: increases from 3.0 → 9.5 mm/s
        vibration = 3.0 + (6.5 * (t ** 1.2))

        return [
            SensorReading("acoustic_emission_db", acoustic, "dB").with_noise(0.04),
            SensorReading("discharge_pressure_bar", discharge_p, "bar").with_noise(0.02),
            SensorReading("suction_pressure_bar", suction_p, "bar").with_noise(0.02),
            SensorReading("cylinder_temp_c", cylinder_temp, "°C").with_noise(0.01),
            SensorReading("lube_oil_pressure_bar", lube_oil_p, "bar").with_noise(0.02),
            SensorReading("vibration_mm_s", vibration, "mm/s").with_noise(0.04),
        ]


# ─────────────────────────────────────────────────────────────────────────────
# Profile Registry
# ─────────────────────────────────────────────────────────────────────────────

ALL_FAILURE_PROFILES: List[FailureProfile] = [
    PumpCavitationProfile(),
    HeaterTubeCokingProfile(),
    CompressorValveChatterProfile(),
]

PROFILE_BY_TAG: Dict[str, FailureProfile] = {
    profile.equipment_tag: profile for profile in ALL_FAILURE_PROFILES
}
