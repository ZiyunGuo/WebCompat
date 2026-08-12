"""MVP framework for pairwise cross-environment compatibility checks."""

from xcompat.envs import ALL_ENVS, REFERENCE_ENV, TARGET_ENVS, branch_for
from xcompat.models import (
    EnvironmentInput,
    PageInput,
    PairContext,
    PairResult,
    PredicateResult,
    SignalBundle,
)
from xcompat.pipeline import run_bench_flat, run_page, run_pages

__all__ = [
    "ALL_ENVS",
    "REFERENCE_ENV",
    "TARGET_ENVS",
    "branch_for",
    "EnvironmentInput",
    "PageInput",
    "PairContext",
    "PairResult",
    "PredicateResult",
    "SignalBundle",
    "run_bench_flat",
    "run_page",
    "run_pages",
]

