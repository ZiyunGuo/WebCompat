"""MVP signal extraction.

This module intentionally avoids the old xcompat webdiff pipeline. It only
normalizes explicit test/fixture flags today. Real DOM and screenshot analysis
can later fill the same SignalBundle without changing the pipeline contract.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping

from xcompat.models import EnvironmentInput, PairContext, SignalBundle

XDI_REFLOW_VIEWPORT_THRESHOLD = 800.0
A11_CONTENT_FILL_RIGHT_MIN = 0.75
_CONTENT_BG_RATIO = 0.90
_CONTENT_MIN_W = 10.0
_CONTENT_MIN_H = 5.0
_DEVICE_WIDTH_RE = re.compile(r"width\s*=\s*device-width", re.IGNORECASE)
_RGB_RE = re.compile(
    r"rgba?\(\s*(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)(?:\s*,\s*(\d+(?:\.\d+)?))?\s*\)",
    re.IGNORECASE,
)
_HEX_COLOR_RE = re.compile(r"#([0-9a-f]{3}|[0-9a-f]{6})\b", re.IGNORECASE)
_BLUE_BG_CLASS_RE = re.compile(r"(^|[-_\s])(bg[-_]?blue|blue[-_]?(box|placeholder))([-_\s]|$)", re.IGNORECASE)
_CONTAINER_OVERFLOW_ALLOW_PX = 2.0
_OVERLAP_AREA_RATIO_TH = 0.05
_OVERLAP_MIN_AREA_PX = 200.0
_OVERLAP_MIN_PAIR_COUNT = 3
_OVERLAP_BLOCK_PAIR_COUNT = 3
_OVERLAP_NAV_PAIR_COUNT = 3
_SIZE_AR_TOLERANCE = 0.3
_BROKEN_IMG_MAX_PX = 24.0
_IMAGE_BLUE_MIN_PIXELS = 25
_IMAGE_BLUE_MIN_RATIO = 0.03
_IMAGE_MAX_SCAN_SIDE = 400
_VISUAL_BLOCK_TAGS = frozenset({"div", "span", "figure", "section", "aside", "a", "li"})
_WHITESPACE_SCAN_MAX_WIDTH = 160
_WHITESPACE_SCAN_MAX_HEIGHT = 900
_WHITESPACE_WHITE_CHANNEL_MIN = 245
_WHITESPACE_WHITE_CHANNEL_DELTA_MAX = 8
_WHITESPACE_ROW_WHITE_RATIO = 0.985
_WHITESPACE_TARGET_RUN_RATIO_MIN = 0.50
_WHITESPACE_TARGET_BOTTOM_RATIO_MIN = 0.10
_WHITESPACE_REF_BOTTOM_RATIO_MAX = 0.025
_WHITESPACE_HEIGHT_GROWTH_MIN = 0.045
_WHITESPACE_XBI_TARGET_RUN_RATIO_MIN = 0.05
_WHITESPACE_XBI_TARGET_BOTTOM_RATIO_MIN = 0.05
_WHITESPACE_XBI_REF_BOTTOM_RATIO_MAX = 0.01
_WHITESPACE_TOP_SHIFT_HEIGHT_GROWTH_MIN = 2.0
_WHITESPACE_TOP_SHIFT_TARGET_TOP_MIN = 0.45
_WHITESPACE_TOP_SHIFT_DELTA_MIN = 0.05
_CONTENT_SCAN_MAX_WIDTH = 96
_CONTENT_SCAN_MAX_HEIGHT = 700
_CONTENT_BG_DIFF_MIN = 18
_CONTENT_ROW_RATIO_MIN = 0.01


def _bool_flags(data: Mapping[str, Any]) -> dict[str, bool]:
    return {str(k): bool(v) for k, v in data.items() if isinstance(v, bool)}


def _viewport_width(viewport: Mapping[str, Any] | None) -> float | None:
    if not viewport:
        return None
    width = viewport.get("width")
    try:
        return float(width)
    except (TypeError, ValueError):
        return None


def _to_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _to_css_px(value: Any, default: float = 0.0) -> float:
    try:
        return float(str(value).strip().removesuffix("px"))
    except (TypeError, ValueError):
        return default


def _rect_area(rect: Mapping[str, Any]) -> float:
    return max(0.0, _to_float(rect.get("width"))) * max(0.0, _to_float(rect.get("height")))


def _intersect_area(a: Mapping[str, Any], b: Mapping[str, Any]) -> float:
    ax1 = _to_float(a.get("left"))
    ay1 = _to_float(a.get("top"))
    ax2 = _to_float(a.get("right"), ax1 + _to_float(a.get("width")))
    ay2 = _to_float(a.get("bottom"), ay1 + _to_float(a.get("height")))
    bx1 = _to_float(b.get("left"))
    by1 = _to_float(b.get("top"))
    bx2 = _to_float(b.get("right"), bx1 + _to_float(b.get("width")))
    by2 = _to_float(b.get("bottom"), by1 + _to_float(b.get("height")))
    return max(0.0, min(ax2, bx2) - max(ax1, bx1)) * max(0.0, min(ay2, by2) - max(ay1, by1))


def _parent_xpath(xpath: str) -> str:
    idx = (xpath or "").rfind("/")
    return xpath[:idx] if idx > 0 else ""


def _is_visible_node(node: Mapping[str, Any]) -> bool:
    rect = node.get("rect") or {}
    if rect.get("inViewport") is False:
        return False
    if node.get("visible") is False:
        return False
    visibility = node.get("visibility") or {}
    if visibility.get("isVisibleByStyle") is False:
        return False
    if visibility.get("isDisplayNone") is True:
        return False
    return True


def _is_hidden_node(node: Mapping[str, Any]) -> bool:
    visibility = node.get("visibility") or {}
    if visibility.get("hiddenAttr") is True:
        return True
    if visibility.get("ariaHidden") is True:
        return True
    if visibility.get("isDisplayNone") is True:
        return True
    if visibility.get("isVisibilityHidden") is True:
        return True
    if visibility.get("isOpacityZero") is True:
        return True
    if visibility.get("isVisibleByStyle") is False:
        return True
    style = node.get("style") or {}
    if style.get("display") == "none":
        return True
    if style.get("visibility") == "hidden":
        return True
    if str(style.get("opacity", "")).strip() == "0":
        return True
    return False


def _node_width(node: Mapping[str, Any]) -> float:
    rect = node.get("rect") or {}
    return _to_float(rect.get("width"))


def _node_height(node: Mapping[str, Any]) -> float:
    rect = node.get("rect") or {}
    return _to_float(rect.get("height"))


def _node_tag(node: Mapping[str, Any]) -> str:
    return (node.get("tag") or "").lower()


def _node_classes(node: Mapping[str, Any]) -> list[str]:
    classes = node.get("classes") or []
    if isinstance(classes, str):
        return [classes]
    return [str(cls) for cls in classes]


def _class_text(node: Mapping[str, Any]) -> str:
    return " ".join(_node_classes(node))


def _parse_css_rgb(value: str) -> tuple[float, float, float, float] | None:
    match = _RGB_RE.search(value or "")
    if match:
        r, g, b = (float(match.group(i)) for i in (1, 2, 3))
        alpha = float(match.group(4)) if match.group(4) is not None else 1.0
        return r, g, b, alpha

    match = _HEX_COLOR_RE.search(value or "")
    if not match:
        return None
    raw = match.group(1)
    if len(raw) == 3:
        r, g, b = (int(ch * 2, 16) for ch in raw)
    else:
        r, g, b = (int(raw[i : i + 2], 16) for i in (0, 2, 4))
    return float(r), float(g), float(b), 1.0


def _is_blue_color(value: str) -> bool:
    color = _parse_css_rgb(value)
    if color is None:
        return False
    r, g, b, alpha = color
    if alpha <= 0:
        return False
    return b >= 120 and b > r * 1.25 and b > g * 1.10


def _has_blue_background(node: Mapping[str, Any]) -> bool:
    style = node.get("style") or {}
    bg_color = str(style.get("backgroundColor") or "")
    if _is_blue_color(bg_color):
        return True

    class_id = f"{_class_text(node)} {node.get('id') or ''}"
    return bool(_BLUE_BG_CLASS_RE.search(class_id))


def _is_blue_image_node(node: Mapping[str, Any]) -> bool:
    """B1 only considers blue-background image placeholders, not normal images."""
    if not _has_blue_background(node):
        return False

    tag = _node_tag(node)
    if tag == "img":
        return True

    if tag not in _VISUAL_BLOCK_TAGS:
        return False
    if (node.get("innerText") or "").strip():
        return False
    if _node_width(node) <= _BROKEN_IMG_MAX_PX or _node_height(node) <= _BROKEN_IMG_MAX_PX:
        return False

    class_id = f"{_class_text(node)} {node.get('id') or ''}".lower()
    if "blue" in class_id:
        return True
    style = node.get("style") or {}
    if str(style.get("backgroundImage") or "").lower() not in ("", "none"):
        return True
    return False


def _nodes_by_xpath(nodes: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {
        str(node.get("xpath")): node
        for node in nodes
        if node.get("xpath")
    }


def _load_jsonl_nodes(path: str | Path | None) -> list[dict[str, Any]]:
    if not path:
        return []
    p = Path(path)
    if p.suffix.lower() != ".jsonl" or not p.exists():
        return []

    nodes: list[dict[str, Any]] = []
    try:
        with p.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    node = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(node, dict):
                    nodes.append(node)
    except OSError:
        return []
    return nodes


@lru_cache(maxsize=64)
def _load_rgb_image(path: str):
    try:
        from PIL import Image
    except Exception:
        return None
    try:
        return Image.open(path).convert("RGB")
    except Exception:
        return None


def _env_image(env: EnvironmentInput):
    if not env.screenshot_path:
        return None
    return _load_rgb_image(str(env.screenshot_path))


def _image_height_growth(ref_env: EnvironmentInput, target_env: EnvironmentInput) -> float | None:
    ref_image = _env_image(ref_env)
    target_image = _env_image(target_env)
    if ref_image is None or target_image is None or ref_image.height <= 0:
        return None
    return (target_image.height - ref_image.height) / max(1.0, float(ref_image.height))


def _css_to_image_scale(env: EnvironmentInput, image) -> float | None:
    viewport_w = _viewport_width(env.viewport)
    if not viewport_w or viewport_w <= 0 or image is None:
        return None
    return image.width / viewport_w


def _crop_node_image(env: EnvironmentInput, node: Mapping[str, Any]):
    image = _env_image(env)
    scale = _css_to_image_scale(env, image)
    if image is None or scale is None:
        return None

    rect = node.get("rect") or {}
    left = _to_float(rect.get("left"))
    top = _to_float(rect.get("top"))
    right = _to_float(rect.get("right"), left + _to_float(rect.get("width")))
    bottom = _to_float(rect.get("bottom"), top + _to_float(rect.get("height")))
    x1 = max(0, int(round(left * scale)))
    y1 = max(0, int(round(top * scale)))
    x2 = min(image.width, int(round(right * scale)))
    y2 = min(image.height, int(round(bottom * scale)))
    if x2 - x1 < 2 or y2 - y1 < 2:
        return None
    return image.crop((x1, y1, x2, y2))


def _blue_region_from_crop(crop) -> dict[str, Any] | None:
    if crop is None:
        return None
    scan = crop.copy()
    scan.thumbnail((_IMAGE_MAX_SCAN_SIDE, _IMAGE_MAX_SCAN_SIDE))
    width, height = scan.size
    if width <= 1 or height <= 1:
        return None

    xs: list[int] = []
    ys: list[int] = []
    for y in range(height):
        for x in range(width):
            r, g, b = scan.getpixel((x, y))[:3]
            if b >= 120 and b > r * 1.25 and b > g * 1.10:
                xs.append(x)
                ys.append(y)

    blue_pixels = len(xs)
    total = width * height
    blue_ratio = blue_pixels / max(1, total)
    if blue_pixels < _IMAGE_BLUE_MIN_PIXELS or blue_ratio < _IMAGE_BLUE_MIN_RATIO:
        return None

    blue_w = max(xs) - min(xs) + 1
    blue_h = max(ys) - min(ys) + 1
    if blue_w <= 1 or blue_h <= 1:
        return None
    return {
        "blue_pixels": blue_pixels,
        "blue_ratio": round(blue_ratio, 4),
        "blue_bbox_width": blue_w,
        "blue_bbox_height": blue_h,
        "blue_ar": blue_w / blue_h,
    }


def _blue_region_for_node(env: EnvironmentInput, node: Mapping[str, Any]) -> dict[str, Any] | None:
    return _blue_region_from_crop(_crop_node_image(env, node))


def _crop_visual_score(crop) -> float | None:
    if crop is None:
        return None
    scan = crop.copy()
    scan.thumbnail((120, 120))
    width, height = scan.size
    if width <= 1 or height <= 1:
        return None
    pixels = list(scan.getdata())
    if not pixels:
        return None
    gray = [(r + g + b) / 3.0 for r, g, b in pixels]
    mean = sum(gray) / len(gray)
    variance = sum((value - mean) ** 2 for value in gray) / len(gray)
    non_white = sum(1 for r, g, b in pixels if min(abs(r - 255), abs(g - 255), abs(b - 255)) > 25)
    return max(variance / 5000.0, non_white / len(pixels))


def _whitespace_scan(image) -> dict[str, Any] | None:
    if image is None:
        return None

    scan = image.copy()
    scan.thumbnail((_WHITESPACE_SCAN_MAX_WIDTH, _WHITESPACE_SCAN_MAX_HEIGHT))
    width, height = scan.size
    if width <= 1 or height <= 1:
        return None

    white_rows: list[int] = []
    pixels = list(scan.getdata())
    for y in range(height):
        white_pixels = 0
        row = pixels[y * width : (y + 1) * width]
        for r, g, b in row:
            if (
                r >= _WHITESPACE_WHITE_CHANNEL_MIN
                and g >= _WHITESPACE_WHITE_CHANNEL_MIN
                and b >= _WHITESPACE_WHITE_CHANNEL_MIN
                and max(r, g, b) - min(r, g, b) <= _WHITESPACE_WHITE_CHANNEL_DELTA_MAX
            ):
                white_pixels += 1
        if white_pixels / width >= _WHITESPACE_ROW_WHITE_RATIO:
            white_rows.append(y)

    runs: list[tuple[int, int, int]] = []
    if white_rows:
        start = prev = white_rows[0]
        for row in white_rows[1:]:
            if row == prev + 1:
                prev = row
                continue
            runs.append((start, prev, prev - start + 1))
            start = prev = row
        runs.append((start, prev, prev - start + 1))

    max_body_run = max((length for start, _, length in runs if start > height * 0.10), default=0)
    bottom_run = 0
    row_set = set(white_rows)
    for y in range(height - 1, -1, -1):
        if y not in row_set:
            break
        bottom_run += 1

    return {
        "scan_width": width,
        "scan_height": height,
        "max_body_run": max_body_run,
        "max_body_run_ratio": round(max_body_run / height, 4),
        "bottom_run": bottom_run,
        "bottom_run_ratio": round(bottom_run / height, 4),
    }


@lru_cache(maxsize=4096)
def _whitespace_scan_for_path(path: str) -> dict[str, Any] | None:
    return _whitespace_scan(_load_rgb_image(path))


def _env_whitespace_scan(env: EnvironmentInput) -> dict[str, Any] | None:
    if not env.screenshot_path:
        return None
    return _whitespace_scan_for_path(str(env.screenshot_path))


def _content_vertical_scan(image) -> dict[str, Any] | None:
    if image is None:
        return None

    scan = image.copy()
    scan.thumbnail((_CONTENT_SCAN_MAX_WIDTH, _CONTENT_SCAN_MAX_HEIGHT))
    width, height = scan.size
    if width <= 1 or height <= 1:
        return None

    bg = scan.getpixel((0, 0))[:3]
    pixels = list(scan.getdata())
    content_rows: list[int] = []
    for y in range(height):
        content_pixels = 0
        row = pixels[y * width : (y + 1) * width]
        for r, g, b in row:
            bg_diff = max(abs(r - bg[0]), abs(g - bg[1]), abs(b - bg[2]))
            dark = (r + g + b) / 3.0 < 230
            saturated = max(r, g, b) - min(r, g, b) > 25
            if bg_diff > _CONTENT_BG_DIFF_MIN and (dark or saturated):
                content_pixels += 1
        if content_pixels / width >= _CONTENT_ROW_RATIO_MIN:
            content_rows.append(y)

    if not content_rows:
        return {
            "scan_width": width,
            "scan_height": height,
            "content_top_ratio": None,
            "content_bottom_ratio": None,
            "content_row_ratio": 0.0,
        }

    return {
        "scan_width": width,
        "scan_height": height,
        "content_top_ratio": round(content_rows[0] / height, 4),
        "content_bottom_ratio": round(content_rows[-1] / height, 4),
        "content_row_ratio": round(len(content_rows) / height, 4),
    }


@lru_cache(maxsize=4096)
def _content_vertical_scan_for_path(path: str) -> dict[str, Any] | None:
    return _content_vertical_scan(_load_rgb_image(path))


def _env_content_vertical_scan(env: EnvironmentInput) -> dict[str, Any] | None:
    if not env.screenshot_path:
        return None
    return _content_vertical_scan_for_path(str(env.screenshot_path))


def _screenshot_whitespace_anomaly(
    ref_env: EnvironmentInput,
    target_env: EnvironmentInput,
    *,
    allow_xbi_mild_bottom_band: bool = False,
    allow_xdi_top_shift: bool = False,
) -> tuple[bool | None, dict[str, Any]]:
    """Conservative A1.3 image signal.

    Fire only when the target screenshot gains a substantial all-white bottom
    band that the reference does not have, and the target capture is also
    noticeably taller. This intentionally misses subtler whitespace issues to
    avoid flagging normal browser font/rendering differences.
    """
    raw_height_growth = _image_height_growth(ref_env, target_env)
    if raw_height_growth is not None and raw_height_growth < _WHITESPACE_HEIGHT_GROWTH_MIN:
        return False, {
            "whitespace_image_check": "height-growth-precheck",
            "height_growth": round(raw_height_growth, 4),
            "thresholds": {
                "height_growth_min": _WHITESPACE_HEIGHT_GROWTH_MIN,
            },
        }

    ref_scan = _env_whitespace_scan(ref_env)
    target_scan = _env_whitespace_scan(target_env)
    if ref_scan is None or target_scan is None:
        return None, {
            "whitespace_image_check": "missing screenshot",
            "ref_whitespace_scan": ref_scan,
            "target_whitespace_scan": target_scan,
        }

    ref_height = float(ref_scan["scan_height"])
    target_height = float(target_scan["scan_height"])
    height_growth = (target_height - ref_height) / max(1.0, ref_height)
    bottom_delta = float(target_scan["bottom_run_ratio"]) - float(ref_scan["bottom_run_ratio"])
    body_delta = float(target_scan["max_body_run_ratio"]) - float(ref_scan["max_body_run_ratio"])
    strict_anomaly = (
        float(target_scan["max_body_run_ratio"]) >= _WHITESPACE_TARGET_RUN_RATIO_MIN
        and float(target_scan["bottom_run_ratio"]) >= _WHITESPACE_TARGET_BOTTOM_RATIO_MIN
        and float(ref_scan["bottom_run_ratio"]) <= _WHITESPACE_REF_BOTTOM_RATIO_MAX
        and height_growth >= _WHITESPACE_HEIGHT_GROWTH_MIN
        and bottom_delta >= _WHITESPACE_TARGET_BOTTOM_RATIO_MIN
    )
    xbi_mild_anomaly = (
        allow_xbi_mild_bottom_band
        and float(target_scan["max_body_run_ratio"]) >= _WHITESPACE_XBI_TARGET_RUN_RATIO_MIN
        and float(target_scan["bottom_run_ratio"]) >= _WHITESPACE_XBI_TARGET_BOTTOM_RATIO_MIN
        and float(ref_scan["bottom_run_ratio"]) <= _WHITESPACE_XBI_REF_BOTTOM_RATIO_MAX
        and height_growth >= _WHITESPACE_HEIGHT_GROWTH_MIN
        and bottom_delta >= _WHITESPACE_XBI_TARGET_BOTTOM_RATIO_MIN
    )

    ref_content_scan = None
    target_content_scan = None
    top_shift_anomaly = False
    content_top_delta = None
    if allow_xdi_top_shift and height_growth >= _WHITESPACE_TOP_SHIFT_HEIGHT_GROWTH_MIN:
        ref_content_scan = _env_content_vertical_scan(ref_env)
        target_content_scan = _env_content_vertical_scan(target_env)
        ref_top = ref_content_scan.get("content_top_ratio") if isinstance(ref_content_scan, dict) else None
        target_top = target_content_scan.get("content_top_ratio") if isinstance(target_content_scan, dict) else None
        if ref_top is not None and target_top is not None:
            content_top_delta = float(target_top) - float(ref_top)
            top_shift_anomaly = (
                float(target_top) >= _WHITESPACE_TOP_SHIFT_TARGET_TOP_MIN
                and content_top_delta >= _WHITESPACE_TOP_SHIFT_DELTA_MIN
            )

    anomaly = strict_anomaly or xbi_mild_anomaly or top_shift_anomaly
    return anomaly, {
        "whitespace_image_check": "bottom-white-band",
        "whitespace_rule": (
            "strict"
            if strict_anomaly
            else ("xbi-mild-bottom-band" if xbi_mild_anomaly else ("xdi-top-shift" if top_shift_anomaly else None))
        ),
        "ref_whitespace_scan": ref_scan,
        "target_whitespace_scan": target_scan,
        "ref_content_vertical_scan": ref_content_scan,
        "target_content_vertical_scan": target_content_scan,
        "height_growth": round(height_growth, 4),
        "bottom_run_ratio_delta": round(bottom_delta, 4),
        "max_body_run_ratio_delta": round(body_delta, 4),
        "content_top_ratio_delta": round(content_top_delta, 4) if content_top_delta is not None else None,
        "thresholds": {
            "target_run_ratio_min": _WHITESPACE_TARGET_RUN_RATIO_MIN,
            "target_bottom_ratio_min": _WHITESPACE_TARGET_BOTTOM_RATIO_MIN,
            "ref_bottom_ratio_max": _WHITESPACE_REF_BOTTOM_RATIO_MAX,
            "height_growth_min": _WHITESPACE_HEIGHT_GROWTH_MIN,
            "xbi_target_run_ratio_min": _WHITESPACE_XBI_TARGET_RUN_RATIO_MIN,
            "xbi_target_bottom_ratio_min": _WHITESPACE_XBI_TARGET_BOTTOM_RATIO_MIN,
            "xbi_ref_bottom_ratio_max": _WHITESPACE_XBI_REF_BOTTOM_RATIO_MAX,
            "top_shift_height_growth_min": _WHITESPACE_TOP_SHIFT_HEIGHT_GROWTH_MIN,
            "top_shift_target_top_min": _WHITESPACE_TOP_SHIFT_TARGET_TOP_MIN,
            "top_shift_delta_min": _WHITESPACE_TOP_SHIFT_DELTA_MIN,
        },
    }


def _has_horizontal_overflow(nodes: list[dict[str, Any]], viewport_w: float) -> bool:
    """Old xcompat-compatible check: any node right edge exceeds viewport."""
    for node in nodes:
        rect = node.get("rect") or {}
        if _to_float(rect.get("right")) > viewport_w:
            return True
    return False


def _root_viewport_overflow(nodes: list[dict[str, Any]]) -> bool:
    if not nodes:
        return False
    scroll = nodes[0].get("scroll") or {}
    return bool(scroll.get("hasHorizontalOverflow", False))


def _has_container_overflow(nodes: list[dict[str, Any]], allow_px: float = _CONTAINER_OVERFLOW_ALLOW_PX) -> bool:
    by_id = {node.get("node_id"): node for node in nodes if node.get("node_id") is not None}
    for node in nodes:
        parent_id = node.get("parent_id")
        if parent_id is None or parent_id not in by_id:
            continue
        rect = node.get("rect") or {}
        parent_rect = by_id[parent_id].get("rect") or {}
        if not rect or not parent_rect:
            continue
        left = _to_float(rect.get("left"))
        right = _to_float(rect.get("right"), left + _to_float(rect.get("width")))
        top = _to_float(rect.get("top"))
        bottom = _to_float(rect.get("bottom"), top + _to_float(rect.get("height")))
        p_left = _to_float(parent_rect.get("left"))
        p_right = _to_float(parent_rect.get("right"), p_left + _to_float(parent_rect.get("width")))
        p_top = _to_float(parent_rect.get("top"))
        p_bottom = _to_float(parent_rect.get("bottom"), p_top + _to_float(parent_rect.get("height")))
        if (
            left < p_left - allow_px
            or right > p_right + allow_px
            or top < p_top - allow_px
            or bottom > p_bottom + allow_px
        ):
            return True
    return False


def _sibling_overlap_pairs(
    nodes: list[dict[str, Any]],
    overlap_ratio_th: float = _OVERLAP_AREA_RATIO_TH,
    min_overlap_px: float = _OVERLAP_MIN_AREA_PX,
) -> set[tuple[str, str]]:
    """Old xcompat-style sibling overlap pairs, restricted to same parent."""
    groups: dict[str, list[dict[str, Any]]] = {}
    for node in nodes:
        if not _is_visible_node(node):
            continue
        xpath = node.get("xpath") or ""
        parent = _parent_xpath(xpath)
        groups.setdefault(parent, []).append(node)

    pairs: set[tuple[str, str]] = set()
    for siblings in groups.values():
        if len(siblings) < 2:
            continue
        for i, a in enumerate(siblings):
            rect_a = a.get("rect") or {}
            area_a = _rect_area(rect_a)
            if area_a <= 1:
                continue
            xp_a = a.get("xpath") or ""
            for b in siblings[i + 1:]:
                rect_b = b.get("rect") or {}
                area_b = _rect_area(rect_b)
                if area_b <= 1:
                    continue
                inter = _intersect_area(rect_a, rect_b)
                if inter < min_overlap_px:
                    continue
                ratio = inter / max(1.0, max(area_a, area_b))
                if ratio > overlap_ratio_th:
                    xp_b = b.get("xpath") or ""
                    pairs.add((min(xp_a, xp_b), max(xp_a, xp_b)))
    return pairs


def _page_overlap_pairs(
    pairs: set[tuple[str, str]],
    nodes: list[dict[str, Any]],
) -> tuple[bool, dict[str, Any]]:
    """Filter raw sibling overlaps to page-level overlap evidence.

    Raw inline boxes often overlap when text wraps across lines. A2.2 should be
    driven by stronger layout evidence, so we keep block-level sibling overlaps
    and crowded header/nav links while suppressing ordinary inline text overlap.
    """
    by_xpath = _nodes_by_xpath(nodes)
    block_tags = {"div", "section", "article", "main", "header", "nav", "ul", "ol"}
    block_examples: list[dict[str, Any]] = []
    nav_examples: list[dict[str, Any]] = []
    suppressed_examples: list[dict[str, Any]] = []
    block_count = 0
    nav_count = 0

    for left, right in sorted(pairs):
        a = by_xpath.get(left, {})
        b = by_xpath.get(right, {})
        tag_a = _node_tag(a)
        tag_b = _node_tag(b)
        parent = _parent_xpath(left)
        item = {
            "left": left,
            "right": right,
            "tags": [tag_a, tag_b],
            "parent": parent,
        }
        if tag_a in block_tags and tag_b in block_tags:
            block_count += 1
            if len(block_examples) < 5:
                block_examples.append(item)
            continue
        if (
            "/header" in parent
            and "/nav" in parent
            and tag_a in {"a", "button"}
            and tag_b in {"a", "button"}
        ):
            nav_count += 1
            if len(nav_examples) < 5:
                nav_examples.append(item)
            continue
        if len(suppressed_examples) < 5:
            suppressed_examples.append(item)

    fires = block_count >= _OVERLAP_BLOCK_PAIR_COUNT or nav_count >= _OVERLAP_NAV_PAIR_COUNT
    return fires, {
        "sibling_overlap_pair_count": block_count + nav_count,
        "raw_sibling_overlap_pair_count": len(pairs),
        "block_sibling_overlap_pair_count": block_count,
        "nav_sibling_overlap_pair_count": nav_count,
        "sibling_overlap_examples": block_examples + nav_examples,
        "sibling_overlap_suppressed_examples": suppressed_examples,
    }


def _pairwise_size_diff(
    ref_env: EnvironmentInput,
    target_env: EnvironmentInput,
    ref_nodes: list[dict[str, Any]],
    target_nodes: list[dict[str, Any]],
) -> tuple[bool, dict[str, Any]]:
    target_by_xpath = _nodes_by_xpath(target_nodes)
    examples: list[dict[str, Any]] = []
    suppressed: list[dict[str, Any]] = []
    checked = 0
    image_checked = 0
    for ref in ref_nodes:
        xpath = ref.get("xpath")
        if not xpath or xpath not in target_by_xpath:
            continue
        target = target_by_xpath[xpath]
        tag = _node_tag(ref)
        is_placeholder = _is_blue_image_node(ref) or _is_blue_image_node(target)
        ref_w, ref_h = _node_width(ref), _node_height(ref)
        target_w, target_h = _node_width(target), _node_height(target)
        broken_placeholder = (
            tag == "img"
            and (
                (ref_w <= _BROKEN_IMG_MAX_PX and ref_h <= _BROKEN_IMG_MAX_PX)
                or (target_w <= _BROKEN_IMG_MAX_PX and target_h <= _BROKEN_IMG_MAX_PX)
            )
        )
        if not (is_placeholder and not broken_placeholder):
            continue
        if ref_w <= 0 or ref_h <= 0 or target_w <= 0 or target_h <= 0:
            continue
        checked += 1
        ar_ref = ref_w / ref_h
        ar_target = target_w / target_h
        ar_diff = abs(ar_ref - ar_target) / max(1e-6, ar_ref)
        if ar_diff > _SIZE_AR_TOLERANCE:
            ref_region = _blue_region_for_node(ref_env, ref)
            target_region = _blue_region_for_node(target_env, target)
            if ref_region is not None or target_region is not None:
                image_checked += 1
                if ref_region is None or target_region is None:
                    suppressed.append({
                        "xpath": xpath,
                        "reason": "blue region missing in screenshot",
                    })
                    continue
                image_ar_ref = ref_region["blue_ar"]
                image_ar_target = target_region["blue_ar"]
                image_ar_diff = abs(image_ar_ref - image_ar_target) / max(1e-6, image_ar_ref)
                if image_ar_diff <= _SIZE_AR_TOLERANCE:
                    suppressed.append({
                        "xpath": xpath,
                        "reason": "screenshot blue region aspect ratio stable",
                        "image_ar_ref": round(image_ar_ref, 4),
                        "image_ar_target": round(image_ar_target, 4),
                        "image_ar_diff": round(image_ar_diff, 4),
                    })
                    continue
            else:
                ref_has_image = _env_image(ref_env) is not None
                target_has_image = _env_image(target_env) is not None
                if ref_has_image and target_has_image:
                    suppressed.append({
                        "xpath": xpath,
                        "reason": "blue region missing in both screenshots",
                    })
                    continue
            examples.append({
                "xpath": xpath,
                "tag": tag,
                "ar_ref": round(ar_ref, 4),
                "ar_target": round(ar_target, 4),
                "ar_diff": round(ar_diff, 4),
            })
    return bool(examples), {
        "size_diff_count": len(examples),
        "size_diff_checked": checked,
        "size_diff_image_checked": image_checked,
        "size_diff_examples": examples[:5],
        "size_diff_suppressed_examples": suppressed[:5],
    }


def _pairwise_visibility_diff(
    ref_env: EnvironmentInput,
    target_env: EnvironmentInput,
    ref_nodes: list[dict[str, Any]],
    target_nodes: list[dict[str, Any]],
) -> tuple[bool, dict[str, Any]]:
    target_by_xpath = _nodes_by_xpath(target_nodes)
    hidden_examples: list[dict[str, Any]] = []
    zero_width_examples: list[dict[str, Any]] = []
    suppressed: list[dict[str, Any]] = []
    checked = 0
    for ref in ref_nodes:
        xpath = ref.get("xpath")
        if not xpath or xpath not in target_by_xpath:
            continue
        target = target_by_xpath[xpath]
        checked += 1
        ref_hidden = _is_hidden_node(ref)
        target_hidden = _is_hidden_node(target)
        if not ref_hidden and target_hidden:
            visual_score = _crop_visual_score(_crop_node_image(target_env, target))
            if visual_score is not None and visual_score > 0.12:
                suppressed.append({
                    "xpath": xpath,
                    "reason": "target screenshot still has visible content",
                    "visual_score": round(visual_score, 4),
                })
                continue
            hidden_examples.append({"xpath": xpath, "reason": "target_hidden"})
        ref_w = _node_width(ref)
        target_w = _node_width(target)
        if ref_w > 0 and target_w <= 0:
            zero_width_examples.append({
                "xpath": xpath,
                "reason": "target_width_zero",
                "ref_width": ref_w,
                "target_width": target_w,
            })
    examples = hidden_examples + zero_width_examples
    return bool(examples), {
        "visibility_diff_count": len(examples),
        "visibility_diff_checked": checked,
        "hidden_examples": hidden_examples[:5],
        "zero_width_examples": zero_width_examples[:5],
        "visibility_diff_suppressed_examples": suppressed[:5],
    }


def _pairwise_appearance_diff(
    pair: PairContext,
    ref_nodes: list[dict[str, Any]],
    target_nodes: list[dict[str, Any]],
) -> tuple[bool, dict[str, Any]]:
    """Conservative XBI B3 signal for native select rendering drift."""
    examples: list[dict[str, Any]] = []
    checked = 0
    if pair.branch != "XBI":
        return False, {
            "appearance_diff_checked": checked,
            "appearance_diff_count": 0,
            "appearance_diff_examples": [],
            "appearance_diff_rule": "not-applicable",
            "appearance_diff_target": pair.target_name,
        }

    target_by_xpath = _nodes_by_xpath(target_nodes)
    for ref in ref_nodes:
        if _node_tag(ref) != "select":
            continue
        xpath = ref.get("xpath")
        if not xpath or xpath not in target_by_xpath:
            continue
        target = target_by_xpath[xpath]
        if _node_tag(target) != "select":
            continue
        checked += 1

        ref_w = _node_width(ref)
        ref_h = _node_height(ref)
        target_w = _node_width(target)
        target_h = _node_height(target)
        if ref_w <= 0 or ref_h <= 0 or target_w <= 0 or target_h <= 0:
            continue

        ref_style = ref.get("style") or {}
        target_style = target.get("style") or {}
        ref_padding_y = _to_css_px(ref_style.get("paddingTop")) + _to_css_px(ref_style.get("paddingBottom"))
        target_padding_y = _to_css_px(target_style.get("paddingTop")) + _to_css_px(target_style.get("paddingBottom"))
        target_font = str(target_style.get("fontFamily") or "").lower()
        ref_text = str(ref.get("innerText") or "").strip()
        target_text = str(target.get("innerText") or "").strip()

        height_ratio = target_h / ref_h
        width_ratio = target_w / ref_w
        if (
            ref_h >= 30
            and height_ratio <= 0.62
            and ref_w >= 60
            and width_ratio <= 0.90
            and ref_padding_y >= 12
            and target_padding_y <= 2
            and "system-ui" in target_font
            and ref_text
            and "\n" not in ref_text
            and not target_text
        ):
            examples.append({
                "xpath": xpath,
                "rule": "native_select_collapse",
                "target_env": pair.target_name,
                "ref_width": round(ref_w, 2),
                "target_width": round(target_w, 2),
                "width_ratio": round(width_ratio, 4),
                "ref_height": round(ref_h, 2),
                "target_height": round(target_h, 2),
                "height_ratio": round(height_ratio, 4),
                "ref_padding_y": round(ref_padding_y, 2),
                "target_padding_y": round(target_padding_y, 2),
                "target_font_family": target_font,
                "ref_text": ref_text[:40],
            })

    return bool(examples), {
        "appearance_diff_checked": checked,
        "appearance_diff_count": len(examples),
        "appearance_diff_examples": examples[:5],
        "appearance_diff_rule": "native_select_collapse",
        "appearance_diff_target": pair.target_name,
    }


def _has_device_width_meta(nodes: list[dict[str, Any]]) -> bool:
    for node in nodes:
        if (node.get("tag") or "").lower() != "meta":
            continue
        attrs = node.get("attributes") or {}
        name = (attrs.get("name") or "").lower()
        if name != "viewport":
            continue
        content = attrs.get("content") or ""
        if _DEVICE_WIDTH_RE.search(str(content)):
            return True
    return False


def _content_fill(nodes: list[dict[str, Any]], viewport_w: float, viewport_h: float | None) -> dict[str, float] | None:
    """Compute old xcompat-style other_content_fill for A1.1/A1.2 routing."""
    if viewport_w <= 0:
        return None

    content_nodes: list[dict[str, Any]] = []
    for node in nodes:
        tag = (node.get("tag") or "").lower()
        rect = node.get("rect") or {}
        width = _to_float(rect.get("width"))
        height = _to_float(rect.get("height"))
        if tag in {"html", "body"}:
            continue
        if width >= viewport_w * _CONTENT_BG_RATIO:
            continue
        if width <= _CONTENT_MIN_W or height <= _CONTENT_MIN_H:
            continue
        content_nodes.append(node)

    if not content_nodes:
        return None

    max_right = max(_to_float((node.get("rect") or {}).get("right")) for node in content_nodes)
    max_bottom = max(_to_float((node.get("rect") or {}).get("bottom")) for node in content_nodes)
    return {
        "max_right": round(max_right, 1),
        "max_bottom": round(max_bottom, 1),
        "fill_right": round(max_right / viewport_w, 4),
        "fill_bottom": round(max_bottom / viewport_h, 4) if viewport_h and viewport_h > 0 else None,
    }


def extract_signals(pair: PairContext) -> SignalBundle:
    """Create standardized signals for a pair.

    Supported MVP overrides:
      page.metadata["signals"] = {"page_overflow": true}
      page.metadata["signals_by_target"][target_env] = {"visibility_diff": true}
      target_env.metadata["signals"] = {"size_diff": true}
    """
    flags: dict[str, bool] = {}
    metrics: dict[str, Any] = {}

    page_signals = pair.metadata.get("signals", {}) if pair.metadata else {}
    if isinstance(page_signals, Mapping):
        flags.update(_bool_flags(page_signals))

    by_target = pair.metadata.get("signals_by_target", {}) if pair.metadata else {}
    if isinstance(by_target, Mapping):
        target_signals = by_target.get(pair.target_name, {})
        if isinstance(target_signals, Mapping):
            flags.update(_bool_flags(target_signals))

    env_signals = pair.target_env.metadata.get("signals", {}) if pair.target_env.metadata else {}
    if isinstance(env_signals, Mapping):
        flags.update(_bool_flags(env_signals))

    metrics["has_ref_screenshot"] = bool(
        pair.ref_env.screenshot_path and Path(pair.ref_env.screenshot_path).exists()
    )
    metrics["has_target_screenshot"] = bool(
        pair.target_env.screenshot_path and Path(pair.target_env.screenshot_path).exists()
    )
    ref_nodes = _load_jsonl_nodes(pair.ref_env.dom_path)
    target_nodes = _load_jsonl_nodes(pair.target_env.dom_path)
    flags["target_has_device_width_meta"] = _has_device_width_meta(target_nodes)
    target_width = _viewport_width(pair.target_env.viewport)
    flags["viewport_overflow"] = _root_viewport_overflow(target_nodes)
    flags["container_overflow"] = _has_container_overflow(target_nodes)
    ref_overlap_pairs = _sibling_overlap_pairs(ref_nodes)
    target_overlap_pairs = _sibling_overlap_pairs(target_nodes)
    new_target_overlap_pairs = target_overlap_pairs - ref_overlap_pairs
    page_overlap, overlap_metrics = _page_overlap_pairs(new_target_overlap_pairs, target_nodes)
    metrics.update(overlap_metrics)
    metrics["target_sibling_overlap_pair_count"] = len(target_overlap_pairs)
    metrics["ref_sibling_overlap_pair_count"] = len(ref_overlap_pairs)
    flags["sibling_overlap"] = page_overlap
    size_diff, size_metrics = _pairwise_size_diff(pair.ref_env, pair.target_env, ref_nodes, target_nodes)
    visibility_diff, visibility_metrics = _pairwise_visibility_diff(pair.ref_env, pair.target_env, ref_nodes, target_nodes)
    appearance_diff, appearance_metrics = _pairwise_appearance_diff(pair, ref_nodes, target_nodes)
    should_check_whitespace = pair.branch == "XBI" or (
        pair.branch == "XDI"
        and target_width is not None
        and target_width > XDI_REFLOW_VIEWPORT_THRESHOLD
        and not flags["target_has_device_width_meta"]
    )
    if should_check_whitespace:
        whitespace_anomaly, whitespace_metrics = _screenshot_whitespace_anomaly(
            pair.ref_env,
            pair.target_env,
            allow_xbi_mild_bottom_band=pair.branch == "XBI",
            allow_xdi_top_shift=pair.branch == "XDI",
        )
    else:
        whitespace_anomaly, whitespace_metrics = None, {
            "whitespace_image_check": "not-applicable-precheck",
        }
    flags.setdefault("size_diff", size_diff)
    flags.setdefault("visibility_diff", visibility_diff)
    flags.setdefault("appearance_diff", appearance_diff)
    if whitespace_anomaly is not None:
        flags.setdefault("whitespace_anomaly", whitespace_anomaly)
    metrics.update(size_metrics)
    metrics.update(visibility_metrics)
    metrics.update(appearance_metrics)
    metrics.update(whitespace_metrics)

    if pair.ref_env.viewport:
        metrics["ref_viewport"] = dict(pair.ref_env.viewport)
    if pair.target_env.viewport:
        metrics["target_viewport"] = dict(pair.target_env.viewport)
        if target_width is not None:
            metrics["target_viewport_width"] = target_width
            target_height = _to_float(pair.target_env.viewport.get("height"), 0.0)
            fill = _content_fill(target_nodes, target_width, target_height)
            metrics["target_content_fill"] = fill
            flags["horizontal_overflow"] = _has_horizontal_overflow(target_nodes, target_width)

    if pair.branch == "XDI" and "responsive_passed" not in flags:
        target_width = _viewport_width(pair.target_env.viewport)
        metrics["xdi_reflow_viewport_threshold"] = XDI_REFLOW_VIEWPORT_THRESHOLD
        if target_width is not None:
            flags["target_viewport_gt_800"] = target_width > XDI_REFLOW_VIEWPORT_THRESHOLD
            flags["target_viewport_lt_800"] = target_width < XDI_REFLOW_VIEWPORT_THRESHOLD
            if target_width < XDI_REFLOW_VIEWPORT_THRESHOLD:
                flags["responsive_passed"] = True
            elif target_width > XDI_REFLOW_VIEWPORT_THRESHOLD:
                flags["responsive_passed"] = False

    return SignalBundle(
        flags=flags,
        metrics=metrics,
        raw={
            "ref_dom": str(pair.ref_env.dom_path) if pair.ref_env.dom_path else None,
            "target_dom": str(pair.target_env.dom_path) if pair.target_env.dom_path else None,
        },
    )

