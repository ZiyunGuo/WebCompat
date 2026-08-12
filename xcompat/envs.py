"""Fixed environment definitions for xcompat.

The first version intentionally supports only the nine benchmark environments.
Unknown environment names are treated as input errors instead of being guessed.
"""

from __future__ import annotations

from typing import Iterable

REFERENCE_ENV = "win_chrome"

XBI_ENVS = frozenset(
    {
        "win_edge",
        "win_firefox",
        "mac_chrome",
        "mac_firefox",
        "mac_safari",
    }
)

XDI_ENVS = frozenset(
    {
        "iphone13_chrome",
        "iphone13_safari",
        "pixel7_chrome",
    }
)

TARGET_ENVS = (
    "win_edge",
    "win_firefox",
    "mac_chrome",
    "mac_firefox",
    "mac_safari",
    "iphone13_chrome",
    "iphone13_safari",
    "pixel7_chrome",
)

ALL_ENVS = (REFERENCE_ENV, *TARGET_ENVS)


def branch_for(target_env: str) -> str:
    """Return the fixed decision branch for a target environment."""
    if target_env in XBI_ENVS:
        return "XBI"
    if target_env in XDI_ENVS:
        return "XDI"
    if target_env == REFERENCE_ENV:
        raise ValueError("reference environment has no target branch")
    raise ValueError(f"unknown xcompat environment: {target_env}")


def validate_environment_names(names: Iterable[str], *, require_all: bool = True) -> None:
    """Validate environment names against the fixed nine-environment set."""
    seen = set(names)
    allowed = set(ALL_ENVS)
    unknown = sorted(seen - allowed)
    if unknown:
        raise ValueError(f"unknown environment(s): {', '.join(unknown)}")

    if require_all:
        missing = [name for name in ALL_ENVS if name not in seen]
        if missing:
            raise ValueError(f"missing environment(s): {', '.join(missing)}")

