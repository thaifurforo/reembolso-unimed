from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path


@dataclass
class SubmissionRecord:
    id: int
    beneficiary_key: str
    invoice_numbers: list[str]
    session_dates: list[str]
    total_cents: int
    protocol: str
    created_at: str
    resubmit: bool


class HistoryStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS submissions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    beneficiary_key TEXT NOT NULL,
                    invoice_numbers TEXT NOT NULL,
                    session_dates TEXT NOT NULL,
                    total_cents INTEGER NOT NULL,
                    protocol TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    resubmit INTEGER NOT NULL DEFAULT 0
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS invoice_index (
                    invoice_number TEXT NOT NULL,
                    beneficiary_key TEXT NOT NULL,
                    submission_id INTEGER NOT NULL,
                    PRIMARY KEY (invoice_number, beneficiary_key),
                    FOREIGN KEY (submission_id) REFERENCES submissions(id)
                )
                """
            )

    def has_invoice(self, invoice_number: str, beneficiary_key: str) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT 1 FROM invoice_index
                WHERE invoice_number = ? AND beneficiary_key = ?
                """,
                (invoice_number, beneficiary_key),
            ).fetchone()
            return row is not None

    def record_submission(
        self,
        *,
        beneficiary_key: str,
        invoice_numbers: list[str],
        session_dates: list[str],
        total_cents: int,
        protocol: str,
        resubmit: bool = False,
    ) -> int:
        created_at = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO submissions (
                    beneficiary_key, invoice_numbers, session_dates,
                    total_cents, protocol, created_at, resubmit
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    beneficiary_key,
                    json.dumps(invoice_numbers),
                    json.dumps(session_dates),
                    total_cents,
                    protocol,
                    created_at,
                    1 if resubmit else 0,
                ),
            )
            submission_id = int(cur.lastrowid)
            for number in invoice_numbers:
                conn.execute(
                    """
                    INSERT INTO invoice_index (invoice_number, beneficiary_key, submission_id)
                    VALUES (?, ?, ?)
                    ON CONFLICT(invoice_number, beneficiary_key) DO UPDATE SET
                        submission_id = excluded.submission_id
                    """,
                    (number, beneficiary_key, submission_id),
                )
            return submission_id

    def list_recent(self, limit: int = 20) -> list[SubmissionRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM submissions
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [
            SubmissionRecord(
                id=row["id"],
                beneficiary_key=row["beneficiary_key"],
                invoice_numbers=json.loads(row["invoice_numbers"]),
                session_dates=json.loads(row["session_dates"]),
                total_cents=row["total_cents"],
                protocol=row["protocol"],
                created_at=row["created_at"],
                resubmit=bool(row["resubmit"]),
            )
            for row in rows
        ]
