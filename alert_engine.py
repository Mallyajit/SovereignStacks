"""
=============================================================================
  MRPL Sovereign AI Workbench — Alert Engine (Anomaly Detector)
  ===============================================================
  Polls the telemetry_live table at regular intervals, compares sensor
  readings against equipment alarm thresholds, and triggers the
  LangGraph investigation workflow when anomalies are detected.

  This bridges the gap between passive telemetry collection and
  active agent-driven investigation.
=============================================================================
"""

from __future__ import annotations

import logging
import sys
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

# Ensure project root is on sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config
from database.connection import execute_query
from tools.schemas import AnomalyAlert

logger = logging.getLogger("MRPL.ALERT")


class AlertEngine:
    """
    Real-time anomaly detection engine that monitors telemetry
    and triggers the agentic AI investigation pipeline.

    Features:
        - Configurable thresholds per equipment/sensor
        - Consecutive breach counting (prevents single-spike false alarms)
        - Deduplication (only triggers once per equipment until resolved)
        - Callback-based triggering (pluggable into any workflow)
    """

    def __init__(
        self,
        on_anomaly: Optional[Callable[[AnomalyAlert], None]] = None,
        poll_interval: float = config.ALERT_POLL_INTERVAL,
        consecutive_threshold: int = config.ALERT_CONSECUTIVE_THRESHOLD,
    ) -> None:
        """
        Args:
            on_anomaly:           Callback invoked when an anomaly is confirmed.
            poll_interval:        Seconds between scans.
            consecutive_threshold: Number of consecutive breaches before triggering.
        """
        self._on_anomaly = on_anomaly
        self._poll_interval = poll_interval
        self._consecutive_threshold = consecutive_threshold

        # Track consecutive breach counts per (equipment_tag, sensor_type)
        self._breach_counts: Dict[tuple, int] = defaultdict(int)

        # Track which equipment has already triggered (prevent duplicates)
        self._triggered_tags: set = set()

        self._running: bool = False

    def _check_thresholds(self, tag: str, sensor_type: str, value: float) -> Optional[AnomalyAlert]:
        """
        Check a sensor reading against configured thresholds.

        Returns an AnomalyAlert if a threshold is breached, else None.
        """
        thresholds = config.THRESHOLDS.get(tag, {}).get(sensor_type)
        if not thresholds:
            return None

        # Check high alarms
        if "high_alarm" in thresholds and value >= thresholds["high_alarm"]:
            return AnomalyAlert(
                equipment_tag=tag,
                sensor_type=sensor_type,
                current_value=value,
                threshold_type="high_alarm",
                threshold_value=thresholds["high_alarm"],
                timestamp=datetime.now().isoformat(),
                message=f"HIGH-HIGH ALARM: {sensor_type} = {value:.2f} >= {thresholds['high_alarm']}",
            )

        if "high_warn" in thresholds and value >= thresholds["high_warn"]:
            return AnomalyAlert(
                equipment_tag=tag,
                sensor_type=sensor_type,
                current_value=value,
                threshold_type="high_warn",
                threshold_value=thresholds["high_warn"],
                timestamp=datetime.now().isoformat(),
                message=f"HIGH WARNING: {sensor_type} = {value:.2f} >= {thresholds['high_warn']}",
            )

        # Check low alarms
        if "low_alarm" in thresholds and value <= thresholds["low_alarm"]:
            return AnomalyAlert(
                equipment_tag=tag,
                sensor_type=sensor_type,
                current_value=value,
                threshold_type="low_alarm",
                threshold_value=thresholds["low_alarm"],
                timestamp=datetime.now().isoformat(),
                message=f"LOW-LOW ALARM: {sensor_type} = {value:.2f} <= {thresholds['low_alarm']}",
            )

        if "low_warn" in thresholds and value <= thresholds["low_warn"]:
            return AnomalyAlert(
                equipment_tag=tag,
                sensor_type=sensor_type,
                current_value=value,
                threshold_type="low_warn",
                threshold_value=thresholds["low_warn"],
                timestamp=datetime.now().isoformat(),
                message=f"LOW WARNING: {sensor_type} = {value:.2f} <= {thresholds['low_warn']}",
            )

        # Reading is normal — reset breach counter
        key = (tag, sensor_type)
        if key in self._breach_counts:
            self._breach_counts[key] = 0

        return None

    def scan_latest_telemetry(self) -> List[AnomalyAlert]:
        """
        Scan the latest telemetry readings for all monitored equipment.
        Returns a list of confirmed anomaly alerts (after consecutive check).
        """
        confirmed_alerts: List[AnomalyAlert] = []

        for tag in config.THRESHOLDS:
            if tag in self._triggered_tags:
                continue  # Already triggered for this tag

            # Get latest readings from DB
            sql = """
                SELECT sensor_type, value, unit, timestamp
                FROM telemetry_live
                WHERE equipment_tag = ?
                  AND id IN (
                      SELECT MAX(id) FROM telemetry_live
                      WHERE equipment_tag = ?
                      GROUP BY sensor_type
                  )
            """
            result = execute_query(sql, (tag, tag), fetch=True)

            if not result.get("success") or not result.get("data"):
                continue

            for row in result["data"]:
                sensor_type = row["sensor_type"]
                value = row["value"]

                alert = self._check_thresholds(tag, sensor_type, value)
                if alert is not None:
                    key = (tag, sensor_type)
                    self._breach_counts[key] += 1
                    alert.breach_count = self._breach_counts[key]

                    if self._breach_counts[key] >= self._consecutive_threshold:
                        logger.warning(
                            f"[ALERT] ⚠ CONFIRMED ANOMALY: {tag}/{sensor_type} "
                            f"= {value:.2f} (breach #{self._breach_counts[key]})"
                        )
                        confirmed_alerts.append(alert)
                        self._triggered_tags.add(tag)
                    else:
                        logger.info(
                            f"[ALERT] Threshold breach {self._breach_counts[key]}/"
                            f"{self._consecutive_threshold}: "
                            f"{tag}/{sensor_type} = {value:.2f}"
                        )

        return confirmed_alerts

    def run_polling_loop(self, max_scans: Optional[int] = None) -> Optional[AnomalyAlert]:
        """
        Start the polling loop.  Scans telemetry at regular intervals
        and calls the on_anomaly callback when an anomaly is confirmed.

        Args:
            max_scans: Optional limit on number of scans (for testing).

        Returns:
            The first confirmed AnomalyAlert, or None if max_scans reached.
        """
        self._running = True
        scan_count = 0

        logger.info(f"[ALERT] Starting alert engine (poll every {self._poll_interval}s, "
                     f"consecutive threshold: {self._consecutive_threshold})")

        while self._running:
            scan_count += 1
            if max_scans and scan_count > max_scans:
                logger.info(f"[ALERT] Reached max_scans ({max_scans}). Stopping.")
                break

            alerts = self.scan_latest_telemetry()

            for alert in alerts:
                print(f"\n\033[91m\033[1m{'!' * 70}")
                print(f"  ANOMALY CONFIRMED: {alert.equipment_tag}")
                print(f"  {alert.message}")
                print(f"{'!' * 70}\033[0m\n")

                if self._on_anomaly:
                    self._on_anomaly(alert)
                    return alert  # Return first confirmed anomaly

            time.sleep(self._poll_interval)

        return None

    def stop(self) -> None:
        """Stop the polling loop."""
        self._running = False
        logger.info("[ALERT] Alert engine stopped")

    def reset(self, tag: Optional[str] = None) -> None:
        """Reset breach counts and triggered state for a tag (or all)."""
        if tag:
            self._triggered_tags.discard(tag)
            keys_to_remove = [k for k in self._breach_counts if k[0] == tag]
            for k in keys_to_remove:
                del self._breach_counts[k]
        else:
            self._triggered_tags.clear()
            self._breach_counts.clear()
