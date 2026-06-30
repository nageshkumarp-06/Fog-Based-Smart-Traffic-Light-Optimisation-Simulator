"""
check_environment.py
====================
Validate local runtime requirements before launching the dashboard.
"""

from __future__ import annotations

import importlib
import os
import shutil
import sys
from pathlib import Path


BASE_DIR = Path(__file__).parent

REQUIRED_MODULES = [
    "flask",
    "pandas",
    "numpy",
    "matplotlib",
    "seaborn",
    "sklearn",
    "joblib",
    "dotenv",
]


def detect_sumo_home() -> str | None:
    candidates = []
    env_home = os.environ.get("SUMO_HOME")
    if env_home:
        candidates.append(env_home)

    for exe_name in ("sumo", "sumo-gui"):
        exe = shutil.which(exe_name)
        if exe:
            candidates.append(str(Path(exe).resolve().parent.parent))

    if sys.platform.startswith("win"):
        candidates.extend([
            r"C:\Program Files (x86)\sumo",
            r"C:\Program Files\sumo",
        ])

    for candidate in candidates:
        if candidate and Path(candidate, "tools").exists():
            return candidate
    return None


def main() -> int:
    print("=" * 60)
    print("Project Environment Check")
    print("=" * 60)
    print(f"Workspace: {BASE_DIR}")
    print(f"Python:    {sys.executable}")

    sumo_home = detect_sumo_home()
    if sumo_home:
        print(f"[OK] SUMO detected: {sumo_home}")
        print(f"[OK] SUMO GUI found: {Path(sumo_home) / 'bin' / ('sumo-gui.exe' if sys.platform.startswith('win') else 'sumo-gui')}")
    else:
        print("[WARN] SUMO not detected. GUI simulation will not open.")

    missing = []
    for module_name in REQUIRED_MODULES:
        try:
            importlib.import_module(module_name)
            print(f"[OK] Python module available: {module_name}")
        except Exception:
            missing.append(module_name)
            print(f"[WARN] Missing Python module: {module_name}")

    if missing:
        print("\nMissing packages were detected.")
        print("Install requirements in your active environment, then start the project again.")
        print("Expected install command:")
        print("  python -m pip install -r requirements.txt")
        return 1

    print("\nEnvironment looks ready.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
