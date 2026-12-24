"""Côté client : état des jobs dans SQLite. Un message reçu deux fois ou en retard ne change pas le résultat."""

import sqlite3
import time

from .model import FINISHED, JobEvent

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    event_id TEXT PRIMARY KEY, cluster TEXT, job_id INTEGER, restart INTEGER, state TEXT, ts REAL,
    received REAL, exit_code INTEGER, signal INTEGER, reason TEXT, source TEXT, deliveries INTEGER DEFAULT 1);
"""


class Store:
    def __init__(self, path: str):
        self.db = sqlite3.connect(path, timeout=10)
        self.db.executescript(SCHEMA)

    def add(self, e: JobEvent) -> None:
        with self.db:
            self.db.execute(
                "INSERT INTO events VALUES (?,?,?,?,?,?,?,?,?,?,?,1) "
                "ON CONFLICT(event_id) DO UPDATE SET deliveries = deliveries + 1",
                (e.event_id, e.cluster, e.job_id, e.restart, e.state, e.ts, time.time(), e.exit_code, e.signal,
                 e.reason, e.source))

    def job(self, cluster: str, job_id: int) -> dict | None:
        """Dernière tentative connue ; à tentative égale, FINISHED l'emporte même s'il arrive en premier."""
        row = self.db.execute(
            "SELECT state, restart, exit_code, signal, reason FROM events WHERE cluster=? AND job_id=? "
            "ORDER BY restart DESC, state = ? DESC LIMIT 1", (cluster, job_id, FINISHED)).fetchone()
        return dict(zip(("state", "restart", "exit_code", "signal", "reason"), row)) if row else None
