"""Element-level taxonomy predicates for the MVP pipeline."""

from __future__ import annotations

from xcompat.models import PairContext, PredicateResult, SignalBundle


def has_image_size_distortion(pair: PairContext, signals: SignalBundle) -> PredicateResult:
    """B1 old XDI size logic: eligible element aspect ratio changed."""
    label = "B1-Image Size Distortion"
    if pair.branch == "XBI":
        return PredicateResult(
            label=label,
            value=0,
            reason="size comparison disabled for XBI",
            evidence={"branch": pair.branch},
        )

    size_diff = signals.flag("size_diff")
    if size_diff is True:
        return PredicateResult(
            label=label,
            value=1,
            reason="eligible element aspect ratio changed",
            evidence={
                "size_diff_count": signals.metrics.get("size_diff_count"),
                "size_diff_examples": signals.metrics.get("size_diff_examples", []),
            },
        )
    if size_diff is None:
        return PredicateResult(
            label=label,
            value=None,
            confidence=0.0,
            reason="missing size_diff signal",
            evidence={"size_diff": None},
        )
    return PredicateResult(
        label=label,
        value=0,
        reason="no eligible element aspect ratio change",
        evidence={
            "size_diff_checked": signals.metrics.get("size_diff_checked"),
            "size_diff_count": signals.metrics.get("size_diff_count"),
            "size_diff_suppressed_examples": signals.metrics.get("size_diff_suppressed_examples", []),
        },
    )


def has_visibility_failure(pair: PairContext, signals: SignalBundle) -> PredicateResult:
    """B2: ref visible/non-zero element becomes hidden or zero-width in target."""
    label = "B2-Visibility Failure"
    visibility_diff = signals.flag("visibility_diff")
    if visibility_diff is True:
        return PredicateResult(
            label=label,
            value=1,
            reason="target element hidden or width became zero",
            evidence={
                "visibility_diff_count": signals.metrics.get("visibility_diff_count"),
                "hidden_examples": signals.metrics.get("hidden_examples", []),
                "zero_width_examples": signals.metrics.get("zero_width_examples", []),
            },
        )
    if visibility_diff is None:
        return PredicateResult(
            label=label,
            value=None,
            confidence=0.0,
            reason="missing visibility_diff signal",
            evidence={"visibility_diff": None},
        )
    return PredicateResult(
        label=label,
        value=0,
        reason="no target hidden or zero-width matched element",
        evidence={
            "visibility_diff_checked": signals.metrics.get("visibility_diff_checked"),
            "visibility_diff_count": signals.metrics.get("visibility_diff_count"),
            "visibility_diff_suppressed_examples": signals.metrics.get("visibility_diff_suppressed_examples", []),
        },
    )


def has_appearance_deviation(pair: PairContext, signals: SignalBundle) -> PredicateResult:
    """B3: conservative XBI native select appearance drift predicate."""
    label = "B3-Appearance Deviation"
    if pair.branch != "XBI":
        return PredicateResult(
            label=label,
            value=0,
            reason=f"not applicable for {pair.branch}",
            evidence={"branch": pair.branch},
        )

    appearance_diff = signals.flag("appearance_diff")
    if appearance_diff is True:
        return PredicateResult(
            label=label,
            value=1,
            reason="native select appearance collapse detected",
            evidence={
                "appearance_diff_count": signals.metrics.get("appearance_diff_count"),
                "appearance_diff_rule": signals.metrics.get("appearance_diff_rule"),
                "appearance_diff_target": signals.metrics.get("appearance_diff_target"),
                "appearance_diff_examples": signals.metrics.get("appearance_diff_examples", []),
            },
        )
    if appearance_diff is None:
        return PredicateResult(
            label=label,
            value=None,
            confidence=0.0,
            reason="missing appearance_diff signal",
            evidence={"appearance_diff": None},
        )
    return PredicateResult(
        label=label,
        value=0,
        reason="no conservative XBI appearance drift",
        evidence={
            "appearance_diff_checked": signals.metrics.get("appearance_diff_checked"),
            "appearance_diff_count": signals.metrics.get("appearance_diff_count"),
            "appearance_diff_rule": signals.metrics.get("appearance_diff_rule"),
            "appearance_diff_target": signals.metrics.get("appearance_diff_target"),
        },
    )

