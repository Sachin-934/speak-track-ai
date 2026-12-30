# SpeakTrack AI — final workspace UI update

This is the existing Streamlit application with the reference-matched split-screen login and unchanged compact employee workspace. The left illustration is cropped directly from the supplied login reference, without generative replacement or illustration recoloring. The final supplied SpeakTrack logo and the original DataPattern logo are used. The navy, orange and light-neutral theme is retained.

## Deploy into the existing Databricks App

1. Back up the deployed source folder.
2. Extract the ZIP. In the existing app source directory, replace `app.py` and `speaktrack_login_art.png` beside it. If you already installed the previous UI update, the other files are unchanged; otherwise install the included assets in their matching locations.
3. The DataPattern logo (`color_logo_cropped.png`) and `recorder/index.html` are included unchanged for completeness. Keep your existing `admin_ui.py`, `adaptive_plan.py`, configuration, requirements, app identity, UC resources, secrets, job and scoring notebooks unchanged.
4. Redeploy the existing app; do not create a new app.
5. Check employee and administrator sign-in, registration, record/upload, the session library, feedback, progress, learning plan and settings with a permitted test account.

## Data and functionality

- The dashboard uses only the signed-in employee's saved analysis and uploaded-video records. Practice time is calculated from available completed-transcript audio durations, and the task snapshot reads existing adaptive plan/schedule tables. Missing data or insufficient table access produces an unavailable indicator rather than fabricated values. No new table or write is performed by the dashboard.
- Dashboard shortcuts route to existing Transcription (record or upload mode), AI Feedback (selected evaluated video), My Progress, Learning Plan and Settings. The previous analysis status and retry/refresh flow is still available.
- The reference's remembered login, password-reset link, company benchmark and live speech waveform are not added because they are not existing application functions or preserved measured data.
- The release contains no mock accounts, preview data, credentials or provider configuration.

The existing deployed source may include edits newer than this saved package. Compare against your backup before replacing app.py.
