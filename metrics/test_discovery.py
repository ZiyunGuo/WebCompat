"""
Tests for eval.discovery.iter_evaluation_inputs.

Run with:
    cd D:\\GitHub\\ASE26
    python -m pytest code/eval/test_discovery.py -v
"""

import warnings
from pathlib import Path

import pytest

import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from eval.discovery import (
    EXCLUDED_TOP_LEVEL_DIRS,
    EvaluationInput,
    iter_evaluation_inputs,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_device(sample_dir: Path, device: str, *, full: bool = True) -> Path:
    """Create a device directory; if full=True, write all signal files."""
    d = sample_dir / device
    d.mkdir(parents=True, exist_ok=True)
    if full:
        (d / "elements.jsonl").write_text("[]")
        (d / "meta.json").write_text("{}")
        (d / "screenshot.png").write_bytes(b"PNG")
        seg = d / "segments"
        seg.mkdir()
        (seg / "segments_long.png").write_bytes(b"PNG")
        (seg / "segments_long_stitch_meta.json").write_text("{}")
    return d


def _make_sample(
    benchmark: Path,
    method: str,
    sample_id: str,
    devices: list[str] | None = None,
    *,
    full_devices: bool = True,
) -> Path:
    """Create a sample directory with the given devices."""
    sample_dir = benchmark / method / sample_id
    sample_dir.mkdir(parents=True, exist_ok=True)
    (sample_dir / f"{sample_id}.json").write_text("{}")
    for dev in devices or ["win_chrome"]:
        _make_device(sample_dir, dev, full=full_devices)
    return sample_dir


def _make_html(html_root: Path, method: str, sample_id: str) -> Path:
    d = html_root / method
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{sample_id}.html"
    p.write_text("<html/>")
    return p


# ---------------------------------------------------------------------------
# Test 1 – numeric sample_id finds the right HTML
# ---------------------------------------------------------------------------

def test_numeric_sample_finds_html(tmp_path):
    benchmark = tmp_path / "benchmark"
    html_root = tmp_path / "benchmark_html"

    _make_sample(benchmark, "direct_gpt5_dcgen", "11")
    expected_html = _make_html(html_root, "direct_gpt5_dcgen", "11")

    inputs = list(iter_evaluation_inputs(benchmark, html_root))

    assert len(inputs) == 1
    inp = inputs[0]
    assert inp.method == "direct_gpt5_dcgen"
    assert inp.sample_id == "11"
    assert inp.html_path == expected_html


# ---------------------------------------------------------------------------
# Test 2 – g-prefixed sample_id finds the right HTML
# ---------------------------------------------------------------------------

def test_g_prefix_sample_finds_html(tmp_path):
    benchmark = tmp_path / "benchmark"
    html_root = tmp_path / "benchmark_html"

    _make_sample(benchmark, "agentc_v0_d2c", "g10")
    expected_html = _make_html(html_root, "agentc_v0_d2c", "g10")

    inputs = list(iter_evaluation_inputs(benchmark, html_root))

    assert len(inputs) == 1
    inp = inputs[0]
    assert inp.method == "agentc_v0_d2c"
    assert inp.sample_id == "g10"
    assert inp.html_path == expected_html


# ---------------------------------------------------------------------------
# Test 3 – management/admin directories are excluded
# ---------------------------------------------------------------------------

def test_excluded_dirs_skipped(tmp_path):
    benchmark = tmp_path / "benchmark"
    html_root = tmp_path / "benchmark_html"

    _make_sample(benchmark, "direct_gpt5_dcgen", "11")
    _make_html(html_root, "direct_gpt5_dcgen", "11")

    # Create every excluded top-level directory with a valid-looking structure
    for excl in EXCLUDED_TOP_LEVEL_DIRS:
        _make_sample(benchmark, excl, "99")

    inputs = list(iter_evaluation_inputs(benchmark, html_root))

    methods_seen = {inp.method for inp in inputs}
    assert methods_seen == {"direct_gpt5_dcgen"}
    assert not methods_seen.intersection(EXCLUDED_TOP_LEVEL_DIRS)


# ---------------------------------------------------------------------------
# Test 4 – missing device files don't crash; that device is skipped
# ---------------------------------------------------------------------------

def test_missing_device_files_no_crash(tmp_path):
    benchmark = tmp_path / "benchmark"
    html_root = tmp_path / "benchmark_html"

    sample_dir = _make_sample(benchmark, "direct_gpt5_dcgen", "11",
                               devices=["win_chrome"])  # full
    # Add an empty device directory (no signal files)
    empty_dev = sample_dir / "win_edge"
    empty_dev.mkdir()

    _make_html(html_root, "direct_gpt5_dcgen", "11")

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        inputs = list(iter_evaluation_inputs(benchmark, html_root))

    devices_seen = {inp.device for inp in inputs}
    assert "win_chrome" in devices_seen
    assert "win_edge" not in devices_seen  # skipped

    # At least one warning about the empty device
    assert any("win_edge" in str(w.message) for w in caught)


# ---------------------------------------------------------------------------
# Test 5 – missing HTML gives a warning, not a crash; html_path is None
# ---------------------------------------------------------------------------

def test_missing_html_warns_no_crash(tmp_path):
    benchmark = tmp_path / "benchmark"
    html_root = tmp_path / "benchmark_html"

    _make_sample(benchmark, "direct_gpt5_dcgen", "11")
    # Intentionally do NOT create the HTML file

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        inputs = list(iter_evaluation_inputs(benchmark, html_root))

    assert len(inputs) == 1
    assert inputs[0].html_path is None

    # Warning must include method, sample_id, and expected path
    msg = str(caught[0].message)
    assert "direct_gpt5_dcgen" in msg
    assert "11" in msg
    assert "11.html" in msg


# ---------------------------------------------------------------------------
# Test 6 – HTML is never looked up inside benchmark/{method}/{sample_id}/
# ---------------------------------------------------------------------------

def test_html_not_looked_up_inside_benchmark(tmp_path):
    benchmark = tmp_path / "benchmark"
    html_root = tmp_path / "benchmark_html"

    _make_sample(benchmark, "direct_gpt5_dcgen", "11")

    # Plant a fake HTML file inside the benchmark tree (wrong location)
    wrong_html = benchmark / "direct_gpt5_dcgen" / "11" / "11.html"
    wrong_html.write_text("<html/>")

    # Correct location is absent → html_path should be None, not wrong_html
    with warnings.catch_warnings(record=True):
        warnings.simplefilter("always")
        inputs = list(iter_evaluation_inputs(benchmark, html_root))

    assert len(inputs) == 1
    assert inputs[0].html_path is None


# ---------------------------------------------------------------------------
# Test 7 – paths resolve correctly on Windows-style absolute paths
# ---------------------------------------------------------------------------

def test_windows_absolute_path_parsing(tmp_path):
    benchmark = tmp_path / "benchmark"
    html_root = tmp_path / "benchmark_html"

    _make_sample(benchmark, "direct_gpt5_dcgen", "11",
                 devices=["win_chrome", "mac_safari"])
    _make_html(html_root, "direct_gpt5_dcgen", "11")

    # Pass as strings (simulating Windows absolute paths from CLI args)
    inputs = list(iter_evaluation_inputs(str(benchmark), str(html_root)))

    assert len(inputs) == 2  # two devices

    for inp in inputs:
        assert isinstance(inp.sample_dir, Path)
        assert isinstance(inp.device_dir, Path)
        assert isinstance(inp.html_path, Path)
        assert inp.html_path.exists()
        assert inp.screenshot_path is not None
        assert inp.screenshot_path.exists()


# ---------------------------------------------------------------------------
# Bonus – default html_root inference
# ---------------------------------------------------------------------------

def test_html_root_inferred_from_benchmark_root(tmp_path):
    # Layout:  tmp_path/benchmark/  and  tmp_path/benchmark_html/
    benchmark = tmp_path / "benchmark"
    html_root = tmp_path / "benchmark_html"

    _make_sample(benchmark, "direct_gpt5_dcgen", "11")
    _make_html(html_root, "direct_gpt5_dcgen", "11")

    # Call without html_root – should infer benchmark_root.parent / "benchmark_html"
    inputs = list(iter_evaluation_inputs(benchmark))

    assert len(inputs) == 1
    assert inputs[0].html_path == html_root / "direct_gpt5_dcgen" / "11.html"


# ---------------------------------------------------------------------------
# Bonus – sorting: numeric before g-prefix, numeric by integer value
# ---------------------------------------------------------------------------

def test_sample_id_sort_order(tmp_path):
    benchmark = tmp_path / "benchmark"
    html_root = tmp_path / "benchmark_html"

    for sid in ("210", "11", "g10", "g2"):
        _make_sample(benchmark, "method_x", sid)

    inputs = list(iter_evaluation_inputs(benchmark, html_root))
    sample_ids = [inp.sample_id for inp in inputs]

    # numeric ids first (11 before 210), then g-prefix (g2 before g10)
    assert sample_ids == ["11", "210", "g2", "g10"]
