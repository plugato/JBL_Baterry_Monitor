#!/usr/bin/env python3
"""Entry point kept for install.sh / systemd. Logic lives in the jbl_quantum910 package."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from jbl_quantum910.tray.app import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
