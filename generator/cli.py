import argparse
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

from .config import load_yaml_config, ensure_credentials
from .caps import DEFAULT_DEVICE_MATRIX, device_matrix_from_config
from .io_utils import list_html_files, read_url_targets
from .worker import process_device, process_device_urls


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Bulk DOM export via BrowserStack")
    parser.add_argument("--root", nargs="+", default=["benchmark_html\\gemini3flash"],
        help="待抓取的本地 HTML 目录（可指定多个）")
    parser.add_argument("--server-root", default=None,
        help="本地 HTTP 服务器实际提供服务的根目录，用于生成正确的 URL。"
             "默认：单个 --root 时等于该目录；多个 --root 时取公共祖先目录。")
    parser.add_argument(
        "--url-txt",
        default=None,
        help="URL 列表 txt（每行一个 URL；也支持 'name url' 两列）。提供该参数时将忽略 --root/--base-url，直接访问 URL。",
    )
    parser.add_argument("--out", default="benchmark", help="输出根目录")
    parser.add_argument("--config", help="BrowserStack YAML 配置路径（可覆盖凭证与设备矩阵）")
    parser.add_argument("--devices", help="逗号分隔的设备 preset 名称（默认全部）")
    parser.add_argument("--base-url", default="http://localhost:8000/", help="BrowserStack 访问本地站点使用的 URL 前缀")
    parser.add_argument("--local",
        default=True,
        help="是否启用 BrowserStack Local 隧道。默认：本地 HTML 模式 True，URL 模式 False。支持 true/false。",
    )
    parser.add_argument("--selector", default="*", help="CSS selector")
    parser.add_argument("--max-count", type=int, default=1500, help="每页最大元素数")
    parser.add_argument("--no-screenshot", action="store_true", help="不保存截图")
    parser.add_argument("--screenshot-dir", help="额外保存整页截图的目录（命名: <page>__<device>.png）")
    resume_group = parser.add_mutually_exclusive_group()
    resume_group.add_argument("--resume", dest="resume", action="store_true", default=True, help="断点重跑：跳过已完成页面（默认开启）")
    resume_group.add_argument("--no-resume", dest="resume", action="store_false", help="不跳过已完成页面，强制重跑")
    parser.add_argument("--concurrency", type=int, default=1, help="并发处理的设备数量 (默认 3 表示并发处理)")
    parser.add_argument("--pages-per-session", type=int, default=10, help="单次会话处理的页面数量上限 (默认 10)")
    parser.add_argument("--session-max-seconds", type=int, default=600, help="单次会话最长持续秒数 (默认 600 秒)")
    return parser.parse_args()


def main() -> None:
    import os
    args = parse_args()
    args.out = Path(args.out).resolve()
    args.out.mkdir(parents=True, exist_ok=True)

    # Determine server_root: the directory the local HTTP server serves.
    # URLs are computed as base_url + file.relative_to(server_root).
    # --server-root alone is enough: it acts as both the scan root and the URL base.
    if args.server_root:
        args.server_root = Path(args.server_root).resolve()
        roots = [args.server_root]
    else:
        roots = [Path(r).resolve() for r in args.root]
        if len(roots) == 1:
            args.server_root = roots[0]
        else:
            args.server_root = Path(os.path.commonpath([str(r) for r in roots]))

    # Decide whether to use BrowserStack Local tunnel.
    # - HTML mode (no --url-txt): default True
    # - URL mode (--url-txt): default False
    def _str2bool(v: object) -> bool:
        if isinstance(v, bool):
            return v
        s = str(v).strip().lower()
        if s in {"1", "true", "t", "yes", "y", "on"}:
            return True
        if s in {"0", "false", "f", "no", "n", "off", "none", "null", ""}:
            return False
        raise ValueError(f"Invalid boolean value for --local: {v}")

    if args.local is None:
        args.use_local = (args.url_txt is None)
    else:
        args.use_local = _str2bool(args.local)

    screenshot_dir = None
    if args.screenshot_dir:
        screenshot_dir = Path(args.screenshot_dir).resolve()
        screenshot_dir.mkdir(parents=True, exist_ok=True)
    args.capture_screenshot = (not args.no_screenshot) or (screenshot_dir is not None)
    args.screenshot_dir = screenshot_dir

    # config path discovery: explicit -> <repo_root>/browserstack.yml
    config_path = None
    if args.config:
        candidate = Path(args.config)
        if not candidate.is_absolute():
            candidate = Path.cwd() / candidate
        if candidate.exists():
            config_path = candidate
        else:
            print(f"[warn] 指定的配置文件未找到: {candidate}")

    if not config_path:
        # repo_root/..../browserstack.yml (与原脚本一致的查找策略)
        default_config = Path(__file__).resolve().parents[1] / "browserstack.yml"
        if default_config.exists():
            config_path = default_config

    config = load_yaml_config(config_path)

    cred = ensure_credentials(config, require_local_id=bool(args.use_local))
    meta = {
        "projectName": str(config.get("projectName", "DOM Bulk Export")),
        "buildName": str(config.get("buildName", "dom-snapshot")),
    }

    url_targets = None
    html_files = None
    if args.url_txt:
        url_txt_path = Path(args.url_txt)
        if not url_txt_path.is_absolute():
            url_txt_path = Path.cwd() / url_txt_path
        url_targets = read_url_targets(url_txt_path)
        if not url_targets:
            raise RuntimeError(f"在 {url_txt_path} 未读取到任何 URL")
        print(f"[info] 处理 {len(url_targets)} 个 URL，输出目录: {args.out}")
    else:
        html_files = []
        for root in roots:
            html_files.extend(list_html_files(root))
        html_files = sorted(set(html_files))
        if not html_files:
            raise RuntimeError(f"在 {roots} 未找到任何 HTML 文件")
        print(f"[info] 处理 {len(html_files)} 个 HTML 文件，server_root: {args.server_root}，输出目录: {args.out}")

    device_matrix = device_matrix_from_config(config) or DEFAULT_DEVICE_MATRIX

    if args.devices:
        device_names = [d.strip() for d in args.devices.split(",") if d.strip()]
    else:
        device_names = list(device_matrix.keys())

    missing = [n for n in device_names if n not in device_matrix]
    if missing:
        raise RuntimeError(f"未知设备预设: {missing}")

    # Calculate total tasks for global progress tracking
    total_devices = len(device_names)
    if html_files is not None:
        total_pages = len(html_files)
    elif url_targets is not None:
        total_pages = len(url_targets)
    else:
        total_pages = 0

    if args.concurrency <= 1 or len(device_names) == 1:
        for device_idx, device_name in enumerate(device_names, 1):
            print(f"[info] 启动 BrowserStack 会话: {device_name} ({device_idx}/{total_devices})")
            if url_targets is not None:
                process_device_urls(
                    device_name,
                    device_matrix[device_name],
                    url_targets,
                    args,
                    cred,
                    meta,
                    device_idx,
                    total_devices,
                )
            else:
                process_device(
                    device_name,
                    device_matrix[device_name],
                    html_files or [],
                    args,
                    cred,
                    meta,
                    device_idx,
                    total_devices,
                )
        return

    workers = max(1, min(args.concurrency, len(device_names)))
    print(f"[info] 并发设备数: {workers}")

    from concurrent.futures import ThreadPoolExecutor, as_completed
    with ThreadPoolExecutor(max_workers=workers) as executor:
        future_map = {
            executor.submit(
                process_device_urls if url_targets is not None else process_device,
                device_name,
                device_matrix[device_name],
                url_targets if url_targets is not None else (html_files or []),
                args,
                cred,
                meta,
            ): device_name
            for device_name in device_names
        }

        for future in as_completed(future_map):
            device_name = future_map[future]
            try:
                success = future.result()
                if success:
                    print(f"[info] 设备 {device_name} 完成")
                else:
                    print(f"[warn] 设备 {device_name} 有失败的页面")
            except Exception as exc:  # noqa: BLE001
                print(f"[error] 设备 {device_name} 执行异常: {exc}")
