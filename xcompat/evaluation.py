"""Offline evaluation for xcompat predictions.

This module is intentionally separate from loader/signals/pipeline because it
reads page-level ground truth JSON files. Detection code must not import it.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from xcompat.aggregation import aggregate
from xcompat.envs import TARGET_ENVS
from xcompat.pipeline import DEFAULT_BENCH_ROOT, run_bench_flat
from xcompat.taxonomy import LEAF_LABELS


def _as_int(value: Any) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return int(value)
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _flatten_gt_issues(issues: Mapping[str, Any]) -> dict[str, int | None]:
    issues = issues or {}
    page = issues.get("A-Page-Level", {}) or {}
    a1 = page.get("A1-Scaling_Incompatibility", {}) or {}
    a2 = page.get("A2-Responsive_Layout_Failure", {}) or {}
    b = issues.get("B-Element", {}) or {}
    return {
        "A1.1-Viewport_Shrink-to-Fit": _as_int(a1.get("A1.1-Viewport_Shrink-to-Fit", 0)),
        "A1.2-Initial_Scale_Mismatch": _as_int(a1.get("A1.2-Initial_Scale_Mismatch", 0)),
        "A1.3-WhiteSpace_Anomaly": _as_int(a1.get("A1.3-WhiteSpace_Anomaly", 0)),
        "A2.1-Overflow": _as_int(a2.get("A2.1-Overflow", 0)),
        "A2.2-Overlap": _as_int(a2.get("A2.2-Overlap", 0)),
        "B1-Image Size Distortion": _as_int(b.get("B1-Image Size Distortion", 0)),
        "B2-Visibility Failure": _as_int(b.get("B2-Visibility Failure", 0)),
        "B3-Appearance Deviation": _as_int(b.get("B3-Appearance Deviation", 0)),
    }


def _find_gt_json(page_dir: Path) -> Path | None:
    candidates = sorted(path for path in page_dir.glob("*.json") if path.is_file())
    if not candidates:
        return None
    exact = page_dir / f"{page_dir.name.split('__')[-1]}.json"
    if exact.exists():
        return exact
    return candidates[0]


def read_gt_for_bench_flat(root_dir: str | Path) -> dict[str, dict[str, dict[str, int | None]]]:
    """Read GT labels by page directory id and target environment."""
    root = Path(root_dir)
    out: dict[str, dict[str, dict[str, int | None]]] = {}
    for page_dir in sorted(path for path in root.iterdir() if path.is_dir()):
        gt_path = _find_gt_json(page_dir)
        if gt_path is None:
            continue
        try:
            page_obj = json.loads(gt_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        envs = ((page_obj.get("annotation") or {}).get("environments") or {})
        page_gt: dict[str, dict[str, int | None]] = {}
        for env_name in TARGET_ENVS:
            env = envs.get(env_name)
            if not isinstance(env, Mapping):
                continue
            labels = _flatten_gt_issues(env.get("issues", {}) or {})
            page_gt[env_name] = {**labels, **aggregate(labels)}
        out[page_dir.name] = page_gt
    return out


@dataclass(frozen=True)
class BinaryCounts:
    tp: int = 0
    fp: int = 0
    tn: int = 0
    fn: int = 0

    def add(self, pred: bool, gt: bool) -> "BinaryCounts":
        return BinaryCounts(
            tp=self.tp + int(pred and gt),
            fp=self.fp + int(pred and not gt),
            tn=self.tn + int((not pred) and (not gt)),
            fn=self.fn + int((not pred) and gt),
        )

    def metrics(self) -> dict[str, float | int]:
        precision = self.tp / (self.tp + self.fp) if (self.tp + self.fp) else 0.0
        recall = self.tp / (self.tp + self.fn) if (self.tp + self.fn) else 0.0
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
        total = self.tp + self.fp + self.tn + self.fn
        acc = (self.tp + self.tn) / total if total else 0.0
        return {
            "precision": precision,
            "recall": recall,
            "f1": f1,
            "accuracy": acc,
            "tp": self.tp,
            "fp": self.fp,
            "tn": self.tn,
            "fn": self.fn,
            "n": total,
        }


def _positive(values: Mapping[str, int | None]) -> bool:
    if values.get("Incompatibility") == 1:
        return True
    return any(values.get(label) == 1 for label in LEAF_LABELS)


def _prediction_positive(result) -> bool:
    value = result.binary_prediction()
    return value == 1


def evaluate_bench_flat(
    root_dir: str | Path = DEFAULT_BENCH_ROOT,
    *,
    disabled_modules: object | None = None,
) -> dict[str, Any]:
    """Run xcompat on bench_flat and compare with page-level GT JSON."""
    predictions = run_bench_flat(root_dir, disabled_modules=disabled_modules)
    gt = read_gt_for_bench_flat(root_dir)

    pair_counts = BinaryCounts()
    page_counts = BinaryCounts()
    missing_gt: list[dict[str, str]] = []

    for page_id, page_results in predictions.items():
        page_pred_positive = False
        page_gt_positive = False
        page_has_gt = False

        for result in page_results:
            env_gt = gt.get(page_id, {}).get(result.target_env)
            if env_gt is None:
                missing_gt.append({"page_id": page_id, "target_env": result.target_env})
                continue

            pred_positive = _prediction_positive(result)
            gt_positive = _positive(env_gt)
            pair_counts = pair_counts.add(pred_positive, gt_positive)
            page_pred_positive = page_pred_positive or pred_positive
            page_gt_positive = page_gt_positive or gt_positive
            page_has_gt = True

        if page_has_gt:
            page_counts = page_counts.add(page_pred_positive, page_gt_positive)

    return {
        "pairwise": pair_counts.metrics(),
        "page": page_counts.metrics(),
        "missing_gt": missing_gt,
    }

