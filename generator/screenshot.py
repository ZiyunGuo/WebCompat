import argparse
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import base64, io, sys, time
import re
from dataclasses import dataclass, field
import numpy as np
from PIL import ImageChops 
from PIL import Image  # type: ignore
from loguru import logger as _LOGGER  # type: ignore
import json

try:
    import cv2
except ModuleNotFoundError:
    cv2 = None  # type: ignore


DEVICE_CROP_PRESETS = {
    "iphone13_safari": {"top": 141, "bottom": 402},
    "iphone13_chrome": {"top": 292, "bottom": 235},
    "pixel7_chrome": {"top": 0, "bottom":210},
    "win_edge": {"top": 0, "bottom": 0},
    "win_chrome": {"top": 0, "bottom": 0},
    "win_firefox": {"top": 0, "bottom": 0},
    "mac_safari": {"top": 0, "bottom": 0},
    "mac_chrome": {"top": 0, "bottom": 0},
    "mac_firefox": {"top": 0, "bottom": 0},
}

def _before_capture_freeze_ui(driver):
    """
    暂时禁用页面上的 position: fixed / sticky / 粘性头部/浮层，隐藏滚动条，关掉平滑滚动。
    截完后用 _after_capture_restore_ui 恢复。
    """
    driver.execute_script(r"""
(function(){
  try {
    // 记录并移除 fixed/sticky
    window.__longshot_patched__ = [];
    const all = document.querySelectorAll('*');
    for (const el of all) {
      const st = window.getComputedStyle(el);
      const pos = st.position;
      if (pos === 'fixed' || pos === 'sticky') {
        const rec = {
          el: el,
          style: el.getAttribute('style'),
          cls: el.className
        };
        window.__longshot_patched__.push(rec);
        // 尽量让它不占位也不遮挡
        el.setAttribute('data-longshot-pos', pos);
        el.style.setProperty('position', 'static', 'important');
        el.style.setProperty('top', 'auto', 'important');
        el.style.setProperty('bottom', 'auto', 'important');
        el.style.setProperty('left', 'auto', 'important');
        el.style.setProperty('right', 'auto', 'important');
        el.style.setProperty('transform', 'none', 'important');
        el.style.setProperty('box-shadow', 'none', 'important');
        el.style.setProperty('z-index', '0', 'important');
      }
    }
    // 关掉平滑滚动，避免布局抖动
    document.documentElement.style.scrollBehavior = 'auto';
    // 隐藏滚动条（避免白边/抖动）
    const hideCss = `
      html, body { scrollbar-width: none !important; }
      ::-webkit-scrollbar { display: none !important; }
    `;
    const tag = document.createElement('style');
    tag.setAttribute('id','__longshot_hide_scrollbar__');
    tag.innerHTML = hideCss;
    document.head.appendChild(tag);
    // 去掉 body margin 以减少缝隙
    document.body.style.margin = '0px';
  } catch(e) {}
})();
""")

def _after_capture_restore_ui(driver):
    """恢复 _before_capture_freeze_ui 做的更改"""
    driver.execute_script(r"""
(function(){
  try {
    if (window.__longshot_patched__) {
      for (const rec of window.__longshot_patched__) {
        const el = rec.el;
        if (!el) continue;
        if (rec.style == null) el.removeAttribute('style');
        else el.setAttribute('style', rec.style);
        el.removeAttribute('data-longshot-pos');
      }
    }
    const tag = document.getElementById('__longshot_hide_scrollbar__');
    if (tag && tag.parentNode) tag.parentNode.removeChild(tag);
    // 不强行改回 scroll-behavior，避免影响站点原样
  } catch(e) {}
})();
""")


def _debug(message: str, *, level: str = "info", **context) -> None:
    stamp = time.strftime("%H:%M:%S")
    if _LOGGER is not None:
        log = _LOGGER.bind(**context) if context else _LOGGER
        try:
            log.log(level.upper(), message)
        except ValueError:
            log.info(message)
        return
    if context:
        extras = ", ".join(f"{k}={v}" for k, v in context.items())
        print(f"[{stamp}] {level.upper()} {message} | {extras}")
    else:
        print(f"[{stamp}] {level.upper()} {message}")



def resolve_device_crop(name: str | None):
    if not name:
        return None
    key = name.lower()
    if key in DEVICE_CROP_PRESETS:
        return DEVICE_CROP_PRESETS[key]
    for k, v in DEVICE_CROP_PRESETS.items():
        if key.startswith(k + "_"):
            return v
    return None



# ==== 新增：平台与裁剪推断 ====
# ==== iOS 真机判定与固定裁剪 ====





def capture_seg(
    driver,
    out_dir,
    viewport_meta,
    pause=0.40,
    step_ratio=0.65,
):
    """
    阶段一：滚动截屏 + 保存原始分段截图（不裁剪、不拼接）
    
    参数：
        driver: Selenium WebDriver 实例
        out_dir: Path 对象，保存截图的目录（会自动创建）
        viewport_meta: 包含 scrollHeight, innerHeight, devicePixelRatio 等的字典
        pause: 每次滚动后等待时间（秒）
        step_ratio: 滚动步长比例（< 1.0 保证重叠）
    
    返回：
        bool: 成功返回 True
    
    输出：
        out_dir/0.png, 1.png, 2.png, ... : 原始截图（包含系统UI）
        out_dir/meta.txt : 每行一个 JSON，记录 {index, scrollTop, stepSize, ...}
    """

    
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    meta_file = out_dir / "meta.txt"
    
    # 读取页面尺寸
    scroll_height = float(viewport_meta.get("scrollHeight", 0) or 0)
    inner_height = float(viewport_meta.get("innerHeight", 0) or 0)
    viewport_height = float(viewport_meta.get("viewportHeight", inner_height) or inner_height)
    visible_height = viewport_height or inner_height

    # 若高度无效，尝试现场刷新 viewport 元信息
    if scroll_height <= 0 or visible_height <= 0:
        for attempt in range(5):
            try:
                time.sleep(0.5)
                result = driver.execute_script(
                    "return (function(){try{const vv=window.visualViewport||{};const sh=Math.max(document.documentElement&&document.documentElement.scrollHeight||0,document.body&&document.body.scrollHeight||0,0);return {innerHeight: window.innerHeight||0, viewportHeight: vv.height||window.innerHeight||0, devicePixelRatio: window.devicePixelRatio||1, offsetTop: vv.offsetTop||0, scrollHeight: sh};}catch(e){return {innerHeight:0,viewportHeight:0,devicePixelRatio:1,offsetTop:0,scrollHeight:0};}})();"
                )
                if result and isinstance(result, dict):
                    scroll_height = float(result.get("scrollHeight", 0) or 0)
                    inner_height = float(result.get("innerHeight", 0) or 0)
                    viewport_height = float(result.get("viewportHeight", inner_height) or inner_height)
                    visible_height = viewport_height or inner_height
                    _debug("viewport refreshed",
                           attempt=attempt+1,
                           scroll_height=round(scroll_height,2),
                           visible_height=round(visible_height,2))
                    if scroll_height > 0 and visible_height > 0:
                        break
            except Exception:
                pass

    if scroll_height <= 0 or visible_height <= 0:
        _debug("scroll capture aborted: invalid heights",
               scroll_height=scroll_height, visible_height=visible_height)
        return False
    
    try:
        dpr = float(viewport_meta.get("devicePixelRatio", 1) or 1)
    except Exception:
        dpr = 1.0
    
    # 计算滚动步长（CSS 像素）
    step_css = max(8.0, min(visible_height - 1.0, visible_height * max(0.1, min(0.95, step_ratio))))
    
    _debug("scroll capture start (segment-only mode)",
           scroll_height=round(scroll_height, 2),
           visible_height=round(visible_height, 2),
           step_css=round(step_css, 2),
           dpr=round(dpr, 2))
    
    metadata_lines = []
    
    # 初始状态元数据
    metadata_lines.append(json.dumps({
        "event": "init",
        "scrollHeight": round(scroll_height, 2),
        "visibleHeight": round(visible_height, 2),
        "stepCss": round(step_css, 2),
        "dpr": round(dpr, 2),
        "pause": pause,
        "stepRatio": step_ratio,
    }, ensure_ascii=False))
    
    try:
        _before_capture_freeze_ui(driver)
        
        # 获取初始 scrollTop
        try:
            current_scroll = float(driver.execute_script(
                "return window.scrollY || document.documentElement.scrollTop || document.body.scrollTop || 0;"))
        except Exception:
            current_scroll = 0.0
        
        # 第一张截图（顶部）
        img_data = driver.get_screenshot_as_base64()
        img_bytes = base64.b64decode(img_data)
        img_path = out_dir / "0.png"
        img_path.write_bytes(img_bytes)
        
        metadata_lines.append(json.dumps({
            "event": "segment",
            "index": 0,
            "scrollTop": round(current_scroll, 2),
            "stepSize": 0,
            "fileName": "0.png",
        }, ensure_ascii=False))
        
        _debug("segment saved", index=0, scrollTop=round(current_scroll, 2))
        
        # 主循环：滚动并截图
        max_iter = int(max(1, (scroll_height / max(1.0, step_css)) + 6))
        segment_index = 1
        
        for idx in range(1, max_iter + 1):
            target_scroll = current_scroll + step_css
            if target_scroll >= scroll_height - visible_height:
                target_scroll = max(0.0, scroll_height - visible_height)
            
            # 执行滚动
            driver.execute_script(
                "window.scrollTo({top:%s,left:0,behavior:'instant'})" % max(0.0, target_scroll))
            time.sleep(pause)
            
            # 获取实际 scrollTop
            try:
                actual_scroll = float(driver.execute_script(
                    "return window.scrollY || document.documentElement.scrollTop || document.body.scrollTop || 0;"))
            except Exception:
                actual_scroll = target_scroll
            actual_scroll = max(0.0, min(scroll_height, actual_scroll))
            
            # 计算实际步长
            actual_step = actual_scroll - current_scroll
            if actual_step <= 0.5:
                _debug("scroll delta too small, skipping", idx=idx, delta=actual_step)
                continue
            
            # 截图
            img_data = driver.get_screenshot_as_base64()
            img_bytes = base64.b64decode(img_data)
            img_path = out_dir / f"{segment_index}.png"
            img_path.write_bytes(img_bytes)
            
            metadata_lines.append(json.dumps({
                "event": "segment",
                "index": segment_index,
                "scrollTop": round(actual_scroll, 2),
                "stepSize": round(actual_step, 2),
                "fileName": f"{segment_index}.png",
            }, ensure_ascii=False))
            
            _debug("segment saved", index=segment_index, scrollTop=round(actual_scroll, 2), step=round(actual_step, 2))
            
            segment_index += 1
            current_scroll = actual_scroll
            
            # 检查是否到达底部
            if current_scroll >= scroll_height - visible_height - 1:
                _debug("reached bottom", index=segment_index - 1, scrollTop=round(current_scroll, 2))
                break
        
        # 写入元数据文件
        meta_file.write_text("\n".join(metadata_lines) + "\n", encoding="utf-8")
        _debug("scroll capture complete (segment-only)", segments=segment_index, meta=str(meta_file))
        
        return True
        
    except Exception as exc:
        _debug("scroll capture failed", error=str(exc))
        metadata_lines.append(json.dumps({"event": "error", "message": str(exc)}, ensure_ascii=False))
        try:
            meta_file.write_text("\n".join(metadata_lines) + "\n", encoding="utf-8")
        except Exception:
            pass
        return False
    finally:
        try:
            driver.execute_script("window.scrollTo({top:0,left:0,behavior:'instant'})")
        except Exception:
            pass
        try:
            _after_capture_restore_ui(driver)
        except Exception:
            pass


# ═══════════════════════════════════════════════════════════════════════════
#  Data Structures
# ═══════════════════════════════════════════════════════════════════════════

_SKIP_KEYWORDS = frozenset({"long", "annotation", "cropped", "stitch"})


@dataclass
class StitchResult:
    """``stitch_screenshots_from_segments`` 的返回结果。

    可直接用 ``if result:`` 判断是否成功（兼容原来返回 bool 的用法）。
    """
    success: bool
    output_path: Optional[Path] = None
    final_size: Optional[Tuple[int, int]] = None       # (width, height)
    stitched_image: Optional[np.ndarray] = None         # 拼接/裁剪后的图像数组
    stitch_info: List[Dict[str, Any]] = field(default_factory=list)
    meta_info: Optional[Dict[str, Any]] = None
    image_count: int = 0
    image_heights: List[int] = field(default_factory=list)
    crop_params: Optional[Dict[str, int]] = None
    error: Optional[str] = None

    def __bool__(self) -> bool:
        return self.success


# ═══════════════════════════════════════════════════════════════════════════
#  Image Loading
# ═══════════════════════════════════════════════════════════════════════════

def _load_segment_images(folder: Path) -> Tuple[List[np.ndarray], List[Path]]:
    """加载 *folder* 下所有分段截图 PNG（按文件名数字顺序，跳过已生成产物）。"""
    images: List[np.ndarray] = []
    paths: List[Path] = []

    def _segment_sort_key(path: Path) -> Tuple[int, int | str]:
        stem = path.stem
        if stem.isdigit():
            return (0, int(stem))
        match = re.search(r"\d+", stem)
        if match:
            return (0, int(match.group(0)))
        return (1, stem.lower())

    for p in sorted(Path(folder).glob("*.png"), key=_segment_sort_key):
        if any(kw in p.stem.lower() for kw in _SKIP_KEYWORDS):
            continue
        img = cv2.imread(str(p))
        if img is not None:
            images.append(img)
            paths.append(p)
    return images, paths


def _crop_content_regions(
    images: List[np.ndarray],
    top_crop: int,
    bottom_crop: int,
) -> List[np.ndarray]:
    """对图片列表统一裁剪顶部/底部，返回内容区域列表。"""
    if not images:
        return []
    H = images[0].shape[0]
    top = max(0, top_crop)
    bot = max(0, bottom_crop)
    if top + bot >= H:
        return [img.copy() for img in images]
    return [img[top : H - bot, :, :] for img in images]


# ═══════════════════════════════════════════════════════════════════════════
#  Meta File Parsing
# ═══════════════════════════════════════════════════════════════════════════

def _parse_meta_file(folder: Path) -> Tuple[Optional[Dict], List[Dict]]:
    """解析 ``folder/meta.txt``，返回 (init_data, segment_events)。"""
    meta_path = Path(folder) / "meta.txt"
    if not meta_path.exists():
        return None, []
    try:
        init_data: Optional[Dict] = None
        segments: List[Dict] = []
        for line in meta_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            entry = json.loads(line)
            evt = entry.get("event")
            if evt == "init":
                init_data = entry
            elif evt == "segment":
                segments.append(entry)
        return init_data, segments
    except Exception as exc:
        _debug("failed to parse meta.txt", error=str(exc))
        return None, []


def _compute_overlap_hints(
    init_data: Optional[Dict],
    segments_meta: List[Dict],
    content_image_height: int,
) -> Tuple[Optional[List[Optional[int]]], Optional[Dict[str, Any]]]:
    """根据 meta 中 init / segment 信息，推算每对图片间的重叠像素。"""
    if not init_data or len(segments_meta) < 2:
        return None, None

    visible = float(
        init_data.get("visibleHeight", 0)
        or init_data.get("viewportHeight", 0)
        or 0
    )
    dpr = float(init_data.get("dpr", 1) or 1)
    viewport_height = float(init_data.get("viewportHeight", 0) or 0)

    # 真实缩放系数
    if content_image_height > 0 and visible > 0 and dpr > 0:
        real_scale = content_image_height / (visible * dpr)
    else:
        real_scale = 1.0

    # 每 CSS 像素对应的图片像素
    px_per_css = (content_image_height / visible) if (content_image_height > 0 and visible > 0) else dpr

    overlaps: List[Optional[int]] = []
    steps: List[float] = []
    overlaps_css: List[Optional[float]] = []

    for i in range(1, len(segments_meta)):
        step = float(segments_meta[i].get("stepSize", 0) or 0)
        steps.append(step)
        if step <= 0 or visible <= 0:
            overlaps.append(None)
            overlaps_css.append(None)
            continue
        oc = max(0.0, visible - step)
        overlaps_css.append(oc)
        overlaps.append(int(round(oc * px_per_css)))

    meta_info: Dict[str, Any] = {
        "dpr": dpr,
        "real_scale": real_scale,
        "px_per_css": px_per_css,
        "visibleHeight": visible,
        "viewportHeight": viewport_height,
        "content_image_height": content_image_height,
        "steps": steps,
        "overlaps_css": overlaps_css,
        "overlaps_px": overlaps,
    }

    if all(v is None for v in overlaps):
        return None, meta_info
    return overlaps, meta_info


# ═══════════════════════════════════════════════════════════════════════════
#  Overlap Detection
# ═══════════════════════════════════════════════════════════════════════════

# 每行判定为"匹配"的每像素各通道平均差阈值（0-255）
_ROW_MATCH_THRESHOLD: float = 3.0


def _color_row_score(
    prev_region: np.ndarray,
    curr_region: np.ndarray,
) -> Tuple[float, float]:
    """彩色逐行像素比较（保留 BGR 三通道，不转灰度）。

    Args:
        prev_region: 上一张图的候选重叠区域，shape (H, W, 3)
        curr_region: 当前图的候选重叠区域，shape (H, W, 3)

    Returns:
        mean_diff   : 所有行的每像素每通道平均绝对差（越小越好，范围 0-255）
        match_ratio : 行均差 < _ROW_MATCH_THRESHOLD 的行占比（越大越好，范围 0-1）

    为何用彩色逐行而非灰度全区均值：
    - 彩色保留色相，灰度会把不同颜色压缩到相近亮度导致漏判；
    - 逐行让每行独立投票，避免少量完美匹配行掩盖大量失配行；
    - 在纯色大背景下，所有候选重叠量 mean_diff≈0，此时 meta 数据
      负责精确定位，图像验证仅负责确认——这才是 sound 的分工。
    """
    diff = np.abs(prev_region.astype(np.int16) - curr_region.astype(np.int16))
    row_means = diff.mean(axis=(1, 2))                       # shape: (H,)
    mean_diff = float(row_means.mean())
    match_ratio = float((row_means < _ROW_MATCH_THRESHOLD).mean())
    return mean_diff, match_ratio


def _find_best_overlap(
    prev_img: np.ndarray,
    curr_img: np.ndarray,
    min_overlap: int,
    preferred_overlap: Optional[int] = None,
    force_image_match: bool = False,
    fine_tune_window: int = 20,
    good_diff: float = 5.0,
    good_ratio: float = 0.4,
    bad_diff: float = 15.0,
    bad_ratio: float = 0.2,
) -> Tuple[int, float]:
    """在竖直方向找到 prev 底部与 curr 顶部的最佳重叠高度。

    策略（meta 优先，彩色图像校验）：

    1. 若有 preferred_overlap（由 meta.txt scrollTop/stepSize/dpr 精确推算）：
       a. 在 ±fine_tune_window px 内用彩色逐行匹配微调
          （处理 DPR 舍入、浮点截断等小误差）。
       b. 若微调后 mean_diff ≤ good_diff 且 match_ratio ≥ good_ratio
          → 匹配成功，直接返回，不做全局扫描。
       c. 若 mean_diff > bad_diff 或 match_ratio < bad_ratio
          → meta 可能有误（滚动不准、截图时序问题），
            回退全范围彩色扫描取全局最优。
       d. 否则（中间区域，内容稀少无法强力验证）
          → 仍返回窗口最优，信任 meta 大方向。
    2. force_image_match=True 或无 preferred_overlap → 全范围彩色扫描。

    为何此设计比原灰度全局扫描更 sound：
    - 原算法在大面积纯色背景下，[min_overlap, max_overlap) 所有位置灰度差≈0，
      只能返回 min_overlap，导致实际重叠量不足、重复拼贴。
    - 新设计中，meta.txt 的 scrollTop 差即是真实滚动量，彩色匹配仅作校验；
      纯色背景时 meta 天然正确，彩色验证 mean_diff≈0 也会通过，两者一致。
    """
    h, w = prev_img.shape[:2]
    max_overlap = h - 10
    x_start, x_end = int(w * 0.1), int(w * 0.9)

    def _score_at(overlap: int) -> Tuple[float, float]:
        """返回 (mean_diff, match_ratio)；越界返回 (inf, 0)。"""
        if not (min_overlap <= overlap < max_overlap):
            return float("inf"), 0.0
        ps = prev_img[h - overlap : h, x_start:x_end]
        cs = curr_img[:overlap, x_start:x_end]
        if ps.shape != cs.shape or ps.size == 0:
            return float("inf"), 0.0
        return _color_row_score(ps, cs)

    def _rank(mean_diff: float, match_ratio: float) -> float:
        """综合排序分（越低越好）：优先低 mean_diff，次要高 match_ratio。"""
        return mean_diff - match_ratio * 2.0

    def _scan(lo: int, hi: int) -> Tuple[int, float, float]:
        """扫描 [lo, hi)，返回 (best_overlap, best_mean_diff, best_match_ratio)。"""
        best_ov = lo
        best_md, best_mr = float("inf"), 0.0
        best_rank = float("inf")
        for ov in range(lo, min(hi, max_overlap)):
            md, mr = _score_at(ov)
            rank = _rank(md, mr)
            if rank < best_rank:
                best_rank, best_ov, best_md, best_mr = rank, ov, md, mr
        return best_ov, best_md, best_mr

    # ── 全范围扫描（无 meta hint 或强制图像匹配）────────────────────────────
    if force_image_match or preferred_overlap is None:
        best_ov, best_md, best_mr = _scan(min_overlap, max_overlap)
        _debug("full color scan (no meta)", overlap=best_ov,
               mean_diff=round(best_md, 2), match_ratio=round(best_mr, 2))
        return best_ov, best_md

    # ── meta 优先：在 hint ± fine_tune_window 内精细搜索 ────────────────────
    lo = max(min_overlap, preferred_overlap - fine_tune_window)
    hi = min(max_overlap, preferred_overlap + fine_tune_window + 1)
    best_ov, best_md, best_mr = _scan(lo, hi)

    _debug("meta-guided color match", preferred=preferred_overlap,
           tuned=best_ov, mean_diff=round(best_md, 2),
           match_ratio=round(best_mr, 2))

    # 情况 b：匹配明确成功 → 接受
    if best_md <= good_diff and best_mr >= good_ratio:
        return best_ov, best_md

    # 情况 c：meta 明显失败 → 全范围彩色扫描兜底
    if best_md > bad_diff or best_mr < bad_ratio:
        _debug(
            "meta overlap verification failed, falling back to full color scan",
            level="warning",
            preferred=preferred_overlap,
            window_best=best_ov,
            mean_diff=round(best_md, 2),
            match_ratio=round(best_mr, 2),
        )
        global_ov, global_md, global_mr = _scan(min_overlap, max_overlap)
        if _rank(global_md, global_mr) < _rank(best_md, best_mr):
            return global_ov, global_md

    # 情况 d：中间区域，信任 meta 大方向
    return best_ov, best_md


# ═══════════════════════════════════════════════════════════════════════════
#  Core Stitching
# ═══════════════════════════════════════════════════════════════════════════

def _stitch_images(
    content_images: List[np.ndarray],
    min_overlap: int = 200,
    preferred_overlaps=None,
    force_image_match: bool = False,
) -> Tuple[np.ndarray, List[Dict[str, Any]]]:
    """顺序拼接内容图片列表，返回 (stitched, stitch_info)。"""
    if not content_images:
        raise ValueError("No content images to stitch")

    stitched = content_images[0].copy()
    h0 = content_images[0].shape[0]
    stitch_info: List[Dict[str, Any]] = [{
        "image_idx": 0,
        "y_start": 0,
        "y_end": h0,
        "overlap": 0,
        "image_height": h0,
        "contributed_height": h0,
    }]
    current_y = h0

    for i in range(1, len(content_images)):
        # 解析 hint
        hint: Optional[int] = None
        if isinstance(preferred_overlaps, list) and len(preferred_overlaps) >= i:
            hint = preferred_overlaps[i - 1]
        elif isinstance(preferred_overlaps, (int, float)):
            hint = int(preferred_overlaps)

        overlap, score = _find_best_overlap(
            content_images[i - 1], content_images[i],
            min_overlap, hint, force_image_match,
        )
        _debug("stitch segment", index=i, overlap=overlap,
               score=round(score, 2), hint=hint)

        h = content_images[i].shape[0]
        contributed = h - overlap
        stitch_info.append({
            "image_idx": i,
            "y_start": current_y,
            "y_end": current_y + contributed,
            "overlap": overlap,
            "image_height": h,
            "contributed_height": contributed,
        })
        stitched = np.vstack([stitched, content_images[i][overlap:, :, :]])
        current_y += contributed

    return stitched, stitch_info


# ═══════════════════════════════════════════════════════════════════════════
#  Annotation & Metadata Helpers
# ═══════════════════════════════════════════════════════════════════════════

def _create_stitch_annotation(
    stitched_image: np.ndarray,
    stitch_info: List[Dict[str, Any]],
    output_path: Path,
    meta_info: Optional[Dict[str, Any]] = None,
) -> None:
    """在拼接结果上标注每张图的贡献区域和分割线。"""
    annotated = stitched_image.copy()
    H, W = annotated.shape[:2]
    colors = [
        (0, 255, 0), (255, 0, 0), (0, 255, 255),
        (255, 0, 255), (0, 165, 255), (255, 255, 0),
    ]

    for idx, info in enumerate(stitch_info):
        color = colors[idx % len(colors)]
        y_start, y_end = info["y_start"], info["y_end"]
        cv2.rectangle(annotated, (0, y_start), (30, y_end), color, -1)
        if idx > 0:
            cv2.line(annotated, (0, y_start), (W, y_start), color, 2)
        text_y = y_start + 40 if y_start + 40 < y_end else y_end - 10
        label = f"Img{idx}: overlap={info['overlap']}px, contributed={info['contributed_height']}px"
        cv2.putText(annotated, label, (40, text_y),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.8, color, 2)

    if meta_info:
        info_lines = [
            f"DPR: {meta_info.get('dpr', 'N/A')}",
            (f"Real Scale: {meta_info['real_scale']:.4f}"
             if meta_info.get("real_scale") else "Real Scale: N/A"),
            (f"Px/CSS: {meta_info['px_per_css']:.2f}"
             if meta_info.get("px_per_css") else "Px/CSS: N/A"),
            f"VisibleHeight: {meta_info.get('visibleHeight', 'N/A')}px",
        ]
        steps = meta_info.get("steps", [])
        if steps:
            info_lines.append(f"Steps: {steps}")
        for i, line in enumerate(info_lines):
            cv2.putText(annotated, line, (W - 400, 30 + i * 25),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)

    cv2.imwrite(str(output_path), annotated)
    _debug("stitch annotation saved", path=str(output_path))


def _save_stitch_metadata(
    output_path: Path,
    stitch_info: List[Dict[str, Any]],
    meta_info: Optional[Dict[str, Any]],
    image_heights: List[int],
    crop_params: Dict[str, int],
    final_width: Optional[int] = None,
) -> None:
    """将拼接元数据写入 JSON 文件。"""
    total_height = stitch_info[-1]["y_end"] if stitch_info else 0
    metadata = {
        "crop_params": crop_params,
        "source_meta": meta_info or {},
        "image_heights": image_heights,
        "stitch_info": stitch_info,
        "final_height": total_height,
        "final_width": final_width,
    }
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(metadata, f, indent=2, ensure_ascii=False)
    _debug("stitch metadata saved", path=str(output_path))


def _save_extras(result: StitchResult) -> None:
    """根据 StitchResult 保存拼接注释图和元数据 JSON（仅多图模式）。"""
    if not result or result.image_count < 2:
        return
    out = result.output_path
    if out is None:
        return

    stem, suffix, parent = out.stem, out.suffix, out.parent

    # 拼接注释图
    if result.stitched_image is not None and result.stitch_info:
        ann_path = parent / f"{stem}_stitch_annotation{suffix}"
        _create_stitch_annotation(
            result.stitched_image, result.stitch_info, ann_path, result.meta_info,
        )

    # 元数据 JSON
    if result.stitch_info:
        meta_path = parent / f"{stem}_stitch_meta.json"
        fw = result.final_size[0] if result.final_size else None
        _save_stitch_metadata(
            meta_path, result.stitch_info, result.meta_info,
            result.image_heights, result.crop_params or {}, fw,
        )


# ═══════════════════════════════════════════════════════════════════════════
#  Main Stitch Interface
# ═══════════════════════════════════════════════════════════════════════════

def stitch_screenshots_from_segments(
    segments_dir,
    output_path,
    crop_top_px=None,
    crop_bottom_px=None,
):
    """从分段截图目录拼接生成长截图（核心入口）。

    读取 *segments_dir* 下的 PNG 分段截图及可选 ``meta.txt``，
    裁剪顶部/底部固定 UI，智能拼接后保存到 *output_path*。
    同时在同一目录下生成注释图（*_stitch_annotation.png*）和
    拼接元数据（*_stitch_meta.json*）。

    * 单张图片 → 仅裁剪保存。
    * 多张图片 → 自动检测重叠并拼接。

    Args:
        segments_dir:   包含 ``0.png, 1.png, ...`` 和可选 ``meta.txt`` 的目录。
        output_path:    输出长截图保存路径。
        crop_top_px:    每张截图裁剪顶部像素数（如状态栏），``None`` 表示不裁剪。
        crop_bottom_px: 每张截图裁剪底部像素数（如底部工具栏），``None`` 表示不裁剪。

    Returns:
        StitchResult -- 拼接状态及详细信息，可用 ``bool()`` / ``if result:`` 判断成功。
    """
    if cv2 is None:
        _debug("stitch failed: cv2 (opencv-python) is not installed")
        return StitchResult(success=False, error="cv2 not installed")

    segments_dir = Path(segments_dir)
    output_path = Path(output_path)
    top = crop_top_px or 0
    bottom = crop_bottom_px or 0

    # ---- 加载 ----
    raw_images, paths = _load_segment_images(segments_dir)
    if not raw_images:
        _debug("stitch failed: no valid PNG images found", path=str(segments_dir))
        return StitchResult(success=False, error="No valid PNG images found")

    # ---- 单图模式: 直接裁剪 ----
    if len(raw_images) == 1:
        img = raw_images[0]
        H = img.shape[0]
        if top + bottom >= H:
            return StitchResult(
                success=False,
                error=f"Crop exceeds image height: top={top} + bottom={bottom} >= {H}",
            )
        cropped = img[top : H - bottom, :, :]
        output_path.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(output_path), cropped)
        _debug("single image cropped and saved", output=str(output_path))
        return StitchResult(
            success=True,
            output_path=output_path,
            final_size=(cropped.shape[1], cropped.shape[0]),
            stitched_image=cropped,
            image_count=1,
            image_heights=[cropped.shape[0]],
            crop_params={"top": top, "bottom": bottom},
        )

    # ---- 多图模式: 裁剪 + 拼接 ----
    content_images = _crop_content_regions(raw_images, top, bottom)
    content_h = content_images[0].shape[0]
    _debug("loaded segments for stitching",
           count=len(raw_images),
           content_size=f"{content_images[0].shape[1]}x{content_h}")

    # 从 meta.txt 获取重叠提示
    init_data, segments_meta = _parse_meta_file(segments_dir)
    overlaps, meta_info = _compute_overlap_hints(init_data, segments_meta, content_h)

    # 拼接
    stitched, stitch_info = _stitch_images(
        content_images, min_overlap=200, preferred_overlaps=overlaps,
    )

    # 保存主输出
    output_path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(output_path), stitched)
    w, h = stitched.shape[1], stitched.shape[0]
    _debug("stitch complete", output=str(output_path), size=f"{w}x{h}")

    heights = [img.shape[0] for img in content_images]

    result = StitchResult(
        success=True,
        output_path=output_path,
        final_size=(w, h),
        stitched_image=stitched,
        stitch_info=stitch_info,
        meta_info=meta_info,
        image_count=len(raw_images),
        image_heights=heights,
        crop_params={"top": top, "bottom": bottom},
    )

    # 保存注释图 + 元数据 JSON（与主输出同目录）
    try:
        _save_extras(result)
    except Exception as exc:
        _debug("failed to save extras", error=str(exc))

    return result


# ═══════════════════════════════════════════════════════════════════════════
#  CLI Utilities
# ═══════════════════════════════════════════════════════════════════════════

def _create_annotation_image(
    images: List[np.ndarray],
    top_nav: int,
    bottom_bar: int,
    output_path: Path,
) -> None:
    """生成带注释的原始截图拼接图，标注顶部栏（红）/ 底部栏（蓝）/ 内容区（绿）。"""
    if cv2 is None:
        return
    annotated_images = []
    for idx, img in enumerate(images):
        annotated = img.copy()
        H, W = annotated.shape[:2]
        if top_nav > 0:
            cv2.rectangle(annotated, (0, 0), (W, top_nav), (0, 0, 255), 3)
            cv2.putText(annotated, f"Top: {top_nav}px", (10, top_nav + 35),
                        cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 0, 255), 3)
        if bottom_bar > 0:
            cv2.rectangle(annotated, (0, H - bottom_bar), (W, H), (255, 0, 0), 3)
            cv2.putText(annotated, f"Bottom: {bottom_bar}px", (10, H - bottom_bar - 15),
                        cv2.FONT_HERSHEY_SIMPLEX, 1.2, (255, 0, 0), 3)
        if top_nav > 0 or bottom_bar > 0:
            cv2.rectangle(annotated, (0, top_nav), (W, H - bottom_bar), (0, 255, 0), 2)
            cv2.putText(annotated, "Content Area", (10, top_nav + 70),
                        cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 255, 0), 2)
        cv2.putText(annotated, f"Image {idx}", (W - 200, 50),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.5, (255, 255, 255), 3)
        annotated_images.append(annotated)

    if annotated_images:
        cv2.imwrite(str(output_path), np.vstack(annotated_images))
        _debug("annotation image saved", path=str(output_path), count=len(annotated_images))


def _effective_crop(args) -> tuple:
    """从 CLI args 中解析出最终生效的 top / bottom 裁剪值。"""
    preset = resolve_device_crop(args.device) if args.device else None
    top = args.force_top if args.force_top is not None else (preset.get("top") if preset else None)
    bottom = args.force_bottom if args.force_bottom is not None else (preset.get("bottom") if preset else None)
    return top, bottom


def _clean_artifacts(root: Path, device_filter=None) -> None:
    """删除 root 目录下的拼接 / 裁剪产物。"""
    def _match(path: Path) -> bool:
        if not device_filter:
            return True
        try:
            return device_filter in [p.lower() for p in path.relative_to(root).parts]
        except Exception:
            return False

    removed_files = 0
    for pat in ("*_long.png", "*_cropped.png", "screenshot.png","*_stitch_annotation.png", "*_stitch_meta.json"):
        for f in root.rglob(pat):
            if _match(f):
                try:
                    f.unlink()
                    removed_files += 1
                except Exception as exc:
                    print(f"  Cannot delete {f}: {exc}")

    scope = f"(device={device_filter})" if device_filter else "(all devices)"
    print(f"Cleanup done {scope}: {removed_files} files removed")


def _build_parser():
    parser = argparse.ArgumentParser(
        description="拼接滚动截图（彩色逐行匹配 + meta hint），使用固定裁剪参数",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
使用示例:
  # 单个文件夹
  python screenshot.py --dir screenshots --output long_screenshot.png

  # 批量处理
  python screenshot.py --batch-dir result/screenshot/ios --force-top 141 --force-bottom 402

  # 按设备预设裁剪
  python screenshot.py --dir screenshots --device iphone13_safari

  # 单图裁剪模式
  python screenshot.py --single-crop input.png --output cropped.png --force-top 141 --force-bottom 402

  # 清理产物
  python screenshot.py --batch-dir result/ --clear
        """,
    )

    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--dir", type=str, help="单个截图文件夹路径")
    group.add_argument("--batch-dir", type=str, help="批量处理此目录下所有含 PNG 的子文件夹")
    group.add_argument("--single-crop", type=str, help="单图裁剪模式：裁剪单张图片的顶部和底部")

    parser.add_argument("--clear", action="store_true", default=False,
                        help="清理模式：删除目录下的拼接/裁剪产物")
    parser.add_argument("--device", type=str, default=None,
                        help="设备标识，用于套用预设裁剪（如 iphone13_safari）")
    parser.add_argument("--output", type=str, default="long_screenshot.png",
                        help="输出路径（批量模式下每个文件夹自动命名）")
    parser.add_argument("--force-top", type=int, default=None, help="强制顶部裁剪高度（像素）")
    parser.add_argument("--force-bottom", type=int, default=None, help="强制底部裁剪高度（像素）")
    parser.add_argument("--skip-annotation", action="store_true", help="跳过生成源截图注释图片")

    return parser


def main() -> None:
    args = _build_parser().parse_args()

    top_crop, bottom_crop = _effective_crop(args)

    # ---- 清理模式 ----
    if args.clear:
        root = args.batch_dir or args.dir
        if not root:
            print("--clear 需要配合 --batch-dir 或 --dir 使用")
            sys.exit(1)
        root_path = Path(root)
        if not root_path.exists():
            print(f"目录不存在: {root_path}")
            sys.exit(1)
        device_filter = args.device.lower() if args.device else None
        _clean_artifacts(root_path, device_filter)
        sys.exit(0)

    # ---- 单图裁剪模式 ----
    if args.single_crop:
        if cv2 is None:
            print("[ERROR] Missing dependency 'cv2'. Install with: pip install opencv-python")
            sys.exit(1)
        src = Path(args.single_crop)
        if not src.exists():
            print(f"图片不存在: {src}")
            sys.exit(1)
        img = cv2.imread(str(src))
        if img is None:
            print(f"无法读取图片: {src}")
            sys.exit(1)
        H, W = img.shape[:2]
        t, b = top_crop or 0, bottom_crop or 0
        if t + b >= H:
            print(f"裁剪高度过大: top={t}, bottom={b}, 图片高度={H}")
            sys.exit(1)
        cropped = img[t : H - b, :, :]
        out = Path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(out), cropped)
        print(f"单图裁剪完成: {out}  ({W}x{H} -> {cropped.shape[1]}x{cropped.shape[0]}, "
              f"top={t}px, bottom={b}px)")
        return

    # ---- 批量处理模式 ----
    if args.batch_dir:
        batch_root = Path(args.batch_dir)
        if not batch_root.exists():
            print(f"批量目录不存在: {batch_root}")
            sys.exit(1)

        device_filter = args.device.lower() if args.device else None
        folders = []
        for item in sorted(batch_root.rglob("*")):
            if not (item.is_dir() and list(item.glob("*.png"))):
                continue
            if device_filter and item.parent.name.lower() != device_filter:
                continue
            folders.append(item)

        if not folders:
            print(f"未找到包含 PNG 的子文件夹: {batch_root}")
            sys.exit(1)

        print(f"找到 {len(folders)} 个文件夹待处理")
        print("=" * 70)

        success_list = []
        failed_list = []

        for folder in folders:
            name = folder.name
            print(f"\n[{name}] 开始处理...")

            n_pngs = sum(
                1 for p in folder.glob("*.png")
                if not any(kw in p.stem.lower() for kw in _SKIP_KEYWORDS)
            )
            output = folder / (f"{name}_cropped.png" if n_pngs == 1 else f"{name}_long.png")

            try:
                result = stitch_screenshots_from_segments(
                    folder, output, crop_top_px=top_crop, crop_bottom_px=bottom_crop,
                )
                if result:
                    w, h = result.final_size or (0, 0)
                    print(f"   Done: {output.name} ({w}x{h})")
                    success_list.append(name)
                else:
                    print(f"   Failed: {result.error}")
                    failed_list.append((name, result.error or "unknown"))
            except Exception as exc:
                print(f"   Failed: {exc}")
                failed_list.append((name, str(exc)))

        print("\n" + "=" * 70)
        print(f"Success: {len(success_list)}")
        print(f"Failed:  {len(failed_list)}")
        if failed_list:
            print("\nFailed list:")
            for n, msg in failed_list:
                print(f"  - {n}: {msg}")
        return

    # ---- 单文件夹模式 ----
    folder = Path(args.dir)
    if not folder.exists():
        print(f"目录不存在: {folder}")
        sys.exit(1)

    output = Path(args.output)

    result = stitch_screenshots_from_segments(
        folder, output, crop_top_px=top_crop, crop_bottom_px=bottom_crop,
    )

    if not result:
        print(f"Failed: {result.error}")
        sys.exit(1)

    # 源截图注释（可选）
    if not args.skip_annotation and result.image_count > 1:
        raw_images, _ = _load_segment_images(folder)
        ann_path = output.parent / f"{output.stem}_annotation{output.suffix}"
        _create_annotation_image(raw_images, top_crop or 0, bottom_crop or 0, ann_path)

    w, h = result.final_size or (0, 0)
    print(f"Final size: {w}x{h}")


if __name__ == "__main__":
    main()

