import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, fields
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path

from core import ticketing
from core.complaint import Complaint


class Status(StrEnum):
    OPEN = "Açık"
    IN_PROGRESS = "İşlemde"
    REVIEW = "Cevap onayda"
    APPROVED = "Gönderime hazır"
    SENDING = "Gönderiliyor"
    SENT = "Cevaplandı"


class JobError(Exception):
    pass


@dataclass(frozen=True)
class Job:
    id: int
    reference: str
    subject: str
    body: str
    complaint: str
    summary: str
    title: str
    topic: str
    unit: str
    type: str
    priority: str
    plate: str
    car_park: str
    note: str
    status: str
    resolution: str
    reply: str
    reply_source: str
    created_at: str
    updated_at: str


_SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    reference TEXT NOT NULL UNIQUE,
    subject TEXT NOT NULL,
    body TEXT NOT NULL,
    complaint TEXT NOT NULL,
    summary TEXT NOT NULL,
    title TEXT NOT NULL,
    topic TEXT NOT NULL,
    unit TEXT NOT NULL,
    type TEXT NOT NULL,
    priority TEXT NOT NULL,
    plate TEXT NOT NULL,
    car_park TEXT NOT NULL,
    note TEXT NOT NULL,
    status TEXT NOT NULL,
    resolution TEXT NOT NULL DEFAULT '',
    reply TEXT NOT NULL DEFAULT '',
    reply_source TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
)
"""
_COLUMNS = ", ".join(f.name for f in fields(Job))


class JobStore:
    def __init__(self, path: Path):
        self._path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute(_SCHEMA)

    def create(self, complaint: Complaint) -> tuple[Job, bool]:
        """Aynı başvuru numarası ikinci kez gelirse mevcut iş döner."""
        ticket = ticketing.build([("", complaint.text)])
        note = ticket.note if ticket.unit else (ticket.hold_reason or ticket.note)
        now = _now()
        with self._connect() as db:
            cursor = db.execute(
                "INSERT INTO jobs (reference, subject, body, complaint, summary, title, topic,"
                " unit, type, priority, plate, car_park, note, status, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT(reference) DO NOTHING",
                (complaint.reference, complaint.subject, complaint.body, complaint.text,
                 ticket.summary, ticket.title, ticket.topic, ticket.unit, ticket.type,
                 ticket.priority, ticket.plate, ticket.car_park, note, Status.OPEN, now, now),
            )
            created = cursor.rowcount == 1
            row = db.execute(
                f"SELECT {_COLUMNS} FROM jobs WHERE reference = ?", (complaint.reference,)
            ).fetchone()
        return Job(**row), created

    def get(self, job_id: int) -> Job:
        with self._connect() as db:
            row = db.execute(f"SELECT {_COLUMNS} FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if row is None:
            raise JobError(f"{job_id} numaralı iş bulunamadı.")
        return Job(**row)

    def all(self) -> list[Job]:
        with self._connect() as db:
            rows = db.execute(f"SELECT {_COLUMNS} FROM jobs ORDER BY id DESC").fetchall()
        return [Job(**row) for row in rows]

    def assign(self, job_id: int, unit: str) -> None:
        self._transition(job_id, (Status.OPEN, Status.IN_PROGRESS), Status.IN_PROGRESS, unit=unit)

    def resolve(
        self, job_id: int, resolution: str, reply: str, source: str, approved: bool
    ) -> None:
        self._transition(
            job_id, (Status.OPEN, Status.IN_PROGRESS, Status.REVIEW),
            Status.APPROVED if approved else Status.REVIEW,
            resolution=resolution, reply=reply, reply_source=source,
        )

    def approve(self, job_id: int, reply: str) -> None:
        if not reply.strip():
            raise JobError("Cevap metni boş olamaz.")
        self._transition(job_id, (Status.REVIEW,), Status.APPROVED, reply=reply.strip())

    def reopen(self, job_id: int) -> None:
        self._transition(job_id, (Status.REVIEW, Status.APPROVED), Status.IN_PROGRESS)

    def claim_approved(self) -> list[Job]:
        """Onaylı cevapları tek seferde devralır; aynı cevap iki kez gönderilmez."""
        with self._connect() as db:
            rows = db.execute(
                f"UPDATE jobs SET status = ?, updated_at = ? WHERE status = ? RETURNING {_COLUMNS}",
                (Status.SENDING, _now(), Status.APPROVED),
            ).fetchall()
        return [Job(**row) for row in rows]

    def mark_sent(self, job_id: int) -> None:
        self._transition(job_id, (Status.SENDING,), Status.SENT)

    def requeue(self, job_id: int) -> None:
        self._transition(job_id, (Status.SENDING,), Status.APPROVED)

    def _transition(self, job_id: int, allowed: tuple, target: Status, **values: str) -> None:
        changes = {**values, "status": target, "updated_at": _now()}
        assignments = ", ".join(f"{name} = ?" for name in changes)
        marks = ", ".join("?" * len(allowed))
        with self._connect() as db:
            cursor = db.execute(
                f"UPDATE jobs SET {assignments} WHERE id = ? AND status IN ({marks})",
                (*changes.values(), job_id, *allowed),
            )
        if cursor.rowcount == 0:
            job = self.get(job_id)
            raise JobError(f"İş “{job.status}” durumunda, bu işlem yapılamaz.")

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self._path, timeout=10)
        connection.row_factory = sqlite3.Row
        try:
            with connection:
                yield connection
        finally:
            connection.close()


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")
