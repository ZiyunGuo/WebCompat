import time
from typing import Dict

SIMPLE_JS = """
var cfg = arguments[0] || {};
var selector = cfg.selector || '*';
var maxCount = cfg.maxCount || 1500;

/* ── helpers ─────────────────────────────────────────────── */
function getXPath(el) {
  if (!el || el.nodeType !== 1) return '';
  if (el === document.body) return '/html/body';
  var parts = [], cur = el;
  while (cur && cur.nodeType === 1) {
    var nth = 1, sib = cur.previousElementSibling;
    while (sib) { if (sib.nodeName === cur.nodeName) nth++; sib = sib.previousElementSibling; }
    parts.unshift(cur.nodeName.toLowerCase() + '[' + nth + ']');
    cur = cur.parentElement;
  }
  return '/' + parts.join('/');
}

function getAttrs(el) {
  var o = {};
  for (var a = 0; a < el.attributes.length; a++)
    o[el.attributes[a].name] = el.attributes[a].value;
  return o;
}

function getClientRectsArr(el) {
  var rects = el.getClientRects(), arr = [];
  for (var r = 0; r < rects.length; r++) {
    var rc = rects[r];
    arr.push({ x: rc.x, y: rc.y, width: rc.width, height: rc.height,
               top: rc.top, right: rc.right, bottom: rc.bottom, left: rc.left });
  }
  return arr;
}

/* ── page-level scroll context ───────────────────────────── */
var docEl = document.documentElement;
var pageScroll = {
  scrollWidth:  Math.max(docEl.scrollWidth  || 0, document.body.scrollWidth  || 0),
  scrollHeight: Math.max(docEl.scrollHeight || 0, document.body.scrollHeight || 0),
  clientWidth:  docEl.clientWidth  || document.body.clientWidth  || 0,
  clientHeight: docEl.clientHeight || document.body.clientHeight || 0,
  scrollX: window.scrollX || window.pageXOffset || 0,
  scrollY: window.scrollY || window.pageYOffset || 0,
  devicePixelRatio: window.devicePixelRatio || 1
};

/* ── collect & index all candidate elements ──────────────── */
var rawEls = document.querySelectorAll(selector);
var limit  = Math.min(maxCount, rawEls.length);

var eleMap = (typeof WeakMap !== 'undefined') ? new WeakMap() : null;
if (eleMap) {
  for (var k = 0; k < limit; k++) eleMap.set(rawEls[k], k);
}

/* ── main loop ───────────────────────────────────────────── */
var items = [];
for (var i = 0; i < limit; i++) {
  var el   = rawEls[i];
  var rect = el.getBoundingClientRect();
  var cs   = window.getComputedStyle(el);

  /* ── 1. Node structure ─────────────────────────────────── */
  var parentEl = el.parentElement;
  var parent_id = (eleMap && parentEl && eleMap.has(parentEl))
                  ? eleMap.get(parentEl) : null;
  var children_ids = [];
  if (eleMap) {
    for (var c = 0; c < el.children.length; c++) {
      var ch = el.children[c];
      if (eleMap.has(ch)) children_ids.push(eleMap.get(ch));
    }
  }
  var depth = 0;
  var dc = el.parentElement;
  while (dc) { depth++; dc = dc.parentElement; }

  var sibling_index = 0;
  var ps = el.previousElementSibling;
  while (ps) { sibling_index++; ps = ps.previousElementSibling; }

  /* ── 2. Visibility / state flags ───────────────────────── */
  var csDisplay    = cs.display;
  var csVisibility = cs.visibility;
  var csOpacity    = parseFloat(cs.opacity);
  var isDisplayNone      = (csDisplay === 'none');
  var isVisibilityHidden = (csVisibility === 'hidden' || csVisibility === 'collapse');
  var isOpacityZero      = (csOpacity === 0);
  var isZeroSized        = (rect.width === 0 || rect.height === 0);
  var isVisibleByStyle   = !isDisplayNone && !isVisibilityHidden && !isOpacityZero && !isZeroSized;
  var vw = window.innerWidth  || docEl.clientWidth  || 0;
  var vh = window.innerHeight || docEl.clientHeight || 0;
  var inViewport = (rect.bottom >= 0 && rect.right >= 0 &&
                    rect.top <= vh && rect.left <= vw);

  /* ── 3. Element-level scroll / geometry ────────────────── */
  var elSW = el.scrollWidth,  elSH = el.scrollHeight;
  var elCW = el.clientWidth,  elCH = el.clientHeight;
  var csOX = cs.overflowX,   csOY = cs.overflowY;
  var scrollableVals = ['auto', 'scroll', 'overlay'];
  var hasHorizOverflow = elSW > elCW;
  var hasVertOverflow  = elSH > elCH;

  /* ── 4. Client rects (multi-line text support) ─────────── */
  var clientRects = getClientRectsArr(el);

  items.push({
    /* node structure */
    node_id:      i,
    parent_id:    parent_id,
    children_ids: children_ids,
    depth:        depth,
    sibling_index: sibling_index,

    /* identity */
    tag:        el.tagName.toLowerCase(),
    id:         el.id || '',
    classes:    el.classList ? Array.prototype.slice.call(el.classList) : [],
    attributes: getAttrs(el),
    xpath:      getXPath(el),

    /* text content */
    innerText:   (el.innerText   || '').substring(0, 200),
    textContent: (el.textContent || '').substring(0, 200),

    /* bounding box */
    rect: {
      x: rect.x, y: rect.y, width: rect.width, height: rect.height,
      top: rect.top, right: rect.right, bottom: rect.bottom, left: rect.left
    },

    /* per-line rects (critical for text-wrap analysis) */
    clientRects: clientRects,

    /* box dimensions */
    offsetWidth:  el.offsetWidth,
    offsetHeight: el.offsetHeight,

    /* computed style — comprehensive */
    style: {
      /* visibility / display */
      display:    csDisplay,
      visibility: csVisibility,
      opacity:    cs.opacity,
      zIndex:     cs.zIndex,
      /* position / layout */
      position:  cs.position,
      top:       cs.top,
      right:     cs.right,
      bottom:    cs.bottom,
      left:      cs.left,
      transform: cs.transform,
      boxSizing: cs.boxSizing,

      /* flex */
      flexDirection:  cs.flexDirection,
      flexWrap:       cs.flexWrap,
      justifyContent: cs.justifyContent,
      alignItems:     cs.alignItems,
      alignSelf:      cs.alignSelf,

      /* grid */
      gridTemplateColumns: cs.gridTemplateColumns,
      gridTemplateRows:    cs.gridTemplateRows,
      gridColumn:          cs.gridColumn,
      gridRow:             cs.gridRow,

      /* box model */
      marginTop:    cs.marginTop,
      marginRight:  cs.marginRight,
      marginBottom: cs.marginBottom,
      marginLeft:   cs.marginLeft,
      paddingTop:    cs.paddingTop,
      paddingRight:  cs.paddingRight,
      paddingBottom: cs.paddingBottom,
      paddingLeft:   cs.paddingLeft,
      minWidth:  cs.minWidth,
      maxWidth:  cs.maxWidth,
      minHeight: cs.minHeight,
      maxHeight: cs.maxHeight,

      /* text wrapping (critical) */
      fontSize:     cs.fontSize,
      lineHeight:   cs.lineHeight,
      fontFamily:   cs.fontFamily,
      fontWeight:   cs.fontWeight,
      whiteSpace:   cs.whiteSpace,
      wordBreak:    cs.wordBreak,
      overflowWrap: cs.overflowWrap,
      wordWrap:     cs.wordWrap,
      lineBreak:    cs.lineBreak,
      hyphens:      cs.hyphens,
      textOverflow: cs.textOverflow,
      textAlign:    cs.textAlign,

      /* color */
      color:           cs.color,
      backgroundColor: cs.backgroundColor,
      backgroundImage: cs.backgroundImage,

      /* border */
      borderRadius: cs.borderRadius,
      border:       cs.border
    },

    /* visibility / state flags */
    visibility: {
      isConnected:        el.isConnected,
      inViewport:         inViewport,
      hiddenAttr:         el.hasAttribute('hidden'),
      ariaHidden:         (el.getAttribute('aria-hidden') === 'true'),
      isDisplayNone:      isDisplayNone,
      isVisibilityHidden: isVisibilityHidden,
      isOpacityZero:      isOpacityZero,
      isZeroSized:        isZeroSized,
      isVisibleByStyle:   isVisibleByStyle
    },

    /* element-level scroll / overflow */
    scroll: {
      scrollWidth:  elSW,
      scrollHeight: elSH,
      clientWidth:  elCW,
      clientHeight: elCH,
      scrollLeft:   el.scrollLeft,
      scrollTop:    el.scrollTop,
      overflowX:    csOX,
      overflowY:    csOY,
      hasHorizontalOverflow:    hasHorizOverflow,
      hasVerticalOverflow:      hasVertOverflow,
      isHorizontallyScrollable: hasHorizOverflow && scrollableVals.indexOf(csOX) >= 0,
      isVerticallyScrollable:   hasVertOverflow  && scrollableVals.indexOf(csOY) >= 0
    }
  });
}

return {
  url:   location.href,
  title: document.title,
  viewport: {
    width:           window.innerWidth,
    height:          window.innerHeight,
    devicePixelRatio: window.devicePixelRatio
  },
  pageScroll: pageScroll,
  count: items.length,
  items: items
};
"""

VIEWPORT_META_JS = """
var safeTmp = document.createElement('div');
safeTmp.style.cssText = 'position:fixed;top:0;left:0;width:0;height:0;padding-top:env(safe-area-inset-top);padding-bottom:env(safe-area-inset-bottom);visibility:hidden;pointer-events:none;z-index:-9999;';
(document.body || document.documentElement).appendChild(safeTmp);
var safeStyles = window.getComputedStyle(safeTmp);
var safeTop = parseFloat(safeStyles.paddingTop) || 0;
var safeBottom = parseFloat(safeStyles.paddingBottom) || 0;
if (safeTmp.parentNode) { safeTmp.parentNode.removeChild(safeTmp); }

return {
    innerWidth: window.innerWidth || 0,
    innerHeight: window.innerHeight || 0,
    devicePixelRatio: window.devicePixelRatio || 1,
    viewportWidth: (window.visualViewport && window.visualViewport.width) || window.innerWidth || 0,
    viewportHeight: (window.visualViewport && window.visualViewport.height) || window.innerHeight || 0,
    offsetTop: (window.visualViewport && window.visualViewport.offsetTop) || 0,
    offsetLeft: (window.visualViewport && window.visualViewport.offsetLeft) || 0,
    scrollWidth: Math.max(document.documentElement.scrollWidth || 0, document.body.scrollWidth || 0),
    scrollHeight: Math.max(document.documentElement.scrollHeight || 0, document.body.scrollHeight || 0),
    clientWidth: document.documentElement.clientWidth || document.body.clientWidth || 0,
    clientHeight: document.documentElement.clientHeight || document.body.clientHeight || 0,
    safeAreaTop: safeTop,
    safeAreaBottom: safeBottom
};
"""


def wait_ready(driver, timeout: float = 10.0, extra_wait: float = 0.5) -> None:
    end = time.time() + timeout
    while time.time() < end:
        state = driver.execute_script("return document.readyState")
        if state == "complete":
            break
        time.sleep(0.2)
    if extra_wait > 0:
        time.sleep(extra_wait)


def gentle_scroll(driver, steps: int = 6, pause: float = 0.25) -> None:
    """Sweep vertically and horizontally once to trigger lazy-loaded resources."""
    try:
        metrics = driver.execute_script(
            """
            return {
              height: document.documentElement.scrollHeight || document.body.scrollHeight || 0,
              width: document.documentElement.scrollWidth || document.body.scrollWidth || 0,
              viewportHeight: window.innerHeight || 0,
              viewportWidth: window.innerWidth || 0
            };
            """
        )
    except Exception:
        metrics = None

    try:
        height = float(metrics.get("height", 0) or 0)
        width = float(metrics.get("width", 0) or 0)
        if height:
            per_y = max(200, int(height / max(1, steps)))
            pos_y = 0
            for _ in range(steps):
                pos_y += per_y
                driver.execute_script(
                    f"window.scrollTo({{top: {pos_y}, behavior: 'instant'}})"
                )
                time.sleep(pause)

        viewport_width = float(metrics.get("viewportWidth", 0) or 0)
        if width and viewport_width and width > viewport_width:
            per_x = max(200, int(width / max(1, steps)))
            pos_x = 0
            for _ in range(steps):
                pos_x += per_x
                driver.execute_script(
                    f"window.scrollTo({{left: {pos_x}, behavior: 'instant'}})"
                )
                time.sleep(pause)

    except Exception:
        pass
    finally:
        try:
            driver.execute_script("window.scrollTo({top: 0, left: 0, behavior: 'instant'})")
        except Exception:
            pass


def get_viewport_meta(driver) -> Dict[str, object]:
    try:
        meta = driver.execute_script(VIEWPORT_META_JS)
        if isinstance(meta, dict):
            return meta
    except Exception:
        pass
    return {}


def collect_dom(driver, url: str, selector: str, max_count: int) -> Dict[str, object]:
    driver.get(url)
    wait_ready(driver)
    gentle_scroll(driver)
    return driver.execute_script(
        SIMPLE_JS,
        {
            "selector": selector,
            "maxCount": max_count,
        },
    )
