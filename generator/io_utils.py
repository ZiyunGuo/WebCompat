from pathlib import Path
from typing import Dict, Iterable, List
import json, time, shutil
from urllib.parse import quote, urlparse
import hashlib

def write_outputs(out_dir: Path, data: Dict[str, object], url: str, screenshot_ok: bool) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)

    jsonl_path = out_dir / "elements.jsonl"
    with jsonl_path.open("w", encoding="utf-8") as fh:
        for item in data.get("items", []):
            record = {
                "url": data.get("url", url),
                "title": data.get("title"),
                "viewport": data.get("viewport"),
                **item,
            }
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")

    meta_path = out_dir / "meta.json"
    with meta_path.open("w", encoding="utf-8") as fh:
        json.dump(
            {
                "url": data.get("url", url),
                "title": data.get("title"),
                "viewport": data.get("viewport"),
                "count": data.get("count", 0),
                "timestamp": time.time(),
                "screenshot": screenshot_ok,
            },
            fh,
            ensure_ascii=False,
            indent=2,
        )


def safe_identifier(rel_path: Path) -> str:
    """Convert a relative path to a safe directory structure.
    
    Preserves directory hierarchy instead of flattening to a single string.
    For example: A/B/file.html -> A/B/file
    """
    # Remove .html extension from the filename
    if rel_path.suffix.lower() in (".html", ".htm"):
        rel_path = rel_path.with_suffix("")
    
    # Clean each part of the path
    pieces: List[str] = []
    for part in rel_path.parts:
        clean = "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in part)
        pieces.append(clean or "segment")
    
    # Return as posix-style path for cross-platform consistency
    return "/".join(pieces)


def to_bs_url(base_url: str, root: Path, html_path: Path) -> str:
    rel = html_path.relative_to(root).as_posix()
    return f"{base_url}{quote(rel)}"


def list_html_files(root: Path) -> Iterable[Path]:
    return sorted(p for p in root.rglob("*.html") if p.is_file())


def safe_identifier_from_url(url: str, index: int, explicit_name: str | None = None) -> str:
    """Generate a stable, filesystem-safe page identifier for a URL."""
    if explicit_name:
        base = explicit_name
    else:
        parsed = urlparse(url)
        host = parsed.netloc or "host"
        path = (parsed.path or "/").strip("/") or "root"
        base = f"{index:04d}__{host}__{path}"

    clean = "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in base)
    clean = clean.strip("_") or f"url_{index:04d}"

    # Avoid extremely long directory names on Windows.
    if len(clean) > 120:
        h = hashlib.md5(url.encode("utf-8")).hexdigest()[:8]
        clean = f"{clean[:100]}__{h}"
    return clean


def read_url_targets(path: Path) -> List[tuple[str, str]]:
    """Read URL targets from a txt file.

    Supported formats per line:
      - <url>
      - <name> <url>
      - <name>\t<url>
    Empty lines and lines starting with '#' are ignored.

    Returns: list of (page_id, url)
    """
    if not path.exists():
        raise FileNotFoundError(path)

    targets: List[tuple[str, str]] = []
    for idx, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue

        parts = line.split()
        if len(parts) == 1:
            name = None
            url = parts[0]
        else:
            name = parts[0]
            url = parts[-1]
            if url == name and len(parts) >= 2:
                url = parts[1]

        if not (url.startswith("http://") or url.startswith("https://")):
            # Skip non-URL lines quietly to be forgiving.
            continue

        page_id = safe_identifier_from_url(url, len(targets), explicit_name=name)
        targets.append((page_id, url))

    return targets


def copy_screenshot_if_needed(src_path: Path, dest_dir: Path, page_id: str, device_name: str) -> None:
    """Copy screenshot to destination directory, preserving subdirectory structure.
    
    Args:
        src_path: Source screenshot file path
        dest_dir: Base destination directory
        page_id: Page identifier (may contain '/' for subdirectories)
        device_name: Device name
    
    Example:
        page_id = "A/B/file" -> dest_dir/A/B/file_device.png
        page_id = "file" -> dest_dir/file_device.png
    """
    # Convert page_id to Path for proper path handling (handles both / and \ separators)
    page_path = Path(page_id)
    
    # If page_id has parent directories, create them in dest_dir
    if page_path.parent != Path("."):
        full_dest_dir = dest_dir / page_path.parent
        full_dest_dir.mkdir(parents=True, exist_ok=True)
        filename = page_path.name
        dest_name = f"{filename}__{device_name}.png"
        dest_path = full_dest_dir / dest_name
    else:
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest_name = f"{page_id}__{device_name}.png"
        dest_path = dest_dir / dest_name
    
    shutil.copyfile(src_path, dest_path)
