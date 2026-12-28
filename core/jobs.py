import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, fields
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path

from core import ticketing
from core.complaint import Complaint
from core.ticketing import Ticket


class Status(StrEnum):
    OPEN = "Açık"
    IN_PROGRESS = "İşlemde"
    REVIEW = "Cevap onayda"
    APPROVED = "Gönderime hazır"
    SENDING = "Gönderiliyor"
    SENT = "Cevaplandı"
    CLOSED = "Kapandı"


EDITABLE = (Status.OPEN, Status.IN_PROGRESS)
MAIL, CALL = "153", "Çağrı"


class JobError(Exception):
    pass


@dataclass(frozen=True)
class Job:
    id: int
    source: str
    reference: str
    subject: str
    body: str
    summary: str
    title: str
    topic: str
    unit: str
    type: str
    priority: str
    plate: str
    car_park: str
    note: str
    category: str
    district: str
    due_at: str
    status: str
    resolution: str
    reply: str
    reply_source: str
    created_at: str
    updated_at: str


_SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL DEFAULT '153',
    reference TEXT NOT NULL UNIQUE,
    subject TEXT NOT NULL,
    body TEXT NOT NULL,
    summary TEXT NOT NULL,
    title TEXT NOT NULL,
    topic TEXT NOT NULL,
    unit TEXT NOT NULL,
    type TEXT NOT NULL,
    priority TEXT NOT NULL,
    plate TEXT NOT NULL,
    car_park TEXT NOT NULL,
    note TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT '',
    district TEXT NOT NULL DEFAULT '',
    due_at TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL,
    resolution TEXT NOT NULL DEFAULT '',
    reply TEXT NOT NULL DEFAULT '',
    reply_source TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
)
"""
_ADDED_COLUMNS = {"source": MAIL, "category": "", "district": "", "due_at": ""}
_COLUMNS = ", ".join(f.name for f in fields(Job))


class JobStore:
    def __init__(self, path: Path):
        self._path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute(_SCHEMA)
            existing = {row["name"] for row in db.execute("PRAGMA table_info(jobs)")}
            for name, default in _ADDED_COLUMNS.items():
                if name not in existing:
                    db.execute(
                        f"ALTER TABLE jobs ADD COLUMN {name} TEXT NOT NULL DEFAULT '{default}'"
                    )

    def create(self, complaint: Complaint) -> tuple[Job, bool]:
        ticket = ticketing.build([("", complaint.text)], complaint.category)
        ticket.plate = complaint.plate or ticket.plate
        if complaint.district and not ticket.car_park:
            ticket.title = f"{complaint.district} - {ticket.title}"
        ticket.description = complaint.body
        ticket.note = ticket.note if ticket.unit else (ticket.hold_reason or ticket.note)
        with self._connect() as db:
            created = self._insert(
                db, MAIL, complaint.reference, complaint.subject, ticket,
                category=complaint.category, district=complaint.district, due_at=complaint.due_at,
            )
            row = db.execute(
                f"SELECT {_COLUMNS} FROM jobs WHERE reference = ?", (complaint.reference,)
            ).fetchone()
        return Job(**row), created is not None

    def create_from_call(self, filename: str, ticket: Ticket) -> Job:
        with self._connect() as db:
            job_id = self._insert(db, CALL, uuid.uuid4().hex, filename, ticket)
            db.execute("UPDATE jobs SET reference = ? WHERE id = ?", (f"K-{job_id:03d}", job_id))
        return self.get(job_id)

    def _insert(
        self, db, source: str, reference: str, subject: str, ticket: Ticket, **extra: str
    ) -> int | None:
        now = _now()
        values = {
            "source": source, "reference": reference, "subject": subject,
            "status": Status.OPEN, "created_at": now, "updated_at": now,
            **_ticket_values(ticket), **extra,
        }
        cursor = db.execute(
            f"INSERT INTO jobs ({', '.join(values)}) VALUES ({', '.join('?' * len(values))})"
            " ON CONFLICT(reference) DO NOTHING",
            tuple(values.values()),
        )
        return cursor.lastrowid if cursor.rowcount == 1 else None

    def update(self, job_id: int, ticket: Ticket) -> None:
        self._change(job_id, EDITABLE, **_ticket_values(ticket))

    def edit(self, job_id: int, **values: str) -> None:
        self._change(job_id, EDITABLE, **values)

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
        self._change(job_id, EDITABLE, status=Status.IN_PROGRESS, unit=unit)

    def close(self, job_id: int, resolution: str) -> None:
        self._change(job_id, EDITABLE, status=Status.CLOSED, resolution=resolution)

    def resolve(
        self, job_id: int, resolution: str, reply: str, source: str, approved: bool
    ) -> None:
        self._change(
            job_id, (*EDITABLE, Status.REVIEW),
            status=Status.APPROVED if approved else Status.REVIEW,
            resolution=resolution, reply=reply, reply_source=source,
        )

    def approve(self, job_id: int, reply: str) -> None:
        if not reply.strip():
            raise JobError("Cevap metni boş olamaz.")
        self._change(job_id, (Status.REVIEW,), status=Status.APPROVED, reply=reply.strip())

    def reopen(self, job_id: int) -> None:
        allowed = (Status.REVIEW, Status.APPROVED, Status.CLOSED)
        self._change(job_id, allowed, status=Status.IN_PROGRESS)

    def claim_approved(self) -> list[Job]:
        # SENDING: aynı cevap iki kez gitmesin
        with self._connect() as db:
            rows = db.execute(
                f"UPDATE jobs SET status = ?, updated_at = ? WHERE status = ? RETURNING {_COLUMNS}",
                (Status.SENDING, _now(), Status.APPROVED),
            ).fetchall()
        return [Job(**row) for row in rows]

    def mark_sent(self, job_id: int) -> None:
        self._change(job_id, (Status.SENDING,), status=Status.SENT)

    def requeue(self, job_id: int) -> None:
        self._change(job_id, (Status.SENDING,), status=Status.APPROVED)

    def _change(self, job_id: int, allowed: tuple, **values: str) -> None:
        changes = {**values, "updated_at": _now()}
        assignments = ", ".join(f"{name} = ?" for name in changes)
        marks = ", ".join("?" * len(allowed))
        with self._connect() as db:
            cursor = db.execute(
                f"UPDATE jobs SET {assignments} WHERE id = ? AND status IN ({marks})",
                (*changes.values(), job_id, *allowed),
            )
        if cursor.rowcount == 0:
            job = self.get(job_id)
            raise JobError(f"İş '{job.status}' durumunda, bu işlem yapılamaz.")

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self._path, timeout=10)
        connection.row_factory = sqlite3.Row
        try:
            with connection:
                yield connection
        finally:
            connection.close()


def _ticket_values(ticket: Ticket) -> dict[str, str]:
    return {
        "body": ticket.description, "summary": ticket.summary, "title": ticket.title,
        "topic": ticket.topic, "unit": ticket.unit, "type": ticket.type,
        "priority": ticket.priority, "plate": ticket.plate, "car_park": ticket.car_park,
        "note": ticket.note,
    }


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")
