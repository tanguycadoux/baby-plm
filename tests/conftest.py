"""Shared test configuration."""

import os

# Run Qt without a display (CI, headless containers).
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
