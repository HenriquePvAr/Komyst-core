"""FLUX must not start an edit the adapter cannot hold.

On a measured 7.98 GB card the diffusion edit failed its own "allocated capacity
check" and the pipeline process died with it: the job log stopped mid-render with no
Python exception and the chapter was left unfinished (two runs of the reference chapter, both at rendering 21/65). The weights and the DirectML sessions share one adapter.
"""
from __future__ import annotations

import inspect
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from komyst.clean.inpainting import flux_edit  # noqa: E402
from komyst.runtime import hardware_profile  # noqa: E402

# conftest replaces ``vram_gb`` for every test; the cache lives on the real one.
REAL_VRAM_GB = hardware_profile.vram_gb


def _pin(monkeypatch, vram, **values):
    monkeypatch.setattr(hardware_profile, "vram_gb", lambda: vram)
    for name, value in values.items():
        monkeypatch.setattr(flux_edit.settings, name, value, raising=False)


def test_adapter_below_the_floor_refuses_resident_weights(monkeypatch):
    _pin(monkeypatch, 7.98, FLUX_OFFLOAD_TO_CPU=False, FLUX_MIN_VRAM_GB=10.0)
    assert flux_edit._vram_allows_resident_weights() is False


def test_adapter_at_the_floor_is_allowed(monkeypatch):
    _pin(monkeypatch, 10.0, FLUX_OFFLOAD_TO_CPU=False, FLUX_MIN_VRAM_GB=10.0)
    assert flux_edit._vram_allows_resident_weights() is True


def test_offloading_to_cpu_lifts_the_floor(monkeypatch):
    """The weights leave the adapter, so its size stops deciding."""
    _pin(monkeypatch, 4.0, FLUX_OFFLOAD_TO_CPU=True, FLUX_MIN_VRAM_GB=10.0)
    assert flux_edit._vram_allows_resident_weights() is True


def test_unknown_vram_keeps_the_previous_behaviour(monkeypatch):
    """An unreadable adapter must not disable a setup that works today."""
    _pin(monkeypatch, None, FLUX_OFFLOAD_TO_CPU=False, FLUX_MIN_VRAM_GB=10.0)
    assert flux_edit._vram_allows_resident_weights() is True


def test_a_reading_that_raises_does_not_block_the_ladder(monkeypatch):
    def explode():
        raise OSError("no adapter")

    monkeypatch.setattr(flux_edit.settings, "FLUX_OFFLOAD_TO_CPU", False, raising=False)
    monkeypatch.setattr(flux_edit.settings, "FLUX_MIN_VRAM_GB", 10.0, raising=False)
    monkeypatch.setattr(hardware_profile, "vram_gb", explode)
    assert flux_edit._vram_allows_resident_weights() is True


def test_floor_of_zero_disables_the_check(monkeypatch):
    _pin(monkeypatch, 2.0, FLUX_OFFLOAD_TO_CPU=False, FLUX_MIN_VRAM_GB=0.0)
    assert flux_edit._vram_allows_resident_weights() is True


def test_availability_still_only_reports_install_and_configuration():
    """A small adapter is a launch-time refusal, not a broken install, so every
    other caller keeps reading `available` as "configured and present"."""
    assert "_vram_allows_resident_weights" not in inspect.getsource(flux_edit.available)


def test_the_launch_path_refuses_before_spending_a_call():
    source = inspect.getsource(flux_edit.flux_reference_edit)
    assert "_vram_allows_resident_weights" in source
    assert "vram_below_resident_weight_floor" in source


def test_vram_is_read_once_per_process(monkeypatch):
    """The launch path asks per region; the adapter does not change mid-run."""
    calls = []
    monkeypatch.setattr(hardware_profile, "vram_gb", REAL_VRAM_GB)
    monkeypatch.setattr(hardware_profile, "_vram_gb", lambda: calls.append(1) or 12.0)
    REAL_VRAM_GB.cache_clear()
    try:
        assert hardware_profile.vram_gb() == 12.0
        assert hardware_profile.vram_gb() == 12.0
        assert len(calls) == 1
    finally:
        REAL_VRAM_GB.cache_clear()
