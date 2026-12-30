"""Names supplied by the signed desktop launcher, before any provider is loaded.

CLI invocations without overrides retain the original Mac layout. Invalid explicit
values must fail closed, never silently redirect writes to the default profile.
"""

import os
import re
from pathlib import Path


def default_home():
    return Path.home() / "Library/Application Support/Oddot"


def data_home():
    value = os.environ.get("ODDOT_DATA_HOME")
    if value is None:
        return default_home()
    path = Path(value)
    if (
        not path.is_absolute()
        or len(path.parts) < 2
        or ".." in path.parts
        or "\\" in value
        or re.search(r"[\x00-\x1f\x7f-\x9f]", value)
        or path.is_symlink()
    ):
        raise ValueError("invalid ODDOT_DATA_HOME")
    return path


def _identifier(key, default):
    value = os.environ.get(key, default)
    if len(value) > 180 or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9_-]*(?:\.[A-Za-z0-9][A-Za-z0-9_-]*)*", value
    ):
        raise ValueError("invalid " + key)
    return value


DEFAULT_BUNDLE_ID = "local.oddot.desktop"
BUNDLE_ID = _identifier("ODDOT_BUNDLE_ID", DEFAULT_BUNDLE_ID)
KEYCHAIN_PREFIX = _identifier("ODDOT_KEYCHAIN_PREFIX", "local.oddot")
LAUNCHD_PREFIX = _identifier("ODDOT_LAUNCHD_PREFIX", "local.oddot")
VAULT_SERVICE = KEYCHAIN_PREFIX + ".connectors.v2"
LEGACY_SERVICE = KEYCHAIN_PREFIX + ".connectors.v1"
FILTER_PORT = 47890 if BUNDLE_ID == DEFAULT_BUNDLE_ID else 47891
APP_STEM = {
    DEFAULT_BUNDLE_ID: "Oddot",
    "local.oddot.desktop.deepseek": "Oddot-DeepSeek",
}.get(BUNDLE_ID, "Oddot-" + BUNDLE_ID)
FEISHU_PROFILE = APP_STEM.lower()


def sync_label(source):
    if not re.fullmatch(r"[a-z][a-z0-9_-]*", source):
        raise ValueError("invalid source")
    return f"{LAUNCHD_PREFIX}.{source}.sync"


def helper_app(name):
    return Path.home() / "Applications" / f"{APP_STEM} {name}.app"


def environment():
    """Only forward these four non-secret settings to a detached reader."""
    return {
        "ODDOT_DATA_HOME": str(data_home()),
        "ODDOT_BUNDLE_ID": BUNDLE_ID,
        "ODDOT_KEYCHAIN_PREFIX": KEYCHAIN_PREFIX,
        "ODDOT_LAUNCHD_PREFIX": LAUNCHD_PREFIX,
    }


def job_settings():
    if (
        BUNDLE_ID == DEFAULT_BUNDLE_ID
        and KEYCHAIN_PREFIX == LAUNCHD_PREFIX == "local.oddot"
        and data_home() == default_home()
    ):
        return {}
    return {"EnvironmentVariables": environment()}
