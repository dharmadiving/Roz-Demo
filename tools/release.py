"""Run release checks with the existing two-platform workflow."""
from pathlib import Path
import subprocess
import sys

root = Path(__file__).resolve().parents[1]
subprocess.run([sys.executable, "-I", "-B", "tools/verify.py"], cwd=root, check=True)
subprocess.run(["node", "tools/checks.cjs"], cwd=root, check=True)
subprocess.run([sys.executable, "-ES", "tools/release.py", "--test"], cwd=root / "demo", check=True)
