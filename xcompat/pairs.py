"""Pair construction and artifact validation."""

from __future__ import annotations

from pathlib import Path

from xcompat.envs import REFERENCE_ENV, TARGET_ENVS, branch_for, validate_environment_names
from xcompat.models import PageInput, PairContext


def build_pairs(page: PageInput, *, require_all_envs: bool = True) -> list[PairContext]:
    """Build the fixed eight win_chrome -> target pairs for one page."""
    validate_environment_names(page.environments.keys(), require_all=require_all_envs)

    if REFERENCE_ENV not in page.environments:
        raise ValueError(f"missing reference environment: {REFERENCE_ENV}")

    ref = page.environments[REFERENCE_ENV]
    pairs: list[PairContext] = []
    for target_name in TARGET_ENVS:
        if target_name not in page.environments:
            if require_all_envs:
                raise ValueError(f"missing target environment: {target_name}")
            continue
        pairs.append(
            PairContext(
                page_id=page.page_id,
                ref_env=ref,
                target_env=page.environments[target_name],
                branch=branch_for(target_name),
                metadata=page.metadata,
            )
        )
    return pairs


def artifact_skip_reason(pair: PairContext) -> str | None:
    """Return a skip reason when required artifacts are missing."""
    if not pair.ref_env.dom_path:
        return f"{pair.ref_name} missing DOM"
    if not pair.target_env.dom_path:
        return f"{pair.target_name} missing DOM"
    if not Path(pair.ref_env.dom_path).exists():
        return f"{pair.ref_name} DOM not found: {pair.ref_env.dom_path}"
    if not Path(pair.target_env.dom_path).exists():
        return f"{pair.target_name} DOM not found: {pair.target_env.dom_path}"
    return None

