"""Copies the site's data to slower permanent storage and back.

Hosts like Modal give a container a fast local disk that disappears with it,
plus a network volume that a live SQLite file shouldn't sit on. So the site
works on the local disk, and a consistent copy goes to the volume every few
seconds. A container that dies loses at most the last few seconds of work.
"""
from __future__ import annotations

import logging
import shutil
import sqlite3
import tempfile
import threading
from pathlib import Path
from typing import Callable

log = logging.getLogger(__name__)


class Backup:
    def __init__(self, local: Path, remote: Path, commit: Callable[[], None] = lambda: None, every: float = 5):
        self.local, self.remote, self.commit, self.every = Path(local), Path(remote), commit, every
        self.lock = threading.Lock()
        self.done = threading.Event()
        self.saved: list | None = None

    def restore(self):
        for folder in ("uploads", "lookups"):
            (self.local / folder).mkdir(parents=True, exist_ok=True)
            if (self.remote / folder).is_dir():
                shutil.copytree(self.remote / folder, self.local / folder, dirs_exist_ok=True)
        for name in ("jobs.db", "checkpoints.db"):
            if (self.remote / name).exists():
                shutil.copy(self.remote / name, self.local / name)

    def _state(self) -> list:
        """Changes whenever there is something new to save."""
        files = [f for f in self.local.rglob("*") if f.is_file() and not f.name.endswith("-shm")]
        found = []
        for f in files:
            try:
                info = f.stat()
            except FileNotFoundError:
                continue
            found.append((str(f), info.st_mtime_ns, info.st_size))
        return sorted(found)

    def save(self):
        with self.lock:
            state = self._state()
            if state == self.saved:
                return
            # The order matters. A job in the copy must have its PDF, and a job
            # the copy says is still running must have its finished work.
            self._copy_new("uploads")
            for name in ("checkpoints.db", "jobs.db"):
                self._copy_db(name)
            for folder in ("uploads", "lookups"):
                self._copy_new(folder)
            for old in (self.remote / "uploads").glob("*"):
                if not (self.local / "uploads" / old.name).exists():
                    old.unlink(missing_ok=True)
            self.commit()
            self.saved = state

    def _copy_db(self, name: str):
        if not (self.local / name).exists():
            return
        with tempfile.TemporaryDirectory() as folder:
            copy = Path(folder) / name
            source, target = sqlite3.connect(self.local / name, timeout=30), sqlite3.connect(copy)
            try:
                source.backup(target)
                target.execute("PRAGMA journal_mode=DELETE")
            finally:
                target.close()
                source.close()
            shutil.copy(copy, self.remote / f"{name}.tmp")
        (self.remote / f"{name}.tmp").replace(self.remote / name)

    def _copy_new(self, folder: str):
        (self.remote / folder).mkdir(parents=True, exist_ok=True)
        for f in (self.local / folder).glob("*"):
            if f.suffix == ".tmp" or (self.remote / folder / f.name).exists():
                continue
            temp = self.remote / folder / f"{f.name}.tmp"
            try:
                shutil.copy(f, temp)
            except FileNotFoundError:  # deleted since it was listed
                continue
            temp.replace(self.remote / folder / f.name)

    def work(self):
        while not self.done.wait(self.every):
            try:
                self.save()
            except Exception:
                log.exception("backup failed, will try again")

    def finish(self):
        self.done.set()
        self.save()
