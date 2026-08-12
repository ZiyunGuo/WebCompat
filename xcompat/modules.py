"""Analysis module definitions for ablation runs."""

from __future__ import annotations

PAGE_LEVEL_MODULE = "page"
ELEMENT_LEVEL_MODULE = "element"

PAGE_LEVEL_MODULE_NAME = "Page-Level Analysis Module"
ELEMENT_LEVEL_MODULE_NAME = "Element-Level Analysis Module"

PAGE_LEVEL_LABELS = (
    "A1.1-Viewport_Shrink-to-Fit",
    "A1.2-Initial_Scale_Mismatch",
    "A1.3-WhiteSpace_Anomaly",
    "A2.1-Overflow",
    "A2.2-Overlap",
)

ELEMENT_LEVEL_LABELS = (
    "B1-Image Size Distortion",
    "B2-Visibility Failure",
    "B3-Appearance Deviation",
)

MODULE_LABELS = {
    PAGE_LEVEL_MODULE: PAGE_LEVEL_LABELS,
    ELEMENT_LEVEL_MODULE: ELEMENT_LEVEL_LABELS,
}

MODULE_NAMES = {
    PAGE_LEVEL_MODULE: PAGE_LEVEL_MODULE_NAME,
    ELEMENT_LEVEL_MODULE: ELEMENT_LEVEL_MODULE_NAME,
}

MODULE_ALIASES = {
    "page": PAGE_LEVEL_MODULE,
    "page-level": PAGE_LEVEL_MODULE,
    "page_level": PAGE_LEVEL_MODULE,
    "page-level-analysis": PAGE_LEVEL_MODULE,
    "page_level_analysis": PAGE_LEVEL_MODULE,
    "element": ELEMENT_LEVEL_MODULE,
    "element-level": ELEMENT_LEVEL_MODULE,
    "element_level": ELEMENT_LEVEL_MODULE,
    "element-level-analysis": ELEMENT_LEVEL_MODULE,
    "element_level_analysis": ELEMENT_LEVEL_MODULE,
}


def normalize_modules(values: object | None) -> tuple[str, ...]:
    """Normalize user-facing module names to stable internal ids."""
    if values is None:
        return ()
    if isinstance(values, str):
        raw_values = (values,)
    else:
        raw_values = tuple(values)

    modules: list[str] = []
    for value in raw_values:
        key = str(value).strip().lower()
        module = MODULE_ALIASES.get(key)
        if module is None:
            valid = ", ".join(sorted(MODULE_ALIASES))
            raise ValueError(f"unknown analysis module: {value!r}; valid values: {valid}")
        if module not in modules:
            modules.append(module)
    return tuple(modules)


def enabled_leaf_labels(disabled_modules: object | None = None) -> tuple[str, ...]:
    """Return the leaf labels that remain active after module ablation."""
    disabled = set(normalize_modules(disabled_modules))
    labels: list[str] = []
    for module, module_labels in MODULE_LABELS.items():
        if module not in disabled:
            labels.extend(module_labels)
    return tuple(labels)
