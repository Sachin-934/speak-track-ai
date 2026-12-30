"""SpeakTrack AI — application configuration.

All Unity Catalog identifiers, storage locations, and limits are configured
through environment variables so the same source runs in development, test,
and production without code changes. See README.md for the full setup.

Environment variables
---------------------
DATABRICKS_VOLUME_UPLOADS    Optional full path to the video upload UC Volume
                             root, e.g. /Volumes/main/default/speaktrack_videos.
                             When set it takes precedence over the catalog /
                             schema / volume variables below.
SPEAKTRACK_CATALOG           Catalog name (default: main).
SPEAKTRACK_SCHEMA            Schema name (default: default).
SPEAKTRACK_VOLUME            Volume name (default: speaktrack_videos).
SPEAKTRACK_TABLE             Metadata table (default: speaktrack_video_jobs).
DATABRICKS_SQL_HTTP_PATH     HTTP path of a SQL warehouse used for Delta
                             metadata persistence (required).
SPEAKTRACK_MAX_UPLOAD_MB     Max accepted upload size in MB (default: 200).
SPEAKTRACK_MAX_VIDEO_MINUTES Target max video duration in minutes
                             (default: 30 — NOT enforceable without FFmpeg).
SPEAKTRACK_MAX_RETRIES       Max retries per job (default: 3).
SPEAKTRACK_ADMIN_USERS       Comma-separated admin email addresses.
SPEAKTRACK_DEV_USER          Local-dev fallback identity for the current user.
"""

from __future__ import annotations

import os
import re

_IDENTIFIER_RE = re.compile(r"^[a-zA-Z0-9_]{1,255}$")


def _ensure_identifier(kind: str, value: str) -> str:
    """Validate a Unity Catalog identifier; raises ValueError when invalid."""
    value = value.strip()
    if not _IDENTIFIER_RE.match(value):
        raise ValueError(
            f"Invalid Unity Catalog {kind} identifier: {value!r}. Only "
            "letters, digits, and underscores are allowed."
        )
    return value


# ---------------------------------------------------------------------------
# Unity Catalog resources
# ---------------------------------------------------------------------------
CATALOG = os.environ.get("SPEAKTRACK_CATALOG", "main").strip()
SCHEMA = os.environ.get("SPEAKTRACK_SCHEMA", "default").strip()
VOLUME = os.environ.get("SPEAKTRACK_VOLUME", "speaktrack_videos").strip()
TABLE = os.environ.get("SPEAKTRACK_TABLE", "speaktrack_video_jobs").strip()

TABLE_FQN = f"{CATALOG}.{SCHEMA}.{TABLE}"

_VOLUME_FROM_ENV = os.environ.get("DATABRICKS_VOLUME_UPLOADS", "").strip().rstrip("/")
VOLUME_ROOT = _VOLUME_FROM_ENV or f"/Volumes/{CATALOG}/{SCHEMA}/{VOLUME}"

# ---------------------------------------------------------------------------
# Databricks SQL access (metadata persistence)
# ---------------------------------------------------------------------------
SQL_HTTP_PATH = os.environ.get("DATABRICKS_SQL_HTTP_PATH", "").strip()

# ---------------------------------------------------------------------------
# Upload limits and domain constants
# ---------------------------------------------------------------------------
MAX_UPLOAD_MB = int(os.environ.get("SPEAKTRACK_MAX_UPLOAD_MB", "200"))
MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024

# Target only: the Apps runtime has no FFmpeg, so duration cannot be verified
# server-side. See README "Limitations".
MAX_VIDEO_MINUTES = int(os.environ.get("SPEAKTRACK_MAX_VIDEO_MINUTES", "30"))

VIDEO_ID_PREFIX = "ST-2026"

PRACTICE_CATEGORIES = [
    "Presentation",
    "Technical Explanation",
    "Team Meeting",
    "Interview Practice",
    "General Communication",
]

STATUSES = [
    "UPLOADING",
    "UPLOADED",
    "QUEUED",
    "PROCESSING",
    "COMPLETED",
    "FAILED",
]
STATUS_UPLOADED = "UPLOADED"

MAX_RETRIES = int(os.environ.get("SPEAKTRACK_MAX_RETRIES", "3"))
RECENT_ACTIVITY_LIMIT = 20
SUBMISSIONS_LIMIT = 200

ADMIN_USERS = {
    user.strip().lower()
    for user in os.environ.get("SPEAKTRACK_ADMIN_USERS", "").split(",")
    if user.strip()
}


def validate_identifiers() -> list[str]:
    """Return a list of configuration problems (empty when valid)."""
    problems: list[str] = []
    for kind, value in (("catalog", CATALOG), ("schema", SCHEMA), ("table", TABLE)):
        try:
            _ensure_identifier(kind, value)
        except ValueError as exc:
            problems.append(str(exc))
    if not VOLUME_ROOT.startswith("/Volumes/"):
        problems.append(
            "Video storage Volume is not configured (expected a "
            "/Volumes/... path)."
        )
    if not SQL_HTTP_PATH:
        problems.append(
            "DATABRICKS_SQL_HTTP_PATH is not set (SQL warehouse HTTP path "
            "for metadata persistence)."
        )
    return problems


def is_ready() -> bool:
    """True when catalog, volume, and SQL access are all configured."""
    return not validate_identifiers()
