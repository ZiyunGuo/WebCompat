"""Lightweight loaders for the fixed environment directory layout."""

from __future__ import annotations

import json
from pathlib import Path
from collections.abc import Iterator

from xcompat.envs import ALL_ENVS, REFERENCE_ENV
from xcompat.models import EnvironmentInput, PageInput


DOM_CANDIDATES = ("elements.jsonl", "compo.json", "compos.json")
SCREENSHOT_CANDIDATES = (
    "screenshot.png",
    "screenshot.jpg",
    "screenshot.jpeg",
    "segments/segments_long.png",
    "segments/segments_cropped.png",
    "segments_long.png",
    "long.png",
)
META_CANDIDATES = ("meta.json",)


def _first_existing(base: Path, names: tuple[str, ...]) -> Path | None:
    for name in names:
        candidate = base / name
        if candidate.exists():
            return candidate
    return None


def _load_viewport(env_dir: Path, dom_path: Path | None) -> dict | None:
    meta_path = _first_existing(env_dir, META_CANDIDATES)
    if meta_path:
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            viewport = meta.get("viewport")
            if isinstance(viewport, dict):
                return viewport
        except Exception:
            pass

    if dom_path and dom_path.suffix.lower() == ".jsonl":
        try:
            first_line = dom_path.read_text(encoding="utf-8").splitlines()[0]
            first_node = json.loads(first_line)
            viewport = first_node.get("viewport")
            if isinstance(viewport, dict):
                return viewport
        except Exception:
            pass

    return None


def load_page_dir(page_dir: str | Path, *, page_id: str | None = None) -> PageInput:
    """Load a page directory containing one subdirectory per fixed environment.

    Do not read page-level JSON files here. In bench_flat those files may contain
    ground truth annotations; xcompat must only consume environment artifacts.
    """
    root = Path(page_dir)
    environments: dict[str, EnvironmentInput] = {}
    for env_name in ALL_ENVS:
        env_dir = root / env_name
        if env_dir.is_dir():
            dom_path = _first_existing(env_dir, DOM_CANDIDATES)
            screenshot_path = _first_existing(env_dir, SCREENSHOT_CANDIDATES)
            viewport = _load_viewport(env_dir, dom_path)
        else:
            dom_path = None
            screenshot_path = None
            viewport = None
        environments[env_name] = EnvironmentInput(
            name=env_name,
            dom_path=dom_path,
            screenshot_path=screenshot_path,
            viewport=viewport,
        )

    return PageInput(
        page_id=page_id or root.name,
        environments=environments,
        metadata={"source_dir": str(root)},
    )


def _is_page_dir(path: Path) -> bool:
    return (path / REFERENCE_ENV).is_dir()


def _page_id_for(root: Path, page_dir: Path) -> str:
    try:
        relative = page_dir.relative_to(root)
    except ValueError:
        return page_dir.name
    if str(relative) == ".":
        return page_dir.name
    return relative.as_posix()


def iter_bench_flat_pages(root_dir: str | Path) -> Iterator[PageInput]:
    """Yield pages from a page root, generator root, or split root.

    Expected layout:
      <root>/<page_id>/<env_name>/{elements.jsonl,screenshot.png,...}
      <root>/<generator>/<page_id>/<env_name>/{elements.jsonl,screenshot.png,...}
    """
    root = Path(root_dir)
    if _is_page_dir(root):
        yield load_page_dir(root)
        return

    page_dirs = sorted(
        path.parent
        for path in root.rglob(REFERENCE_ENV)
        if path.is_dir() and _is_page_dir(path.parent)
    )
    seen: set[Path] = set()
    for page_dir in page_dirs:
        if page_dir in seen:
            continue
        seen.add(page_dir)
        yield load_page_dir(page_dir, page_id=_page_id_for(root, page_dir))

