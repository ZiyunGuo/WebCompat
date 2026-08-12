"""Parent label aggregation for xcompat taxonomy values."""

from __future__ import annotations

from xcompat.taxonomy import PARENT_CHILDREN


LabelValue = int | None


def tri_or(values: list[LabelValue] | tuple[LabelValue, ...]) -> LabelValue:
    """OR with 1 > None > 0 semantics."""
    if any(value == 1 for value in values):
        return 1
    if any(value is None for value in values):
        return None
    return 0


def aggregate(labels: dict[str, LabelValue]) -> dict[str, LabelValue]:
    """Aggregate leaf labels into parent labels."""
    values: dict[str, LabelValue] = dict(labels)
    parents: dict[str, LabelValue] = {}
    for parent, children in PARENT_CHILDREN.items():
        parent_value = tri_or(tuple(values.get(child) for child in children))
        parents[parent] = parent_value
        values[parent] = parent_value
    return parents

