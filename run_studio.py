"""PyInstaller entry point for HoMM3Studio4Majesty."""

import sys

from homm3studio4majesty.__main__ import main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
