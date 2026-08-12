#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CLI entrypoint mirroring the original script name."""

import sys
from pathlib import Path

# Ensure the package root is importable when executed as a loose script.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dom_processor.cli import main

if __name__ == "__main__":
    main()
