from pathlib import Path
from typing import Dict, Optional
import os

try:
    import yaml  # type: ignore
except ImportError:  # pragma: no cover
    yaml = None


def load_env_file(path: str = ".env") -> None:
    """Load simple KEY=VALUE pairs from .env (no external dependency)."""
    env_path = Path(path)
    if not env_path.exists():
        return
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


def load_yaml_config(path: Optional[Path]) -> Dict[str, object]:
    if not path or not path.exists():
        return {}
    if yaml is None:
        raise RuntimeError(
            f"需要读取 {path}, 但当前环境缺少 PyYAML。请运行 `pip install pyyaml` 或移除 --config。"
        )
    with path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
        if not isinstance(data, dict):
            raise RuntimeError(f"YAML 配置 {path} 顶层应为对象")
        return data


def ensure_credentials(config: Dict[str, object], *, require_local_id: bool = True) -> Dict[str, str]:
    load_env_file()

    username = os.getenv("BROWSERSTACK_USERNAME") or config.get("userName")
    access_key = os.getenv("BROWSERSTACK_ACCESS_KEY") or config.get("accessKey")
    local_id = (
        os.getenv("BS_LOCAL_ID")
        or os.getenv("BROWSERSTACK_LOCAL_IDENTIFIER")
        or config.get("localIdentifier")
        or config.get("local_id")
    )

    if not username or not access_key:
        raise RuntimeError(
            "BrowserStack 凭证缺失。请在 .env、browserstack.yml 或环境变量中配置 "
            "BROWSERSTACK_USERNAME 与 BROWSERSTACK_ACCESS_KEY。"
        )

    if require_local_id and not local_id:
        raise RuntimeError(
            "BrowserStack Local identifier 未配置。请在环境变量 BS_LOCAL_ID 或 "
            "BROWSERSTACK_LOCAL_IDENTIFIER，或在 browserstack.yml 中的 localIdentifier 指定隧道 ID。"
        )

    return {
        "username": str(username),
        "access_key": str(access_key),
        "local_id": str(local_id or ""),
    }
