"""CLI for page directories or benchmark roots."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from xcompat.loader import load_page_dir
from xcompat.modules import normalize_modules
from xcompat.pipeline import DEFAULT_BENCH_ROOT, run_bench_flat, run_page


DEFAULT_PAGE_DIR = DEFAULT_BENCH_ROOT / "61"
DEFAULT_OUT_DIR = Path("xcompat_output")
INPUT_ALIASES = {
    "test": Path("benchmark/test_set"),
    "test_set": Path("benchmark/test_set"),
    "empirical": Path("benchmark/empirical_set"),
    "empirical_set": Path("benchmark/empirical_set"),
}


def resolve_input_path(value: str | Path) -> Path:
    raw = str(value)
    return INPUT_ALIASES.get(raw.lower(), Path(raw))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m xcompat",
        description="Run binary cross-environment compatibility detection.",
    )
    parser.add_argument(
        "input",
        nargs="?",
        default=str(DEFAULT_PAGE_DIR),
        help=(
            "page directory, benchmark root, or split alias "
            f"(test, empirical), default: {DEFAULT_PAGE_DIR.as_posix()}"
        ),
    )
    parser.add_argument(
        "out_dir",
        nargs="?",
        default=str(DEFAULT_OUT_DIR),
        help=f"output directory, default: {DEFAULT_OUT_DIR.as_posix()}",
    )
    parser.add_argument(
        "--disable-module",
        "--disable-model",
        action="append",
        default=[],
        choices=("page", "page-level", "element", "element-level"),
        help="disable one analysis module for ablation runs",
    )
    args = parser.parse_args(list(sys.argv[1:] if argv is None else argv))

    input_path = resolve_input_path(args.input)
    out_dir = Path(args.out_dir) if args.out_dir else None
    disabled_modules = normalize_modules(args.disable_module)

    if not input_path.exists():
        parser.error(
            f"input path not found: {input_path}. "
            "Run from the repository root or pass a repository-relative path."
        )

    if (input_path / "win_chrome").is_dir():
        page = load_page_dir(input_path)
        results = run_page(page, out_dir=out_dir, disabled_modules=disabled_modules)
        payload = [result.to_dict() for result in results]
    else:
        results_by_page = run_bench_flat(
            input_path,
            out_dir=out_dir,
            disabled_modules=disabled_modules,
        )
        payload = {
            "pages": len(results_by_page),
            "pairs": sum(len(results) for results in results_by_page.values()),
            "disabled_modules": list(disabled_modules),
            "results": {
                page_id: [result.to_dict() for result in results]
                for page_id, results in results_by_page.items()
            },
        }

    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
