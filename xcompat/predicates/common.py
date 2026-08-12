"""Small helpers shared by MVP predicates."""

from __future__ import annotations

from xcompat.models import PairContext, PredicateResult, SignalBundle


def result_from_flag(
    *,
    label: str,
    signal_name: str,
    pair: PairContext,
    signals: SignalBundle,
    branches: set[str] | None = None,
) -> PredicateResult:
    """Map one boolean signal flag to a PredicateResult.

    If the predicate is not meaningful for the current branch, return 0.
    If the branch is applicable but the signal is absent, return None.
    """
    if branches is not None and pair.branch not in branches:
        return PredicateResult(
            label=label,
            value=0,
            reason=f"not applicable for {pair.branch}",
            evidence={"branch": pair.branch},
        )

    flag = signals.flag(signal_name)
    if flag is None:
        return PredicateResult(
            label=label,
            value=None,
            confidence=0.0,
            reason=f"missing signal: {signal_name}",
            evidence={"signal": signal_name},
        )

    return PredicateResult(
        label=label,
        value=1 if flag else 0,
        reason=f"signal {signal_name}={flag}",
        evidence={"signal": signal_name, "value": flag},
    )

