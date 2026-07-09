from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal


from app.paths import BASE_DIR, database_path


DATABASE_PATH = database_path()
DEFAULT_RETENTION_HOURS = 24
TaskStatus = Literal["pending", "processing", "success", "failed"]


@dataclass
class StoredFileRecord:
    id: str
    original_name: str
    source_format: str
    path: str
    created_at: str
    expires_at: str


@dataclass
class ConversionTaskRecord:
    id: str
    file_id: str
    target_format: str
    status: TaskStatus
    output_name: str | None
    output_path: str | None
    error: str | None
    created_at: str
    updated_at: str


def utc_now() -> datetime:
    return datetime.now(UTC)


def isoformat(value: datetime) -> str:
    return value.astimezone(UTC).isoformat(timespec="seconds")


def parse_datetime(value: str) -> datetime:
    return datetime.fromisoformat(value)


def default_expires_at(now: datetime | None = None) -> str:
    base = now or utc_now()
    return isoformat(base + timedelta(hours=DEFAULT_RETENTION_HOURS))


def connect() -> sqlite3.Connection:
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DATABASE_PATH, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def init_db() -> None:
    with connect() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS stored_files (
                id TEXT PRIMARY KEY,
                original_name TEXT NOT NULL,
                source_format TEXT NOT NULL,
                path TEXT NOT NULL,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS conversion_tasks (
                id TEXT PRIMARY KEY,
                file_id TEXT NOT NULL,
                target_format TEXT NOT NULL,
                status TEXT NOT NULL,
                output_name TEXT,
                output_path TEXT,
                error TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (file_id) REFERENCES stored_files(id)
            );

            CREATE INDEX IF NOT EXISTS idx_stored_files_expires_at
                ON stored_files(expires_at);

            CREATE INDEX IF NOT EXISTS idx_conversion_tasks_file_id
                ON conversion_tasks(file_id);
            """
        )


def row_to_file(row: sqlite3.Row | None) -> StoredFileRecord | None:
    if row is None:
        return None
    return StoredFileRecord(**dict(row))


def row_to_task(row: sqlite3.Row | None) -> ConversionTaskRecord | None:
    if row is None:
        return None
    data = dict(row)
    return ConversionTaskRecord(**data)


def create_stored_file(record: StoredFileRecord) -> None:
    with connect() as connection:
        connection.execute(
            """
            INSERT INTO stored_files (id, original_name, source_format, path, created_at, expires_at)
            VALUES (:id, :original_name, :source_format, :path, :created_at, :expires_at)
            """,
            record.__dict__,
        )


def get_stored_file(file_id: str) -> StoredFileRecord | None:
    with connect() as connection:
        row = connection.execute(
            "SELECT * FROM stored_files WHERE id = ?",
            (file_id,),
        ).fetchone()
    return row_to_file(row)


def create_conversion_task(record: ConversionTaskRecord) -> None:
    with connect() as connection:
        connection.execute(
            """
            INSERT INTO conversion_tasks (
                id, file_id, target_format, status, output_name, output_path, error, created_at, updated_at
            )
            VALUES (
                :id, :file_id, :target_format, :status, :output_name, :output_path, :error,
                :created_at, :updated_at
            )
            """,
            record.__dict__,
        )


def get_conversion_task(task_id: str) -> ConversionTaskRecord | None:
    with connect() as connection:
        row = connection.execute(
            "SELECT * FROM conversion_tasks WHERE id = ?",
            (task_id,),
        ).fetchone()
    return row_to_task(row)


def update_conversion_task(task_id: str, **fields: Any) -> ConversionTaskRecord | None:
    allowed = {"status", "output_name", "output_path", "error", "updated_at"}
    unknown = set(fields) - allowed
    if unknown:
        raise ValueError(f"Unsupported task fields: {', '.join(sorted(unknown))}")

    fields.setdefault("updated_at", isoformat(utc_now()))
    assignments = ", ".join(f"{name} = :{name}" for name in fields)
    payload = {**fields, "id": task_id}

    with connect() as connection:
        connection.execute(
            f"UPDATE conversion_tasks SET {assignments} WHERE id = :id",
            payload,
        )
        row = connection.execute(
            "SELECT * FROM conversion_tasks WHERE id = ?",
            (task_id,),
        ).fetchone()

    return row_to_task(row)


def list_expired_files(now: datetime | None = None) -> list[StoredFileRecord]:
    cutoff = isoformat(now or utc_now())
    with connect() as connection:
        rows = connection.execute(
            "SELECT * FROM stored_files WHERE expires_at <= ?",
            (cutoff,),
        ).fetchall()
    return [record for row in rows if (record := row_to_file(row)) is not None]


def list_tasks_for_file(file_id: str) -> list[ConversionTaskRecord]:
    with connect() as connection:
        rows = connection.execute(
            "SELECT * FROM conversion_tasks WHERE file_id = ?",
            (file_id,),
        ).fetchall()
    return [record for row in rows if (record := row_to_task(row)) is not None]


def delete_file_record(file_id: str) -> None:
    with connect() as connection:
        connection.execute("DELETE FROM conversion_tasks WHERE file_id = ?", (file_id,))
        connection.execute("DELETE FROM stored_files WHERE id = ?", (file_id,))


def reset_db() -> None:
    init_db()
    with connect() as connection:
        connection.execute("DELETE FROM conversion_tasks")
        connection.execute("DELETE FROM stored_files")
