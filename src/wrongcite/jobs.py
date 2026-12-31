"""A small queue on SQLite. One paper is checked at a time.

Jobs that were running when the server stopped go back in the queue when it
starts, and the graph continues them from the last finished task.
"""
from __future__ import annotations

import hashlib
import json
import logging
import secrets
import sqlite3
import threading
import time
import uuid
from pathlib import Path

from . import config, graph
from .judge import Judge, ModelDown
from .lookup import Finder
from .pdf import UnreadablePaper

log = logging.getLogger(__name__)

_TABLES = """
CREATE TABLE IF NOT EXISTS jobs (
  id TEXT PRIMARY KEY, name TEXT, state TEXT, error TEXT, report TEXT, created REAL);
CREATE TABLE IF NOT EXISTS steps (
  job TEXT, kind TEXT, key TEXT, PRIMARY KEY (job, kind, key));
CREATE TABLE IF NOT EXISTS visits (visitor TEXT, at REAL);
CREATE TABLE IF NOT EXISTS salt (value TEXT);
"""


class QueueFull(Exception):
    pass


class LimitReached(Exception):
    """The message is safe to show to a user."""


class Jobs:
    def __init__(self, folder: Path, finder: Finder | None = None, judge: Judge | None = None):
        self.folder = folder
        (folder / "uploads").mkdir(parents=True, exist_ok=True)
        self.finder = finder or Finder(cache_dir=folder / "lookups")
        self.judge = judge or Judge()
        self.lock = threading.Lock()
        self.wake = threading.Event()
        self.stopping = False
        self.db = sqlite3.connect(folder / "jobs.db", check_same_thread=False)
        self.db.executescript(_TABLES)
        self._write("UPDATE jobs SET state = 'queued' WHERE state = 'running'")
        self._write("INSERT INTO salt SELECT ? WHERE NOT EXISTS (SELECT 1 FROM salt)", (secrets.token_hex(16),))
        self.salt = self._read("SELECT value FROM salt")[0][0]

    def _write(self, sql: str, args=()):
        with self.lock, self.db:
            self.db.execute(sql, args)

    def _read(self, sql: str, args=()):
        with self.lock:
            return self.db.execute(sql, args).fetchall()

    def upload_path(self, job: str) -> Path:
        return self.folder / "uploads" / f"{job}.pdf"

    def has_room(self) -> bool:
        waiting = "SELECT COUNT(*) FROM jobs WHERE state IN ('queued', 'running')"
        return self._read(waiting)[0][0] < config.MAX_QUEUE

    def _count_visit(self, visitor: str):
        """Records an upload, or refuses it. Addresses are only kept hashed, for a day."""
        visitor = hashlib.sha256((self.salt + visitor).encode()).hexdigest()
        with self.lock, self.db:
            self.db.execute("DELETE FROM visits WHERE at < ?", (time.time() - 86400,))
            count = lambda sql, *args: self.db.execute("SELECT COUNT(*) FROM visits" + sql, args).fetchone()[0]
            if 0 < config.MAX_PER_VISITOR <= count(" WHERE visitor = ?", visitor):
                raise LimitReached(
                    f"You can check {config.MAX_PER_VISITOR} papers a day. Please come back tomorrow.")
            if 0 < config.MAX_PER_DAY <= count(""):
                raise LimitReached("The site has reached its limit for today. Please come back tomorrow.")
            self.db.execute("INSERT INTO visits VALUES (?, ?)", (visitor, time.time()))

    def add(self, name: str, pdf: bytes, visitor: str = "") -> str:
        if not self.has_room():
            raise QueueFull
        self._count_visit(visitor)
        job = uuid.uuid4().hex
        self.upload_path(job).write_bytes(pdf)
        self._write("INSERT INTO jobs VALUES (?, ?, 'queued', NULL, NULL, ?)",
                    (job, name[:120], time.time()))
        self.wake.set()
        return job

    def retry(self, job: str) -> bool:
        with self.lock, self.db:
            changed = self.db.execute(
                "UPDATE jobs SET state = 'queued', error = NULL WHERE id = ? AND state = 'stopped'", (job,)
            ).rowcount
        self.wake.set()
        return bool(changed)

    def get(self, job: str) -> dict | None:
        rows = self._read("SELECT name, state, error, report, created FROM jobs WHERE id = ?", (job,))
        if not rows:
            return None
        name, state, error, report, created = rows[0]
        steps = {}
        for kind, key in self._read("SELECT kind, key FROM steps WHERE job = ?", (job,)):
            steps.setdefault(kind, []).append(key)
        total = lambda kind: int(steps[kind][0]) if kind in steps else None
        ahead = self._read(
            "SELECT COUNT(*) FROM jobs WHERE state IN ('queued', 'running') AND created < ?", (created,)
        )[0][0]
        return {
            "name": name, "state": state, "error": error, "ahead": ahead,
            "report": json.loads(report) if report else None,
            "progress": {
                "citations": total("citations"),
                "references": total("references"), "looked_up": len(steps.get("looked_up", [])),
                "to_judge": total("to_judge"), "judged": len(steps.get("judged", [])),
            },
        }

    def run_next(self) -> bool:
        rows = self._read("SELECT id FROM jobs WHERE state = 'queued' ORDER BY created LIMIT 1")
        if not rows:
            return False
        job = rows[0][0]
        self._write("UPDATE jobs SET state = 'running' WHERE id = ?", (job,))

        def on_step(kind: str, key: str):
            self._write("INSERT OR IGNORE INTO steps VALUES (?, ?, ?)", (job, kind, key))

        state, error, report = "done", None, None
        try:
            built = graph.build(self.finder, self.judge, on_step)
            with graph.checkpoints(self.folder / "checkpoints.db") as saver:
                report = graph.run(built, saver, job, str(self.upload_path(job)))
                saver.delete_thread(job)
        except UnreadablePaper as e:
            state, error = "failed", str(e)
        except ModelDown as e:  # finished work is kept, so this can be continued
            state, error = "stopped", str(e)
        except Exception:
            log.exception("job %s failed", job)
            state, error = "failed", "Something went wrong while checking this paper."
        self._write("UPDATE jobs SET state = ?, error = ?, report = ? WHERE id = ?",
                    (state, error, json.dumps(report) if report else None, job))
        if state != "stopped":
            self.upload_path(job).unlink(missing_ok=True)
        return True

    def purge(self):
        """Deletes jobs, their uploads and their checkpoints after KEEP_HOURS."""
        cutoff = time.time() - config.KEEP_HOURS * 3600
        old = self._read("SELECT id FROM jobs WHERE created < ? AND state != 'running'", (cutoff,))
        for (job,) in old:
            self.upload_path(job).unlink(missing_ok=True)
            with graph.checkpoints(self.folder / "checkpoints.db") as saver:
                saver.delete_thread(job)
            self._write("DELETE FROM steps WHERE job = ?", (job,))
            self._write("DELETE FROM jobs WHERE id = ?", (job,))

    def work(self):
        while not self.stopping:
            try:
                self.purge()
                if self.run_next():
                    continue
            except Exception:
                log.exception("worker error")
            self.wake.wait(timeout=60)
            self.wake.clear()
