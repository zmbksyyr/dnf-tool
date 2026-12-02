"""Observe the actual GM UI while sharing the currently running game stack."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

from runtime_context import windows_session


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--package", type=Path)
    parser.add_argument("--owned-windows-session", action="store_true")
    parser.add_argument("--observation-dir", required=True, type=Path)
    args = parser.parse_args()
    runtime = windows_session(args.workspace) if args.owned_windows_session else None
    package = Path(runtime["package"]) if runtime else args.package
    if not package:
        parser.error("--package or --owned-windows-session is required")
    directory = args.observation_dir.resolve()
    directory.mkdir(parents=True, exist_ok=True)
    build = args.workspace / "x/dnf-tool/sessions/gm"
    build.mkdir(parents=True, exist_ok=True)
    shutil.copy2(package / "resources/DNF_GM.exe", build / "DNF_GM.exe")
    os.environ["DNF_GM_BUILD"] = str(build)
    sys.path.insert(0, str(args.workspace / "src/dnf-gm/tools"))
    from regress import core
    facts = {"started_at": datetime.now(timezone.utc).isoformat(), "checks": {}, "pages": []}
    if runtime:
        facts["runtime"] = runtime
    process = None
    try:
        process, window = core.boot(connect=True, wait=0)
        deadline = time.monotonic() + 20
        count = 0
        while time.monotonic() < deadline:
            count = core.rows(core.u.GetDlgItem(window, 113))
            if count > 0:
                break
            time.sleep(0.1)
        facts["character_rows"] = count
        facts["checks"]["connected_and_loaded_characters"] = count > 0
        for index, name in enumerate(core.PAGES):
            core.switch(window, index)
            visible = []

            def visit(child, unused):
                if core.cls_of(child) == "DnfPage" and core.u.IsWindowVisible(child):
                    visible.append(int(child))
                return True

            import ctypes
            core.u.EnumChildWindows(window, ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)(visit), 0)
            facts["pages"].append({"index": index, "name": name, "visible_pages": len(visible)})
        facts["checks"]["all_existing_pages_visible"] = all(p["visible_pages"] == 1 for p in facts["pages"])
        # Real optional screenshot from the already running UI; no dependency on it for every case.
        try:
            core.grab(window, str(directory / "gm-log-page.png"))
            facts["screenshot"] = "gm-log-page.png"
        except (OSError, RuntimeError) as error:
            facts["screenshot_error"] = str(error)
        facts["checks"]["process_alive"] = process.poll() is None
        facts["passed"] = all(facts["checks"].values())
    finally:
        if process and process.poll() is None:
            core.u.PostMessageW(window, core.WM_CLOSE, 0, 0)
            process.wait(timeout=15)
        facts["finished_at"] = datetime.now(timezone.utc).isoformat()
        (directory / "gm-result.json").write_text(json.dumps(facts, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(facts, ensure_ascii=False, indent=2))
    return 0 if facts.get("passed") else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
