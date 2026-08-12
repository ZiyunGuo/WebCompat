"""Shared dataclasses for the xcompat MVP pipeline."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping


JsonValue = Any
LabelValue = int | None


def _path_to_str(path: str | Path | None) -> str | None:
    return str(path) if path is not None else None


@dataclass(frozen=True)
class EnvironmentInput:
    """Artifacts for one browser/device environment."""

    name: str
    dom_path: str | Path | None = None
    screenshot_path: str | Path | None = None
    viewport: Mapping[str, JsonValue] | None = None
    metadata: Mapping[str, JsonValue] = field(default_factory=dict)

    def to_dict(self) -> dict[str, JsonValue]:
        return {
            "name": self.name,
            "dom_path": _path_to_str(self.dom_path),
            "screenshot_path": _path_to_str(self.screenshot_path),
            "viewport": dict(self.viewport or {}),
            "metadata": dict(self.metadata or {}),
        }


@dataclass(frozen=True)
class PageInput:
    """A page/sample containing the fixed environment artifact map."""

    page_id: str
    environments: Mapping[str, EnvironmentInput]
    metadata: Mapping[str, JsonValue] = field(default_factory=dict)


@dataclass(frozen=True)
class PairContext:
    """Normalized pairwise comparison context."""

    page_id: str
    ref_env: EnvironmentInput
    target_env: EnvironmentInput
    branch: str
    metadata: Mapping[str, JsonValue] = field(default_factory=dict)

    @property
    def ref_name(self) -> str:
        return self.ref_env.name

    @property
    def target_name(self) -> str:
        return self.target_env.name


@dataclass(frozen=True)
class SignalBundle:
    """Standardized signals consumed by predicates.

    MVP signals are deliberately sparse. Later iterations can populate the same
    object from real DOM matching, screenshot analysis, and responsive checks.
    """

    flags: Mapping[str, bool] = field(default_factory=dict)
    metrics: Mapping[str, JsonValue] = field(default_factory=dict)
    raw: Mapping[str, JsonValue] = field(default_factory=dict)

    def flag(self, name: str) -> bool | None:
        if name not in self.flags:
            return None
        return bool(self.flags[name])


@dataclass(frozen=True)
class PredicateResult:
    """Result returned by one leaf predicate."""

    label: str
    value: LabelValue
    confidence: float = 1.0
    reason: str = ""
    evidence: Mapping[str, JsonValue] = field(default_factory=dict)

    def to_dict(self) -> dict[str, JsonValue]:
        return {
            "label": self.label,
            "value": self.value,
            "confidence": self.confidence,
            "reason": self.reason,
            "evidence": dict(self.evidence or {}),
        }


@dataclass(frozen=True)
class PairResult:
    """Final result for one reference-target pair."""

    page_id: str
    ref_env: str
    target_env: str
    branch: str
    status: str
    labels: Mapping[str, LabelValue]
    parents: Mapping[str, LabelValue]
    predicates: Mapping[str, PredicateResult] = field(default_factory=dict)
    evidence: Mapping[str, JsonValue] = field(default_factory=dict)
    skip_reason: str | None = None

    def binary_prediction(self) -> int | None:
        if self.status != "ok":
            return None
        if self.parents.get("Incompatibility") == 1:
            return 1
        return int(any(value == 1 for value in self.labels.values()))

    def to_dict(self) -> dict[str, JsonValue]:
        return {
            "page_id": self.page_id,
            "ref_env": self.ref_env,
            "target_env": self.target_env,
            "branch": self.branch,
            "status": self.status,
            "skip_reason": self.skip_reason,
            "prediction": self.binary_prediction(),
        }

    def to_debug_dict(self) -> dict[str, JsonValue]:
        return {
            **self.to_dict(),
            "labels": dict(self.labels),
            "parents": dict(self.parents),
            "predicates": {
                label: result.to_dict()
                for label, result in self.predicates.items()
            },
            "evidence": dict(self.evidence or {}),
        }

