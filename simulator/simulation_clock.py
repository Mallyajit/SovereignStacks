"""
=============================================================================
  MRPL Sovereign AI Workbench — Simulation Clock
  ================================================
  Virtual clock engine that decouples simulated time from wall-clock time.

  Missing Link #3 Fix: Industrial failures like tube coking take weeks.
  The simulation clock lets 1 real second = N simulated seconds, so a
  4-hour pump cavitation failure completes in ~16 real seconds.
=============================================================================
"""

from __future__ import annotations

import threading
from datetime import datetime, timedelta
from typing import Optional


class SimulationClock:
    """
    Thread-safe virtual clock with configurable time multiplier.

    The clock starts at a given simulated datetime and advances at
    `multiplier` times real speed.  All simulator components read
    simulated time from this single source of truth.

    Example:
        clock = SimulationClock(multiplier=900)  # 1s real = 15 min sim
        clock.start()
        print(clock.now())  # simulated datetime
    """

    def __init__(
        self,
        multiplier: int = 900,
        sim_start: Optional[datetime] = None,
    ) -> None:
        """
        Args:
            multiplier: How many simulated seconds per 1 real second.
                        900 = 1 real second equals 15 simulated minutes.
            sim_start:  The simulated start datetime.
                        Defaults to current real time.
        """
        self._multiplier: int = multiplier
        self._sim_start: datetime = sim_start or datetime.now()
        self._real_start: Optional[datetime] = None
        self._lock: threading.Lock = threading.Lock()
        self._tick_count: int = 0
        self._running: bool = False

    @property
    def multiplier(self) -> int:
        return self._multiplier

    @property
    def tick_count(self) -> int:
        return self._tick_count

    def start(self) -> None:
        """Mark the real-world start time.  Call once before using now()."""
        with self._lock:
            self._real_start = datetime.now()
            self._running = True

    def now(self) -> datetime:
        """
        Return the current simulated datetime.

        Calculated as:
            sim_now = sim_start + (real_elapsed * multiplier)
        """
        with self._lock:
            if self._real_start is None:
                return self._sim_start

            real_elapsed: timedelta = datetime.now() - self._real_start
            sim_elapsed: timedelta = real_elapsed * self._multiplier
            return self._sim_start + sim_elapsed

    def elapsed_sim_seconds(self) -> float:
        """Total simulated seconds since start."""
        with self._lock:
            if self._real_start is None:
                return 0.0
            real_elapsed = (datetime.now() - self._real_start).total_seconds()
            return real_elapsed * self._multiplier

    def elapsed_sim_hours(self) -> float:
        """Total simulated hours since start."""
        return self.elapsed_sim_seconds() / 3600.0

    def tick(self) -> int:
        """
        Increment and return the tick counter.
        Called by the telemetry simulator on each emission cycle.
        """
        with self._lock:
            self._tick_count += 1
            return self._tick_count

    def format_sim_time(self) -> str:
        """Return the simulated time as a formatted string for logging."""
        return self.now().strftime("%Y-%m-%d %H:%M:%S")

    def __repr__(self) -> str:
        return (
            f"SimulationClock(multiplier={self._multiplier}, "
            f"sim_start={self._sim_start.isoformat()}, "
            f"elapsed_sim_hours={self.elapsed_sim_hours():.2f}h)"
        )
