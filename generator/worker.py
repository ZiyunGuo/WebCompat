from pathlib import Path
from typing import Dict, List, Optional, Tuple
import concurrent.futures
import json
import time

from selenium import webdriver
from selenium.common.exceptions import WebDriverException

from .caps import DictOptions, build_caps
from .dom import collect_dom, get_viewport_meta
from .io_utils import write_outputs, safe_identifier, to_bs_url, copy_screenshot_if_needed
from .screenshot import capture_seg, stitch_screenshots_from_segments, resolve_device_crop


def _format_duration(seconds: float) -> str:
    """将秒数转换为人类可读的时间格式 (如 "1h 23m 45s" 或 "45s")"""
    if seconds < 0:
        return "0s"

    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)

    if hours > 0:
        return f"{hours}h {minutes}m {secs}s"
    elif minutes > 0:
        return f"{minutes}m {secs}s"
    else:
        return f"{secs}s"


def _is_mobile_preset(preset: Dict[str, object]) -> bool:
    if "deviceName" in preset:
        return True
    options = preset.get("bstack:options")
    return isinstance(options, dict) and "deviceName" in options


def _maybe_widen_desktop_viewport(driver, *, max_width_px: int = 3840) -> None:
    """Best-effort: widen desktop window if the page has horizontal overflow.

    This helps when the website renders wider than the current viewport, causing
    screenshots to miss left/right content.
    """
    try:
        metrics = driver.execute_script(
            "return {"
            "  scrollWidth: Math.max(document.documentElement.scrollWidth||0, document.body.scrollWidth||0),"
            "  clientWidth: Math.max(document.documentElement.clientWidth||0, document.body.clientWidth||0),"
            "  innerWidth: window.innerWidth||0"
            "};"
        )
        if not isinstance(metrics, dict):
            return
        scroll_w = int(float(metrics.get("scrollWidth", 0) or 0))
        client_w = int(float(metrics.get("clientWidth", 0) or 0))
        if scroll_w <= 0 or client_w <= 0:
            return

        # Only act when there is real horizontal overflow.
        if scroll_w <= client_w + 8:
            return

        current = driver.get_window_size() or {}
        cur_w = int(current.get("width", 0) or 0)
        cur_h = int(current.get("height", 0) or 0)
        if cur_w <= 0:
            cur_w = client_w
        if cur_h <= 0:
            cur_h = 900

        target_w = min(max_width_px, max(cur_w, min(scroll_w, max_width_px)))
        if target_w <= cur_w + 10:
            return

        driver.set_window_size(target_w, cur_h)
        time.sleep(0.4)
        try:
            driver.execute_script("window.scrollTo({top:0,left:0,behavior:'instant'})")
        except Exception:
            pass
    except Exception:
        return


def _output_complete(out_dir: Path, require_screenshot: bool) -> bool:
    jsonl_path = out_dir / "elements.jsonl"
    meta_path = out_dir / "meta.json"
    if not jsonl_path.exists() or not meta_path.exists():
        return False
    if not require_screenshot:
        return True
    if (out_dir / "screenshot.png").exists():
        return True
    if (out_dir / "segments" / "segments_long.png").exists():
        return True
    return False


def _do_stitch_and_write(
    out_dir: Path,
    segments_dir: Path,
    long_path: Path,
    crop: dict,
    dom_data,
    url: str,
    screenshot_ok: bool,
    page_id: str,
    screenshot_dir,
    device_name: str,
) -> None:
    """Stitch page segments and write all outputs.

    Designed to run in a background thread while the WebDriver captures the next
    page's segments, overlapping CPU/IO work with browser interaction.

    Pipeline:
        Main thread : [collect_dom + capture_seg for page N+1]
        Background  : [stitch + write_outputs for page N]
    """
    if screenshot_ok:
        if stitch_screenshots_from_segments(
            segments_dir,
            long_path,
            crop_top_px=crop.get("top"),
            crop_bottom_px=crop.get("bottom"),
        ):
            try:
                (out_dir / "screenshot.png").write_bytes(long_path.read_bytes())
            except Exception:
                pass
            if screenshot_dir:
                try:
                    copy_screenshot_if_needed(long_path, screenshot_dir, page_id, device_name)
                except Exception:
                    pass
    write_outputs(out_dir, dom_data, url, screenshot_ok)


def process_device(
    device_name: str,
    preset: Dict[str, object],
    html_files: List[Path],
    args,
    cred,
    meta: Dict[str, str],
    device_idx: int = 1,
    total_devices: int = 1,
):
    batch_size = args.pages_per_session if args.pages_per_session and args.pages_per_session > 0 else len(html_files)
    total_batches = max(1, (len(html_files) + batch_size - 1) // batch_size)
    failures: List[str] = []
    processed_count = 0
    processed_times: List[float] = []

    for batch_index in range(total_batches):
        start = batch_index * batch_size
        end = min(len(html_files), start + batch_size)
        batch = html_files[start:end]
        if not batch:
            continue

        session_label = device_name if total_batches == 1 else f"{device_name}__batch{batch_index + 1:02d}"

        # 如果本批次所有页面的输出已存在（本地 checkpoint），则跳过整个批次，避免创建 BrowserStack 会话
        try:
            all_done = True
            for html_file in batch:
                rel_path = html_file.relative_to(args.server_root)
                page_id = safe_identifier(rel_path)
                out_dir = args.out / Path(page_id) / device_name
                if not _output_complete(out_dir, bool(args.capture_screenshot)):
                    all_done = False
                    break
            if all_done:
                print(f"[skip-batch] {session_label} :: all pages complete locally")
                continue
        except Exception:
            # 若检查过程中出错，则按正常流程继续（创建会话）
            pass

        caps = build_caps(device_name, preset, cred, meta, session_label=session_label, use_local=bool(getattr(args, "use_local", True)))
        options = DictOptions(caps)
        driver = webdriver.Remote(
            command_executor="https://hub.browserstack.com/wd/hub",
            options=options,
        )

        # Apply custom viewport size if specified in preset (for desktop browsers)
        if "viewport" in preset and isinstance(preset["viewport"], dict):
            try:
                vp = preset["viewport"]
                width = int(vp.get("width", 1280))
                height = int(vp.get("height", 1024))
                driver.set_window_size(width, height)
                time.sleep(0.5)
            except Exception:
                pass

        session_failures: List[str] = []
        try:
            # Pipeline optimisation: one background thread runs stitch+write for page N
            # while the driver captures segments for page N+1 on the main thread.
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as stitch_executor:
                # pending = (future, rel_path, page_id, start_time) for the page whose
                # stitch+write is currently running in the background.
                pending: Optional[Tuple] = None

                def _collect_pending() -> None:
                    """Block until the pending stitch task finishes, then log its result."""
                    nonlocal pending, processed_count
                    if pending is None:
                        return
                    prev_future, prev_rel_path, prev_start_time = pending
                    pending = None
                    try:
                        prev_future.result()
                        page_time = time.time() - prev_start_time
                        processed_count += 1
                        processed_times.append(page_time)
                        global_completed = (device_idx - 1) * len(html_files) + processed_count
                        global_total = total_devices * len(html_files)
                        global_percent = int((global_completed / global_total) * 100) if global_total > 0 else 0
                        avg_time = sum(processed_times) / len(processed_times)
                        remaining_in_device = len(html_files) - processed_count
                        estimated_remaining_sec = remaining_in_device * avg_time
                        estimated_remaining_str = _format_duration(estimated_remaining_sec)
                        print(f"[ok] {session_label} :: {prev_rel_path} ({page_time:.1f}s) [Global {global_percent}% | Device {processed_count}/{len(html_files)} | ETA {estimated_remaining_str}]")
                    except Exception as exc:
                        message = f"{prev_rel_path}: {exc}"
                        failures.append(message)
                        session_failures.append(message)
                        print(f"[fail] {session_label} :: {prev_rel_path} -> {exc}")

                for html_file in batch:
                    rel_path = html_file.relative_to(args.server_root)
                    page_id = safe_identifier(rel_path)
                    url = to_bs_url(args.base_url, args.server_root, html_file)
                    # page_id may contain '/', convert to Path for proper directory handling
                    out_dir = args.out / Path(page_id) / device_name

                    if getattr(args, "resume", True) and _output_complete(out_dir, bool(args.capture_screenshot)):
                        print(f"[skip] {session_label} :: {rel_path}")
                        continue

                    page_start_time = time.time()
                    try:
                        dom_data = collect_dom(driver, url, args.selector, args.max_count)

                        screenshot_ok = False
                        segments_dir = out_dir / "segments"
                        if args.capture_screenshot:
                            if not _is_mobile_preset(preset):
                                _maybe_widen_desktop_viewport(driver)
                            time.sleep(1.0)
                            viewport_meta = get_viewport_meta(driver)
                            out_dir.mkdir(parents=True, exist_ok=True)
                            screenshot_ok = capture_seg(
                                driver,
                                segments_dir,
                                viewport_meta or {},
                            )

                        # Submit stitch + write to the background thread as early as
                        # possible so it can run while the driver handles the next page.
                        long_path = segments_dir / "segments_long.png"
                        crop = resolve_device_crop(device_name) or {}
                        future = stitch_executor.submit(
                            _do_stitch_and_write,
                            out_dir, segments_dir, long_path, crop,
                            dom_data, url, screenshot_ok, page_id,
                            getattr(args, "screenshot_dir", None), device_name,
                        )

                        # Now collect the PREVIOUS page's result. It has had the entire
                        # collect_dom + capture_seg duration above to finish in the background.
                        _collect_pending()

                        pending = (future, rel_path, page_start_time)

                    except Exception as exc:  # noqa: BLE001
                        _collect_pending()  # still report previous page before logging this failure
                        message = f"{rel_path}: {exc}"
                        failures.append(message)
                        session_failures.append(message)
                        print(f"[fail] {session_label} :: {rel_path} -> {exc}")

                # Collect the very last page's stitch result.
                _collect_pending()

            status = "passed" if not session_failures else "failed"
            if session_failures:
                sample = ", ".join(session_failures[:3])
                reason = f"{len(session_failures)} failures: {sample}"
            else:
                reason = f"pages {start + 1}-{end} processed"

            try:
                driver.execute_script(
                    'browserstack_executor: {"action":"setSessionStatus","arguments":'
                    f'{{"status":"{status}","reason":{json.dumps(reason)} }}'
                    "}"
                )
            except WebDriverException:
                pass
        finally:
            try:
                driver.quit()
            except WebDriverException:
                pass

    return not failures


def process_device_urls(
    device_name: str,
    preset: Dict[str, object],
    url_targets: List[Tuple[str, str]],
    args,
    cred,
    meta: Dict[str, str],
    device_idx: int = 1,
    total_devices: int = 1,
):
    """Process a list of (page_id, url) targets.

    This is the URL counterpart of process_device(), preserving the same output
    layout and screenshot/DOM behavior.
    """
    batch_size = args.pages_per_session if args.pages_per_session and args.pages_per_session > 0 else len(url_targets)
    total_batches = max(1, (len(url_targets) + batch_size - 1) // batch_size)
    failures: List[str] = []
    total_start_time = time.time()
    processed_count = 0
    processed_times: List[float] = []

    for batch_index in range(total_batches):
        start = batch_index * batch_size
        end = min(len(url_targets), start + batch_size)
        batch = url_targets[start:end]
        if not batch:
            continue

        session_label = device_name if total_batches == 1 else f"{device_name}__batch{batch_index + 1:02d}"

        # 如果本批次所有页面的输出已存在（本地 checkpoint），则跳过整个批次，避免创建 BrowserStack 会话
        try:
            all_done = True
            for page_id, _ in batch:
                out_dir = args.out / Path(page_id) / device_name
                if not _output_complete(out_dir, bool(args.capture_screenshot)):
                    all_done = False
                    break
            if all_done:
                print(f"[skip-batch] {session_label} :: all pages complete locally")
                continue
        except Exception:
            pass

        caps = build_caps(device_name, preset, cred, meta, session_label=session_label, use_local=bool(getattr(args, "use_local", True)))
        options = DictOptions(caps)
        driver = webdriver.Remote(
            command_executor="https://hub.browserstack.com/wd/hub",
            options=options,
        )

        # Apply custom viewport size if specified in preset (for desktop browsers)
        if "viewport" in preset and isinstance(preset["viewport"], dict):
            try:
                vp = preset["viewport"]
                width = int(vp.get("width", 1280))
                height = int(vp.get("height", 1024))
                driver.set_window_size(width, height)
                time.sleep(0.5)
            except Exception:
                pass

        session_failures: List[str] = []
        try:
            # Pipeline optimisation: one background thread runs stitch+write for page N
            # while the driver captures segments for page N+1 on the main thread.
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as stitch_executor:
                # pending = (future, page_id, start_time) for the page whose
                # stitch+write is currently running in the background.
                pending: Optional[Tuple] = None

                def _collect_pending() -> None:
                    """Block until the pending stitch task finishes, then log its result."""
                    nonlocal pending, processed_count
                    if pending is None:
                        return
                    prev_future, prev_page_id, prev_start_time = pending
                    pending = None
                    try:
                        prev_future.result()
                        page_time = time.time() - prev_start_time
                        processed_count += 1
                        processed_times.append(page_time)
                        global_completed = (device_idx - 1) * len(url_targets) + processed_count
                        global_total = total_devices * len(url_targets)
                        global_percent = int((global_completed / global_total) * 100) if global_total > 0 else 0
                        avg_time = sum(processed_times) / len(processed_times)
                        remaining_in_device = len(url_targets) - processed_count
                        estimated_remaining_sec = remaining_in_device * avg_time
                        estimated_remaining_str = _format_duration(estimated_remaining_sec)
                        print(f"[ok] {session_label} :: {prev_page_id} ({page_time:.1f}s) [Global {global_percent}% | Device {processed_count}/{len(url_targets)} | ETA {estimated_remaining_str}]")
                    except Exception as exc:
                        message = f"{prev_page_id}: {exc}"
                        failures.append(message)
                        session_failures.append(message)
                        print(f"[fail] {session_label} :: {prev_page_id} -> {exc}")

                for page_id, url in batch:
                    out_dir = args.out / Path(page_id) / device_name
                    if getattr(args, "resume", True) and _output_complete(out_dir, bool(args.capture_screenshot)):
                        print(f"[skip] {session_label} :: {page_id}")
                        continue

                    page_start_time = time.time()
                    try:
                        dom_data = collect_dom(driver, url, args.selector, args.max_count)

                        screenshot_ok = False
                        segments_dir = out_dir / "segments"
                        if args.capture_screenshot:
                            if not _is_mobile_preset(preset):
                                _maybe_widen_desktop_viewport(driver)
                            time.sleep(0.3)
                            viewport_meta = get_viewport_meta(driver)
                            out_dir.mkdir(parents=True, exist_ok=True)
                            screenshot_ok = capture_seg(
                                driver,
                                segments_dir,
                                viewport_meta or {},
                            )

                        # Submit stitch + write to the background thread as early as
                        # possible so it can run while the driver handles the next page.
                        long_path = segments_dir / "segments_long.png"
                        crop = resolve_device_crop(device_name) or {}
                        future = stitch_executor.submit(
                            _do_stitch_and_write,
                            out_dir, segments_dir, long_path, crop,
                            dom_data, url, screenshot_ok, page_id,
                            getattr(args, "screenshot_dir", None), device_name,
                        )

                        # Now collect the PREVIOUS page's result. It has had the entire
                        # collect_dom + capture_seg duration above to finish in the background.
                        _collect_pending()

                        pending = (future, page_id, page_start_time)

                    except Exception as exc:  # noqa: BLE001
                        _collect_pending()  # still report previous page before logging this failure
                        message = f"{page_id}: {exc}"
                        failures.append(message)
                        session_failures.append(message)
                        print(f"[fail] {session_label} :: {page_id} -> {exc}")

                # Collect the very last page's stitch result.
                _collect_pending()

            status = "passed" if not session_failures else "failed"
            if session_failures:
                sample = ", ".join(session_failures[:3])
                reason = f"{len(session_failures)} failures: {sample}"
            else:
                reason = f"pages {start + 1}-{end} processed"

            try:
                driver.execute_script(
                    'browserstack_executor: {"action":"setSessionStatus","arguments":'
                    f'{{"status":"{status}","reason":{json.dumps(reason)} }}'
                    "}"
                )
            except WebDriverException:
                pass
        finally:
            try:
                driver.quit()
            except WebDriverException:
                pass

    return not failures
