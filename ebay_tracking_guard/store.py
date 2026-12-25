"""Atomic JSON persistence with a ``.bak`` backup and an import history.

Writes go to a temporary file in the same directory, are flushed to disk,
then ``os.replace`` swaps them in atomically - a crash mid-write can never
leave a half-written store.  The previous good file is copied to
``<store>.bak`` first, and loading falls back to that backup if the main
file is ever corrupt.
"""

from __future__ import annotations

import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path

from .importer import order_key, tracking_key

STORE_VERSION = 1


def empty_store() -> dict:
    return {"version": STORE_VERSION, "orders": [], "tracking": [], "history": []}


class Store:
    """A small JSON document store for orders, tracking rows and history."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.data: dict = empty_store()
        self.recovered_from_backup = False

    # -- loading -------------------------------------------------------------
    def load(self) -> dict:
        if not self.path.exists():
            self.data = empty_store()
            return self.data
        try:
            self.data = self._read(self.path)
        except (json.JSONDecodeError, OSError, ValueError):
            backup = self.backup_path
            if backup.exists():
                self.data = self._read(backup)
                self.recovered_from_backup = True
            else:
                raise
        # Tolerate older/partial files by filling missing sections.
        for key, default in empty_store().items():
            self.data.setdefault(key, default)
        return self.data

    @staticmethod
    def _read(path: Path) -> dict:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        if not isinstance(data, dict):
            raise ValueError(f"Store file {path} does not contain a JSON object.")
        return data

    @property
    def backup_path(self) -> Path:
        return self.path.with_suffix(self.path.suffix + ".bak")

    # -- saving ---------------------------------------------------------------
    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists():
            shutil.copyfile(self.path, self.backup_path)
        tmp_path = self.path.with_suffix(self.path.suffix + ".tmp")
        with open(tmp_path, "w", encoding="utf-8") as handle:
            json.dump(self.data, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, self.path)  # atomic on POSIX and Windows

    # -- history ----------------------------------------------------------------
    def record_history(self, action: str, details: dict | None = None) -> None:
        self.data.setdefault("history", []).append({
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "action": action,
            "details": details or {},
        })

    # -- imports with dedup -------------------------------------------------------
    def add_orders(self, orders: list[dict]) -> dict:
        """Add orders, skipping exact re-imports. Returns added/duplicates."""
        existing = {order_key(o) for o in self.data["orders"]}
        added = duplicates = 0
        for order in orders:
            key = order_key(order)
            if key in existing:
                duplicates += 1
                continue
            existing.add(key)
            self.data["orders"].append(order)
            added += 1
        return {"added": added, "duplicates": duplicates}

    def add_tracking(self, tracking: list[dict]) -> dict:
        """Add tracking rows, skipping exact re-imports."""
        existing = {tracking_key(t) for t in self.data["tracking"]}
        added = duplicates = 0
        for entry in tracking:
            key = tracking_key(entry)
            if key in existing:
                duplicates += 1
                continue
            existing.add(key)
            self.data["tracking"].append(entry)
            added += 1
        return {"added": added, "duplicates": duplicates}
