from typing import Dict
from selenium.webdriver.common.options import BaseOptions

DEFAULT_DEVICE_MATRIX = {
    # ---------------- mobile (all real devices) ----------------
    "pixel7_chrome": {
        "browserName": "chrome",
        "deviceName": "Google Pixel 7",
        "osVersion": "14",
        "bstack:options": {"realMobile": True},
    },

    "iphone13_safari": {
        "browserName": "safari",
        "deviceName": "iPhone 13",
        "osVersion": "18",
        "bstack:options": {"realMobile": True},
    },

    "iphone13_chrome": {
        "browserName": "chrome",
        "deviceName": "iPhone 13",
        "osVersion": "18",
        "bstack:options": {"realMobile": True},
    },

    # ---------------- desktop baseline (fixed CSS viewport) ----------------
    "win_edge": {
        "browserName": "Edge",
        "bstack:options": {
            "os": "Windows",
            "osVersion": "11",
            "browserName": "Edge",
            "browserVersion": "latest",
            "resolution": "1920x1080",
        },
        "viewport": {"width": 1280, "height": 800},
    },

    "win_chrome": {
        "browserName": "Chrome",
        "bstack:options": {
            "os": "Windows",
            "osVersion": "11",
            "browserName": "Chrome",
            "browserVersion": "latest",
            "resolution": "1920x1080",
        },
        "viewport": {"width": 1280, "height": 800},
    },

    "win_firefox": {
        "browserName": "Firefox",
        "bstack:options": {
            "os": "Windows",
            "osVersion": "11",
            "browserName": "Firefox",
            "browserVersion": "latest",
            "resolution": "1920x1080",
        },
        "viewport": {"width": 1280, "height": 800},
    },

    "mac_firefox": {
        "bstack:options": {
            "os": "OS X",
            "osVersion": "Monterey",
            "browserName": "Firefox",
            "browserVersion": "latest",
            "resolution": "1920x1080",
        },
        "viewport": {"width": 1280, "height": 800},
    },

    "mac_safari": {
        "browserName": "Safari",
        "bstack:options": {
            "os": "OS X",
            "osVersion": "Monterey",
            "browserName": "Safari",
            "browserVersion": "15.6",
            "resolution": "1920x1080",
        },
        "viewport": {"width": 1280, "height": 800},
    },

    "mac_chrome": {
        "browserName": "chrome",
        "bstack:options": {
            "os": "OS X",
            "osVersion": "Monterey",
            "browserName": "Chrome",
            "browserVersion": "latest",
            "resolution": "1920x1080",
        },
        "viewport": {"width": 1280, "height": 800},
    },
}

"""
DEFAULT_DEVICE_MATRIX: Dict[str, Dict[str, object]] = {
    "pixel7_chrome": {
        "browserName": "chrome",
        "deviceName": "Google Pixel 7",
        "osVersion": "14",
    },
    "iphone13_safari": {
        "browserName": "safari",
        "deviceName": "iPhone 13",
        "osVersion": "18",
    },
    "iphone13_chrome": {
        "browserName": "chrome",
        "deviceName": "iPhone 13",
        "osVersion": "18",
    },
    "win_edge": {
        "browserName": "Edge",
        "bstack:options": {"os": "Windows", "osVersion": "11", "browserName": "Edge", "browserVersion": "143.0", "resolution": "1920x1080"},
    },
    "win_chrome_360": {
        "browserName": "Chrome",
        "bstack:options": {"os": "Windows", "osVersion": "11", "browserName": "Chrome", "browserVersion": "latest", "resolution": "1920x1080"},
        "viewport": {"width": 360, "height": 800},
    },
    "win_chrome": {
        "browserName": "Chrome",
        "bstack:options": {"os": "Windows", "osVersion": "11", "browserName": "Chrome", "browserVersion": "latest", "resolution": "1920x1080"},
    },
    "win_firefox": {
        "browserName": "Firefox",
        "bstack:options": {"os": "Windows", "osVersion": "11", "browserName": "Firefox", "browserVersion": "latest", "resolution": "1920x1080"},
    },
    "mac_firefox": {
        "bstack:options": {"os": "OS X", "osVersion": "Monterey", "browserName": "Firefox", "browserVersion": "latest", "resolution": "1920x1080"},
    },
    "mac_safari": {
        "browserName": "Safari",
        "bstack:options": {"os": "OS X", "osVersion": "Monterey", "browserName": "Safari", "browserVersion": "15.6", "resolution": "1920x1080"},
    },
    "mac_chrome": {
        "browserName": "chrome",
        "bstack:options": {"os": "OS X", "osVersion": "Monterey", "browserName": "Chrome", "browserVersion": "latest", "resolution": "1920x1080"},
    }
}

"""

def sanitize_key(*parts: str) -> str:
    raw = "_".join(p for p in parts if p)
    if not raw:
        raw = "device"
    return "".join(c.lower() if c.isalnum() else "_" for c in raw)


class DictOptions(BaseOptions):
    """Thin wrapper so we can pass raw capability dicts into webdriver.Remote."""
    def __init__(self, capabilities: Dict[str, object]):
        super().__init__()
        for key, value in capabilities.items():
            self.set_capability(key, value)

    @property
    def default_capabilities(self):
        return {}

    def to_capabilities(self):
        caps = dict(self._caps)
        if self._proxy:
            caps["proxy"] = self._proxy.to_capabilities()
        if self.mobile_options:
            caps["mobileOptions"] = self.mobile_options
        if self._ignore_local_proxy:
            caps["se:ignoreLocalProxy"] = True
        return caps




def device_matrix_from_config(config: Dict[str, object]) -> Dict[str, Dict[str, object]]:
    platforms = config.get("platforms")
    if not isinstance(platforms, list) or not platforms:
        return {}

    matrix: Dict[str, Dict[str, object]] = {}
    for idx, raw_entry in enumerate(platforms):
        if not isinstance(raw_entry, dict):
            continue

        entry = dict(raw_entry)
        key = entry.pop("name", None)

        caps: Dict[str, object] = {}
        options = entry.pop("bstack:options", {})
        if not isinstance(options, dict):
            options = {}

        browser_name = entry.pop("browserName", None)
        if browser_name:
            caps["browserName"] = browser_name

        browser_version = entry.pop("browserVersion", None)
        if browser_version:
            caps["browserVersion"] = browser_version

        namespaced_keys = [k for k in list(entry.keys()) if ":" in k]
        for namespaced in namespaced_keys:
            caps[namespaced] = entry.pop(namespaced)

        is_mobile = "deviceName" in entry or "deviceName" in options

        if is_mobile:
            device_name = entry.pop("deviceName", options.get("deviceName"))
            if device_name:
                options["deviceName"] = device_name

            os_version = entry.pop("osVersion", options.get("osVersion"))
            if os_version:
                options["osVersion"] = os_version

            if "realMobile" not in options:
                options["realMobile"] = "true"
        else:
            os_name = entry.pop("os", options.get("os"))
            if os_name:
                options["os"] = os_name

            os_version = entry.pop("osVersion", options.get("osVersion"))
            if os_version:
                options["osVersion"] = os_version

        for field in (
            "deviceOrientation",
            "appiumVersion",
            "geoLocation",
            "seleniumVersion",
            "resolution",
        ):
            if field in entry and entry[field] is not None:
                options[field] = entry.pop(field)

        for leftover_key, leftover_value in entry.items():
            options[leftover_key] = leftover_value

        caps.setdefault("browserName", "chrome")
        if options:
            caps["bstack:options"] = options

        if not key:
            if is_mobile:
                key = sanitize_key(
                    str(options.get("deviceName", "device")),
                    str(caps.get("browserName", "browser")),
                    str(options.get("osVersion", idx)),
                )
            else:
                key = sanitize_key(
                    str(options.get("os", "desktop")),
                    str(caps.get("browserName", "browser")),
                    str(caps.get("browserVersion", idx)),
                )

        matrix[key] = caps

    return matrix


def build_caps(
    name: str,
    preset: Dict[str, object],
    cred: Dict[str, str],
    meta: Dict[str, str],
    session_label: str | None = None,
    use_local: bool = True,
) -> Dict[str, object]:
    bstack_options = preset.get("bstack:options", {}).copy()
    bstack_options.update(
        {
            "userName": cred["username"],
            "accessKey": cred["access_key"],
            "projectName": meta.get("projectName", "DOM Bulk Export"),
            "buildName": meta.get("buildName", "dom-snapshot"),
            "sessionName": session_label or name,
        }
    )

    # BrowserStack Local tunnel: only enable when requested.
    if use_local:
        bstack_options["local"] = "true"
        if cred.get("local_id"):
            bstack_options["localIdentifier"] = cred["local_id"]
    else:
        bstack_options.pop("local", None)
        bstack_options.pop("localIdentifier", None)

    caps: Dict[str, object] = {"browserName": preset.get("browserName", "chrome")}

    if "deviceName" in preset:  # 真机
        bstack_options.update(
            {
                "deviceName": preset["deviceName"],
                "osVersion": preset["osVersion"],
                "realMobile": "true",
            }
        )

    caps["bstack:options"] = bstack_options
    if use_local:
        caps["browserstack.local"] = "true"
        if cred.get("local_id"):
            caps["browserstack.localIdentifier"] = cred["local_id"]
    return caps
