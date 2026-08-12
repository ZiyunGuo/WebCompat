"""Page-level taxonomy predicates.

These are MVP predicates. They consume normalized signal flags and deliberately
avoid hard-coded DOM/screenshot heuristics until the pipeline is stable.
"""

from __future__ import annotations

from xcompat.models import PairContext, PredicateResult, SignalBundle

A11_MOBILE_DESKTOP_VIEWPORT_MIN = 800.0
A11_CONTENT_FILL_RIGHT_MIN = 0.75
A12_MOBILE_WIDE_CONTENT_FILL_MIN = 2.0
A12_DESKTOP_OVERFLOW_FILL_MIN = 1.1


def is_viewport_shrink_to_fit(pair: PairContext, signals: SignalBundle) -> PredicateResult:
    """A1.1: missing device-width viewport meta plus desktop-width viewport.

    XDI only. Trigger when the target mobile environment does not declare
    ``width=device-width``, renders with a desktop viewport width (>800), the
    content fills the horizontal viewport (fill_right >= 0.75 when fill can be
    computed), and there is no horizontal overflow.
    """
    label = "A1.1-Viewport_Shrink-to-Fit"
    if pair.branch != "XDI":
        return PredicateResult(
            label=label,
            value=0,
            reason=f"not applicable for {pair.branch}",
            evidence={"branch": pair.branch},
        )

    target_width = signals.metrics.get("target_viewport_width")
    try:
        target_width = float(target_width)
    except (TypeError, ValueError):
        return PredicateResult(
            label=label,
            value=0,
            reason="missing target viewport width",
            evidence={"target_viewport_width": signals.metrics.get("target_viewport_width")},
        )

    if target_width <= A11_MOBILE_DESKTOP_VIEWPORT_MIN:
        return PredicateResult(
            label=label,
            value=0,
            reason="target viewport is not desktop-width",
            evidence={
                "target_viewport_width": target_width,
                "threshold": A11_MOBILE_DESKTOP_VIEWPORT_MIN,
            },
        )

    if signals.flag("target_has_device_width_meta") is True:
        return PredicateResult(
            label=label,
            value=0,
            reason="device-width viewport meta exists; route to A1.2",
            evidence={
                "target_viewport_width": target_width,
                "target_has_device_width_meta": True,
            },
        )

    fill = signals.metrics.get("target_content_fill")
    fill_right = fill.get("fill_right") if isinstance(fill, dict) else None
    if fill_right is not None and float(fill_right) < A11_CONTENT_FILL_RIGHT_MIN:
        return PredicateResult(
            label=label,
            value=0,
            reason="content does not fill the desktop-width viewport",
            evidence={
                "target_viewport_width": target_width,
                "fill_right": fill_right,
                "fill_right_min": A11_CONTENT_FILL_RIGHT_MIN,
            },
        )

    if signals.flag("horizontal_overflow") is True:
        return PredicateResult(
            label=label,
            value=0,
            reason="horizontal overflow is routed to A1.2",
            evidence={
                "target_viewport_width": target_width,
                "fill_right": fill_right,
                "horizontal_overflow": True,
            },
        )

    return PredicateResult(
        label=label,
        value=1,
        reason="desktop-width viewport with horizontally filled content",
        evidence={
            "target_viewport_width": target_width,
            "fill_right": fill_right,
            "horizontal_overflow": bool(signals.flag("horizontal_overflow")),
            "target_has_device_width_meta": bool(signals.flag("target_has_device_width_meta")),
        },
    )


def is_initial_scale_mismatch(pair: PairContext, signals: SignalBundle) -> PredicateResult:
    """A1.2: the page uses the wrong horizontal scale in a mobile target.

    The main case is a mobile target that still reports a desktop-width viewport
    even though a device-width viewport meta tag exists. The benchmark also has
    cases where the viewport is mobile-width but the rendered content remains
    much wider than the viewport; those are handled by the mobile-wide-content
    branch below.
    """
    label = "A1.2-Initial_Scale_Mismatch"
    if pair.branch != "XDI":
        return PredicateResult(
            label=label,
            value=0,
            reason=f"not applicable for {pair.branch}",
            evidence={"branch": pair.branch},
        )

    target_width = signals.metrics.get("target_viewport_width")
    try:
        target_width = float(target_width)
    except (TypeError, ValueError):
        return PredicateResult(
            label=label,
            value=0,
            reason="missing target viewport width",
            evidence={"target_viewport_width": signals.metrics.get("target_viewport_width")},
        )

    fill = signals.metrics.get("target_content_fill")
    fill_right = fill.get("fill_right") if isinstance(fill, dict) else None

    if target_width <= A11_MOBILE_DESKTOP_VIEWPORT_MIN:
        if (
            signals.flag("target_has_device_width_meta") is True
            and signals.flag("viewport_overflow") is True
            and fill_right is not None
            and float(fill_right) >= A12_MOBILE_WIDE_CONTENT_FILL_MIN
        ):
            return PredicateResult(
                label=label,
                value=1,
                reason="mobile-width viewport but content remains much wider than the viewport",
                evidence={
                    "target_viewport_width": target_width,
                    "target_has_device_width_meta": True,
                    "viewport_overflow": True,
                    "fill_right": fill_right,
                    "fill_right_min": A12_MOBILE_WIDE_CONTENT_FILL_MIN,
                },
            )
        return PredicateResult(
            label=label,
            value=0,
            reason="target viewport is mobile-width and wide-content evidence is absent",
            evidence={
                "target_viewport_width": target_width,
                "threshold": A11_MOBILE_DESKTOP_VIEWPORT_MIN,
                "target_has_device_width_meta": bool(signals.flag("target_has_device_width_meta")),
                "viewport_overflow": bool(signals.flag("viewport_overflow")),
                "fill_right": fill_right,
                "fill_right_min": A12_MOBILE_WIDE_CONTENT_FILL_MIN,
            },
        )

    if signals.flag("target_has_device_width_meta") is not True:
        if (
            signals.flag("horizontal_overflow") is True
            and fill_right is not None
            and float(fill_right) >= A12_DESKTOP_OVERFLOW_FILL_MIN
        ):
            return PredicateResult(
                label=label,
                value=1,
                reason="desktop-width mobile target has strong horizontal overflow",
                evidence={
                    "target_viewport_width": target_width,
                    "target_has_device_width_meta": bool(signals.flag("target_has_device_width_meta")),
                    "horizontal_overflow": True,
                    "fill_right": fill_right,
                    "fill_right_min": A12_DESKTOP_OVERFLOW_FILL_MIN,
                },
            )
        return PredicateResult(
            label=label,
            value=0,
            reason="device-width viewport meta is missing and overflow evidence is weak",
            evidence={
                "target_viewport_width": target_width,
                "target_has_device_width_meta": bool(signals.flag("target_has_device_width_meta")),
                "horizontal_overflow": bool(signals.flag("horizontal_overflow")),
                "fill_right": fill_right,
                "fill_right_min": A12_DESKTOP_OVERFLOW_FILL_MIN,
            },
        )

    return PredicateResult(
        label=label,
        value=1,
        reason="device-width viewport meta exists but target viewport is desktop-width",
        evidence={
            "target_viewport_width": target_width,
            "target_has_device_width_meta": True,
            "image_column_similarity": None,
            "image_auxiliary_check": "not implemented",
        },
    )


def has_whitespace_anomaly(pair: PairContext, signals: SignalBundle) -> PredicateResult:
    """A1.3 may apply to either branch; absent signal means insufficient evidence."""
    label = "A1.3-WhiteSpace_Anomaly"
    flag = signals.flag("whitespace_anomaly")
    if flag is None:
        return PredicateResult(
            label=label,
            value=None,
            confidence=0.0,
            reason="missing signal: whitespace_anomaly",
            evidence={
                "signal": "whitespace_anomaly",
                "whitespace_image_check": signals.metrics.get("whitespace_image_check"),
            },
        )

    return PredicateResult(
        label=label,
        value=1 if flag else 0,
        reason=f"signal whitespace_anomaly={flag}",
        evidence={
            "signal": "whitespace_anomaly",
            "value": flag,
            "whitespace_image_check": signals.metrics.get("whitespace_image_check"),
            "whitespace_rule": signals.metrics.get("whitespace_rule"),
            "ref_whitespace_scan": signals.metrics.get("ref_whitespace_scan"),
            "target_whitespace_scan": signals.metrics.get("target_whitespace_scan"),
            "ref_content_vertical_scan": signals.metrics.get("ref_content_vertical_scan"),
            "target_content_vertical_scan": signals.metrics.get("target_content_vertical_scan"),
            "height_growth": signals.metrics.get("height_growth"),
            "bottom_run_ratio_delta": signals.metrics.get("bottom_run_ratio_delta"),
            "max_body_run_ratio_delta": signals.metrics.get("max_body_run_ratio_delta"),
            "content_top_ratio_delta": signals.metrics.get("content_top_ratio_delta"),
        },
    )


def has_page_overflow(pair: PairContext, signals: SignalBundle) -> PredicateResult:
    """A2.1 overflow.

    XDI only. The XDI registry runs this only in the viewport<800 branch, and
    the predicate fires on root viewport overflow from the first DOM line:
    scroll.hasHorizontalOverflow.
    """
    label = "A2.1-Overflow"
    if pair.branch != "XDI":
        return PredicateResult(
            label=label,
            value=0,
            reason=f"not applicable for {pair.branch}",
            evidence={"branch": pair.branch},
        )

    if signals.flag("page_overflow") is True:
        return PredicateResult(
            label=label,
            value=1,
            reason="explicit page_overflow signal",
            evidence={"page_overflow": True},
        )

    viewport_overflow = signals.flag("viewport_overflow")
    if viewport_overflow is True:
        return PredicateResult(
            label=label,
            value=1,
            reason="root hasHorizontalOverflow detected",
            evidence={
                "viewport_overflow": bool(viewport_overflow),
            },
        )

    if viewport_overflow is None:
        return PredicateResult(
            label=label,
            value=None,
            confidence=0.0,
            reason="missing viewport overflow signal",
            evidence={
                "viewport_overflow": None,
            },
        )

    return PredicateResult(
        label=label,
        value=0,
        reason="root hasHorizontalOverflow is false",
        evidence={
            "viewport_overflow": bool(viewport_overflow),
        },
    )


def has_page_overlap(pair: PairContext, signals: SignalBundle) -> PredicateResult:
    """A2.2 overlap from sibling-only overlap pairs. XDI only."""
    label = "A2.2-Overlap"
    if pair.branch != "XDI":
        return PredicateResult(
            label=label,
            value=0,
            reason=f"not applicable for {pair.branch}",
            evidence={"branch": pair.branch},
        )

    if signals.flag("page_overlap") is True:
        return PredicateResult(
            label=label,
            value=1,
            reason="explicit page_overlap signal",
            evidence={"page_overlap": True},
        )

    sibling_overlap = signals.flag("sibling_overlap")
    count = signals.metrics.get("sibling_overlap_pair_count")
    if sibling_overlap is True:
        return PredicateResult(
            label=label,
            value=1,
            reason="sibling overlap detected",
            evidence={
                "sibling_overlap_pair_count": count,
                "raw_sibling_overlap_pair_count": signals.metrics.get("raw_sibling_overlap_pair_count"),
                "block_sibling_overlap_pair_count": signals.metrics.get("block_sibling_overlap_pair_count"),
                "nav_sibling_overlap_pair_count": signals.metrics.get("nav_sibling_overlap_pair_count"),
                "sibling_overlap_examples": signals.metrics.get("sibling_overlap_examples", []),
                "target_sibling_overlap_pair_count": signals.metrics.get("target_sibling_overlap_pair_count"),
                "ref_sibling_overlap_pair_count": signals.metrics.get("ref_sibling_overlap_pair_count"),
            },
        )

    if sibling_overlap is None:
        return PredicateResult(
            label=label,
            value=None,
            confidence=0.0,
            reason="missing sibling overlap signal",
            evidence={"sibling_overlap_pair_count": None},
        )

    return PredicateResult(
        label=label,
        value=0,
        reason="no sibling overlap",
        evidence={
            "sibling_overlap_pair_count": count,
            "raw_sibling_overlap_pair_count": signals.metrics.get("raw_sibling_overlap_pair_count"),
            "block_sibling_overlap_pair_count": signals.metrics.get("block_sibling_overlap_pair_count"),
            "nav_sibling_overlap_pair_count": signals.metrics.get("nav_sibling_overlap_pair_count"),
            "sibling_overlap_suppressed_examples": signals.metrics.get("sibling_overlap_suppressed_examples", []),
            "target_sibling_overlap_pair_count": signals.metrics.get("target_sibling_overlap_pair_count"),
            "ref_sibling_overlap_pair_count": signals.metrics.get("ref_sibling_overlap_pair_count"),
        },
    )

