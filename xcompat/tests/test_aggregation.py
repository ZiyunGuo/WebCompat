from xcompat.aggregation import aggregate, tri_or
from xcompat.taxonomy import LEAF_LABELS


def test_tri_or_semantics():
    assert tri_or([0, 0]) == 0
    assert tri_or([0, None]) is None
    assert tri_or([None, None]) is None
    assert tri_or([0, 1, None]) == 1


def test_parent_aggregation():
    labels = {label: 0 for label in LEAF_LABELS}
    labels["A2.1-Overflow"] = 1
    labels["B3-Appearance Deviation"] = None

    parents = aggregate(labels)

    assert parents["A2-Responsive_Layout_Failure"] == 1
    assert parents["A-Page-Level"] == 1
    assert parents["B-Element"] is None
    assert parents["Incompatibility"] == 1

