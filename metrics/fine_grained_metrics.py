"""
Fine-grained visual metrics via Design2Code's visual_eval_v3_multi.

Provides block_match, text, position, color, fg_clip scores.
Design2Code path: D:/GitHub/Design2Code
"""

import gc
import os
import sys

import numpy as np

# Path to the Design2Code repo root (contains the Design2Code package).
_D2C_REPO = os.path.normpath(
    os.path.join(os.path.dirname(__file__), "..", "..", "..", "Design2Code")
)

# Directory to chdir into before calling visual_eval_v3_multi,
# so that its internal `os.system("python3 metrics/screenshot_single.py ...")` resolves correctly.
_D2C_PKG_DIR = os.path.join(_D2C_REPO, "Design2Code")

_visual_eval_func = None


def _load() -> None:
    global _visual_eval_func
    if _visual_eval_func is not None:
        return

    if _D2C_REPO not in sys.path:
        sys.path.insert(0, _D2C_REPO)

    # Patch removed in NumPy ≥ 2.0 — colormath still calls np.asscalar internally.
    if not hasattr(np, "asscalar"):
        np.asscalar = lambda value: value.item()

    from Design2Code.metrics.visual_score import visual_eval_v3_multi  # noqa: PLC0415
    _visual_eval_func = visual_eval_v3_multi


def fine_grained_similarity(reference_html_path: str, generated_html_path: str) -> dict | None:
    """
    Run Design2Code fine-grained evaluation on a single (reference, generated) pair.

    Returns a dict with keys:
      block_match, text, position, color, fg_clip, overall   (all floats, 0-1 range)

    Returns None on failure (error is printed to stdout).
    """
    _load()

    # Resolve to absolute paths BEFORE chdir, otherwise relative paths break.
    reference_html_path = os.path.abspath(reference_html_path)
    generated_html_path = os.path.abspath(generated_html_path)

    cwd = os.getcwd()
    old_path = os.environ.get("PATH", "")
    python_dir = os.path.dirname(sys.executable)

    try:
        os.environ["PATH"] = python_dir + os.pathsep + old_path
        if os.path.isdir(_D2C_PKG_DIR):
            os.chdir(_D2C_PKG_DIR)

        input_list = [[generated_html_path], reference_html_path]
        results = _visual_eval_func(input_list)
    except Exception as exc:
        print(f"[fine_grained] Error: {exc}")
        return None
    finally:
        os.chdir(cwd)
        os.environ["PATH"] = old_path
        gc.collect()

    if not results:
        return None

    result_stats = results[0]
    # result_stats: [sum_areas, final_score, (block_match, text, position, color, clip)]
    if len(result_stats) > 2 and isinstance(result_stats[2], (list, tuple)):
        scores = result_stats[2]
        return {
            "block_match": float(scores[0]),
            "text":        float(scores[1]),
            "position":    float(scores[2]),
            "color":       float(scores[3]),
            "fg_clip":     float(scores[4]),
            "overall":     float(result_stats[1]),
        }

    print(f"[fine_grained] Unexpected result format: {result_stats!r}")
    return None
