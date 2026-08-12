"""Predicate registration and leaf prediction."""

from __future__ import annotations

from collections.abc import Callable

from xcompat.models import PairContext, PredicateResult, SignalBundle
from xcompat.modules import enabled_leaf_labels
from xcompat.taxonomy import B3_LABEL, LEAF_LABELS

PredicateFn = Callable[[PairContext, SignalBundle], PredicateResult]


A11 = "A1.1-Viewport_Shrink-to-Fit"
A12 = "A1.2-Initial_Scale_Mismatch"
A13 = "A1.3-WhiteSpace_Anomaly"
A21 = "A2.1-Overflow"
A22 = "A2.2-Overlap"
B1 = "B1-Image Size Distortion"
B2 = "B2-Visibility Failure"


class PredicateRegistry:
    """Explicit label -> predicate mapping."""

    def __init__(self) -> None:
        self._items: dict[str, PredicateFn] = {}

    def register(self, label: str, predicate: PredicateFn) -> None:
        if label not in LEAF_LABELS:
            raise ValueError(f"unknown taxonomy label: {label}")
        self._items[label] = predicate

    def get(self, label: str) -> PredicateFn | None:
        return self._items.get(label)

    def labels(self) -> tuple[str, ...]:
        return tuple(self._items.keys())


def build_default_registry(disabled_modules: object | None = None) -> PredicateRegistry:
    from xcompat.predicates.element import (
        has_appearance_deviation,
        has_image_size_distortion,
        has_visibility_failure,
    )
    from xcompat.predicates.page import (
        has_page_overlap,
        has_page_overflow,
        has_whitespace_anomaly,
        is_initial_scale_mismatch,
        is_viewport_shrink_to_fit,
    )

    registry = PredicateRegistry()
    enabled = set(enabled_leaf_labels(disabled_modules))
    predicates = {
        "A1.1-Viewport_Shrink-to-Fit": is_viewport_shrink_to_fit,
        "A1.2-Initial_Scale_Mismatch": is_initial_scale_mismatch,
        "A1.3-WhiteSpace_Anomaly": has_whitespace_anomaly,
        "A2.1-Overflow": has_page_overflow,
        "A2.2-Overlap": has_page_overlap,
        "B1-Image Size Distortion": has_image_size_distortion,
        "B2-Visibility Failure": has_visibility_failure,
        "B3-Appearance Deviation": has_appearance_deviation,
    }
    for label, predicate in predicates.items():
        if label in enabled:
            registry.register(label, predicate)
    return registry


def predict_leaf_labels(
    pair: PairContext,
    signals: SignalBundle,
    registry: PredicateRegistry | None = None,
    *,
    disabled_modules: object | None = None,
) -> tuple[dict[str, int | None], dict[str, PredicateResult]]:
    """Run all leaf predicates."""
    registry = registry or build_default_registry(disabled_modules=disabled_modules)
    if pair.branch == "XDI":
        return _predict_xdi_leaf_labels(pair, signals, registry)

    labels: dict[str, int | None] = {}
    details: dict[str, PredicateResult] = {}

    for label in LEAF_LABELS:
        predicate = registry.get(label)
        if predicate is None:
            labels[label] = None
            continue
        result = predicate(pair, signals)
        labels[label] = result.value
        details[label] = result

    return labels, details


def _forced(label: str, value: int | None, reason: str, **evidence) -> PredicateResult:
    return PredicateResult(
        label=label,
        value=value,
        confidence=1.0 if value is not None else 0.0,
        reason=reason,
        evidence=evidence,
    )


def _run(label: str, pair: PairContext, signals: SignalBundle, registry: PredicateRegistry) -> PredicateResult:
    predicate = registry.get(label)
    if predicate is None:
        return _forced(label, None, "analysis module disabled or no predicate registered")
    return predicate(pair, signals)


def _set(
    labels: dict[str, int | None],
    details: dict[str, PredicateResult],
    result: PredicateResult,
) -> None:
    labels[result.label] = result.value
    details[result.label] = result


def _set_forced_if_enabled(
    labels: dict[str, int | None],
    details: dict[str, PredicateResult],
    registry: PredicateRegistry,
    label: str,
    value: int | None,
    reason: str,
    **evidence,
) -> None:
    if registry.get(label) is None:
        value = None
        reason = "analysis module disabled or no predicate registered"
        evidence = {}
    _set(labels, details, _forced(label, value, reason, **evidence))


def _predict_xdi_leaf_labels(
    pair: PairContext,
    signals: SignalBundle,
    registry: PredicateRegistry,
) -> tuple[dict[str, int | None], dict[str, PredicateResult]]:
    """Apply XDI's top-level responsive gate before leaf predicates.

    If responsive_passed is true, A2/B1/B2 may fire, and A1.2 may still fire
    when the viewport is mobile-width but the content remains much wider than
    the viewport.
    If responsive_passed is false, only A1.1/A1.2/A1.3 may fire.
    A1.1 and A1.2 are mutually exclusive; A1.1 has priority when both
    underlying signals are present. A1.3 may only fire when A1.1 fires.
    """
    labels: dict[str, int | None] = {label: None for label in LEAF_LABELS}
    details: dict[str, PredicateResult] = {}
    responsive_passed = signals.flag("responsive_passed")

    if responsive_passed is None:
        for label in LEAF_LABELS:
            if label == B3_LABEL:
                continue
            _set_forced_if_enabled(
                labels,
                details,
                registry,
                label,
                None,
                "missing XDI gate: responsive_passed",
                gate="responsive_passed",
            )
        return labels, details

    if responsive_passed:
        for label in (A11, A13):
            _set_forced_if_enabled(
                labels,
                details,
                registry,
                label,
                0,
                "XDI responsive layout passed; A1 labels disabled",
                responsive_passed=True,
            )
        _set(labels, details, _run(A12, pair, signals, registry))
        for label in (A21, A22, B1, B2):
            _set(labels, details, _run(label, pair, signals, registry))
        return labels, details

    for label in (A21, A22, B1, B2):
        _set_forced_if_enabled(
            labels,
            details,
            registry,
            label,
            0,
            "XDI responsive layout failed; A2/B labels disabled",
            responsive_passed=False,
        )

    a11 = _run(A11, pair, signals, registry)
    _set(labels, details, a11)
    if a11.value == 1:
        _set_forced_if_enabled(
            labels,
            details,
            registry,
            A12,
            0,
            "A1.1 and A1.2 are mutually exclusive; A1.1 has priority",
            responsive_passed=False,
            conflict=signals.flag("target_has_device_width_meta") is True,
        )
        _set(labels, details, _run(A13, pair, signals, registry))
    else:
        _set(labels, details, _run(A12, pair, signals, registry))
        _set_forced_if_enabled(
            labels,
            details,
            registry,
            A13,
            0,
            "A1.3 requires A1.1 to fire",
            responsive_passed=False,
            a11_value=a11.value,
        )

    return labels, details

