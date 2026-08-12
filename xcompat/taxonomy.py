"""Taxonomy constants and parent aggregation topology."""

LEAF_LABELS = (
    "A1.1-Viewport_Shrink-to-Fit",
    "A1.2-Initial_Scale_Mismatch",
    "A1.3-WhiteSpace_Anomaly",
    "A2.1-Overflow",
    "A2.2-Overlap",
    "B1-Image Size Distortion",
    "B2-Visibility Failure",
    "B3-Appearance Deviation",
)

B3_LABEL = "B3-Appearance Deviation"

PARENT_CHILDREN = {
    "A1-Scaling_Incompatibility": (
        "A1.1-Viewport_Shrink-to-Fit",
        "A1.2-Initial_Scale_Mismatch",
        "A1.3-WhiteSpace_Anomaly",
    ),
    "A2-Responsive_Layout_Failure": (
        "A2.1-Overflow",
        "A2.2-Overlap",
    ),
    "A-Page-Level": (
        "A1-Scaling_Incompatibility",
        "A2-Responsive_Layout_Failure",
    ),
    "B-Element": (
        "B1-Image Size Distortion",
        "B2-Visibility Failure",
        "B3-Appearance Deviation",
    ),
    "Incompatibility": (
        "A-Page-Level",
        "B-Element",
    ),
}

PARENT_LABELS = tuple(PARENT_CHILDREN.keys())
