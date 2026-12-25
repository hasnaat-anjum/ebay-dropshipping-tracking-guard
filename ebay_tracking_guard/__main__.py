"""Allow ``python3 -m ebay_tracking_guard ...``."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
