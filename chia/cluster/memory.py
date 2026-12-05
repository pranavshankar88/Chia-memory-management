"""Memory profiling and admission helpers for Ray-backed CHIA workloads.

The helpers in this module deliberately use portable interfaces: host memory
comes from ``/proc/meminfo`` when available and Ray custom resources are used
for admission.  They do not assume a particular model server or GPU vendor.
"""

from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass
from typing import Callable, Mapping


@dataclass(frozen=True)
class MemorySnapshot:
    """A point-in-time host memory measurement."""

    timestamp: float
    total_bytes: int
    available_bytes: int
    used_bytes: int
    kv_cache_used_bytes: int | None = None
    kv_cache_capacity_bytes: int | None = None

    def to_dict(self) -> dict[str, int | float | None]:
        return {
            "timestamp": self.timestamp,
            "total_bytes": self.total_bytes,
            "available_bytes": self.available_bytes,
            "used_bytes": self.used_bytes,
            "kv_cache_used_bytes": self.kv_cache_used_bytes,
            "kv_cache_capacity_bytes": self.kv_cache_capacity_bytes,
        }

    @property
    def used_fraction(self) -> float:
        return self.used_bytes / self.total_bytes if self.total_bytes else 0.0

    @property
    def kv_cache_fraction(self) -> float | None:
        if self.kv_cache_used_bytes is None or not self.kv_cache_capacity_bytes:
            return None
        return self.kv_cache_used_bytes / self.kv_cache_capacity_bytes


class MemorySampler:
    """Sample process RSS and host memory while a profiled task is running."""

    def __init__(self, *, interval_seconds: float = 0.02):
        if interval_seconds <= 0:
            raise ValueError("interval_seconds must be positive")
        self.interval_seconds = interval_seconds
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._error: Exception | None = None
        self._sample_count = 0
        self._worker_rss_peak_bytes = 0
        self._worker_rss_peak_timestamp = 0.0
        self._node_memory_peak_bytes = 0
        self._node_memory_peak_timestamp = 0.0

    def _sample(self) -> None:
        timestamp = time.time()
        worker_rss = read_process_rss_bytes()
        node_memory_used = read_memory_snapshot().used_bytes
        with self._lock:
            self._sample_count += 1
            if worker_rss > self._worker_rss_peak_bytes:
                self._worker_rss_peak_bytes = worker_rss
                self._worker_rss_peak_timestamp = timestamp
            if node_memory_used > self._node_memory_peak_bytes:
                self._node_memory_peak_bytes = node_memory_used
                self._node_memory_peak_timestamp = timestamp

    def _sample_loop(self) -> None:
        while not self._stop.wait(self.interval_seconds):
            try:
                self._sample()
            except Exception as exc:
                with self._lock:
                    self._error = exc
                self._stop.set()
                return

    def start(self) -> None:
        if self._thread is not None:
            raise RuntimeError("memory sampler has already been started")
        self._sample()
        self._thread = threading.Thread(
            target=self._sample_loop,
            name="chia-memory-sampler",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> dict[str, int | float]:
        if self._thread is None:
            raise RuntimeError("memory sampler has not been started")
        self._stop.set()
        self._thread.join()
        if self._error is not None:
            raise RuntimeError("continuous memory sampling failed") from self._error
        self._sample()
        with self._lock:
            if self._error is not None:
                raise RuntimeError(
                    "continuous memory sampling failed"
                ) from self._error
            return {
                "memory_sample_count": self._sample_count,
                "memory_sampling_interval_seconds": self.interval_seconds,
                "worker_rss_peak_continuous_bytes": (
                    self._worker_rss_peak_bytes
                ),
                "worker_rss_peak_continuous_timestamp": (
                    self._worker_rss_peak_timestamp
                ),
                "node_memory_peak_continuous_bytes": (
                    self._node_memory_peak_bytes
                ),
                "node_memory_peak_continuous_timestamp": (
                    self._node_memory_peak_timestamp
                ),
            }


def read_memory_snapshot(
    *,
    kv_cache_used_bytes: int | None = None,
    kv_cache_capacity_bytes: int | None = None,
) -> MemorySnapshot:
    """Read host memory without adding a platform-specific dependency.

    Linux ``MemAvailable`` is preferred because it accounts for reclaimable
    cache.  On systems without ``/proc/meminfo`` a clear ``OSError`` is raised
    instead of returning a misleading zero measurement.
    """

    values: dict[str, int] = {}
    try:
        with open("/proc/meminfo", encoding="ascii") as meminfo:
            for line in meminfo:
                key, _, value = line.partition(":")
                if not value:
                    continue
                fields = value.strip().split()
                if fields and fields[0].isdigit():
                    values[key] = int(fields[0]) * 1024
    except OSError as exc:
        raise OSError("host memory profiling requires /proc/meminfo") from exc

    total = values.get("MemTotal")
    available = values.get("MemAvailable", values.get("MemFree"))
    if not total or available is None:
        raise OSError("/proc/meminfo did not contain MemTotal and MemAvailable")
    return MemorySnapshot(
        timestamp=time.time(),
        total_bytes=total,
        available_bytes=available,
        used_bytes=max(0, total - available),
        kv_cache_used_bytes=kv_cache_used_bytes,
        kv_cache_capacity_bytes=kv_cache_capacity_bytes,
    )


def read_process_rss_bytes() -> int:
    """Read the current process's resident set size from Linux procfs."""

    try:
        with open("/proc/self/status", encoding="ascii") as status:
            for line in status:
                if line.startswith("VmRSS:"):
                    fields = line.split()
                    if len(fields) >= 2 and fields[1].isdigit():
                        return int(fields[1]) * 1024
    except OSError as exc:
        raise OSError("process memory profiling requires /proc/self/status") from exc
    raise OSError("/proc/self/status did not contain a valid VmRSS value")


class PeakMemoryModel:
    """EWMA predictor for task peak memory.

    A task key can include model name, design revision, and iteration.  The
    prediction is conservative: it is the larger of the EWMA and the observed
    recent peak, with a configurable safety margin.
    """

    def __init__(self, *, alpha: float = 0.35, safety_factor: float = 1.15):
        if not 0 < alpha <= 1:
            raise ValueError("alpha must be in (0, 1]")
        if safety_factor < 1:
            raise ValueError("safety_factor must be >= 1")
        self.alpha = alpha
        self.safety_factor = safety_factor
        self._ewma: dict[str, float] = {}
        self._peak: dict[str, int] = {}

    def observe(self, task_key: str, peak_bytes: int) -> None:
        if peak_bytes < 0:
            raise ValueError("peak_bytes must be non-negative")
        previous = self._ewma.get(task_key, float(peak_bytes))
        self._ewma[task_key] = self.alpha * peak_bytes + (1 - self.alpha) * previous
        self._peak[task_key] = max(peak_bytes, self._peak.get(task_key, 0))

    def predict(self, task_key: str, *, fallback_bytes: int = 0) -> int:
        if fallback_bytes < 0:
            raise ValueError("fallback_bytes must be non-negative")
        estimate = max(self._ewma.get(task_key, 0.0), self._peak.get(task_key, 0), fallback_bytes)
        return int(estimate * self.safety_factor)


class MemoryAdmission:
    """Thread-safe admission gate for a Ray task launch loop.

    ``available_bytes`` is supplied by the caller so the policy can use a
    per-node Ray resource snapshot or a model-server telemetry endpoint.
    Reservations are released in a ``finally`` block by :meth:`reservation`.
    """

    def __init__(
        self,
        available_bytes: Callable[[], int],
        *,
        headroom_bytes: int = 512 * 1024 * 1024,
        poll_seconds: float = 0.25,
    ):
        if headroom_bytes < 0 or poll_seconds <= 0:
            raise ValueError("headroom_bytes must be >= 0 and poll_seconds > 0")
        self.available_bytes = available_bytes
        self.headroom_bytes = headroom_bytes
        self.poll_seconds = poll_seconds
        self._reserved = 0
        self._condition = threading.Condition()

    @property
    def reserved_bytes(self) -> int:
        with self._condition:
            return self._reserved

    def can_admit(self, predicted_peak_bytes: int) -> bool:
        if predicted_peak_bytes < 0:
            raise ValueError("predicted_peak_bytes must be non-negative")
        with self._condition:
            return self._can_admit_locked(predicted_peak_bytes)

    def _can_admit_locked(self, predicted_peak_bytes: int) -> bool:
        return (
            self.available_bytes() - self._reserved
            >= predicted_peak_bytes + self.headroom_bytes
        )

    def reservation(self, predicted_peak_bytes: int, *, timeout_seconds: float | None = None):
        """Return a context manager that waits until the task can be admitted."""

        if predicted_peak_bytes < 0:
            raise ValueError("predicted_peak_bytes must be non-negative")
        gate = self

        class _Reservation:
            def __enter__(self):
                deadline = (
                    None if timeout_seconds is None else time.monotonic() + timeout_seconds
                )
                with gate._condition:
                    while not gate._can_admit_locked(predicted_peak_bytes):
                        remaining = None if deadline is None else deadline - time.monotonic()
                        if remaining is not None and remaining <= 0:
                            raise TimeoutError(
                                f"memory admission timed out for {predicted_peak_bytes} bytes"
                            )
                        gate._condition.wait(
                            gate.poll_seconds if remaining is None else min(gate.poll_seconds, remaining)
                        )
                    gate._reserved += predicted_peak_bytes
                return self

            def __exit__(self, exc_type, exc, tb):
                with gate._condition:
                    gate._reserved -= predicted_peak_bytes
                    gate._condition.notify_all()
                return False

        return _Reservation()


def ray_memory_resource_options(predicted_peak_bytes: int, *, headroom_bytes: int = 0) -> dict[str, int]:
    """Translate a prediction into Ray's byte-valued ``memory`` resource.

    Passing this mapping to ``ChiaFunction.options(**mapping)`` makes Ray
    perform task admission before starting the process, preventing concurrent
    tasks from exceeding the node's reserved memory budget.
    """

    if predicted_peak_bytes < 0 or headroom_bytes < 0:
        raise ValueError("memory values must be non-negative")
    return {"memory": predicted_peak_bytes + headroom_bytes}


def node_memory_resources(snapshot: MemorySnapshot) -> Mapping[str, float]:
    """Return serializable metrics suitable for profiler events."""

    result: dict[str, float] = {
        "host_memory_total_bytes": float(snapshot.total_bytes),
        "host_memory_available_bytes": float(snapshot.available_bytes),
        "host_memory_used_bytes": float(snapshot.used_bytes),
        "host_memory_used_fraction": snapshot.used_fraction,
    }
    if snapshot.kv_cache_fraction is not None:
        result.update(
            kv_cache_used_bytes=float(snapshot.kv_cache_used_bytes or 0),
            kv_cache_capacity_bytes=float(snapshot.kv_cache_capacity_bytes or 0),
            kv_cache_used_fraction=snapshot.kv_cache_fraction,
        )
    return result
