"""End-to-end MVP pipeline for one page."""

from __future__ import annotations

from pathlib import Path
from typing import Iterable

from xcompat.aggregation import aggregate
from xcompat.loader import iter_bench_flat_pages
from xcompat.models import PairResult, PageInput
from xcompat.pairs import artifact_skip_reason, build_pairs
from xcompat.predicates import predict_leaf_labels
from xcompat.reporting import write_page_summary, write_pair_result
from xcompat.signals import extract_signals
from xcompat.taxonomy import LEAF_LABELS


DEFAULT_BENCH_ROOT = Path("benchmark/test_set/direct_gpt5_dcgen")


def _skipped_result(pair, reason: str) -> PairResult:
    labels = {label: None for label in LEAF_LABELS}
    return PairResult(
        page_id=pair.page_id,
        ref_env=pair.ref_name,
        target_env=pair.target_name,
        branch=pair.branch,
        status="skipped",
        labels=labels,
        parents=aggregate(labels),
        skip_reason=reason,
    )


def run_pair(pair, *, disabled_modules: object | None = None) -> PairResult:
    """Run one pair through signal extraction, predicates, and aggregation."""
    skip_reason = artifact_skip_reason(pair)
    if skip_reason:
        return _skipped_result(pair, skip_reason)

    signals = extract_signals(pair)
    labels, predicate_details = predict_leaf_labels(
        pair,
        signals,
        disabled_modules=disabled_modules,
    )
    parents = aggregate(labels)
    return PairResult(
        page_id=pair.page_id,
        ref_env=pair.ref_name,
        target_env=pair.target_name,
        branch=pair.branch,
        status="ok",
        labels=labels,
        parents=parents,
        predicates=predicate_details,
        evidence={"signals": {"flags": dict(signals.flags), "metrics": dict(signals.metrics)}},
    )


def run_page(
    page: PageInput,
    *,
    out_dir: str | Path | None = None,
    require_all_envs: bool = True,
    disabled_modules: object | None = None,
) -> list[PairResult]:
    """Run all fixed reference-target pairs for one page."""
    results = [
        run_pair(pair, disabled_modules=disabled_modules)
        for pair in build_pairs(page, require_all_envs=require_all_envs)
    ]

    if out_dir is not None:
        for result in results:
            write_pair_result(out_dir, result)
        write_page_summary(out_dir, page.page_id, results)

    return results


def run_pages(
    pages: Iterable[PageInput],
    *,
    out_dir: str | Path | None = None,
    require_all_envs: bool = True,
    disabled_modules: object | None = None,
) -> dict[str, list[PairResult]]:
    """Run multiple pages and return results keyed by page_id."""
    all_results: dict[str, list[PairResult]] = {}
    for page in pages:
        all_results[page.page_id] = run_page(
            page,
            out_dir=out_dir,
            require_all_envs=require_all_envs,
            disabled_modules=disabled_modules,
        )
    return all_results


def run_bench_flat(
    root_dir: str | Path = DEFAULT_BENCH_ROOT,
    *,
    out_dir: str | Path | None = None,
    require_all_envs: bool = True,
    disabled_modules: object | None = None,
) -> dict[str, list[PairResult]]:
    """Run a benchmark root with layout <root>/<page_id>/<env_name>/..."""
    return run_pages(
        iter_bench_flat_pages(root_dir),
        out_dir=out_dir,
        require_all_envs=require_all_envs,
        disabled_modules=disabled_modules,
    )

