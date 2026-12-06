import importlib.util
from pathlib import Path
import shutil
import tempfile
import unittest

from dnf_tool.runner import ROOT


spec = importlib.util.spec_from_file_location("windows_session", ROOT / "tools/windows_session.py")
session = importlib.util.module_from_spec(spec)
spec.loader.exec_module(session)


class FixtureTests(unittest.TestCase):
    def test_preparation_preserves_source_and_config_case_but_excludes_stale_runtime(self):
        location = ROOT.parent.parent / "x/dnf-tool/tests"
        location.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=location) as temporary:
            source, instance = Path(temporary) / "source", Path(temporary) / "instance"
            (source / "robot/conf").mkdir(parents=True)
            config = source / "robot/conf/config.ini"
            config.write_text("[Ports]\nRobotAPI = 1\nWeb = 2\n[Robot]\nDfGameR = old\n[Services]\nRoot = old\n"
                              f"RunScript = {source / 'robot/run.bat'}\n", encoding="utf-8")
            for name in ("home/neople/game/log", "home/neople/game/pid", "robot/state"):
                (source / name).mkdir(parents=True)
            pid = source / "home/neople/game/pid/game.pid"
            pid.write_text("9876")
            shutil.copytree(source, instance, ignore=session.exclude_generated)
            session.prepare_fixture(source, instance)
            for name in ("home/neople/game/log", "home/neople/game/pid", "robot/state"):
                self.assertTrue((instance / name).is_dir())
            self.assertFalse((instance / "home/neople/game/pid/game.pid").exists())
            self.assertEqual(pid.read_text(), "9876")
            self.assertIn("RobotAPI = 1", config.read_text())
            prepared = session.read_ini(instance / "robot/conf/config.ini")
            self.assertEqual(prepared["Ports"]["RobotAPI"], "8111")
            self.assertEqual(Path(prepared["Services"]["RunScript"]), instance / "robot/run.bat")
            self.assertEqual(Path(session.read_ini(config)["Services"]["RunScript"]), source / "robot/run.bat")
            self.assertNotIn("robotapi", prepared["Ports"])

    def test_exclusion_keeps_product_core_files_and_removes_only_elf_core_dumps(self):
        location = ROOT.parent.parent / "x/dnf-tool/tests"
        location.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=location) as temporary:
            root = Path(temporary)
            (root / "core.lua").write_text("return {}")
            (root / "core.so").write_bytes(b"\x7fELF" + b"\0" * 12 + b"\x03\0")
            (root / "core.1234").write_bytes(b"\x7fELF" + b"\0" * 12 + b"\x04\0")
            excluded = session.exclude_generated(root, ["core.lua", "core.so", "core.1234"])
            self.assertEqual(excluded, ["core.1234"])


if __name__ == "__main__":
    unittest.main()
