"""
Benchmark directory discovery for evaluation inputs.

Directory layout expected:
    benchmark_root/
        {method}/
            {sample_id}/          # sample_id matches ^\\d+$ or ^g\\d+$
                {sample_id}.json
                {device}/
                    elements.jsonl
                    meta.json
                    screenshot.png
                    segments/
                        segments_long.png
                        segments_long_stitch_meta.json

    html_root/
        {method}/
            {sample_id}.html      # generated HTML
"""

import logging
import re
import warnings
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

logger = logging.getLogger(__name__)

EXCLUDED_TOP_LEVEL_DIRS: frozenset[str] = frozenset({
    "cleaned_by_validity",
    "filtered_out_invalid_validity",
    "moved_out_device2",
    "moved_out_invalid_validity",
})

_SAMPLE_ID_RE = re.compile(r"^\d+$|^g\d+$")

_DEVICE_SIGNAL_FILES = ("elements.jsonl", "meta.json", "screenshot.png")


@dataclass
class EvaluationInput:
    method: str
    sample_id: str
    device: str
    sample_dir: Path
    device_dir: Path
    html_path: Path | None
    sample_meta_path: Path | None
    elements_path: Path | None
    device_meta_path: Path | None
    screenshot_path: Path | None
    long_screenshot_path: Path | None
    long_stitch_meta_path: Path | None


def _sample_id_sort_key(sid: str) -> tuple:
    if sid.isdigit():
        return (0, int(sid))
    if sid.startswith("g") and sid[1:].isdigit():
        return (1, int(sid[1:]))
    return (2, sid)


def _has_device_signal(device_dir: Path) -> bool:
    """Return True if the directory contains at least one expected benchmark file."""
    return (
        any((device_dir / f).exists() for f in _DEVICE_SIGNAL_FILES)
        or (device_dir / "segments").is_dir()
    )


def _is_valid_method_dir(path: Path) -> bool:
    """A method directory must contain at least one valid sample directory."""
    for child in path.iterdir():
        if not child.is_dir():
            continue
        if not _SAMPLE_ID_RE.match(child.name):
            continue
        for sub in child.iterdir():
            if sub.is_dir() and _has_device_signal(sub):
                return True
    return False


def iter_evaluation_inputs(
    benchmark_root: Path,
    html_root: Path | None = None,
) -> Iterator[EvaluationInput]:
    """
    Yield one EvaluationInput per (method, sample_id, device) triple found
    under benchmark_root.

    Args:
        benchmark_root: Root directory containing method result directories.
        html_root: Root directory containing generated HTML files.
            Defaults to benchmark_root.parent / "benchmark_html".
    """
    benchmark_root = Path(benchmark_root)
    if html_root is None:
        html_root = benchmark_root.parent / "benchmark_html"
    else:
        html_root = Path(html_root)

    method_dirs = sorted(
        (
            d for d in benchmark_root.iterdir()
            if d.is_dir()
            and d.name not in EXCLUDED_TOP_LEVEL_DIRS
            and not d.name.startswith(".")
            and not d.name.startswith("tmp")
        ),
        key=lambda d: d.name,
    )

    for method_dir in method_dirs:
        if not _is_valid_method_dir(method_dir):
            continue
        method = method_dir.name

        sample_dirs = sorted(
            (
                d for d in method_dir.iterdir()
                if d.is_dir() and _SAMPLE_ID_RE.match(d.name)
            ),
            key=lambda d: _sample_id_sort_key(d.name),
        )

        for sample_dir in sample_dirs:
            sample_id = sample_dir.name

            sample_meta = sample_dir / f"{sample_id}.json"
            sample_meta_path = sample_meta if sample_meta.exists() else None

            expected_html = html_root / method / f"{sample_id}.html"
            if expected_html.exists():
                html_path: Path | None = expected_html
            else:
                warnings.warn(
                    f"HTML not found: method={method!r}, sample_id={sample_id!r}, "
                    f"expected={expected_html}"
                )
                html_path = None

            device_dirs = sorted(
                (d for d in sample_dir.iterdir() if d.is_dir()),
                key=lambda d: d.name,
            )

            for device_dir in device_dirs:
                device = device_dir.name

                if not _has_device_signal(device_dir):
                    warnings.warn(
                        f"Device directory has no recognised benchmark files and "
                        f"will be skipped: {device_dir}"
                    )
                    continue

                elements = device_dir / "elements.jsonl"
                device_meta = device_dir / "meta.json"
                screenshot = device_dir / "screenshot.png"
                segments_dir = device_dir / "segments"
                long_shot = segments_dir / "segments_long.png"
                long_meta = segments_dir / "segments_long_stitch_meta.json"

                yield EvaluationInput(
                    method=method,
                    sample_id=sample_id,
                    device=device,
                    sample_dir=sample_dir,
                    device_dir=device_dir,
                    html_path=html_path,
                    sample_meta_path=sample_meta_path,
                    elements_path=elements if elements.exists() else None,
                    device_meta_path=device_meta if device_meta.exists() else None,
                    screenshot_path=screenshot if screenshot.exists() else None,
                    long_screenshot_path=long_shot if long_shot.exists() else None,
                    long_stitch_meta_path=long_meta if long_meta.exists() else None,
                )
