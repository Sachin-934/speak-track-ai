"""SpeakTrack AI — video storage in a Unity Catalog Volume.

Videos are written to the configured UC Volume through the Databricks Files
API using the app's runtime identity (no hard-coded credentials). Large
video binaries are NEVER stored in Delta tables — only metadata goes there.

The Files API upload is atomic: either the whole object is written or
nothing is, so a failed upload never leaves a partial file behind.
"""

from __future__ import annotations

import logging
from typing import BinaryIO, Union

from databricks.sdk import WorkspaceClient

import config
import validation

logger = logging.getLogger("speaktrack.storage")


class StorageError(RuntimeError):
    """A user-presentable storage failure (no stack traces or secrets)."""


def storage_path_for(video_id: str, extension: str) -> str:
    """Build a deterministic, safe storage path from the Video ID.

    The original filename is never used for storage — only the validated,
    whitelisted extension is appended to the unique Video ID.
    """
    if extension not in validation.ACCEPTED_EXTENSIONS:
        raise StorageError(f"Unsupported video extension: {extension!r}.")
    root = config.VOLUME_ROOT.rstrip("/")
    return f"{root}/{video_id}.{extension}"


def write_video(video_id: str, extension: str, contents: Union[bytes, BinaryIO]) -> str:
    """Upload video bytes to the Volume; returns the full storage path.

    Raises StorageError on any failure. Because the write is atomic, no
    incomplete temporary file is ever left in the Volume.
    """
    target = storage_path_for(video_id, extension)
    try:
        client = WorkspaceClient()
        client.files.upload(file_path=target, contents=contents, overwrite=False)
        logger.info("Stored video %s at %s", video_id, target)
    except Exception as exc:  # noqa: BLE001 - converted to a safe message
        logger.exception("Volume write failed for %s", video_id)
        raise StorageError(
            "The video could not be saved to Unity Catalog storage. Nothing "
            "was partially written. Please try again, or contact an "
            "administrator if the problem persists (check the app's WRITE "
            "VOLUME permission)."
        ) from exc
    return target


def delete_video(storage_path: str) -> bool:
    """Best-effort cleanup of a stored video (admin / recovery use only)."""
    try:
        WorkspaceClient().files.delete(file_path=storage_path)
        logger.info("Deleted stored file %s", storage_path)
        return True
    except Exception:  # noqa: BLE001 - cleanup is best-effort
        logger.exception("Could not delete %s", storage_path)
        return False
