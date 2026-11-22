"""RAM guard before loading heavy local models (LaMa, FLUX).

Unknown free memory never blocks: without ``psutil`` the guard allows everything.
Every denial is counted so the timing report can show how often it fired.
"""
from __future__ import annotations

import threading
import time

_SKIPPED: dict[str, int] = {"lama_skipped_low_memory": 0, "flux_skipped_low_memory": 0}
_LOCK = threading.Lock()
_CACHE_TTL_S = 0.5
_CACHED_RAM: tuple[float, float | None] | None = None


def available_ram_mb() -> float | None:
    """Free physical RAM in MB, or ``None`` when it cannot be measured."""
    global _CACHED_RAM
    now = time.monotonic()
    cached = _CACHED_RAM
    if cached is not None and (now - cached[0]) < _CACHE_TTL_S:
        return cached[1]
    try:
        import psutil

        value = psutil.virtual_memory().available / (1024 * 1024)
    except Exception:  # noqa: BLE001 - no psutil / no reading: do not block
        value = None
    _CACHED_RAM = (now, value)
    return value


def allow(feature: str, need_mb: float) -> bool:
    """True when ``feature`` ("lama"/"flux") may run; a denial is counted."""
    free = available_ram_mb()
    if free is None or free >= float(need_mb):
        return True
    with _LOCK:
        key = f"{feature}_skipped_low_memory"
        _SKIPPED[key] = _SKIPPED.get(key, 0) + 1
    return False


def skipped_counters() -> dict[str, int]:
    with _LOCK:
        return dict(_SKIPPED)


def reset_counters() -> None:
    global _CACHED_RAM
    with _LOCK:
        _CACHED_RAM = None
        for key in _SKIPPED:
            _SKIPPED[key] = 0
