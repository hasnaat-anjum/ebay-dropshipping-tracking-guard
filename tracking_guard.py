#!/usr/bin/env python3
"""Entry point: ``python3 tracking_guard.py <command> ...``.

Run ``python3 tracking_guard.py --help`` for all subcommands, or
``python3 tracking_guard.py demo`` to see the tool work on bundled data.
"""

from ebay_tracking_guard.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
