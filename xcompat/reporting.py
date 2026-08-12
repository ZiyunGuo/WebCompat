"""JSON reporting helpers."""

from __future__ import annotations

import json
from pathlib import Path

from xcompat.models import PairResult


def pair_result_path(out_dir: str | Path, result: PairResult) -> Path:
    return Path(out_dir) / result.page_id / f"{result.ref_env}_VS_{result.target_env}.json"


def write_pair_result(out_dir: str | Path, result: PairResult) -> Path:
    path = pair_result_path(out_dir, result)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def write_page_summary(out_dir: str | Path, page_id: str, results: list[PairResult]) -> Path:
    path = Path(out_dir) / page_id / "summary.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "page_id": page_id,
        "pairs": [result.to_dict() for result in results],
        "skipped": [
            result.to_dict()
            for result in results
            if result.status == "skipped"
        ],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path

