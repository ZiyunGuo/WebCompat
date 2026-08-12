import json

from PIL import Image, ImageDraw

from xcompat.envs import ALL_ENVS
from xcompat.models import EnvironmentInput, PageInput
from xcompat.pairs import build_pairs
from xcompat.predicates.registry import build_default_registry, predict_leaf_labels
from xcompat.signals import extract_signals
from xcompat.taxonomy import B3_LABEL


def _page_with_signals(tmp_path, target, signals):
    envs = {}
    for env in ALL_ENVS:
        dom = tmp_path / env / "elements.jsonl"
        dom.parent.mkdir(parents=True)
        dom.write_text("{}", encoding="utf-8")
        envs[env] = EnvironmentInput(name=env, dom_path=dom)
    return PageInput(
        page_id="p1",
        environments=envs,
        metadata={"signals_by_target": {target: signals}},
    )


def _page_with_target_viewport(tmp_path, target, width, signals):
    envs = {}
    for env in ALL_ENVS:
        dom = tmp_path / env / "elements.jsonl"
        dom.parent.mkdir(parents=True)
        dom.write_text("{}", encoding="utf-8")
        viewport = {"width": width if env == target else 1264, "height": 700}
        envs[env] = EnvironmentInput(name=env, dom_path=dom, viewport=viewport)
    return PageInput(
        page_id="p1",
        environments=envs,
        metadata={"signals_by_target": {target: signals}},
    )


def _page_with_target_nodes(tmp_path, target, width, signals, nodes, *, device_width_meta=False):
    envs = {}
    target_nodes = list(nodes)
    if device_width_meta:
        target_nodes.insert(
            0,
            {
                "tag": "meta",
                "attributes": {
                    "name": "viewport",
                    "content": "width=device-width, initial-scale=1.0",
                },
            },
        )
    for env in ALL_ENVS:
        dom = tmp_path / env / "elements.jsonl"
        dom.parent.mkdir(parents=True)
        if env == target:
            dom.write_text(
                "\n".join(json.dumps(node) for node in target_nodes),
                encoding="utf-8",
            )
        else:
            dom.write_text("{}", encoding="utf-8")
        viewport = {"width": width if env == target else 1264, "height": 700}
        envs[env] = EnvironmentInput(name=env, dom_path=dom, viewport=viewport)
    return PageInput(
        page_id="p1",
        environments=envs,
        metadata={"signals_by_target": {target: signals}},
    )


def _page_with_ref_and_target_nodes(tmp_path, target, width, ref_nodes, target_nodes):
    envs = {}
    for env in ALL_ENVS:
        dom = tmp_path / env / "elements.jsonl"
        dom.parent.mkdir(parents=True)
        if env == "win_chrome":
            dom.write_text("\n".join(json.dumps(node) for node in ref_nodes), encoding="utf-8")
        elif env == target:
            dom.write_text("\n".join(json.dumps(node) for node in target_nodes), encoding="utf-8")
        else:
            dom.write_text("{}", encoding="utf-8")
        viewport = {"width": width if env == target else 1264, "height": 700}
        envs[env] = EnvironmentInput(name=env, dom_path=dom, viewport=viewport)
    return PageInput(page_id="p1", environments=envs)


def _page_with_ref_and_target_nodes_and_screenshots(
    tmp_path,
    target,
    target_width,
    ref_nodes,
    target_nodes,
    ref_image,
    target_image,
):
    envs = {}
    for env in ALL_ENVS:
        dom = tmp_path / env / "elements.jsonl"
        screenshot = tmp_path / env / "screenshot.png"
        dom.parent.mkdir(parents=True)
        if env == "win_chrome":
            dom.write_text("\n".join(json.dumps(node) for node in ref_nodes), encoding="utf-8")
            ref_image.save(screenshot)
        elif env == target:
            dom.write_text("\n".join(json.dumps(node) for node in target_nodes), encoding="utf-8")
            target_image.save(screenshot)
        else:
            dom.write_text("{}", encoding="utf-8")
            Image.new("RGB", (10, 10), "white").save(screenshot)
        viewport = {"width": target_width if env == target else 100, "height": 100}
        envs[env] = EnvironmentInput(name=env, dom_path=dom, screenshot_path=screenshot, viewport=viewport)
    return PageInput(page_id="p1", environments=envs)


def _node(node_id, parent_id, xpath, left, top, right, bottom):
    return {
        "node_id": node_id,
        "parent_id": parent_id,
        "xpath": xpath,
        "tag": "div",
        "rect": {
            "left": left,
            "top": top,
            "right": right,
            "bottom": bottom,
            "width": right - left,
            "height": bottom - top,
        },
        "visibility": {"isVisibleByStyle": True, "isDisplayNone": False},
    }


def test_b3_is_registered():
    registry = build_default_registry()

    assert registry.get(B3_LABEL) is not None


def test_b3_fires_on_mac_safari_native_select_collapse(tmp_path):
    ref_nodes = [
        {
            "tag": "select",
            "xpath": "/html/body/select[1]",
            "innerText": "English",
            "rect": {"width": 92, "height": 36, "right": 92, "bottom": 36},
            "style": {"fontFamily": "Arial", "paddingTop": "8px", "paddingBottom": "8px"},
        }
    ]
    target_nodes = [
        {
            "tag": "select",
            "xpath": "/html/body/select[1]",
            "innerText": "",
            "rect": {"width": 80, "height": 22, "right": 80, "bottom": 22},
            "style": {"fontFamily": "system-ui", "paddingTop": "0px", "paddingBottom": "0px"},
        }
    ]
    page = _page_with_ref_and_target_nodes(tmp_path, "mac_safari", 1264, ref_nodes, target_nodes)
    pair = next(pair for pair in build_pairs(page) if pair.target_name == "mac_safari")

    labels, details = predict_leaf_labels(pair, extract_signals(pair))

    assert labels[B3_LABEL] == 1
    assert details[B3_LABEL].evidence["appearance_diff_rule"] == "native_select_collapse"
    assert details[B3_LABEL].evidence["appearance_diff_target"] == "mac_safari"


def test_b3_checks_other_xbi_selects_without_firing(tmp_path):
    ref_nodes = [
        {
            "tag": "select",
            "xpath": "/html/body/select[1]",
            "innerText": "English",
            "rect": {"width": 92, "height": 36, "right": 92, "bottom": 36},
            "style": {"fontFamily": "Arial", "paddingTop": "8px", "paddingBottom": "8px"},
        }
    ]
    target_nodes = [
        {
            "tag": "select",
            "xpath": "/html/body/select[1]",
            "innerText": "English",
            "rect": {"width": 92, "height": 36, "right": 92, "bottom": 36},
            "style": {"fontFamily": "Arial", "paddingTop": "8px", "paddingBottom": "8px"},
        }
    ]
    page = _page_with_ref_and_target_nodes(tmp_path, "win_edge", 1264, ref_nodes, target_nodes)
    pair = next(pair for pair in build_pairs(page) if pair.target_name == "win_edge")

    labels, details = predict_leaf_labels(pair, extract_signals(pair))

    assert labels[B3_LABEL] == 0
    assert details[B3_LABEL].evidence["appearance_diff_checked"] == 1
    assert details[B3_LABEL].evidence["appearance_diff_count"] == 0
    assert details[B3_LABEL].evidence["appearance_diff_rule"] == "native_select_collapse"
    assert details[B3_LABEL].evidence["appearance_diff_target"] == "win_edge"


def test_b3_suppresses_multi_option_select_text(tmp_path):
    ref_nodes = [
        {
            "tag": "select",
            "xpath": "/html/body/select[1]",
            "innerText": "RU\nEN",
            "rect": {"width": 74, "height": 35, "right": 74, "bottom": 35},
            "style": {"fontFamily": "Arial", "paddingTop": "8px", "paddingBottom": "8px"},
        }
    ]
    target_nodes = [
        {
            "tag": "select",
            "xpath": "/html/body/select[1]",
            "innerText": "",
            "rect": {"width": 47, "height": 18, "right": 47, "bottom": 18},
            "style": {"fontFamily": "system-ui", "paddingTop": "0px", "paddingBottom": "0px"},
        }
    ]
    page = _page_with_ref_and_target_nodes(tmp_path, "mac_safari", 1264, ref_nodes, target_nodes)
    pair = next(pair for pair in build_pairs(page) if pair.target_name == "mac_safari")

    labels, _ = predict_leaf_labels(pair, extract_signals(pair))

    assert labels[B3_LABEL] == 0


def test_predicates_return_labels_from_signals(tmp_path):
    page = _page_with_target_nodes(
        tmp_path,
        "iphone13_safari",
        980,
        {"visibility_diff": False},
        [
            {"tag": "html", "rect": {"width": 980, "height": 700, "right": 980, "bottom": 700}},
            {"tag": "div", "rect": {"width": 200, "height": 20, "right": 900, "bottom": 20}},
        ],
        device_width_meta=True,
    )
    pair = next(pair for pair in build_pairs(page) if pair.target_name == "iphone13_safari")

    labels, details = predict_leaf_labels(pair, extract_signals(pair))

    assert labels["A1.2-Initial_Scale_Mismatch"] == 1
    assert labels["B2-Visibility Failure"] == 0
    assert labels[B3_LABEL] is None
    assert details["A1.2-Initial_Scale_Mismatch"].evidence["target_has_device_width_meta"] is True


def test_xdi_only_predicate_not_applicable_on_xbi(tmp_path):
    page = _page_with_signals(
        tmp_path,
        "mac_safari",
        {"initial_scale_mismatch": True},
    )
    pair = next(pair for pair in build_pairs(page) if pair.target_name == "mac_safari")

    labels, _ = predict_leaf_labels(pair, extract_signals(pair))

    assert labels["A1.2-Initial_Scale_Mismatch"] == 0


def test_xdi_responsive_passed_allows_a2_and_b_only(tmp_path):
    page = _page_with_signals(
        tmp_path,
        "pixel7_chrome",
        {
            "responsive_passed": True,
            "page_overflow": True,
            "size_diff": True,
            "viewport_shrink_to_fit": True,
            "initial_scale_mismatch": True,
            "whitespace_anomaly": True,
        },
    )
    pair = next(pair for pair in build_pairs(page) if pair.target_name == "pixel7_chrome")

    labels, details = predict_leaf_labels(pair, extract_signals(pair))

    assert labels["A2.1-Overflow"] == 1
    assert labels["B1-Image Size Distortion"] == 1
    assert labels["A1.1-Viewport_Shrink-to-Fit"] == 0
    assert labels["A1.2-Initial_Scale_Mismatch"] == 0
    assert labels["A1.3-WhiteSpace_Anomaly"] == 0
    assert details["A1.1-Viewport_Shrink-to-Fit"].reason.startswith("XDI responsive layout passed")


def test_xdi_responsive_failed_allows_a1_only_and_a11_suppresses_a12(tmp_path):
    page = _page_with_target_viewport(
        tmp_path,
        "iphone13_chrome",
        980,
        {
            "initial_scale_mismatch": True,
            "whitespace_anomaly": True,
            "page_overlap": True,
            "visibility_diff": True,
        },
    )
    pair = next(pair for pair in build_pairs(page) if pair.target_name == "iphone13_chrome")

    labels, details = predict_leaf_labels(pair, extract_signals(pair))

    assert labels["A1.1-Viewport_Shrink-to-Fit"] == 1
    assert labels["A1.2-Initial_Scale_Mismatch"] == 0
    assert details["A1.2-Initial_Scale_Mismatch"].evidence["conflict"] is False
    assert labels["A1.3-WhiteSpace_Anomaly"] == 1
    assert labels["A2.2-Overlap"] == 0
    assert labels["B2-Visibility Failure"] == 0


def test_xdi_a13_requires_a11(tmp_path):
    page = _page_with_signals(
        tmp_path,
        "iphone13_safari",
        {
            "responsive_passed": False,
            "viewport_shrink_to_fit": False,
            "whitespace_anomaly": True,
        },
    )
    pair = next(pair for pair in build_pairs(page) if pair.target_name == "iphone13_safari")

    labels, details = predict_leaf_labels(pair, extract_signals(pair))

    assert labels["A1.1-Viewport_Shrink-to-Fit"] == 0
    assert labels["A1.3-WhiteSpace_Anomaly"] == 0
    assert details["A1.3-WhiteSpace_Anomaly"].reason == "A1.3 requires A1.1 to fire"


def test_a13_image_signal_fires_on_new_bottom_whitespace(tmp_path):
    ref_image = Image.new("RGB", (100, 100), "gray")
    ImageDraw.Draw(ref_image).rectangle((0, 0, 99, 94), fill="gray")
    target_image = Image.new("RGB", (100, 220), "gray")
    ImageDraw.Draw(target_image).rectangle((0, 100, 99, 219), fill="white")
    page = _page_with_ref_and_target_nodes_and_screenshots(
        tmp_path,
        "mac_safari",
        100,
        [{"tag": "html", "rect": {"width": 100, "height": 100, "right": 100, "bottom": 100}}],
        [{"tag": "html", "rect": {"width": 100, "height": 220, "right": 100, "bottom": 220}}],
        ref_image,
        target_image,
    )
    pair = next(pair for pair in build_pairs(page) if pair.target_name == "mac_safari")

    labels, details = predict_leaf_labels(pair, extract_signals(pair))

    assert labels["A1.3-WhiteSpace_Anomaly"] == 1
    assert details["A1.3-WhiteSpace_Anomaly"].evidence["whitespace_image_check"] == "bottom-white-band"
    assert details["A1.3-WhiteSpace_Anomaly"].evidence["whitespace_rule"] == "strict"


def test_a13_xbi_mild_bottom_whitespace_fires_when_reference_has_no_bottom_band(tmp_path):
    ref_image = Image.new("RGB", (100, 100), "gray")
    target_image = Image.new("RGB", (100, 120), "gray")
    ImageDraw.Draw(target_image).rectangle((0, 113, 99, 119), fill="white")
    page = _page_with_ref_and_target_nodes_and_screenshots(
        tmp_path,
        "mac_safari",
        100,
        [{"tag": "html", "rect": {"width": 100, "height": 100, "right": 100, "bottom": 100}}],
        [{"tag": "html", "rect": {"width": 100, "height": 120, "right": 100, "bottom": 120}}],
        ref_image,
        target_image,
    )
    pair = next(pair for pair in build_pairs(page) if pair.target_name == "mac_safari")

    labels, details = predict_leaf_labels(pair, extract_signals(pair))

    assert labels["A1.3-WhiteSpace_Anomaly"] == 1
    assert details["A1.3-WhiteSpace_Anomaly"].evidence["whitespace_rule"] == "xbi-mild-bottom-band"


def test_a13_xdi_top_shift_fires_on_large_light_background_gap(tmp_path):
    ref_image = Image.new("RGB", (100, 100), (240, 244, 248))
    ImageDraw.Draw(ref_image).rectangle((20, 35, 80, 55), fill="black")
    target_image = Image.new("RGB", (100, 350), (240, 244, 248))
    ImageDraw.Draw(target_image).rectangle((20, 170, 80, 190), fill="black")
    page = _page_with_ref_and_target_nodes_and_screenshots(
        tmp_path,
        "pixel7_chrome",
        980,
        [{"tag": "html", "rect": {"width": 980, "height": 100, "right": 980, "bottom": 100}}],
        [{"tag": "html", "rect": {"width": 980, "height": 350, "right": 980, "bottom": 350}}],
        ref_image,
        target_image,
    )
    pair = next(pair for pair in build_pairs(page) if pair.target_name == "pixel7_chrome")

    labels, details = predict_leaf_labels(pair, extract_signals(pair))

    assert labels["A1.1-Viewport_Shrink-to-Fit"] == 1
    assert labels["A1.3-WhiteSpace_Anomaly"] == 1
    assert details["A1.3-WhiteSpace_Anomaly"].evidence["whitespace_rule"] == "xdi-top-shift"


def test_a13_image_signal_suppresses_shared_bottom_whitespace(tmp_path):
    ref_image = Image.new("RGB", (100, 100), "gray")
    ImageDraw.Draw(ref_image).rectangle((0, 40, 99, 99), fill="white")
    target_image = Image.new("RGB", (100, 220), "gray")
    ImageDraw.Draw(target_image).rectangle((0, 100, 99, 219), fill="white")
    page = _page_with_ref_and_target_nodes_and_screenshots(
        tmp_path,
        "mac_safari",
        100,
        [{"tag": "html", "rect": {"width": 100, "height": 100, "right": 100, "bottom": 100}}],
        [{"tag": "html", "rect": {"width": 100, "height": 220, "right": 100, "bottom": 220}}],
        ref_image,
        target_image,
    )
    pair = next(pair for pair in build_pairs(page) if pair.target_name == "mac_safari")

    labels, details = predict_leaf_labels(pair, extract_signals(pair))

    assert labels["A1.3-WhiteSpace_Anomaly"] == 0
    assert details["A1.3-WhiteSpace_Anomaly"].evidence["ref_whitespace_scan"]["bottom_run_ratio"] > 0.025


def test_xdi_missing_responsive_gate_returns_insufficient(tmp_path):
    page = _page_with_signals(
        tmp_path,
        "pixel7_chrome",
        {"page_overflow": True, "visibility_diff": True},
    )
    pair = next(pair for pair in build_pairs(page) if pair.target_name == "pixel7_chrome")

    labels, details = predict_leaf_labels(pair, extract_signals(pair))

    assert all(value is None for value in labels.values())
    assert details["A2.1-Overflow"].reason == "missing XDI gate: responsive_passed"


def test_xdi_viewport_lt_800_derives_reflow_passed(tmp_path):
    page = _page_with_target_viewport(
        tmp_path,
        "pixel7_chrome",
        390,
        {"page_overflow": True, "viewport_shrink_to_fit": True},
    )
    pair = next(pair for pair in build_pairs(page) if pair.target_name == "pixel7_chrome")

    signals = extract_signals(pair)
    labels, _ = predict_leaf_labels(pair, signals)

    assert signals.flags["responsive_passed"] is True
    assert labels["A2.1-Overflow"] == 1
    assert labels["A1.1-Viewport_Shrink-to-Fit"] == 0


def test_a12_fires_on_mobile_width_viewport_with_very_wide_content(tmp_path):
    root = {
        "node_id": 0,
        "parent_id": None,
        "tag": "html",
        "rect": {"left": 0, "top": 0, "width": 390, "height": 700, "right": 390, "bottom": 700},
        "scroll": {"hasHorizontalOverflow": True},
    }
    target_nodes = [
        root,
        {"tag": "meta", "attributes": {"name": "viewport", "content": "width=device-width"}},
        {
            "node_id": 1,
            "parent_id": 0,
            "tag": "div",
            "rect": {"left": 780, "top": 0, "width": 60, "height": 20, "right": 840, "bottom": 20},
        },
    ]
    page = _page_with_ref_and_target_nodes(tmp_path, "iphone13_chrome", 390, [root], target_nodes)
    pair = next(pair for pair in build_pairs(page) if pair.target_name == "iphone13_chrome")

    signals = extract_signals(pair)
    labels, details = predict_leaf_labels(pair, signals)

    assert signals.flags["responsive_passed"] is True
    assert labels["A1.2-Initial_Scale_Mismatch"] == 1
    assert labels["A2.1-Overflow"] == 1
    assert details["A1.2-Initial_Scale_Mismatch"].evidence["fill_right"] >= 2.0


def test_a12_does_not_fire_on_mobile_width_with_small_content_overflow(tmp_path):
    root = {
        "node_id": 0,
        "parent_id": None,
        "tag": "html",
        "rect": {"left": 0, "top": 0, "width": 390, "height": 700, "right": 390, "bottom": 700},
        "scroll": {"hasHorizontalOverflow": True},
    }
    target_nodes = [
        root,
        {"tag": "meta", "attributes": {"name": "viewport", "content": "width=device-width"}},
        {
            "node_id": 1,
            "parent_id": 0,
            "tag": "div",
            "rect": {"left": 525, "top": 0, "width": 60, "height": 20, "right": 585, "bottom": 20},
        },
    ]
    page = _page_with_ref_and_target_nodes(tmp_path, "iphone13_chrome", 390, [root], target_nodes)
    pair = next(pair for pair in build_pairs(page) if pair.target_name == "iphone13_chrome")

    labels, details = predict_leaf_labels(pair, extract_signals(pair))

    assert labels["A1.2-Initial_Scale_Mismatch"] == 0
    assert details["A1.2-Initial_Scale_Mismatch"].evidence["fill_right"] < 2.0


def test_xdi_viewport_gt_800_derives_reflow_failed(tmp_path):
    page = _page_with_target_viewport(
        tmp_path,
        "iphone13_chrome",
        980,
        {"viewport_shrink_to_fit": True, "page_overflow": True},
    )
    pair = next(pair for pair in build_pairs(page) if pair.target_name == "iphone13_chrome")

    signals = extract_signals(pair)
    labels, _ = predict_leaf_labels(pair, signals)

    assert signals.flags["responsive_passed"] is False
    assert labels["A1.1-Viewport_Shrink-to-Fit"] == 1
    assert labels["A2.1-Overflow"] == 0


def test_a12_fires_on_desktop_width_no_meta_with_strong_overflow(tmp_path):
    root = {
        "node_id": 0,
        "parent_id": None,
        "tag": "html",
        "rect": {"left": 0, "top": 0, "width": 980, "height": 700, "right": 980, "bottom": 700},
        "scroll": {"hasHorizontalOverflow": True},
    }
    target_nodes = [
        root,
        {
            "node_id": 1,
            "parent_id": 0,
            "tag": "div",
            "rect": {"left": 1140, "top": 0, "width": 60, "height": 20, "right": 1200, "bottom": 20},
        },
    ]
    page = _page_with_ref_and_target_nodes(tmp_path, "iphone13_chrome", 980, [root], target_nodes)
    pair = next(pair for pair in build_pairs(page) if pair.target_name == "iphone13_chrome")

    labels, details = predict_leaf_labels(pair, extract_signals(pair))

    assert labels["A1.1-Viewport_Shrink-to-Fit"] == 0
    assert labels["A1.2-Initial_Scale_Mismatch"] == 1
    assert details["A1.2-Initial_Scale_Mismatch"].evidence["fill_right"] >= 1.1


def test_a11_does_not_fire_and_a12_fires_when_device_width_meta_exists(tmp_path):
    page = _page_with_target_nodes(
        tmp_path,
        "iphone13_chrome",
        980,
        {},
        [
            {"tag": "html", "rect": {"width": 980, "height": 700, "right": 980, "bottom": 700}},
            {"tag": "div", "rect": {"width": 200, "height": 20, "right": 900, "bottom": 20}},
        ],
        device_width_meta=True,
    )
    pair = next(pair for pair in build_pairs(page) if pair.target_name == "iphone13_chrome")

    signals = extract_signals(pair)
    labels, details = predict_leaf_labels(pair, signals)

    assert signals.flags["target_has_device_width_meta"] is True
    assert labels["A1.1-Viewport_Shrink-to-Fit"] == 0
    assert labels["A1.2-Initial_Scale_Mismatch"] == 1
    assert details["A1.1-Viewport_Shrink-to-Fit"].reason == "device-width viewport meta exists; route to A1.2"


def test_a11_does_not_fire_when_content_does_not_fill_desktop_viewport(tmp_path):
    page = _page_with_target_nodes(
        tmp_path,
        "iphone13_chrome",
        980,
        {},
        [
            {"tag": "html", "rect": {"width": 980, "height": 700, "right": 980, "bottom": 700}},
            {"tag": "div", "rect": {"width": 200, "height": 20, "right": 600, "bottom": 20}},
        ],
    )
    pair = next(pair for pair in build_pairs(page) if pair.target_name == "iphone13_chrome")

    labels, details = predict_leaf_labels(pair, extract_signals(pair))

    assert labels["A1.1-Viewport_Shrink-to-Fit"] == 0
    assert details["A1.1-Viewport_Shrink-to-Fit"].reason == "content does not fill the desktop-width viewport"


def test_a11_does_not_fire_when_horizontal_overflow_exists(tmp_path):
    page = _page_with_target_nodes(
        tmp_path,
        "iphone13_chrome",
        980,
        {},
        [
            {"tag": "html", "rect": {"width": 980, "height": 700, "right": 980, "bottom": 700}},
            {"tag": "div", "rect": {"width": 200, "height": 20, "right": 900, "bottom": 20}},
            {"tag": "span", "rect": {"width": 40, "height": 20, "right": 1001, "bottom": 40}},
        ],
    )
    pair = next(pair for pair in build_pairs(page) if pair.target_name == "iphone13_chrome")

    labels, details = predict_leaf_labels(pair, extract_signals(pair))

    assert labels["A1.1-Viewport_Shrink-to-Fit"] == 0
    assert details["A1.1-Viewport_Shrink-to-Fit"].reason == "horizontal overflow is routed to A1.2"


def test_xdi_viewport_eq_800_keeps_reflow_unknown(tmp_path):
    page = _page_with_target_viewport(
        tmp_path,
        "iphone13_safari",
        800,
        {"page_overflow": True},
    )
    pair = next(pair for pair in build_pairs(page) if pair.target_name == "iphone13_safari")

    signals = extract_signals(pair)
    labels, details = predict_leaf_labels(pair, signals)

    assert "responsive_passed" not in signals.flags
    assert all(value is None for value in labels.values())
    assert details["A2.1-Overflow"].reason == "missing XDI gate: responsive_passed"


def test_a21_fires_on_root_viewport_overflow(tmp_path):
    page = _page_with_target_nodes(
        tmp_path,
        "pixel7_chrome",
        390,
        {},
        [
            {
                "node_id": 0,
                "parent_id": None,
                "tag": "html",
                "rect": {"width": 390, "height": 700, "right": 390, "bottom": 700},
                "scroll": {"hasHorizontalOverflow": True},
            },
        ],
    )
    pair = next(pair for pair in build_pairs(page) if pair.target_name == "pixel7_chrome")

    signals = extract_signals(pair)
    labels, details = predict_leaf_labels(pair, signals)

    assert signals.flags["responsive_passed"] is True
    assert signals.flags["viewport_overflow"] is True
    assert labels["A2.1-Overflow"] == 1
    assert details["A2.1-Overflow"].evidence["viewport_overflow"] is True


def test_a21_ignores_container_overflow_without_root_horizontal_overflow(tmp_path):
    page = _page_with_target_nodes(
        tmp_path,
        "iphone13_chrome",
        390,
        {},
        [
            {
                "node_id": 0,
                "parent_id": None,
                "tag": "html",
                "rect": {"left": 0, "top": 0, "width": 390, "height": 700, "right": 390, "bottom": 700},
                "scroll": {"hasHorizontalOverflow": False},
            },
            {
                "node_id": 1,
                "parent_id": 0,
                "tag": "section",
                "rect": {"left": 0, "top": 0, "width": 200, "height": 100, "right": 200, "bottom": 100},
            },
            {
                "node_id": 2,
                "parent_id": 1,
                "tag": "div",
                "rect": {"left": 10, "top": 10, "width": 250, "height": 20, "right": 260, "bottom": 30},
            },
        ],
    )
    pair = next(pair for pair in build_pairs(page) if pair.target_name == "iphone13_chrome")

    signals = extract_signals(pair)
    labels, details = predict_leaf_labels(pair, signals)

    assert signals.flags["container_overflow"] is True
    assert signals.flags["viewport_overflow"] is False
    assert labels["A2.1-Overflow"] == 0
    assert details["A2.1-Overflow"].reason == "root hasHorizontalOverflow is false"


def test_a21_returns_zero_when_no_overflow(tmp_path):
    page = _page_with_target_nodes(
        tmp_path,
        "iphone13_safari",
        390,
        {},
        [
            {
                "node_id": 0,
                "parent_id": None,
                "tag": "html",
                "rect": {"left": 0, "top": 0, "width": 390, "height": 700, "right": 390, "bottom": 700},
                "scroll": {"hasHorizontalOverflow": False},
            },
            {
                "node_id": 1,
                "parent_id": 0,
                "tag": "div",
                "rect": {"left": 10, "top": 10, "width": 100, "height": 20, "right": 110, "bottom": 30},
            },
        ],
    )
    pair = next(pair for pair in build_pairs(page) if pair.target_name == "iphone13_safari")

    labels, details = predict_leaf_labels(pair, extract_signals(pair))

    assert labels["A2.1-Overflow"] == 0
    assert details["A2.1-Overflow"].reason == "root hasHorizontalOverflow is false"


def test_a22_fires_on_new_sibling_overlap_pairs(tmp_path):
    root = _node(0, None, "/html[1]", 0, 0, 390, 700)
    ref_nodes = [root]
    target_nodes = [
        root,
        _node(1, 0, "/html[1]/body[1]/div[1]", 0, 0, 100, 100),
        _node(2, 0, "/html[1]/body[1]/div[2]", 10, 10, 110, 110),
        _node(3, 0, "/html[1]/body[1]/div[3]", 20, 20, 120, 120),
    ]
    page = _page_with_ref_and_target_nodes(tmp_path, "pixel7_chrome", 390, ref_nodes, target_nodes)
    pair = next(pair for pair in build_pairs(page) if pair.target_name == "pixel7_chrome")

    signals = extract_signals(pair)
    labels, details = predict_leaf_labels(pair, signals)

    assert signals.metrics["sibling_overlap_pair_count"] == 3
    assert labels["A2.2-Overlap"] == 1
    assert details["A2.2-Overlap"].reason == "sibling overlap detected"


def test_a22_suppresses_inline_text_wrap_overlap(tmp_path):
    root = _node(0, None, "/html[1]", 0, 0, 390, 700)
    target_nodes = [
        root,
        {**_node(1, 0, "/html[1]/body[1]/p[1]/span[1]", 0, 0, 360, 42), "tag": "span"},
        {**_node(2, 0, "/html[1]/body[1]/p[1]/span[2]", 10, 0, 130, 18), "tag": "span"},
        {**_node(3, 0, "/html[1]/body[1]/p[1]/span[3]", 140, 0, 260, 18), "tag": "span"},
        {**_node(4, 0, "/html[1]/body[1]/p[1]/span[4]", 270, 0, 380, 18), "tag": "span"},
    ]
    page = _page_with_ref_and_target_nodes(tmp_path, "pixel7_chrome", 390, [root], target_nodes)
    pair = next(pair for pair in build_pairs(page) if pair.target_name == "pixel7_chrome")

    labels, details = predict_leaf_labels(pair, extract_signals(pair))

    assert labels["A2.2-Overlap"] == 0
    assert details["A2.2-Overlap"].evidence["raw_sibling_overlap_pair_count"] >= 3
    assert details["A2.2-Overlap"].evidence["sibling_overlap_pair_count"] == 0


def test_a22_fires_on_header_nav_link_overlap(tmp_path):
    root = _node(0, None, "/html[1]", 0, 0, 390, 700)
    target_nodes = [
        root,
        {**_node(1, 0, "/html[1]/body[1]/header[1]/nav[1]/a[1]", 150, 40, 360, 84), "tag": "a"},
        {**_node(2, 0, "/html[1]/body[1]/header[1]/nav[1]/a[2]", 165, 40, 240, 60), "tag": "a"},
        {**_node(3, 0, "/html[1]/body[1]/header[1]/nav[1]/a[3]", 194, 64, 284, 84), "tag": "a"},
        {**_node(4, 0, "/html[1]/body[1]/header[1]/nav[1]/a[4]", 304, 64, 345, 84), "tag": "a"},
    ]
    page = _page_with_ref_and_target_nodes(tmp_path, "pixel7_chrome", 390, [root], target_nodes)
    pair = next(pair for pair in build_pairs(page) if pair.target_name == "pixel7_chrome")

    labels, details = predict_leaf_labels(pair, extract_signals(pair))

    assert labels["A2.2-Overlap"] == 1
    assert details["A2.2-Overlap"].evidence["nav_sibling_overlap_pair_count"] >= 3


def test_a22_ignores_non_sibling_overlap(tmp_path):
    root = _node(0, None, "/html[1]", 0, 0, 390, 700)
    target_nodes = [
        root,
        _node(1, 0, "/html[1]/body[1]/section[1]", 0, 0, 200, 200),
        _node(2, 1, "/html[1]/body[1]/section[1]/div[1]", 10, 10, 180, 180),
        _node(3, 0, "/html[1]/body[1]/section[2]", 20, 20, 220, 220),
    ]
    page = _page_with_ref_and_target_nodes(tmp_path, "pixel7_chrome", 390, [root], target_nodes)
    pair = next(pair for pair in build_pairs(page) if pair.target_name == "pixel7_chrome")

    signals = extract_signals(pair)
    labels, details = predict_leaf_labels(pair, signals)

    assert signals.metrics["sibling_overlap_pair_count"] < 3
    assert labels["A2.2-Overlap"] == 0
    assert details["A2.2-Overlap"].reason == "no sibling overlap"


def test_a22_ignores_overlap_pairs_already_present_in_ref(tmp_path):
    root = _node(0, None, "/html[1]", 0, 0, 390, 700)
    overlap_nodes = [
        root,
        _node(1, 0, "/html[1]/body[1]/div[1]", 0, 0, 100, 100),
        _node(2, 0, "/html[1]/body[1]/div[2]", 10, 10, 110, 110),
        _node(3, 0, "/html[1]/body[1]/div[3]", 20, 20, 120, 120),
    ]
    page = _page_with_ref_and_target_nodes(tmp_path, "pixel7_chrome", 390, overlap_nodes, overlap_nodes)
    pair = next(pair for pair in build_pairs(page) if pair.target_name == "pixel7_chrome")

    signals = extract_signals(pair)
    labels, details = predict_leaf_labels(pair, signals)

    assert signals.metrics["target_sibling_overlap_pair_count"] == 3
    assert signals.metrics["sibling_overlap_pair_count"] == 0
    assert labels["A2.2-Overlap"] == 0
    assert details["A2.2-Overlap"].reason == "no sibling overlap"


def test_a21_a22_are_xdi_only_and_do_not_fire_on_xbi(tmp_path):
    root = _node(0, None, "/html[1]", 0, 0, 1264, 700)
    ref_nodes = [root]
    target_nodes = [
        {
            **root,
            "scroll": {"hasHorizontalOverflow": True},
        },
        _node(1, 0, "/html[1]/body[1]/div[1]", 0, 0, 100, 100),
        _node(2, 0, "/html[1]/body[1]/div[2]", 10, 10, 110, 110),
        _node(3, 0, "/html[1]/body[1]/div[3]", 20, 20, 120, 120),
    ]
    page = _page_with_ref_and_target_nodes(tmp_path, "mac_safari", 1264, ref_nodes, target_nodes)
    pair = next(pair for pair in build_pairs(page) if pair.target_name == "mac_safari")

    labels, details = predict_leaf_labels(pair, extract_signals(pair))

    assert pair.branch == "XBI"
    assert labels["A2.1-Overflow"] == 0
    assert labels["A2.2-Overlap"] == 0
    assert details["A2.1-Overflow"].reason == "not applicable for XBI"
    assert details["A2.2-Overlap"].reason == "not applicable for XBI"


def test_b1_fires_on_xdi_blue_background_image_aspect_ratio_change(tmp_path):
    ref_nodes = [
        _node(0, None, "/html[1]", 0, 0, 1264, 700),
        {
            "xpath": "/html[1]/body[1]/img[1]",
            "tag": "img",
            "rect": {"width": 100, "height": 100, "left": 0, "top": 0, "right": 100, "bottom": 100},
            "style": {"backgroundColor": "rgb(0, 0, 255)"},
        },
    ]
    target_nodes = [
        _node(0, None, "/html[1]", 0, 0, 390, 700),
        {
            "xpath": "/html[1]/body[1]/img[1]",
            "tag": "img",
            "rect": {"width": 200, "height": 100, "left": 0, "top": 0, "right": 200, "bottom": 100},
            "style": {"backgroundColor": "rgb(0, 0, 255)"},
        },
    ]
    page = _page_with_ref_and_target_nodes(tmp_path, "pixel7_chrome", 390, ref_nodes, target_nodes)
    pair = next(pair for pair in build_pairs(page) if pair.target_name == "pixel7_chrome")

    labels, details = predict_leaf_labels(pair, extract_signals(pair))

    assert labels["B1-Image Size Distortion"] == 1
    assert details["B1-Image Size Distortion"].evidence["size_diff_count"] == 1


def test_b1_ignores_normal_img_aspect_ratio_change(tmp_path):
    ref_nodes = [
        _node(0, None, "/html[1]", 0, 0, 1264, 700),
        {"xpath": "/html[1]/body[1]/img[1]", "tag": "img", "rect": {"width": 100, "height": 100, "left": 0, "top": 0, "right": 100, "bottom": 100}},
    ]
    target_nodes = [
        _node(0, None, "/html[1]", 0, 0, 390, 700),
        {"xpath": "/html[1]/body[1]/img[1]", "tag": "img", "rect": {"width": 200, "height": 100, "left": 0, "top": 0, "right": 200, "bottom": 100}},
    ]
    page = _page_with_ref_and_target_nodes(tmp_path, "pixel7_chrome", 390, ref_nodes, target_nodes)
    pair = next(pair for pair in build_pairs(page) if pair.target_name == "pixel7_chrome")

    labels, details = predict_leaf_labels(pair, extract_signals(pair))

    assert labels["B1-Image Size Distortion"] == 0
    assert details["B1-Image Size Distortion"].reason == "no eligible element aspect ratio change"


def test_b1_screenshot_suppresses_stable_blue_region(tmp_path):
    ref_nodes = [
        _node(0, None, "/html[1]", 0, 0, 100, 100),
        {
            "xpath": "/html[1]/body[1]/img[1]",
            "tag": "img",
            "rect": {"width": 100, "height": 100, "left": 0, "top": 0, "right": 100, "bottom": 100},
            "style": {"backgroundColor": "rgb(0, 0, 255)"},
        },
    ]
    target_nodes = [
        _node(0, None, "/html[1]", 0, 0, 200, 100),
        {
            "xpath": "/html[1]/body[1]/img[1]",
            "tag": "img",
            "rect": {"width": 200, "height": 100, "left": 0, "top": 0, "right": 200, "bottom": 100},
            "style": {"backgroundColor": "rgb(0, 0, 255)"},
        },
    ]
    ref_image = Image.new("RGB", (100, 100), "blue")
    target_image = Image.new("RGB", (200, 100), "white")
    ImageDraw.Draw(target_image).rectangle((0, 0, 99, 99), fill="blue")
    page = _page_with_ref_and_target_nodes_and_screenshots(
        tmp_path,
        "pixel7_chrome",
        200,
        ref_nodes,
        target_nodes,
        ref_image,
        target_image,
    )
    pair = next(pair for pair in build_pairs(page) if pair.target_name == "pixel7_chrome")

    labels, details = predict_leaf_labels(pair, extract_signals(pair))

    assert labels["B1-Image Size Distortion"] == 0
    suppressed = details["B1-Image Size Distortion"].evidence["size_diff_suppressed_examples"]
    assert suppressed[0]["reason"] == "screenshot blue region aspect ratio stable"


def test_b1_ignores_blue_text_block_aspect_ratio_change(tmp_path):
    ref_nodes = [
        _node(0, None, "/html[1]", 0, 0, 1264, 700),
        {
            "xpath": "/html[1]/body[1]/div[1]",
            "tag": "div",
            "classes": ["bg-blue"],
            "innerText": "Header",
            "rect": {"width": 100, "height": 50, "left": 0, "top": 0, "right": 100, "bottom": 50},
            "style": {"backgroundColor": "rgb(30, 136, 229)"},
        },
    ]
    target_nodes = [
        _node(0, None, "/html[1]", 0, 0, 390, 700),
        {
            "xpath": "/html[1]/body[1]/div[1]",
            "tag": "div",
            "classes": ["bg-blue"],
            "innerText": "Header",
            "rect": {"width": 200, "height": 50, "left": 0, "top": 0, "right": 200, "bottom": 50},
            "style": {"backgroundColor": "rgb(30, 136, 229)"},
        },
    ]
    page = _page_with_ref_and_target_nodes(tmp_path, "pixel7_chrome", 390, ref_nodes, target_nodes)
    pair = next(pair for pair in build_pairs(page) if pair.target_name == "pixel7_chrome")

    labels, details = predict_leaf_labels(pair, extract_signals(pair))

    assert labels["B1-Image Size Distortion"] == 0
    assert details["B1-Image Size Distortion"].reason == "no eligible element aspect ratio change"


def test_b1_disabled_for_xbi(tmp_path):
    ref_nodes = [
        _node(0, None, "/html[1]", 0, 0, 1264, 700),
        {"xpath": "/html[1]/body[1]/img[1]", "tag": "img", "rect": {"width": 100, "height": 100, "left": 0, "top": 0, "right": 100, "bottom": 100}},
    ]
    target_nodes = [
        _node(0, None, "/html[1]", 0, 0, 1264, 700),
        {"xpath": "/html[1]/body[1]/img[1]", "tag": "img", "rect": {"width": 200, "height": 100, "left": 0, "top": 0, "right": 200, "bottom": 100}},
    ]
    page = _page_with_ref_and_target_nodes(tmp_path, "mac_safari", 1264, ref_nodes, target_nodes)
    pair = next(pair for pair in build_pairs(page) if pair.target_name == "mac_safari")

    labels, details = predict_leaf_labels(pair, extract_signals(pair))

    assert labels["B1-Image Size Distortion"] == 0
    assert details["B1-Image Size Distortion"].reason == "size comparison disabled for XBI"


def test_b1_ignores_button_aspect_ratio_change(tmp_path):
    ref_nodes = [
        _node(0, None, "/html[1]", 0, 0, 1264, 700),
        {"xpath": "/html[1]/body[1]/button[1]", "tag": "button", "rect": {"width": 100, "height": 100, "left": 0, "top": 0, "right": 100, "bottom": 100}},
    ]
    target_nodes = [
        _node(0, None, "/html[1]", 0, 0, 390, 700),
        {"xpath": "/html[1]/body[1]/button[1]", "tag": "button", "rect": {"width": 200, "height": 100, "left": 0, "top": 0, "right": 200, "bottom": 100}},
    ]
    page = _page_with_ref_and_target_nodes(tmp_path, "pixel7_chrome", 390, ref_nodes, target_nodes)
    pair = next(pair for pair in build_pairs(page) if pair.target_name == "pixel7_chrome")

    labels, details = predict_leaf_labels(pair, extract_signals(pair))

    assert labels["B1-Image Size Distortion"] == 0
    assert details["B1-Image Size Distortion"].reason == "no eligible element aspect ratio change"


def test_b2_fires_when_ref_visible_target_hidden(tmp_path):
    ref_nodes = [
        _node(0, None, "/html[1]", 0, 0, 1264, 700),
        {"xpath": "/html[1]/body[1]/button[1]", "tag": "button", "rect": {"width": 80, "height": 30}, "visibility": {"isVisibleByStyle": True}},
    ]
    target_nodes = [
        _node(0, None, "/html[1]", 0, 0, 390, 700),
        {"xpath": "/html[1]/body[1]/button[1]", "tag": "button", "rect": {"width": 80, "height": 30}, "visibility": {"isDisplayNone": True, "isVisibleByStyle": False}},
    ]
    page = _page_with_ref_and_target_nodes(tmp_path, "iphone13_chrome", 390, ref_nodes, target_nodes)
    pair = next(pair for pair in build_pairs(page) if pair.target_name == "iphone13_chrome")

    labels, details = predict_leaf_labels(pair, extract_signals(pair))

    assert labels["B2-Visibility Failure"] == 1
    assert details["B2-Visibility Failure"].evidence["hidden_examples"][0]["reason"] == "target_hidden"


def test_b2_screenshot_suppresses_dom_hidden_when_target_still_visible(tmp_path):
    ref_nodes = [
        _node(0, None, "/html[1]", 0, 0, 100, 100),
        {
            "xpath": "/html[1]/body[1]/div[1]",
            "tag": "div",
            "rect": {"width": 50, "height": 50, "left": 0, "top": 0, "right": 50, "bottom": 50},
            "visibility": {"isVisibleByStyle": True},
        },
    ]
    target_nodes = [
        _node(0, None, "/html[1]", 0, 0, 100, 100),
        {
            "xpath": "/html[1]/body[1]/div[1]",
            "tag": "div",
            "rect": {"width": 50, "height": 50, "left": 0, "top": 0, "right": 50, "bottom": 50},
            "visibility": {"isDisplayNone": True, "isVisibleByStyle": False},
        },
    ]
    ref_image = Image.new("RGB", (100, 100), "white")
    target_image = Image.new("RGB", (100, 100), "white")
    ImageDraw.Draw(target_image).rectangle((0, 0, 49, 49), fill="black")
    page = _page_with_ref_and_target_nodes_and_screenshots(
        tmp_path,
        "iphone13_safari",
        100,
        ref_nodes,
        target_nodes,
        ref_image,
        target_image,
    )
    pair = next(pair for pair in build_pairs(page) if pair.target_name == "iphone13_safari")

    labels, details = predict_leaf_labels(pair, extract_signals(pair))

    assert labels["B2-Visibility Failure"] == 0
    suppressed = details["B2-Visibility Failure"].evidence["visibility_diff_suppressed_examples"]
    assert suppressed[0]["reason"] == "target screenshot still has visible content"


def test_b2_fires_when_target_width_becomes_zero(tmp_path):
    ref_nodes = [
        _node(0, None, "/html[1]", 0, 0, 1264, 700),
        {"xpath": "/html[1]/body[1]/div[1]", "tag": "div", "rect": {"width": 80, "height": 30}, "visibility": {"isVisibleByStyle": True}},
    ]
    target_nodes = [
        _node(0, None, "/html[1]", 0, 0, 390, 700),
        {"xpath": "/html[1]/body[1]/div[1]", "tag": "div", "rect": {"width": 0, "height": 30}, "visibility": {"isVisibleByStyle": True}},
    ]
    page = _page_with_ref_and_target_nodes(tmp_path, "iphone13_safari", 390, ref_nodes, target_nodes)
    pair = next(pair for pair in build_pairs(page) if pair.target_name == "iphone13_safari")

    labels, details = predict_leaf_labels(pair, extract_signals(pair))

    assert labels["B2-Visibility Failure"] == 1
    assert details["B2-Visibility Failure"].evidence["zero_width_examples"][0]["reason"] == "target_width_zero"

