"""PyInstaller entry point for the standalone HoMM3QuestInstaller.exe."""

import sys

from homm3studio4majesty.ui.installer_wizard import run_installer_gui

if __name__ == "__main__":
    initial = sys.argv[1] if len(sys.argv) > 1 else None
    raise SystemExit(run_installer_gui(initial_project=initial))
