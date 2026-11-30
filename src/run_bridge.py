"""PyInstaller entry script for SP616E Bridge."""

from __future__ import annotations

import sys

from sp616e_bridge.main import main

if __name__ == "__main__":
    sys.exit(main())
