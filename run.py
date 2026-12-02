"""Run without installing dependencies or creating bytecode in the source tree."""
import sys

sys.dont_write_bytecode = True
sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")

from dnf_tool.runner import main

if __name__ == "__main__":
    raise SystemExit(main())
