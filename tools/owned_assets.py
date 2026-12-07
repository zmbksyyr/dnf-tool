"""Single source for "which assets does this rig own".

Every destructive fixture first checks that its target is ours: the Robot UID
range, the isolated Linux database directory, and (on Windows) the instance
directory. Those checks used to be literal values copied into several tools,
so a typo in one copy could turn a guard into a mutation of real player data.

Values come from ``acceptance-profile.json`` at the repository root; the
defaults keep older workspaces working.
"""
import json
from pathlib import Path

PROFILE = Path(__file__).resolve().parents[1] / "acceptance-profile.json"

DEFAULTS = {
    "owned_robot_uid_start": 17000000,
    "owned_robot_uid_end": 17000999,
    "owned_database_root": "/root/dnf-tool/mysql/data",
}


def profile():
    """Profile values with defaults filled in; never raises on a missing file."""
    try:
        data = json.loads(PROFILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return dict(DEFAULTS)
    merged = dict(DEFAULTS)
    for key in DEFAULTS:
        if key in data:
            merged[key] = data[key]
    return merged


def owned_uid_range():
    values = profile()
    return int(values["owned_robot_uid_start"]), int(values["owned_robot_uid_end"])


def is_owned_uid(uid):
    """True for a Robot fixture account, False for anything else (incl. players)."""
    low, high = owned_uid_range()
    try:
        value = int(uid)
    except (TypeError, ValueError):
        return False
    return low <= value <= high


def database_root():
    return str(profile()["owned_database_root"]).replace("\\", "/").rstrip("/")


def normalize_datadir(value):
    return str(value).replace("\\", "/").rstrip("/")


def is_owned_linux_database(datadir):
    """True when the server reports the isolated Linux datadir, not /home/neople."""
    return normalize_datadir(datadir) == database_root()
