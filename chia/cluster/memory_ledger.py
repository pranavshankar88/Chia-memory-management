"""Opt-in memory ledger that feeds measured peaks back into Ray scheduling.

Ray's ``memory`` option is a *logical* resource: Ray never measures it, it only
refuses to start a task when the node's declared memory is already promised to
other tasks. Most CHIA code never sets it, so Ray sees every task as free and
packs as many as there are CPUs. This module closes the loop:

  1. the profiler hook measures each call's process-tree peak RSS and reports
     it here (``record_peak``);
  2. the dispatcher asks here for a prediction and adds ``memory=`` to the
     Ray options (``with_memory_option``);
  3. Ray's own scheduler then queues tasks that do not fit.

Everything is a no-op until ``enable_memory_awareness()`` has been called (or
``CHIA_MEMORY_AWARE=1`` is set on the driver), and every failure falls back to
the unmodified options, so it cannot break a loop that works today.
"""
from __future__ import annotations

import os
import time

import ray

from chia.cluster.memory import PeakMemoryModel, ray_memory_resource_options

_MIB = 1024 * 1024
ACTOR_NAME = "chia_memory_ledger"
ACTOR_NAMESPACE = "chia_memory"

_handle_cache = None
_miss_until = 0.0


def parse_warm_peaks(text: str) -> dict:
    """'build_big:1800,build_small:500' -> {'build_big': 1800*MiB, ...}"""
    out = {}
    for part in filter(None, (p.strip() for p in (text or "").split(","))):
        key, _, mib = part.rpartition(":")
        out[key] = int(float(mib) * _MIB)
    return out


@ray.remote(num_cpus=0)
class _Ledger:
    def __init__(self, safety_factor, headroom_bytes, fallback_bytes, warm):
        self.model = PeakMemoryModel(safety_factor=safety_factor)
        self.headroom = int(headroom_bytes)
        self.fallback = int(fallback_bytes)
        self.counts = {}
        for key, peak in warm.items():
            self.model.observe(key, peak)

    def _largest_node(self):
        try:
            return max(float(n["Resources"].get("memory", 0))
                       for n in ray.nodes() if n.get("Alive"))
        except Exception:
            return 0.0

    def option(self, key):
        pred = self.model.predict(key, fallback_bytes=self.fallback)
        if pred <= 0:
            return {}
        mem = ray_memory_resource_options(pred, headroom_bytes=self.headroom)["memory"]
        cap = self._largest_node()
        if cap:  # a request above any node's memory would never schedule
            mem = min(mem, int(cap))
        return {"memory": int(mem)}

    def record(self, key, peak_bytes):
        if peak_bytes and peak_bytes > 0:
            self.model.observe(key, int(peak_bytes))
            self.counts[key] = self.counts.get(key, 0) + 1

    def stats(self):
        return {"counts": dict(self.counts),
                "predicted_mib": {k: self.model.predict(k) / _MIB for k in self.counts}}


def enable_memory_awareness(*, safety_factor=1.15, headroom_mib=256,
                            fallback_mib=0, warm_peaks=None):
    """Start (or reuse) the ledger. Call once on the driver after ray.init().

    fallback_mib: reservation for a function with no history yet. 0 means
    'do not constrain the first call'.
    """
    h = _Ledger.options(name=ACTOR_NAME, namespace=ACTOR_NAMESPACE,
                        get_if_exists=True).remote(
        safety_factor, headroom_mib * _MIB, fallback_mib * _MIB, warm_peaks or {})
    global _handle_cache, _miss_until
    _handle_cache, _miss_until = h, 0.0
    return h


def _handle():
    global _handle_cache, _miss_until
    if _handle_cache is not None:
        return _handle_cache
    if os.environ.get("CHIA_MEMORY_AWARE", "") not in ("", "0", "false"):
        return enable_memory_awareness(
            warm_peaks=parse_warm_peaks(os.environ.get("CHIA_MEMORY_WARM_PEAKS", "")),
            headroom_mib=int(os.environ.get("CHIA_MEMORY_HEADROOM_MIB", "256")),
            fallback_mib=int(os.environ.get("CHIA_MEMORY_FALLBACK_MIB", "0")))
    if time.monotonic() < _miss_until:
        return None
    try:
        _handle_cache = ray.get_actor(ACTOR_NAME, namespace=ACTOR_NAMESPACE)
        return _handle_cache
    except Exception:
        _miss_until = time.monotonic() + 2.0   # do not hit the GCS on every dispatch
        return None


def with_memory_option(key, opts):
    """Return opts plus a predicted ``memory`` unless the caller set one."""
    if "memory" in opts:
        return opts
    try:
        h = _handle()
        if h is None:
            return opts
        extra = ray.get(h.option.remote(key), timeout=10)
        return {**opts, **extra} if extra else opts
    except Exception:
        return opts


def record_peak(key, peak_bytes):
    """Fire-and-forget report of a finished call's measured peak."""
    try:
        h = _handle()
        if h is not None:
            h.record.remote(key, int(peak_bytes or 0))
    except Exception:
        pass


_warned = False


def remote_with_memory(remote_func, key, static_opts, rebuild):
    """Return the Ray function to call for this dispatch.

    The cached function has its options baked in, and Ray's ``.options()``
    result cannot be re-optioned, so when the ledger has a prediction we
    rebuild the function with ``rebuild(extra_opts)``. With no ledger, or with
    a caller-set ``memory``, the cached function is used unchanged."""
    global _warned
    if "memory" in static_opts:
        return remote_func
    try:
        extra = with_memory_option(key, {})
        if extra.get("memory"):
            return rebuild({"memory": extra["memory"]})
    except Exception as e:                      # never break dispatch, but do not hide it
        if not _warned:
            _warned = True
            import warnings
            warnings.warn(f"chia memory ledger could not apply memory option: {e!r}")
    return remote_func
