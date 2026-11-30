"""Module entry point enabling `python -m sp616e_bridge`."""

from __future__ import annotations

import sys

from .main import main

if __name__ == "__main__":
    sys.exit(main())
