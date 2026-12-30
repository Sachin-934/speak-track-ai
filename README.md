# SpeakTrack AI — Employee Communication Intelligence Platform

A Databricks Apps (Streamlit) prototype for employee communication-skills
training. **Phase 1** implements the video-upload and submission-tracking
workflow: validated uploads, Unity Catalog Volume storage, Delta metadata
persistence, and administrative visibility. Transcription (Whisper),
filler-word detection, scoring, and AI feedback are deliberately **not**
implemented yet — the architecture is modular so those stages can be added
later without reworking the upload pipeline.

## What works in this prototype

| Capability | Status |
| --- | --- |
| Upload Video page (validation, storage, registration) | Implemented |
| Unique Video IDs `ST-2026-<uuid>` | Implemented |
| Video storage in a UC Volume (binaries never in Delta) | Implemented |
| Metadata in managed Delta table `speaktrack_video_jobs` | Implemented |
| My Submissions (filters, details, Refresh Status) | Implemented |
| Admin Dashboard (live metrics, recent activity, failed jobs) | Implemented |
| Duplicate-upload protection (content SHA-256 idempotency) | Implemented |
| Employee Dashboard / Analysis Results pages | Placeholder |
| Transcription, scoring, AI feedback | Not implemented |
| Processing worker / Retry orchestration | Not implemented |

## Architecture

```
app.py          Streamlit UI, navigation, identity, page logic
validation.py   field checks, magic-byte media sniffing, streaming size
                limit, SHA-256 content hashing (idempotency key)
storage.py      video writes to the UC Volume via the Databricks Files API
                (atomic — never leaves partial files)
database.py     Delta metadata via the Databricks SQL connector (app's
                service identity; no hard-coded tokens)
config.py       all identifiers and limits from environment variables
```

Submission workflow: validate -> duplicate check (SHA-256) -> generate
`ST-2026-<uuid>` -> write video to Volume (`<video_id>.<ext>`, original
filename is never the identifier) -> insert metadata row -> status
`UPLOADED`. Because no processing worker exists, records stay `UPLOADED`;
the UI says so explicitly and never reports analysis as completed.

## 1. Prerequisites

* A Databricks workspace with Databricks Apps enabled.
* A SQL warehouse (Serverless works) — the app uses it for metadata reads
  and writes. Note its HTTP path (Connection details).
* The app `speaktrack-ai` already created (its service principal appears as
  `app-5kkds1 speaktrack-ai`).

## 2. Unity Catalog setup

Run as a metastore/catalog admin (adjust `main.default` to your catalog and
schema):

```sql
-- Schema (skip if you use an existing one)
CREATE SCHEMA IF NOT EXISTS main.default;

-- Video storage Volume
CREATE VOLUME IF NOT EXISTS main.default.speaktrack_videos;
```

The metadata table `main.default.speaktrack_video_jobs` is **created
automatically** by the app on first use (`CREATE TABLE IF NOT EXISTS`), so
the app identity needs `CREATE TABLE`. To pre-create it yourself instead,
run the DDL from `database.py` and skip the `CREATE TABLE` grant below.

## 3. Grant the app identity permissions

```sql
-- Replace the principal with your app's service principal name
-- (see: databricks apps get speaktrack-ai -> service_principal_name)

GRANT USE CATALOG ON CATALOG main TO `app-5kkds1 speaktrack-ai`;
GRANT USE SCHEMA ON SCHEMA main.default TO `app-5kkds1 speaktrack-ai`;
GRANT CREATE TABLE ON SCHEMA main.default TO `app-5kkds1 speaktrack-ai`;
GRANT SELECT, MODIFY ON TABLE main.default.speaktrack_video_jobs TO `app-5kkds1 speaktrack-ai`;
GRANT WRITE VOLUME ON VOLUME main.default.speaktrack_videos TO `app-5kkds1 speaktrack-ai`;
```

Also grant the principal **Can use** permission on the SQL warehouse:
SQL Warehouses -> `<warehouse>` -> Permissions -> add the service principal.

Authentication uses the Databricks Apps runtime identity only — no personal
access tokens are stored anywhere in this project.

## 4. Configure the application environment

Environment variables are set in `app.yaml` (see the `env` section). The one
value you MUST fill in before deploying:

* `DATABRICKS_SQL_HTTP_PATH` — your SQL warehouse HTTP path, e.g.
  `/sql/1.0/warehouses/abc123def456`.

Optional tuning: `SPEAKTRACK_CATALOG`, `SPEAKTRACK_SCHEMA`,
`SPEAKTRACK_VOLUME`, `SPEAKTRACK_TABLE`, `SPEAKTRACK_MAX_UPLOAD_MB` (default
200), `SPEAKTRACK_MAX_VIDEO_MINUTES` (default 30), `SPEAKTRACK_ADMIN_USERS`
(comma-separated emails with Admin Dashboard access).

If `DATABRICKS_VOLUME_UPLOADS` is set to a full `/Volumes/...` path it
overrides the catalog/schema/volume combination.

Changing `app.yaml` env values requires a redeploy to take effect.

## 5. Deploy and run

```bash
# Inspect state first (mandatory)
databricks apps get speaktrack-ai --output JSON

# If status is STOPPED:
databricks apps start speaktrack-ai --timeout 20m

# Deploy from the workspace source folder
databricks apps deploy speaktrack-ai \
  --source-code-path /Workspace/Users/<you>@example.com/speaktrack-ai

# Verify: status RUNNING + url
databricks apps get speaktrack-ai --output JSON
```

## 6. Testing checklist (acceptance criteria)

1. Open the app URL, go to **Upload Video**, fill in the fields, and upload
   a small MP4 — expect a success banner with a `ST-2026-…` Video ID.
2. Open **My Submissions** — the new submission appears with status
   `UPLOADED`; the details view shows the storage path
   `/Volumes/main/default/speaktrack_videos/<video_id>.mp4`.
3. Upload the same video again for the same Employee ID — expect the
   duplicate warning (no second job record).
4. Rename a non-video file to `.mp4` and submit — expect rejection based
   on content inspection.
5. Submit a file larger than the configured limit — expect a clear size
   error.
6. Check the Delta table (`SELECT * FROM main.default.speaktrack_video_jobs`)
   — one row per accepted submission, `retry_count` 0, no error message.
7. Open **Admin Dashboard** as an admin user — metrics come from the Delta
   table and match the rows just inserted.
8. Non-admin users see the Admin Dashboard access-denied message.

## Limitations (read before promising capabilities)

* **No FFmpeg in this runtime.** Video *duration* cannot be verified
  server-side, so the 30-minute cap is a stated target only. Enforce it in
  the future processing stage (where FFmpeg is provisioned) or client-side.
* **No background worker.** Records stay `UPLOADED`; `QUEUED`,
  `PROCESSING`, `COMPLETED`, and `FAILED` are reserved for the future
  analysis stage. The Retry button is intentionally absent because retry
  logic is not implemented (bounded retries, no duplicate metadata, no
  overwrite of the original video must be built with the worker).
* **Uploads are buffered in app memory** (Streamlit single-process model).
  The default cap is 200 MB, enforced while streaming so oversized files
  fail early. Do not raise the limit without load testing.
* **Metadata-insert failure after storage success**: the file is preserved
  (never silently deleted), and the UI shows the Video ID and storage path
  so an administrator can recover the submission. There is no persistent
  local disk for a fallback ledger.
* **Identity** comes from forwarded request headers; `SPEAKTRACK_DEV_USER`
  is a local-testing fallback only. Employee-ID-based row scoping uses the
  authenticated user (`submitted_by`), never a user-editable field alone.
* Failure messages never expose stack traces, tokens, or internal
  credentials; diagnostics go to the app logs (Apps UI -> Logs).

## Security notes

* Only open-source libraries; no paid external AI APIs.
* The Files API upload is atomic — a failed storage write leaves nothing
  behind.
* All SQL uses parameterized statements; identifiers are regex-validated
  against `[A-Za-z0-9_]` before being interpolated into DDL.
