"""SpeakTrack AI — upload and file validation.

Security notes:
- The media type is verified with magic-byte inspection of the file
  content, not just the filename extension, so a renamed arbitrary file
  (e.g. report.docx -> video.mp4) is rejected.
- The size limit is enforced while the file is streamed, so an oversized
  upload is rejected before it can exhaust app memory.
- The SHA-256 content digest doubles as the idempotency key that blocks
  duplicate job creation.
"""

from __future__ import annotations

import hashlib
import io
import logging
import re
from typing import BinaryIO, Optional, Tuple

import config

logger = logging.getLogger("speaktrack.validation")

ACCEPTED_EXTENSIONS = {"mp4", "mov", "webm"}
READ_CHUNK_BYTES = 1024 * 1024
HEADER_BYTES = 64

_EBML_MAGIC = b"\x1a\x45\xdf\xa3"  # WebM / Matroska
_FOURCC_FTYP = b"ftyp"              # ISO Base Media File Format (MP4/MOV)
_QUICKTIME_BRANDS = {b"qt  ", b"qt"}
_MOV_LEADING_ATOMS = (b"moov", b"mdat", b"wide", b"free", b"skip")

_EMPLOYEE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$")


class FileTooLargeError(Exception):
    """Raised while streaming a file that exceeds the configured size limit."""


def sniff_media_type(header: bytes) -> Optional[str]:
    """Identify the container format from leading bytes (magic-byte sniffing).

    Returns "mp4", "mov", "webm", or None when the bytes are not recognized
    as one of the supported video containers.
    """
    header = header or b""
    if header[:4] == _EBML_MAGIC:
        return "webm"
    if len(header) >= 12 and header[4:8] == _FOURCC_FTYP:
        brand = header[8:12]
        if brand in _QUICKTIME_BRANDS:
            return "mov"
        return "mp4"
    # Some QuickTime files begin with atoms before the 'ftyp' box.
    if header[:4] in _MOV_LEADING_ATOMS:
        return "mov"
    return None


def read_and_hash(stream: BinaryIO) -> Tuple[io.BytesIO, str, int]:
    """Fully read an upload into memory while hashing it.

    Enforces the configured size limit during streaming so an oversized file
    is rejected as soon as the limit is crossed. Returns
    (buffer, sha256-hex-digest, total-size)."""
    buffer = io.BytesIO()
    digest = hashlib.sha256()
    size = 0
    while True:
        chunk = stream.read(READ_CHUNK_BYTES)
        if not chunk:
            break
        size += len(chunk)
        if size > config.MAX_UPLOAD_BYTES:
            raise FileTooLargeError(
                f"The file exceeds the maximum upload size of "
                f"{config.MAX_UPLOAD_MB} MB."
            )
        digest.update(chunk)
        buffer.write(chunk)
    buffer.seek(0)
    return buffer, digest.hexdigest(), size


def file_extension(filename: str) -> str:
    """Return a lower-case extension without the leading dot."""
    return filename.rsplit(".", 1)[-1].lower() if "." in filename else ""


def validate_video_file(filename: str, size_bytes: int, header: bytes) -> list[str]:
    """Validate filename, size, and true media type. Returns a list of errors."""
    errors: list[str] = []
    extension = file_extension(filename or "")
    if extension not in ACCEPTED_EXTENSIONS:
        errors.append(
            f"Unsupported file type '.{extension or 'unknown'}'. Supported "
            "formats: MP4, MOV, WebM."
        )
    if size_bytes <= 0:
        errors.append("The file is empty.")
    if size_bytes > config.MAX_UPLOAD_BYTES:
        errors.append(
            f"The file is larger than the {config.MAX_UPLOAD_MB} MB upload limit."
        )
    sniffed = sniff_media_type(header)
    if sniffed is None:
        errors.append(
            "The file content is not a recognizable MP4, MOV, or WebM video "
            "container (checked by inspecting the file bytes, not the name)."
        )
    elif extension == "webm" and sniffed != "webm":
        errors.append("The file claims to be WebM but its content is a different format.")
    elif extension in ("mp4", "mov") and sniffed not in ("mp4", "mov"):
        errors.append(
            f"The file claims to be {extension.upper()} but its content does "
            "not match that format."
        )
    return errors


def validate_submission_details(
    employee_id: str,
    employee_name: str,
    session_title: str,
    category: str,
) -> list[str]:
    """Validate the employee-entered session details. Returns error list."""
    errors: list[str] = []

    employee_id = (employee_id or "").strip()
    if not employee_id:
        errors.append("Employee ID is required.")
    elif not _EMPLOYEE_ID_RE.match(employee_id):
        errors.append(
            "Employee ID must be 2-64 characters using letters, digits, dots, "
            "dashes, or underscores."
        )

    employee_name = (employee_name or "").strip()
    if len(employee_name) < 2:
        errors.append("Employee name is required (at least 2 characters).")
    elif len(employee_name) > 100:
        errors.append("Employee name must be 100 characters or fewer.")

    session_title = (session_title or "").strip()
    if len(session_title) < 3:
        errors.append("Session title is required (at least 3 characters).")
    elif len(session_title) > 200:
        errors.append("Session title must be 200 characters or fewer.")

    if category not in config.PRACTICE_CATEGORIES:
        errors.append("Select a valid practice category.")

    return errors
