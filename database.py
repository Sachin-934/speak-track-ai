"""SpeakTrack AI — Delta table initialization and database operations.

Job metadata is persisted in a Unity Catalog managed Delta table using the
Databricks SQL connector. Authentication uses the Databricks Apps runtime
identity supplied via the environment (never a hard-coded token).

All user-facing failures raise DatabaseError with a safe, presentable
message; diagnostic details go to the app logs only.
"""

from __future__ import annotations

import logging
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta
from typing import Any, Optional

from databricks import sql
from databricks.sdk.core import Config as SdkConfig

import config

logger = logging.getLogger("speaktrack.database")


class DatabaseError(RuntimeError):
    """A user-presentable database failure."""


_TABLE_READY = False

_COLUMN_ORDER = (
    "video_id",
    "employee_id",
    "employee_name",
    "session_title",
    "practice_category",
    "original_filename",
    "file_size_bytes",
    "content_sha256",
    "upload_timestamp_utc",
    "storage_path",
    "processing_status",
    "retry_count",
    "error_message",
    "submitted_by",
    "last_updated_utc",
)

_CREATE_TABLE_SQL = f"""
CREATE TABLE IF NOT EXISTS {config.TABLE_FQN} (
    video_id             STRING    NOT NULL COMMENT 'Unique ID, e.g. ST-2026-<uuid>',
    employee_id          STRING    NOT NULL,
    employee_name        STRING    NOT NULL,
    session_title        STRING    NOT NULL,
    practice_category    STRING    NOT NULL,
    original_filename    STRING    NOT NULL,
    file_size_bytes      BIGINT    NOT NULL,
    content_sha256       STRING    NOT NULL COMMENT 'Idempotency key over file content',
    upload_timestamp_utc TIMESTAMP NOT NULL,
    storage_path         STRING    NOT NULL,
    processing_status    STRING    NOT NULL,
    retry_count          INT       NOT NULL,
    error_message        STRING,
    submitted_by         STRING    NOT NULL COMMENT 'Authenticated user who uploaded',
    last_updated_utc     TIMESTAMP NOT NULL
) USING DELTA
COMMENT 'SpeakTrack AI video processing job metadata'
"""

_INSERT_SQL = f"""
INSERT INTO {config.TABLE_FQN}
    ({", ".join(_COLUMN_ORDER)})
VALUES ({", ".join(["?"] * len(_COLUMN_ORDER))})
"""


@contextmanager
def _connection():
    """Open a SQL connection as the app's runtime identity."""
    if not config.SQL_HTTP_PATH:
        raise DatabaseError(
            "Databricks SQL access is not configured. An administrator must "
            "set DATABRICKS_SQL_HTTP_PATH to a SQL warehouse HTTP path and "
            "redeploy the app."
        )
    try:
        sdk_config = SdkConfig()
        hostname = (
            (sdk_config.host or "")
            .replace("https://", "")
            .replace("http://", "")
            .rstrip("/")
        )
        token = sdk_config.authenticate()
    except Exception as exc:  # noqa: BLE001
        logger.exception("Could not obtain Databricks runtime credentials")
        raise DatabaseError(
            "The app could not authenticate to Databricks with its runtime "
            "identity."
        ) from exc
    conn = sql.connect(
        server_hostname=hostname,
        http_path=config.SQL_HTTP_PATH,
        credentials_provider=lambda: [("Authorization", f"Bearer {token}")],
    )
    try:
        yield conn
    finally:
        try:
            conn.close()
        except Exception:  # noqa: BLE001
            logger.exception("Error while closing SQL connection")


def _fetch_all(cursor) -> list[dict[str, Any]]:
    columns = [c[0] for c in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]


def ensure_table() -> None:
    """Create the metadata Delta table on first use (idempotent)."""
    global _TABLE_READY
    if _TABLE_READY:
        return
    problems = [p for p in config.validate_identifiers() if "SQL_HTTP_PATH" not in p]
    if problems:
        raise DatabaseError("Unity Catalog configuration is invalid: " + "; ".join(problems))
    try:
        with _connection() as conn, conn.cursor() as cur:
            cur.execute(_CREATE_TABLE_SQL)
        _TABLE_READY = True
        logger.info("Metadata table %s is ready", config.TABLE_FQN)
    except DatabaseError:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.exception("ensure_table failed for %s", config.TABLE_FQN)
        raise DatabaseError(
            f"Could not create or reach table {config.TABLE_FQN}. Check the "
            "app service principal's Unity Catalog permissions (see README)."
        ) from exc


def find_by_content(content_sha256: str, employee_id: str) -> Optional[dict[str, Any]]:
    """Return an existing job with the same content hash for this employee.

    Used as the duplicate-submission guard (idempotency key lookup).
    """
    query = (
        f"SELECT video_id, session_title, upload_timestamp_utc, "
        f"processing_status FROM {config.TABLE_FQN} "
        f"WHERE content_sha256 = ? AND employee_id = ?"
    )
    try:
        with _connection() as conn, conn.cursor() as cur:
            cur.execute(query, [content_sha256, employee_id])
            rows = _fetch_all(cur)
        return rows[0] if rows else None
    except DatabaseError:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.exception("find_by_content failed")
        raise DatabaseError("Could not check for duplicate submissions.") from exc


def insert_job(record: dict[str, Any]) -> None:
    """Insert one job metadata row. Raises DatabaseError on failure."""
    missing = [column for column in _COLUMN_ORDER if column not in record]
    if missing:
        raise DatabaseError(f"Internal error: incomplete job record {missing}.")
    values = [record[column] for column in _COLUMN_ORDER]
    try:
        with _connection() as conn, conn.cursor() as cur:
            cur.execute(_INSERT_SQL, values)
    except DatabaseError:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.exception("insert_job failed for %s", record.get("video_id"))
        raise DatabaseError(
            "The job record could not be written to the metadata table."
        ) from exc


def get_submissions(
    submitted_by: Optional[str] = None,
    statuses: Optional[list[str]] = None,
    employee_id: Optional[str] = None,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    limit: Optional[int] = None,
) -> list[dict[str, Any]]:
    """Query submissions with optional authorization and display filters.

    `submitted_by` scopes results to one authenticated user (authorization);
    the remaining arguments are user-facing filters on top of that scope.
    """
    where: list[str] = []
    params: list[Any] = []
    if submitted_by:
        where.append("submitted_by = ?")
        params.append(submitted_by)
    if employee_id:
        where.append("employee_id = ?")
        params.append(employee_id)
    if statuses:
        where.append("processing_status IN (" + ", ".join(["?"] * len(statuses)) + ")")
        params.extend(statuses)
    if date_from is not None:
        where.append("upload_timestamp_utc >= ?")
        params.append(datetime.combine(date_from, time.min))
    if date_to is not None:
        where.append("upload_timestamp_utc < ?")
        params.append(datetime.combine(date_to, time.min) + timedelta(days=1))

    query = f"SELECT {', '.join(_COLUMN_ORDER)} FROM {config.TABLE_FQN}"
    if where:
        query += " WHERE " + " AND ".join(where)
    query += " ORDER BY upload_timestamp_utc DESC, video_id DESC"
    if limit:
        query += f" LIMIT {int(limit)}"

    try:
        with _connection() as conn, conn.cursor() as cur:
            cur.execute(query, params)
            return _fetch_all(cur)
    except DatabaseError:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.exception("get_submissions failed")
        raise DatabaseError("Submissions could not be loaded.") from exc


def get_job(video_id: str) -> Optional[dict[str, Any]]:
    """Fetch a single job by Video ID."""
    query = f"SELECT {', '.join(_COLUMN_ORDER)} FROM {config.TABLE_FQN} WHERE video_id = ?"
    try:
        with _connection() as conn, conn.cursor() as cur:
            cur.execute(query, [video_id])
            rows = _fetch_all(cur)
        return rows[0] if rows else None
    except DatabaseError:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.exception("get_job failed for %s", video_id)
        raise DatabaseError("The submission could not be loaded.") from exc


def admin_stats() -> dict[str, int]:
    """Return submission counts by processing status (live Delta data)."""
    counts = {status: 0 for status in config.STATUSES}
    try:
        with _connection() as conn, conn.cursor() as cur:
            cur.execute(
                f"SELECT processing_status, COUNT(*) FROM {config.TABLE_FQN} "
                f"GROUP BY processing_status"
            )
            for status, count in cur.fetchall():
                counts[status] = int(count)
    except DatabaseError:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.exception("admin_stats failed")
        raise DatabaseError("Admin metrics could not be loaded.") from exc
    counts["total"] = sum(counts.values())
    return counts


def recent_activity(limit: int) -> list[dict[str, Any]]:
    """Most recent submissions across all employees (admin view)."""
    query = (
        f"SELECT video_id, employee_id, employee_name, session_title, "
        f"practice_category, original_filename, file_size_bytes, "
        f"upload_timestamp_utc, processing_status FROM {config.TABLE_FQN} "
        f"ORDER BY upload_timestamp_utc DESC, video_id DESC LIMIT {int(limit)}"
    )
    try:
        with _connection() as conn, conn.cursor() as cur:
            cur.execute(query)
            return _fetch_all(cur)
    except DatabaseError:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.exception("recent_activity failed")
        raise DatabaseError("Recent activity could not be loaded.") from exc


def failed_jobs(limit: int = 50) -> list[dict[str, Any]]:
    """All jobs currently in FAILED status (admin view)."""
    query = (
        f"SELECT video_id, employee_id, session_title, upload_timestamp_utc, "
        f"retry_count, error_message FROM {config.TABLE_FQN} "
        f"WHERE processing_status = 'FAILED' "
        f"ORDER BY last_updated_utc DESC LIMIT {int(limit)}"
    )
    try:
        with _connection() as conn, conn.cursor() as cur:
            cur.execute(query)
            return _fetch_all(cur)
    except DatabaseError:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.exception("failed_jobs failed")
        raise DatabaseError("Failed jobs could not be loaded.") from exc


def update_status(video_id: str, processing_status: str, error_message: Optional[str] = None) -> None:
    """Transition a job to a new status.

    Reserved for the future processing stage (a background worker that does
    FFmpeg audio extraction, Whisper transcription, and scoring). It is NOT
    used by the upload workflow, which intentionally leaves records in
    status UPLOADED.
    """
    if processing_status not in config.STATUSES:
        raise DatabaseError(f"Unknown processing status: {processing_status!r}.")
    query = (
        f"UPDATE {config.TABLE_FQN} SET processing_status = ?, "
        f"error_message = ?, last_updated_utc = current_timestamp() "
        f"WHERE video_id = ?"
    )
    try:
        with _connection() as conn, conn.cursor() as cur:
            cur.execute(query, [processing_status, error_message, video_id])
    except DatabaseError:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.exception("update_status failed for %s", video_id)
        raise DatabaseError("The job status could not be updated.") from exc
