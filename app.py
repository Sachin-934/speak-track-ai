# SpeakTrack AI UI V5 — approved split-screen login + V4 aligned dashboards
import os
import uuid
import hmac
import hashlib
import secrets
import logging
import traceback
import time
import json
import html
import base64
import inspect
import imageio_ffmpeg
from pathlib import Path
from datetime import datetime, timezone, timedelta
import pandas as pd
import altair as alt

import streamlit as st
from databricks import sql
from databricks.sdk.core import Config
from admin_ui import render_admin
from adaptive_plan import render_adaptive_plan, make_tables


# --------------------------------------------------
# APP CONFIGURATION
# --------------------------------------------------

st.set_page_config(
    page_title="SpeakTrack AI",
    page_icon=":material/mic:",
    layout="wide",
    initial_sidebar_state="expanded",
)

CATALOG = "`speak-track-ai`"
SCHEMA = "`speaktrack-ai`"

USERS = f"{CATALOG}.{SCHEMA}.users"
VIDEOS = f"{CATALOG}.{SCHEMA}.video_uploads"
ANALYSIS = f"{CATALOG}.{SCHEMA}.communication_analysis"
FEEDBACK = f"{CATALOG}.{SCHEMA}.ai_feedback"
LEARNING_PLANS = f"{CATALOG}.{SCHEMA}.learning_plans"
DAILY_TASKS = f"{CATALOG}.{SCHEMA}.daily_tasks"
SKILL_PROFILES = f"{CATALOG}.{SCHEMA}.employee_skill_profiles"

VOLUME = "/Volumes/speak-track-ai/speaktrack-ai/videos_uploaded"

WAREHOUSE_ID = os.getenv("SPEAKTRACK_WAREHOUSE_ID", "")
ANALYSIS_JOB_ID = 11815238640762
ANALYSIS_V2 = f"{CATALOG}.{SCHEMA}.communication_analysis_v2_dev"
FEEDBACK_V2 = f"{CATALOG}.{SCHEMA}.ai_feedback_v2_dev"

# Set these securely in the Databricks App environment.
ADMIN_USERNAME = os.getenv("SPEAKTRACK_ADMIN_USERNAME", "")
ADMIN_PASSWORD = os.getenv("SPEAKTRACK_ADMIN_PASSWORD", "")
LOGO_PATH = Path(__file__).parent / "color_logo copy (2).png"


BRAND_ICON_PATH = Path(__file__).parent / "speaktrack_logo.webp"
AUTH_ART_PATH = Path(__file__).parent / "speaktrack_login_art.png"

# Release V5: original approved login art and logo are embedded below.
AUTH_UI_RELEASE = "V5-split-login"

EMPLOYEE_NAV_ICONS = {
    "🏠 Dashboard": ("dashboard", "Dashboard"),
    "📈 My Progress": ("monitoring", "My Progress"),
    "🎯 Learning Plan": ("school", "Learning Plan"),
    "🤖 AI Feedback": ("chat", "AI Feedback"),
    "📝 Transcription": ("description", "Transcription"),
    "📊 Performance": ("analytics", "Performance"),
    "⚙️ Settings": ("settings", "Settings"),
}


def brand_image_uri(path):
    # Use the approved versions for the login, even if an older local asset exists.
    embedded = _AUTH_ASSETS.get(path.name)
    if embedded is not None:
        return embedded
    if not path.is_file():
        return ""
    mime = "image/webp" if path.suffix.lower() == ".webp" else "image/png"
    return f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode('ascii')}"


def brand_lockup(auth=False):
    if auth:
        logo_uri = brand_image_uri(BRAND_ICON_PATH)
        mark = (f'<span class="brand-symbol"><img src="{logo_uri}" alt=""></span>'
                if logo_uri else '')
    else:
        # Small outline version of the SpeakTrack microphone and rising arrow.
        # The full, supplied brand artwork remains on the login heading.
        mark = (
            '<span class="sidebar-brand-mark" aria-hidden="true">'
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32" '
            'width="32" height="32" fill="none" stroke-width="1.9" '
            'stroke-linecap="round" stroke-linejoin="round">'
            '<g stroke="#b9d1e9">'
            '<rect x="11.5" y="3.5" width="9" height="17" rx="4.5"/>'
            '<path d="M7.5 15.5v1.3a8.5 8.5 0 0 0 17 0v-1.3M16 25.3V29M12 29h8"/>'
            '</g>'
            '<path d="M3.5 16l7.2-6.2 5 3.6L28 3.5M22.4 3.5H28v5.6" '
            'stroke="#14253b" stroke-width="4.4"/>'
            '<path d="M3.5 16l7.2-6.2 5 3.6L28 3.5M22.4 3.5H28v5.6" '
            'stroke="#ff9b59"/>'
            '</svg></span>'
        )
    name = "SpeakTrack <em>AI</em>" if auth else "SpeakTrack AI"
    tagline = '<div class="brand-tagline">by DataPattern</div>' if auth else '<div class="brand-tagline">Ensure Better Communication</div>'
    return f'<div class="brand-pair">{mark}<div class="brand-copy"><div class="brand-name">{name}</div>{tagline}</div></div>'


def render_sidebar_brand():
    logo = LOGO_PATH.with_name("color_logo_cropped.png")
    if not logo.is_file():
        logo = LOGO_PATH
    uri = brand_image_uri(logo)
    company = (f'<div class="company-logo-frame"><img src="{uri}" alt="DataPattern — Ensure Transformation"></div>'
               if uri else '<div class="company-logo-frame"><b style="color:#13263d">DataPattern</b></div>')
    st.sidebar.markdown(
        f'<div class="st-brand-shell">{company}{brand_lockup()}</div>',
        unsafe_allow_html=True,
    )


def render_sidebar_account(account):
    name = str(account.get("name") or "Employee")
    initials = "".join(part[0].upper() for part in name.split()[:2]) or "U"
    detail = "Administrator" if account.get("role") == "ADMIN" else (
        f"{account.get('emp_id') or 'Employee'} · {account.get('team') or 'Team not set'}"
    )
    st.sidebar.markdown(
        f'<div class="sidebar-user"><div class="sidebar-avatar">{html.escape(initials)}</div>'
        f'<div class="sidebar-user-copy"><b>{html.escape(name)}</b><small>{html.escape(detail)}</small></div></div>',
        unsafe_allow_html=True,
    )


# --------------------------------------------------
# UI STYLING - DATAPATTERN LIGHT THEME
# --------------------------------------------------
st.markdown("""
<style>
:root {
  --dp-orange:#FF7900; --dp-orange-2:#FF9A35; --dp-navy:#092B55;
  --dp-white:#FFFFFF; --dp-bg:#F5F7FB; --dp-orange-soft:#FFF1E5;
  --dp-blue-soft:#EAF3FF; --dp-text:#172B4D; --dp-muted:#52647D;
  --dp-border:#E3EAF3; --dp-shadow:0 8px 24px rgba(9,43,85,.055);
  --dp-orange-ink:#C2410C;
}
html, body, [data-testid="stAppViewContainer"], .stApp {
  background:var(--dp-bg)!important; color:var(--dp-text)!important;
}
[data-testid="stHeader"] {background:rgba(245,247,251,.94)!important;}
[data-testid="stMain"], section.stMain, [data-testid="stAppViewContainer"] > div {padding-left:0!important;}
.stMainBlockContainer, [data-testid="stMainBlockContainer"], .block-container {max-width:100%!important; margin-left:0!important; padding:3.75rem 1rem 2.2rem .75rem!important;}
[data-testid="stSidebar"] {background:#fff!important;border-right:1px solid var(--dp-border)!important;min-width:330px!important;}
[data-testid="stSidebar"]>div:first-child {padding:1.1rem .9rem 1.5rem!important;}
[data-testid="stSidebar"] h2 {font-size:1.5rem!important;margin:6px 0 2px!important;letter-spacing:-.02em!important;}
[data-testid="stSidebar"] [data-testid="stCaptionContainer"], [data-testid="stSidebar"] [data-testid="stCaptionContainer"] p {font-size:.88rem!important;}
[data-testid="stSidebar"] [data-testid="stMarkdownContainer"],
[data-testid="stSidebar"] p,[data-testid="stSidebar"] label {color:var(--dp-text)!important;}
[data-testid="stSidebar"] [role="radiogroup"] {gap:6px!important;}
[data-testid="stSidebar"] [role="radiogroup"] label {
  border:1px solid transparent!important;border-radius:12px!important;
  padding:10px 12px!important;margin:2px 0!important;min-height:42px;
  transition:background .18s ease,border-color .18s ease,transform .18s ease;
}
[data-testid="stSidebar"] [role="radiogroup"] label:hover {
  background:var(--dp-orange-soft)!important;border-color:#FFD8B8!important;transform:translateX(2px);
}
[data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) {
  background:var(--dp-orange-soft)!important;border:1px solid #FFD4AE!important;
  box-shadow:inset 4px 0 0 var(--dp-orange)!important;
}
[data-testid="stSidebar"] [role="radiogroup"] label p {font-weight:600!important;color:var(--dp-navy)!important;}
[data-testid="stMetric"],.section-card,.kpi-card,.insight-card,.skill-card,.action-card,.session-card {
  background:#fff!important;border:1px solid var(--dp-border)!important;border-radius:17px!important;
  box-shadow:var(--dp-shadow)!important;
}
[data-testid="stMetric"] {padding:15px 17px!important;min-height:108px;}
[data-testid="stMetricLabel"], [data-testid="stMetricLabel"] p {color:var(--dp-muted)!important;font-weight:600!important;}
[data-testid="stMetricValue"], [data-testid="stMetricValue"] div {color:var(--dp-navy)!important;font-weight:750!important;}
.stButton>button,.stDownloadButton>button {
  border-radius:11px!important;min-height:2.55rem!important;font-weight:650!important;
  transition:all .18s ease!important;border:1px solid #D7E1ED!important;
  color:var(--dp-navy)!important;background:#fff!important;
}
.stButton>button:hover,.stDownloadButton>button:hover {border-color:var(--dp-orange-ink)!important;color:var(--dp-orange-ink)!important;box-shadow:0 5px 14px rgba(194,65,12,.12)!important;transform:translateY(-1px);}
.stButton>button[kind="primary"],.stFormSubmitButton>button {
  background:var(--dp-orange-ink)!important;border-color:var(--dp-orange-ink)!important;color:#fff!important;
}
.stButton>button[kind="primary"]:hover,.stFormSubmitButton>button:hover {background:#A63A0B!important;color:#fff!important;}
.stTextInput input,.stTextArea textarea,.stNumberInput input {
  background:#fff!important;color:var(--dp-text)!important;border:1px solid #D7E1ED!important;border-radius:10px!important;
}
.stTextInput input::placeholder,.stTextArea textarea::placeholder {color:#52647D!important;opacity:1!important;}
[data-baseweb="select"]>div {background:#fff!important;color:var(--dp-text)!important;border-color:#D7E1ED!important;border-radius:10px!important;}
[data-baseweb="select"] * {color:var(--dp-text)!important;}
.stTabs [data-baseweb="tab"] {color:var(--dp-muted)!important;font-weight:650!important;}
.stTabs [aria-selected="true"] {color:var(--dp-orange)!important;}

[data-testid="stDataFrame"],[data-testid="stTable"] {border:1px solid var(--dp-border)!important;border-radius:13px!important;overflow:hidden;color-scheme:light!important;}
[data-testid="stAlert"] {border-radius:12px!important;}
[data-testid="stAlert"] p {color:var(--dp-text)!important;}
[data-testid="stVegaLiteChart"], [data-testid="stArrowVegaLiteChart"] {background:#fff!important;border:1px solid var(--dp-border)!important;border-radius:15px!important;padding:8px!important;}
[data-testid="stExpander"] {background:#fff!important;border:1px solid var(--dp-border)!important;border-radius:13px!important;}
h1,h2,h3,h4 {color:var(--dp-navy)!important;letter-spacing:-.025em;}
p,li,label {color:var(--dp-text);font-size:.94rem;} small {color:var(--dp-text);font-size:.84rem;}
hr {border-color:var(--dp-border)!important;}
.hero-banner {
  display:flex;align-items:center;justify-content:space-between;gap:24px;
  padding:26px 30px;margin:2px 0 18px;border-radius:22px;
  background:linear-gradient(108deg,#FFF1E5 0%,#FFF9F4 60%,#FFE3C8 100%);
  border:1px solid #F5DCC8;border-left:7px solid var(--dp-orange);
  box-shadow:0 8px 24px rgba(9,43,85,.045);overflow:hidden;
}
.hero-copy h1 {font-size:2rem!important;margin:0 0 8px!important;color:var(--dp-navy)!important;}
.hero-copy p {margin:0!important;color:#52647D!important;font-size:1rem!important;}
.hero-brand {min-width:210px;text-align:center;color:var(--dp-navy);font-weight:750;}
.hero-mic {font-size:2.3rem;line-height:1.2;}
.waveform {height:36px;display:flex;align-items:center;justify-content:center;gap:4px;margin:8px auto 0;}
.waveform span {display:block;width:4px;border-radius:8px;background:var(--dp-orange);opacity:.85;}
.kpi-card {padding:17px 18px;min-height:125px;position:relative;overflow:hidden;}
.kpi-label {font-size:.82rem;color:var(--dp-muted);font-weight:650;display:flex;align-items:center;gap:7px;}
.kpi-value {font-size:1.85rem;font-weight:800;color:var(--dp-navy);margin:9px 0 3px;letter-spacing:-.03em;}
.kpi-foot {font-size:.78rem;color:var(--dp-muted);}
.kpi-icon {position:absolute;right:15px;top:14px;width:34px;height:34px;border-radius:11px;background:var(--dp-orange-soft);display:grid;place-items:center;color:var(--dp-orange-ink);font-size:1.1rem;}
.section-heading {display:flex;align-items:center;justify-content:space-between;gap:12px;margin:8px 0 12px;}
.section-heading h3 {font-size:1.18rem!important;margin:0!important;}
.section-subtitle {font-size:.84rem;color:var(--dp-muted);margin-top:3px;}
.insight-card {background:var(--dp-navy)!important;border:0!important;padding:21px 22px;color:#fff!important;}
.insight-card h3,.insight-card h4,.insight-card p,.insight-card li {color:#fff!important;}
.insight-card .muted {color:#D7E5F5!important;}
.insight-pill {display:inline-block;background:rgba(255,255,255,.12);color:#fff;padding:5px 10px;border-radius:99px;font-size:.75rem;font-weight:700;margin-bottom:10px;}
.feedback-item {padding:15px 16px;border:1px solid var(--dp-border);border-radius:14px;background:#fff;margin:9px 0;box-shadow:0 4px 14px rgba(9,43,85,.035);}
.feedback-item p {margin:5px 0;color:var(--dp-text)!important;}
.feedback-tag {font-size:.8rem;font-weight:750;letter-spacing:.04em;text-transform:uppercase;color:var(--dp-orange-ink);}
.feedback-action {margin-top:8px;padding:10px 12px;background:var(--dp-blue-soft);border-radius:10px;color:var(--dp-navy)!important;font-size:.88rem;}
.skill-row {margin:11px 0 14px;}
.skill-label {display:flex;justify-content:space-between;gap:12px;font-weight:650;color:var(--dp-text);font-size:.9rem;margin-bottom:6px;}
.profile-card {background:#FFF9F4;border:1px solid #F2E2D4;border-radius:14px;padding:13px;color:var(--dp-navy);}
.dp-wordmark {font-size:1.08rem;font-weight:850;color:var(--dp-navy);letter-spacing:-.02em;margin:4px 0 22px;}
.dp-wordmark span {display:block;font-size:.56rem;letter-spacing:.12em;text-transform:uppercase;color:var(--dp-orange-ink);font-weight:750;}
.sidebar-caption {font-size:.84rem;letter-spacing:.09em;font-weight:750;color:var(--dp-muted);margin:20px 0 8px;}
.action-card {padding:14px 15px;min-height:105px;}
.action-card h4 {margin:0 0 5px!important;font-size:1rem!important;}
.action-card p {margin:0!important;font-size:.82rem;color:var(--dp-muted)!important;}
/* ---- UI polish: contrast, alignment, spacing (colours unchanged) ---- */
:root, .stApp {color-scheme:light;}
[data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p, .stCaption {color:var(--dp-muted)!important;opacity:1!important;}
[data-testid="stWidgetLabel"] p, [data-testid="stWidgetLabel"] label {color:var(--dp-text)!important;font-weight:600!important;font-size:.88rem!important;}
/* top header: notification + profile popover buttons */
[data-testid="stPopover"] > div > button, [data-testid="stPopover"] button {
  background:#fff!important;color:var(--dp-navy)!important;border:1px solid #D7E1ED!important;
  border-radius:11px!important;min-height:2.55rem!important;font-weight:650!important;box-shadow:none!important;
}
[data-testid="stPopover"] button p, [data-testid="stPopover"] button span, [data-testid="stPopover"] button svg {color:var(--dp-navy)!important;fill:var(--dp-navy)!important;}
[data-testid="stPopover"] button:hover {border-color:var(--dp-orange)!important;}
[data-testid="stPopoverBody"], [data-baseweb="popover"] > div {background:#fff!important;color:var(--dp-text)!important;}
[data-testid="stPopoverBody"] p, [data-testid="stPopoverBody"] span {color:var(--dp-text)!important;}
[data-baseweb="menu"], [data-baseweb="menu"] li {background:#fff!important;color:var(--dp-text)!important;}
[data-baseweb="menu"] li:hover {background:var(--dp-orange-soft)!important;}
/* header search box */
.stTextInput input {min-height:2.55rem;font-size:.95rem!important;}
.stTextInput [data-baseweb="input"], .stTextInput [data-baseweb="base-input"] {background:#fff!important;border-radius:10px!important;}
.stNumberInput [data-baseweb="input"], .stNumberInput [data-baseweb="base-input"] {background:#fff!important;}
.stNumberInput button {background:#fff!important;color:var(--dp-navy)!important;}
/* sidebar navigation: hide duplicate radio dot, keep emoji + active bar */
[data-testid="stSidebar"] [role="radiogroup"] label > div:first-child {display:none!important;}
[data-testid="stSidebar"] [role="radiogroup"] label p {font-size:.95rem!important;}
/* progress bars: visible track, rounded, tight to their label */

[data-testid="stProgress"] {margin-top:4px;margin-bottom:12px;}
.skill-row {margin:12px 0 2px;}
.skill-label {margin-bottom:0;}
/* overview: consistent spacing and larger readable text */
.kpi-card {margin-bottom:6px;}
.kpi-label {font-size:.9rem;}
.kpi-foot {font-size:.88rem;line-height:1.35;}
.section-heading {margin:22px 0 12px;}
.section-subtitle {font-size:.88rem;}
.section-card {padding:15px 18px;margin-bottom:6px;}
.insight-card {margin-top:22px;min-height:440px;display:flex;flex-direction:column;justify-content:flex-start;}
.insight-card h3 {font-size:1.3rem!important;margin:4px 0 6px!important;}
.insight-card p {font-size:.96rem!important;line-height:1.6!important;margin:0 0 14px!important;}
.insight-card .muted {font-size:.88rem!important;margin-bottom:18px!important;}
.insight-pill {font-size:.78rem;letter-spacing:.06em;}
.action-card {padding:16px 18px;min-height:96px;margin-bottom:-6px;}
.action-card h4 {font-size:1.02rem!important;}
.action-card p {font-size:.9rem!important;}
[data-testid="stVegaLiteChart"], [data-testid="stArrowVegaLiteChart"], [data-testid="stVegaLiteChart"] canvas {background:#fff!important;}
/* ---- Learning plan module ---- */
.kpi-value.sm {font-size:1.4rem;line-height:1.25;}
.chip-row {display:flex;flex-wrap:wrap;gap:8px;margin-bottom:10px;}
.chip {display:inline-block;background:var(--dp-orange-soft);color:var(--dp-orange-ink);border:1px solid #FFD4AE;padding:4px 11px;border-radius:99px;font-size:.78rem;font-weight:750;letter-spacing:.05em;}
.chip.soft {background:var(--dp-blue-soft);color:var(--dp-navy);border-color:#D3E6FB;letter-spacing:0;font-weight:650;font-size:.84rem;}
.plan-bar {height:10px;border-radius:99px;background:#E3EAF3;overflow:hidden;margin:6px 0 12px;}
.plan-bar-fill {height:100%;border-radius:99px;background:var(--dp-orange);}
.plan-summary {padding:18px 22px;margin:20px 0 6px;}
.plan-summary h3 {margin:8px 0 2px!important;font-size:1.25rem!important;}
.plan-summary-head {display:flex;justify-content:space-between;align-items:flex-start;gap:16px;margin-bottom:12px;}
.plan-pct {font-size:2rem;font-weight:800;color:var(--dp-navy);letter-spacing:-.03em;}
.task-card {padding:22px 24px;}
.task-card h3 {font-size:1.35rem!important;margin:2px 0 8px!important;}
.task-card p {font-size:1rem;line-height:1.6;margin:0 0 12px;}
.task-prompt {background:var(--dp-blue-soft);border-radius:12px;padding:12px 14px;margin:0 0 12px;color:var(--dp-navy);font-size:.95rem;line-height:1.5;}
.task-prompt span {display:block;font-size:.78rem;font-weight:750;letter-spacing:.07em;color:var(--dp-muted);margin-bottom:4px;}
.task-focus {font-size:.88rem;color:var(--dp-muted);font-weight:600;}
.plan-list {margin:10px 0 0;padding-left:1.1rem;} .plan-list li {margin:5px 0;font-size:.93rem;line-height:1.5;}
.dp-table-wrap {background:#fff;border:1px solid var(--dp-border);border-radius:14px;overflow:auto;box-shadow:var(--dp-shadow);margin:6px 0 10px;}
.dp-table-wrap.tall {max-height:460px;}
.dp-table {width:100%;border-collapse:collapse;font-size:.95rem;}
.dp-table th {position:sticky;top:0;background:#F5F7FB;color:var(--dp-muted);text-align:left;font-size:.82rem;font-weight:700;letter-spacing:.04em;text-transform:uppercase;padding:11px 14px;border-bottom:1px solid var(--dp-border);}
.dp-table td {color:var(--dp-text);padding:12px 14px;border-bottom:1px solid #EEF2F8;vertical-align:top;line-height:1.45;}
.dp-table tr:last-child td {border-bottom:0;}
.status {display:inline-block;padding:3px 10px;border-radius:99px;font-size:.75rem;font-weight:700;white-space:nowrap;}
.status.done {background:#E7F6EC;color:#1E6B3A;} .status.active {background:var(--dp-orange-soft);color:#B35400;} .status.todo {background:#EEF2F8;color:#52647D;}
[data-testid="stVerticalBlockBorderWrapper"] {background:#fff!important;border-color:var(--dp-border)!important;border-radius:16px!important;margin-left:0!important;max-width:100%!important;}
.review-note {background:var(--dp-blue-soft);border-radius:12px;padding:12px 14px;margin:4px 0 12px;color:var(--dp-navy);font-size:.93rem;line-height:1.5;}
@media (max-width:900px) {
 [data-testid="stMainBlockContainer"], .block-container {padding:3.75rem 1rem 2rem!important;}
 .hero-banner {padding:20px;}.hero-brand {min-width:130px;}
 .hero-copy h1 {font-size:1.55rem!important;}
}
@media (max-width:620px) {
 .hero-banner {display:block;padding:18px;}.hero-brand {display:none;}
 .kpi-card {min-height:105px;}.kpi-value {font-size:1.5rem;}
}
/* SpeakTrack professional theme — compact layout, real Streamlit widgets. */
:root {
 --dp-navy:#13263d; --dp-orange:#ef741f; --dp-orange-ink:#bc4c10;
 --dp-orange-soft:#fff2e6; --dp-blue-soft:#eaf2fc;
 --dp-bg:#f4f6fa; --dp-text:#172b43; --dp-muted:#63748b;
 --dp-border:#dde4ed; --dp-shadow:0 2px 10px rgba(21,38,60,.045);
 --dp-white:#fff;
}
html,body,[data-testid="stAppViewContainer"],.stApp{background:var(--dp-bg)!important;color:var(--dp-text)!important;}
[data-testid="stHeader"]{background:rgba(244,246,250,.96)!important;}
[data-testid="stMainBlockContainer"],.stMainBlockContainer,.block-container{
 max-width:1480px!important;margin-inline:auto!important;padding:2.85rem 1.35rem 1.15rem!important;
}
[data-testid="stMainBlockContainer"] [data-testid="stVerticalBlock"]{gap:.65rem;}
[data-testid="stHorizontalBlock"]{gap:.85rem;}
[data-testid="stSidebar"]{background:#14253b!important;border-right:1px solid #263b54!important;color:#e7edf5!important;min-width:0!important;}
@media(min-width:851px){[data-testid="stSidebar"][aria-expanded="true"]{width:248px!important;min-width:248px!important;max-width:248px!important;}}
[data-testid="stSidebar"]>div:first-child{padding:.7rem .72rem 1rem!important;}
[data-testid="stSidebarContent"]{background:#14253b!important;}
[data-testid="stSidebar"] [data-testid="stVerticalBlock"]{gap:.45rem;}
[data-testid="stSidebar"] [data-testid="stMarkdownContainer"],
[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p,
[data-testid="stSidebar"] p,[data-testid="stSidebar"] label,[data-testid="stSidebar"] h2{color:#e8eef7!important;}
[data-testid="stSidebar"] [data-testid="stCaptionContainer"] p{color:#a7b7ca!important;font-size:.77rem!important;}
[data-testid="stSidebar"] hr{margin:.55rem 0!important;border-color:#30445d!important;}
[data-testid="stSidebar"] [role="radiogroup"]{gap:2px!important;}
[data-testid="stSidebar"] [role="radiogroup"] label{
 position:relative;padding:7px 10px 7px 12px!important;margin:0!important;
 min-height:39px!important;border-radius:7px!important;transition:background .16s ease,transform .16s ease,border-color .16s ease;
}
[data-testid="stSidebar"] [role="radiogroup"] label > div:first-child{display:flex!important;opacity:0!important;position:absolute!important;width:1px!important;height:1px!important;overflow:hidden!important;}
[data-testid="stSidebar"] [role="radiogroup"] label > div:last-child{width:100%!important;}
[data-testid="stSidebar"] [role="radiogroup"] label p{font-size:.88rem!important;font-weight:550!important;color:#d8e3f0!important;display:flex;align-items:center;gap:.52rem;}
[data-testid="stSidebar"] [role="radiogroup"] label p [data-testid="stIconMaterial"]{font-size:1.15rem!important;color:#99b3d2!important;}
[data-testid="stSidebar"] [role="radiogroup"] label:hover{background:#243c57!important;border-color:#35516e!important;transform:translateX(1px);}
[data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked){
 background:#2a425c!important;border-color:#41576c!important;box-shadow:inset 3px 0 0 #ff8b3b!important;
}
[data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) p{color:#fff!important;}
[data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) [data-testid="stIconMaterial"]{color:#ffad76!important;}
[data-testid="stSidebar"] [role="radiogroup"] label:focus-within{outline:2px solid #a6cffd;outline-offset:1px;}
[data-testid="stSidebar"] .stButton button{background:#20364e!important;border-color:#3a526a!important;color:#e9f0f8!important;min-height:36px!important;}
[data-testid="stSidebar"] .stButton button:hover{background:#304d69!important;border-color:#f49a60!important;color:#fff!important;}
[data-testid="stSidebar"] .stButton button[kind="primary"]{background:#b94d13!important;border-color:#d06a31!important;color:#fff!important;}
[data-testid="stSidebar"] .stButton button[kind="primary"]:hover{background:#d8641a!important;}
[data-testid="stSidebar"] button[data-testid="stBaseButton-headerNoPadding"]{color:#fff!important;}
.st-brand-shell{padding:.1rem .25rem .45rem;}
.company-logo-frame{background:#fff;border-radius:8px;padding:9px 10px;display:flex;align-items:center;justify-content:center;max-width:100%;margin-bottom:15px;}
.company-logo-frame img{display:block;width:100%;height:auto;max-width:196px;max-height:42px;object-fit:contain;}
.brand-pair{display:flex;align-items:center;gap:10px;min-width:0;}
.brand-symbol{display:block;position:relative;overflow:hidden;flex-shrink:0;width:39px;height:39px;border-radius:9px;background:#f1f6f9;}
.brand-symbol img{position:absolute!important;width:118px!important;max-width:none!important;height:auto!important;left:-39px;top:-18px;transition:transform .18s ease;}
.brand-pair:hover .brand-symbol img{transform:scale(1.05);}
.brand-name{font-size:1rem;font-weight:750;line-height:1.18;color:#fff;white-space:nowrap;letter-spacing:-.015em;}
.brand-tagline{font-size:.66rem;color:#aabcce;margin-top:3px;white-space:nowrap;}
.sidebar-caption{font-size:.69rem!important;color:#a2b2c4!important;font-weight:700;letter-spacing:.09em;margin:8px 0 1px!important;}
.sidebar-user{display:flex;align-items:center;gap:9px;padding:9px 8px;background:#1f354e;border:1px solid #344b65;border-radius:9px;overflow:hidden;}
.sidebar-avatar{width:32px;height:32px;flex-shrink:0;border-radius:8px;display:grid;place-items:center;font-weight:750;background:#3e586f;color:#fff;}
.sidebar-user-copy{min-width:0;}
.sidebar-user-copy b{display:block;color:#fff;font-size:.82rem;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}
.sidebar-user-copy small{display:block;font-size:.68rem;color:#adbed1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}
h1,h2,h3,h4{letter-spacing:-.025em;color:var(--dp-navy)!important;}
h1{font-size:1.72rem!important;line-height:1.2!important;padding:0!important;margin:0!important;}
h2{font-size:1.2rem!important;line-height:1.25!important;padding:.15rem 0!important;margin:0!important;}
h3{font-size:1.04rem!important;line-height:1.3!important;padding:0!important;margin:0!important;}
[data-testid="stHeadingWithActionElements"]{gap:0!important;}
[data-testid="stCaptionContainer"] p{font-size:.83rem!important;line-height:1.35!important;margin:0!important;}
p,li,label{font-size:.88rem;}
[data-testid="stMetric"],.section-card,.kpi-card,.insight-card,.skill-card,.action-card,.session-card{
 border-radius:10px!important;box-shadow:var(--dp-shadow)!important;border:1px solid var(--dp-border)!important;
}
[data-testid="stMetric"]{padding:11px 13px!important;min-height:85px!important;}
[data-testid="stMetricLabel"] p{font-size:.76rem!important;}
[data-testid="stMetricValue"]{font-size:1.62rem!important;line-height:1.2!important;}
[data-testid="stMetricValue"] div{font-size:clamp(1rem,2vw,1.55rem)!important;line-height:1.2!important;overflow-wrap:anywhere!important;}
[data-testid="stMetricDelta"]{font-size:.75rem!important;}
.stButton>button,.stDownloadButton>button,.stFormSubmitButton>button,[data-testid="stPopover"] button{
 border-radius:8px!important;font-weight:650!important;min-height:36px!important;transition:background .16s ease,border-color .16s ease,box-shadow .16s ease,transform .16s ease!important;
}
.stButton>button p,.stDownloadButton>button p,.stFormSubmitButton>button p,[data-testid="stPopover"] button p{font-size:.84rem!important;}
.stButton>button:hover,.stDownloadButton>button:hover,.stFormSubmitButton>button:not(:disabled):hover{
 transform:translateY(-1px);box-shadow:0 4px 12px #c4591921!important;
}
.stButton>button:active,.stFormSubmitButton>button:active,.stDownloadButton>button:active{transform:translateY(0)!important;}
.stButton>button:focus-visible,.stFormSubmitButton>button:focus-visible,.stDownloadButton>button:focus-visible{outline:2px solid #156dce!important;outline-offset:2px!important;}
.stButton>button:disabled,.stFormSubmitButton>button:disabled{opacity:.52!important;box-shadow:none!important;transform:none!important;}
.stButton>button[kind="primary"],.stFormSubmitButton>button{background:#b94d13!important;color:#fff!important;border-color:#b94d13!important;}
.stButton>button[kind="primary"] p,.stFormSubmitButton>button p{color:#fff!important;}
.stButton>button[kind="primary"]:hover,.stFormSubmitButton>button:hover{background:#a6430e!important;border-color:#a6430e!important;}
.stTextInput input,.stTextArea textarea,.stNumberInput input{border:0!important;border-radius:7px!important;font-size:.88rem!important;min-height:36px!important;}
[data-baseweb="input"],[data-baseweb="base-input"],[data-baseweb="select"]>div{border-radius:7px!important;background:#fff!important;}
[data-baseweb="input"]:focus-within,[data-baseweb="select"]>div:focus-within{border-color:#4584c3!important;box-shadow:0 0 0 2px #c8dff7!important;}
[data-testid="stWidgetLabel"] p,[data-testid="stWidgetLabel"] label{font-size:.79rem!important;font-weight:650!important;}
.stTabs [data-baseweb="tab"]{padding:8px 11px!important;font-size:.85rem!important;border-radius:7px 7px 0 0;transition:background .15s ease;}
.stTabs [data-baseweb="tab"]:hover{background:#fdefe4!important;}
.stTabs [aria-selected="true"]{color:#b94d13!important;}
[data-testid="stProgress"]{margin:2px 0 7px!important;}

.section-heading{margin:5px 0 5px!important;}
.section-subtitle{font-size:.8rem!important;margin:2px 0 0!important;}
.section-card{padding:12px!important;margin:0!important;}
.hero-banner{min-height:0!important;padding:15px 17px!important;margin:0!important;border-radius:12px!important;}
.hero-copy h1{font-size:1.5rem!important;}
.hero-copy p{font-size:.84rem!important;}
.hero-brand{min-width:0!important;}
.insight-card{background:#142e48!important;padding:14px!important;min-height:0!important;margin-top:0!important;}
.insight-card p{font-size:.85rem!important;line-height:1.4!important;margin-bottom:8px!important;}
.kpi-card{padding:10px 13px!important;min-height:85px!important;margin:0!important;}
.kpi-value{font-size:1.55rem!important;margin:2px 0 0!important;}
.kpi-label,.kpi-foot{font-size:.76rem!important;}
.action-card{min-height:0!important;padding:12px!important;margin:0!important;}
.feedback-item{padding:12px 14px;border-radius:9px;margin:4px 0 8px;box-shadow:none;}
.feedback-item p{font-size:.85rem;line-height:1.45;}
.feedback-tag{font-size:.71rem;}
.feedback-action{font-size:.82rem;padding:8px 10px;}
[data-testid="stVegaLiteChart"],[data-testid="stArrowVegaLiteChart"]{border-radius:9px!important;padding:4px!important;box-shadow:none;}
[data-testid="stExpander"],[data-testid="stDataFrame"],[data-testid="stTable"]{border-radius:9px!important;}
[data-testid="stExpander"] summary{padding:7px 10px!important;min-height:38px!important;}
[data-testid="stVerticalBlockBorderWrapper"],[data-testid="stForm"]{background:#fff!important;border-color:var(--dp-border)!important;border-radius:11px!important;padding:12px!important;box-shadow:none;}
[data-testid="stForm"] [data-testid="stVerticalBlock"]{gap:.65rem;}
.plan-summary{padding:12px 14px;margin:6px 0 0;}
.plan-summary-head{margin-bottom:5px;}
.task-card{padding:13px 15px;}
.task-card p{font-size:.88rem;margin-bottom:6px;}
.task-prompt{padding:9px 11px;margin-bottom:6px;font-size:.85rem;}
.dp-table-wrap.tall{max-height:290px;}
.dp-table td,.dp-table th{padding:8px 10px;}
.workspace-topline{font-size:.78rem;letter-spacing:.02em;color:#6b7e95;white-space:nowrap;margin:2px 0 0;display:flex;align-items:center;gap:7px;}
.workspace-topline strong{color:#223950;font-weight:650;overflow:hidden;text-overflow:ellipsis;}
/* Authentication: centered real forms, restrained brand illustration, compact viewport. */
body:has(.auth-hero) [data-testid="stMainBlockContainer"]{max-width:1060px!important;padding-top:3.1rem!important;}
.auth-hero{text-align:center;display:flex;flex-direction:column;align-items:center;gap:6px;margin:0 auto 6px;}
.auth-hero .brand-pair{gap:12px;}
.auth-hero .brand-symbol{width:60px;height:60px;border-radius:13px;}
.auth-hero .brand-symbol img{width:181px!important;left:-60px;top:-27px;}
.auth-hero .brand-name{font-size:2rem;color:#14263e;letter-spacing:-.04em;}
.auth-hero .brand-name em{font-style:normal;color:#2464cf;}
.auth-hero p{font-size:.9rem;color:#64748b!important;margin:0!important;}
.auth-card-title{font-size:1.18rem;font-weight:750;color:#13263d;margin:0 0 3px;}
.auth-card-subtitle{font-size:.81rem;color:#697a8e;margin:0 0 4px;}
.auth-insights{border:1px solid #dde4ed;background:#fff;border-radius:11px;padding:16px;box-shadow:0 5px 18px #18314a09;}
.auth-insights h3{font-size:1rem!important;margin:0 0 5px!important;}
.auth-insights p{color:#64748b!important;font-size:.81rem;margin:4px 0 10px;line-height:1.5;}
.auth-wave{height:61px;border-radius:8px;border:1px solid #e5edf6;background:#f7fafe;display:flex;justify-content:center;align-items:center;gap:3px;overflow:hidden;padding:8px;}
.auth-wave span{display:block;width:3px;background:#447fbd;border-radius:4px;opacity:.85;}
.auth-wave span:nth-child(n+16){background:#ea863c;}
.auth-feature{display:grid;grid-template-columns:27px 1fr;align-items:center;gap:10px;margin-top:12px;}
.auth-feature i{font-style:normal;display:grid;place-items:center;width:27px;height:27px;border-radius:7px;background:#eef4fc;color:#2863a4;font-weight:700;}
.auth-feature b{font-size:.78rem;color:#1d3855;display:block;}
.auth-feature small{font-size:.71rem;color:#63748b;display:block;line-height:1.35;}
.auth-security{color:#64748b;text-align:center;font-size:.72rem;margin:4px 0 0;}
body:has(.auth-hero) [data-testid="stForm"]{box-shadow:none!important;padding:3px 0 0!important;}
body:has(.auth-hero) [data-testid="stRadio"] [role="radiogroup"] label{padding:6px 9px!important;border:1px solid #dce4ec!important;border-radius:7px;background:#fff;margin:0!important;}
body:has(.auth-hero) [data-testid="stMainBlockContainer"] [data-testid="stRadio"] [role="radiogroup"] label:has(input:checked){border-color:#df7c40!important;background:#fff4e9!important;}
body:has(.auth-hero) [data-testid="stSidebar"] [role="radiogroup"] label{background:transparent!important;border-color:transparent!important;}
body:has(.auth-hero) [data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked){background:#2a425c!important;border-color:#41576c!important;}
@media(max-width:850px){
 [data-testid="stMainBlockContainer"],.block-container{padding:2.75rem .85rem 1rem!important;}
 .auth-hero .brand-name{font-size:1.65rem;}
 .brand-tagline{white-space:normal;}
}
@media(max-width:640px){
 h1{font-size:1.45rem!important;}
 .auth-hero .brand-name{font-size:1.5rem;}
 .auth-hero .brand-symbol{width:50px;height:50px;}
 .auth-hero .brand-symbol img{width:151px!important;left:-50px;top:-22px;}
 .auth-insights{padding:12px;}
 .workspace-topline{white-space:normal;}
}
@media(prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important;}}


/* Final layout safeguards for both legacy and current Streamlit renderers. */
@media(min-width:851px){
 [data-testid="stSidebar"][data-collapsed="false"]{width:252px!important;min-width:252px!important;max-width:252px!important;flex-basis:252px!important;}
}
[data-testid="stSidebar"] [data-testid="stSidebarCollapseButton"] button{color:#dbe6f4!important;}
[data-testid="stSidebar"] [role="radiogroup"] label{box-sizing:border-box;width:100%!important;}
[data-testid="stSidebar"] [data-testid="stRadioOption"] > div > div:first-child:not([data-testid="stMarkdownContainer"]){display:none!important;}
[data-testid="stSidebar"] [role="radiogroup"] label [role="img"]{color:#a7bfdb!important;font-size:1.08rem!important;}
[data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) [role="img"]{color:#ffbc90!important;}
[data-testid="stSidebar"] .sidebar-caption{padding-bottom:5px;}
[data-testid="stMainBlockContainer"] :is([data-testid="stElementContainer"],.element-container):has(h1){min-height:43px!important;}
[data-testid="stMainBlockContainer"] :is([data-testid="stElementContainer"],.element-container):has(h2,h3){min-height:32px!important;}
[data-testid="stMainBlockContainer"] :is([data-testid="stElementContainer"],.element-container):has([data-testid="stCaptionContainer"]){min-height:24px!important;}
[data-testid="stMainBlockContainer"] [data-testid="stHeadingWithActionElements"]{padding-bottom:3px;}
.st-key-auth_card, .st-key-home_trend, .st-key-home_actions{background:#fff!important;border:1px solid var(--dp-border)!important;border-radius:11px!important;box-shadow:var(--dp-shadow)!important;}
.st-key-auth_card{padding:16px!important;}
body:has(.auth-hero) [data-testid="stMainBlockContainer"]{padding-top:clamp(3.1rem,8vh,5.5rem)!important;}
.auth-hero{margin-bottom:18px!important;}


/* Brand alignment: one clean outline mark on the dark sidebar. */
[data-testid="stSidebar"] .st-brand-shell .brand-pair{
 display:grid;grid-template-columns:34px minmax(0,1fr);align-items:center;
 gap:10px;padding:0 4px;margin:14px 0 2px;
}
.sidebar-brand-mark{
 width:34px;height:34px;display:grid;place-items:center;flex-shrink:0;
 color:#b9d1e9;transition:transform .16s ease;
}
.sidebar-brand-mark svg{display:block;width:30px;height:30px;overflow:visible;}
.brand-pair:hover .sidebar-brand-mark{transform:translateY(-1px);}
[data-testid="stSidebar"] .brand-copy{min-width:0;}
[data-testid="stSidebar"] .brand-name{line-height:1.25;font-size:1rem;white-space:nowrap;}
[data-testid="stSidebar"] .brand-tagline{
 font-size:.66rem;line-height:1.35;margin-top:3px;white-space:normal;
}
.auth-hero .brand-pair{align-items:center;justify-content:center;}
/* One accessible score meter per saved assessment category. */
.performance-skill-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:11px 22px;margin:2px 0 9px;}
.performance-skill-item{min-width:0;padding:3px 0;}
.performance-skill-label{display:flex;align-items:baseline;justify-content:space-between;gap:10px;color:var(--dp-text);font-size:.88rem;font-weight:650;line-height:1.4;margin-bottom:7px;}
.performance-skill-value{color:var(--dp-navy);font-variant-numeric:tabular-nums;white-space:nowrap;}
.performance-skill-track{height:8px;border-radius:999px;background:#dfe7f0;overflow:hidden;}
.performance-skill-fill{height:100%;background:#2477bd;border-radius:999px;}
@media(max-width:700px){.performance-skill-grid{grid-template-columns:1fr;gap:10px;}}


/* Split login portal: genuine logo, native controls, no unnecessary navigation. */
body:has(.auth-split-marker),body:has(.auth-split-marker) [data-testid="stAppViewContainer"]{background:#fff!important;}
body:has(.auth-split-marker) [data-testid="stSidebar"],body:has(.auth-split-marker) [data-testid="stSidebarCollapsedControl"],body:has(.auth-split-marker) [data-testid="stSidebarCollapseButton"]{display:none!important;}
body:has(.auth-split-marker) [data-testid="stHeader"]{background:transparent!important;}
body:has(.auth-split-marker) [data-testid="stMainBlockContainer"]{max-width:none!important;width:100%!important;padding:0!important;margin:0!important;}
body:has(.auth-split-marker) [data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"]{gap:0!important;}
body:has(.auth-split-marker) [data-testid="stElementContainer"]:has(.auth-split-marker){display:none!important;}
body:has(.auth-split-marker) [data-testid="stHorizontalBlock"]:has(.st-key-auth_left):has(.st-key-auth_right){gap:0!important;align-items:stretch!important;}
body:has(.auth-split-marker) .st-key-auth_left{background:#eef3f8!important;min-height:100vh;min-height:100dvh;}
body:has(.auth-split-marker) .st-key-auth_right{background:#fff!important;min-height:100vh;min-height:100dvh;display:flex!important;justify-content:center!important;align-items:center!important;padding:48px clamp(24px,4.5vw,72px)!important;box-sizing:border-box;}
.auth-visual{display:flex;flex-direction:column;min-height:100vh;min-height:100dvh;box-sizing:border-box;padding:clamp(22px,3vw,44px);}
.auth-visual-brand{display:flex;justify-content:flex-start;align-items:center;min-height:65px;}
.auth-visual-brand .brand-pair{gap:12px;align-items:center;}
.auth-visual-brand .brand-name{color:#12304d;font-size:1.36rem;letter-spacing:-.035em;}
.auth-visual-brand .brand-name em{font-style:normal;color:#12304d;}
.auth-visual-brand .brand-tagline{color:#536578;font-size:.78rem;}
.auth-visual-brand .brand-symbol{width:49px;height:49px;background:transparent;position:relative;border-radius:0;}
.auth-visual-brand .brand-symbol img{width:151px!important;top:-22px!important;left:-51px!important;height:auto!important;max-width:none!important;mix-blend-mode:multiply;transform:none!important;}
.auth-visual-body{flex:1;display:flex;align-items:center;justify-content:center;padding:18px 0 50px;min-height:0;}
.auth-illustration{display:block;width:min(100%,650px);height:auto;max-height:65vh;object-fit:contain;border-radius:16px;mix-blend-mode:multiply;}
.st-key-auth_form_panel{max-width:490px!important;width:100%!important;margin:auto!important;gap:13px!important;}
.auth-intro{margin-bottom:12px;}
.auth-intro h1{font-size:clamp(1.6rem,2.1vw,2rem)!important;line-height:1.22!important;font-weight:760;letter-spacing:-.035em;margin:0 0 12px!important;}
.auth-intro p{font-size:.94rem!important;color:#63748b;line-height:1.5;margin:0!important;}
body:has(.auth-split-marker) .st-key-auth_form_panel [data-testid="stForm"]{padding:0!important;background:transparent!important;border:0!important;box-shadow:none!important;}
body:has(.auth-split-marker) .st-key-auth_form_panel [data-testid="stVerticalBlock"]{gap:15px!important;}
body:has(.auth-split-marker) .st-key-auth_form_panel [role="radiogroup"]{display:flex!important;gap:0!important;width:100%;border-bottom:1px solid #dfe6ee;margin:2px 0 7px!important;}
body:has(.auth-split-marker) .st-key-auth_form_panel [role="radiogroup"]>label{flex:1;justify-content:center;position:relative;box-sizing:border-box;margin:0!important;padding:12px 8px!important;background:none!important;border:0!important;border-bottom:3px solid transparent!important;border-radius:0!important;cursor:pointer!important;}
body:has(.auth-split-marker) .st-key-auth_form_panel [role="radiogroup"]>label:has(input:checked),
body:has(.auth-split-marker) .st-key-auth_form_panel [role="radiogroup"]>label[data-selected="true"]{border-bottom-color:#c05a19!important;}
body:has(.auth-split-marker) .st-key-auth_form_panel [role="radiogroup"]>label p{font-size:.94rem!important;font-weight:650!important;color:#66778b!important;text-align:center;}
body:has(.auth-split-marker) .st-key-auth_form_panel [role="radiogroup"]>label:has(input:checked) p{color:#b64e16!important;}
body:has(.auth-split-marker) .st-key-auth_form_panel [data-testid="stRadioOption"] > div > div:first-child:not([data-testid="stMarkdownContainer"]){display:none!important;}
body:has(.auth-split-marker) .st-key-auth_form_panel [role="radiogroup"]>label:focus-within{outline:2px solid #90b9de;outline-offset:1px;}
body:has(.auth-split-marker) .st-key-auth_form_panel [data-testid="stWidgetLabel"] p{font-size:.86rem!important;}
body:has(.auth-split-marker) .st-key-auth_form_panel [data-baseweb="input"],body:has(.auth-split-marker) .st-key-auth_form_panel [data-testid="stTextInput"] input{min-height:46px!important;border-radius:8px!important;}
body:has(.auth-split-marker) .st-key-auth_form_panel .stFormSubmitButton>button{min-height:45px!important;margin-top:4px!important;font-size:.93rem!important;}
body:has(.auth-split-marker) .st-key-auth_form_panel .stButton>button{border-color:transparent!important;box-shadow:none!important;background:transparent!important;font-size:.86rem!important;color:#b64e16!important;font-weight:650!important;}
body:has(.auth-split-marker) .st-key-auth_form_panel .stButton>button:hover{background:#fff2e6!important;transform:none!important;}
/* Compact enterprise employee workspace. Use existing navy, blue and orange tokens. */
body:has(.workspace-dashboard-marker) [data-testid="stMainBlockContainer"]{padding:2.65rem 1.05rem 1rem!important;max-width:1600px!important;}
body:has(.workspace-dashboard-marker) [data-testid="stElementContainer"]:has(.workspace-dashboard-marker){display:none!important;}
body:has(.workspace-dashboard-marker) [data-testid="stMainBlockContainer"] [data-testid="stVerticalBlock"]{gap:.58rem!important;}
body:has(.workspace-dashboard-marker) [data-testid="stMainBlockContainer"] [data-testid="stHorizontalBlock"]{gap:.65rem!important;}
body:has(.workspace-dashboard-marker) .workspace-topline{font-size:.74rem!important;min-height:30px;align-items:center;white-space:normal;}
.st-key-workspace_actionbar{padding:5px 8px;background:#fff;border:1px solid #dce4ee;border-radius:8px!important;box-shadow:0 1px 3px #13263d08;}
.workspace-action-context{display:flex;gap:8px;align-items:center;font-size:.76rem;color:#4a6079;font-weight:650;min-height:36px;white-space:normal;}
.workspace-context-dot{width:9px;height:9px;border-radius:50%;background:#f0791f;flex-shrink:0;}
.st-key-workspace_actionbar button{min-height:34px!important;}
.st-key-workspace_actionbar button p{font-size:.73rem!important;}
.workspace-welcome{display:flex;justify-content:space-between;align-items:center;gap:12px;margin:1px 0 1px;}
.workspace-welcome h1{font-size:clamp(1.18rem,1.62vw,1.6rem)!important;line-height:1.25!important;margin:0 0 5px!important;}
.workspace-welcome p{font-size:.81rem;color:#64748b!important;margin:0!important;line-height:1.35;}
.workspace-role{font-size:.72rem;font-weight:650;color:#4a6079;border:1px solid #dce4ee;background:white;padding:5px 9px;border-radius:7px;white-space:nowrap;}
.workspace-kpi-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;}
.workspace-kpi{background:#fff;border:1px solid #dce4ee;border-radius:9px;box-shadow:var(--dp-shadow);padding:10px 12px;min-width:0;}
.workspace-kpi-top{display:flex;justify-content:space-between;align-items:flex-start;gap:8px;color:#62748c;font-size:.74rem;line-height:1.3;font-weight:600;}
.workspace-kpi-symbol{position:relative;width:11px;height:11px;border:2px solid #dc782c;border-radius:3px;flex-shrink:0;font-size:0;margin:2px 0 0;}
.workspace-kpi:nth-child(2) .workspace-kpi-symbol{border-color:#577fa7;transform:rotate(45deg);}
.workspace-kpi:nth-child(3) .workspace-kpi-symbol{border-radius:50%;border-right-color:#e5edf6;}
.workspace-kpi:nth-child(4) .workspace-kpi-symbol{height:11px;border-color:#577fa7;}
.workspace-kpi-value{font-size:clamp(1.12rem,1.75vw,1.6rem);font-weight:760;color:#13263d;line-height:1.2;letter-spacing:-.015em;overflow-wrap:anywhere;margin:5px 0 4px;}
.workspace-kpi-note{color:#65768a;font-size:.7rem;line-height:1.35;overflow:hidden;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;min-height:1.3em;}
.st-key-workspace_submissions,.st-key-workspace_delivery,.st-key-workspace_insights,.st-key-workspace_tasks,.st-key-workspace_trend{background:#fff!important;border:1px solid #dce4ee!important;border-radius:9px!important;box-shadow:0 2px 8px #13263d07!important;padding:10px!important;}
.workspace-section-title{font-size:.95rem;color:#172b43;font-weight:730;line-height:1.35;margin:1px 0 4px;}
.st-key-workspace_submissions [role="radiogroup"]{gap:3px!important;border-bottom:1px solid #e2e8f0;padding-bottom:2px;}
.st-key-workspace_submissions [role="radiogroup"]>label{padding:5px 7px!important;margin:0!important;border-bottom:2px solid transparent;white-space:nowrap;}
.st-key-workspace_submissions [role="radiogroup"]>label:has(input:checked){border-bottom-color:#c45b19;}
.st-key-workspace_submissions [role="radiogroup"]>label p{font-size:.76rem!important;}
.st-key-workspace_submissions [data-testid="stRadioOption"] > div > div:first-child:not([data-testid="stMarkdownContainer"]){display:none!important;}
.workspace-submission-table{width:100%;overflow-x:auto;border:1px solid #e2e8f0;border-radius:7px;}
.workspace-submission-table table{border-collapse:collapse;width:100%;table-layout:fixed;text-align:left;font-size:.76rem!important;color:#263a50;}
.workspace-submission-table th,.workspace-submission-table td{padding:8px 9px;border-bottom:1px solid #e7edf3;line-height:1.35;vertical-align:middle;}
.workspace-submission-table th{font-size:.71rem;font-weight:650;color:#6b7d92;background:#f5f7fa;}
.workspace-submission-table th:first-child{width:43%;}
.workspace-submission-table th:nth-child(2){width:17%;}
.workspace-submission-table th:nth-child(3){width:24%;}
.workspace-submission-table th:nth-child(4){width:16%;}
.workspace-submission-table tr:last-child td{border-bottom:0;}
.workspace-submission-table tr:hover td{background:#f8fafc;}
.workspace-session-cell{display:flex;align-items:center;gap:7px;min-width:0;}
.workspace-video-icon{display:flex;align-items:center;justify-content:center;background:#edf2f8;color:#577da7;width:26px;height:23px;border-radius:5px;flex-shrink:0;font-size:11px;}
.workspace-session-name,.workspace-task-name{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;display:block;min-width:0;}
.workspace-status{display:inline-block;max-width:100%;font-size:.67rem;font-weight:650;padding:3px 6px;border-radius:5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.workspace-status.evaluated{background:#e7f4ea;color:#237342;}
.workspace-status.waiting{background:#fff1e5;color:#95501e;}
.workspace-score{font-weight:680;font-variant-numeric:tabular-nums;white-space:nowrap;}
.workspace-insight-row{display:flex;align-items:center;gap:12px;padding:6px 0;min-width:0;}
.workspace-ring{width:76px;height:76px;background:conic-gradient(#c35e19 var(--meter),#e6edf4 0);border-radius:50%;display:grid;place-items:center;flex-shrink:0;}
.workspace-ring>div{width:63px;height:63px;border-radius:50%;background:#fff;display:flex;align-items:center;justify-content:center;flex-direction:column;}
.workspace-ring strong{font-size:1.3rem;color:#14253b;line-height:1.1;}
.workspace-ring small{font-size:.67rem;color:#65768a;line-height:1.4;}
.workspace-insight-copy{display:flex;flex-direction:column;gap:5px;min-width:0;font-size:.8rem;color:#14253b;}
.workspace-insight-copy span,.workspace-insight-copy small{font-size:.72rem;color:#65768a;line-height:1.3;}
.workspace-feedback-preview{border-radius:6px;background:#f3f6fa;padding:8px 9px;color:#21354c;font-size:.75rem;}
.workspace-feedback-preview p{margin:3px 0 0!important;color:#52667e;font-size:.74rem!important;line-height:1.35;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:3;overflow:hidden;overflow-wrap:anywhere;}
.workspace-task-summary{color:#64748b;font-size:.73rem;margin:0 0 5px;}
.workspace-task-row{display:flex;justify-content:space-between;gap:8px;align-items:center;border-bottom:1px solid #edf1f5;padding:6px 0;font-size:.76rem;color:#243a52;}
.workspace-task-row:last-child{border-bottom:0;}
.workspace-delivery-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:7px;}
.workspace-delivery-item{background:#f5f7fa;border:1px solid #e7edf2;min-width:0;padding:8px;border-radius:6px;display:flex;flex-direction:column;gap:3px;}
.workspace-delivery-item small{color:#61758d;font-size:.7rem;}
.workspace-delivery-item b{font-size:1.05rem;color:#13263d;overflow-wrap:anywhere;}
body:has(.workspace-dashboard-marker) [data-testid="stCaptionContainer"] p{font-size:.72rem!important;line-height:1.35!important;}
body:has(.workspace-dashboard-marker) [data-testid="stCaptionContainer"]{min-height:0!important;}
body:has(.workspace-dashboard-marker) [data-testid="stElementContainer"]:has([data-testid="stCaptionContainer"]){min-height:0!important;}
body:has(.workspace-dashboard-marker) [data-baseweb="select"]>div{min-height:34px!important;background:white!important;color:#172b43!important;}
body:has(.workspace-dashboard-marker) [data-baseweb="select"] *{color:#172b43!important;}
body:has(.workspace-dashboard-marker) [data-testid="stVegaLiteChart"]{border:0!important;padding:0!important;}
body:has(.workspace-dashboard-marker) [data-testid="stArrowVegaLiteChart"]{border:0!important;padding:0!important;}
@media(max-width:1100px){
 .workspace-kpi-grid{grid-template-columns:repeat(2,minmax(0,1fr));}
 .workspace-submission-table table{min-width:420px;}
 .workspace-role{display:none;}
 .workspace-delivery-grid{grid-template-columns:repeat(2,minmax(0,1fr));}
}
@media(max-width:760px){
 body:has(.auth-split-marker) [data-testid="stHorizontalBlock"]:has(.st-key-auth_left):has(.st-key-auth_right){flex-direction:column!important;}
 body:has(.auth-split-marker) [data-testid="stColumn"]:has(.st-key-auth_left),body:has(.auth-split-marker) [data-testid="stColumn"]:has(.st-key-auth_right){width:100%!important;min-width:0!important;flex:1 1 100%!important;}
 body:has(.auth-split-marker) .st-key-auth_left{min-height:0!important;}
 .auth-visual{min-height:0!important;padding:18px 22px!important;}
 .auth-visual-brand{min-height:50px!important;}
 .auth-visual-body{display:none;}
 body:has(.auth-split-marker) .st-key-auth_right{min-height:0!important;padding:28px 24px 38px!important;}
 .workspace-welcome{align-items:flex-start;}
 .workspace-kpi-grid{grid-template-columns:repeat(2,minmax(0,1fr));}
 .workspace-submission-table table{min-width:400px;}
}


/* Native radio controls use different wrappers across Streamlit versions.
   Keep the role options clear, evenly spaced, and visibly selected. */
body:has(.auth-split-marker) .st-key-auth_form_panel [data-testid="stRadio"]{width:100%!important;}
body:has(.auth-split-marker) .st-key-auth_form_panel [role="radiogroup"]{display:flex!important;width:100%!important;justify-content:stretch!important;gap:12px!important;margin:6px 0 12px!important;border:0!important;}
body:has(.auth-split-marker) .st-key-auth_form_panel [role="radiogroup"] label{flex:1 1 0!important;min-width:0!important;display:flex!important;align-items:center!important;justify-content:center!important;min-height:42px!important;padding:10px 12px!important;border-bottom:2px solid #e1e7ef!important;box-sizing:border-box;}
body:has(.auth-split-marker) .st-key-auth_form_panel [role="radiogroup"] label:has(input:checked),
body:has(.auth-split-marker) .st-key-auth_form_panel [role="radiogroup"] label[data-selected="true"]{border-bottom-color:#c05a19!important;background:#fff4e9!important;border-radius:7px 7px 0 0!important;}
body:has(.auth-split-marker) .st-key-auth_form_panel [role="radiogroup"] label p{font-size:.95rem!important;font-weight:650!important;color:#566a80!important;}
body:has(.auth-split-marker) .st-key-auth_form_panel [role="radiogroup"] label:has(input:checked) p,
body:has(.auth-split-marker) .st-key-auth_form_panel [role="radiogroup"] label[data-selected="true"] p{color:#b34c11!important;}
.workspace-kpi-symbol{font-family:"Material Symbols Rounded",sans-serif;font-size:18px!important;font-weight:400;line-height:1;color:#c05a19;width:20px;height:20px;flex-shrink:0;border:0!important;transform:none!important;margin:0!important;overflow:hidden;}
.workspace-kpi:nth-child(n+2) .workspace-kpi-symbol{color:#577fa7;}


/* Align the wrappers used by React-Aria and the older BaseWeb controls. */
body:has(.auth-split-marker) .st-key-auth_form_panel [role="radiogroup"]>div{flex:1 1 0!important;min-width:0!important;width:100%!important;}
body:has(.auth-split-marker) .st-key-auth_form_panel [role="radiogroup"]>div>label{width:100%!important;}
.st-key-workspace_submissions [role="radiogroup"]{gap:8px!important;margin:0 0 3px!important;}
.st-key-workspace_submissions [role="radiogroup"] label{display:flex!important;align-items:center;box-sizing:border-box;padding:5px 8px 6px!important;border-bottom:2px solid transparent!important;}
.st-key-workspace_submissions [role="radiogroup"] label:has(input:checked),
.st-key-workspace_submissions [role="radiogroup"] label[data-selected="true"]{border-bottom-color:#c45b19!important;}
.st-key-workspace_submissions [role="radiogroup"] label:has(input:checked) p,
.st-key-workspace_submissions [role="radiogroup"] label[data-selected="true"] p{color:#b44f11!important;font-weight:650!important;}
.st-key-workspace_submissions [role="radiogroup"] label p{font-size:.77rem!important;}
body:has(.workspace-dashboard-marker) .workspace-welcome{padding-bottom:7px!important;}
body:has(.workspace-dashboard-marker) .workspace-kpi-grid{padding-bottom:5px!important;}
.st-key-workspace_delivery{padding-bottom:14px!important;}
.workspace-delivery-grid{padding:1px 0 4px;}
.workspace-task-row{padding:3px 0;}
.workspace-feedback-preview p{-webkit-line-clamp:2;}
.workspace-insight-row{padding:3px 0;}
.workspace-ring{width:70px;height:70px;}
.workspace-ring>div{width:58px;height:58px;}
body:has(.workspace-dashboard-marker) .st-key-workspace_insights [data-testid="stVerticalBlock"],
body:has(.workspace-dashboard-marker) .st-key-workspace_tasks [data-testid="stVerticalBlock"],
body:has(.workspace-dashboard-marker) .st-key-workspace_trend [data-testid="stVerticalBlock"]{gap:.4rem!important;}
@media(min-width:850px){
 [data-testid="stSidebarHeader"]{height:35px!important;min-height:35px!important;padding-top:3px!important;padding-bottom:2px!important;}
}


body:has(.auth-split-marker) .st-key-auth_form_panel :is([data-testid="stElementContainer"],[data-testid="stLayoutWrapper"]):has([role="radiogroup"]){width:100%!important;max-width:none!important;align-self:stretch!important;}
body:has(.auth-split-marker) .st-key-auth_form_panel [role="radiogroup"]{max-width:100%!important;}


/* Reference login portal: original supplied illustration, restrained navy/orange controls. */
body:has(.auth-split-marker) [data-testid="stHeader"]{display:none!important;}
body:has(.auth-split-marker) .st-key-auth_left{background:#eff5f9!important;}
body:has(.auth-split-marker) .st-key-auth_right{padding:32px clamp(28px,8.8vw,170px)!important;}
.auth-visual{padding:0!important;position:relative;overflow:hidden;}
.auth-visual-brand{position:absolute;top:clamp(24px,2.4vw,46px);left:clamp(23px,2.4vw,46px);z-index:1;min-height:0;}
.auth-visual-brand .brand-pair{gap:11px;}
.auth-visual-brand .brand-symbol{background:transparent!important;mix-blend-mode:multiply;}
.auth-visual-brand .brand-name{font-size:clamp(1.25rem,1.65vw,1.65rem)!important;letter-spacing:-.025em;}
.auth-visual-brand .brand-name em{color:#12304d;}
.auth-visual-brand .brand-tagline{font-size:.85rem!important;}
.auth-visual-body{position:absolute;inset:clamp(88px,7.44vw,135px) 0 0;padding:0!important;display:flex;align-items:center;justify-content:center;}
.auth-illustration{width:100%!important;height:100%!important;max-height:none!important;object-fit:contain;object-position:center;border-radius:0!important;mix-blend-mode:normal!important;}
.st-key-auth_form_panel{max-width:520px!important;gap:18px!important;}
.auth-intro{margin:0 0 27px!important;}
.auth-intro h1{font-size:clamp(1.55rem,2.05vw,2rem)!important;line-height:1.2!important;letter-spacing:-.023em;margin:0 0 18px!important;font-weight:700!important;color:#13263d!important;}
.auth-intro p{font-size:clamp(.8rem,1.08vw,.99rem)!important;color:#48586a!important;line-height:1.5!important;margin:0!important;}
body:has(.auth-split-marker) .st-key-auth_form_panel [role="radiogroup"]{width:68%!important;max-width:330px!important;min-width:225px!important;align-self:center!important;justify-content:center!important;gap:0!important;margin:2px auto 14px!important;}
body:has(.auth-split-marker) .st-key-auth_form_panel [role="radiogroup"] label{background:transparent!important;border-radius:0!important;border-bottom:2px solid #e3e8ee!important;min-height:38px!important;padding:8px 10px!important;}
body:has(.auth-split-marker) .st-key-auth_form_panel [role="radiogroup"] label:has(input:checked),
body:has(.auth-split-marker) .st-key-auth_form_panel [role="radiogroup"] label[data-selected="true"]{background:transparent!important;border-bottom:3px solid #b94d13!important;}
body:has(.auth-split-marker) .st-key-auth_form_panel [role="radiogroup"] label p{font-weight:500!important;font-size:1rem!important;color:#66717c!important;}
body:has(.auth-split-marker) .st-key-auth_form_panel [role="radiogroup"] label:has(input:checked) p{color:#13263d!important;}
body:has(.auth-split-marker) .st-key-auth_form_panel [data-testid="stForm"] [data-testid="stVerticalBlock"]{gap:16px!important;}
body:has(.auth-split-marker) .st-key-auth_form_panel [data-testid="stWidgetLabel"] p{font-size:.94rem!important;font-weight:500!important;color:#172b42!important;}
body:has(.auth-split-marker) .st-key-auth_form_panel [data-baseweb="input"]{background:#fff!important;border:1px solid #ccd5df!important;border-radius:6px!important;min-height:43px!important;}
body:has(.auth-split-marker) .st-key-auth_form_panel [data-baseweb="input"]:focus-within{border-color:#164766!important;box-shadow:0 0 0 2px #16476622!important;}
body:has(.auth-split-marker) .st-key-auth_form_panel [data-testid="stTextInput"] input{font-size:1rem!important;min-height:43px!important;background:#fff!important;}
body:has(.auth-split-marker) .st-key-auth_form_panel .stFormSubmitButton>button{font-size:1rem!important;min-height:43px!important;border-radius:6px!important;margin:0!important;box-shadow:none!important;}
body:has(.auth-split-marker) .st-key-auth_form_panel .stFormSubmitButton>button[kind="primaryFormSubmit"] p{font-size:1rem!important;font-weight:600!important;}
/* The native Sign in submit remains first in DOM, so Enter always signs in.
   The registration submit is visually placed above it as in the reference. */
body:has(.auth-split-marker) .st-key-auth_form_panel [data-testid="stForm"]:has(.auth-login-actions) [data-testid="stVerticalBlock"] > :is([data-testid="stElementContainer"],[data-testid="stLayoutWrapper"]):has([data-testid="stFormSubmitButton"] button[kind="primaryFormSubmit"]){order:2;}
body:has(.auth-split-marker) .st-key-auth_form_panel [data-testid="stForm"]:has(.auth-login-actions) [data-testid="stVerticalBlock"] > :is([data-testid="stElementContainer"],[data-testid="stLayoutWrapper"]):has([data-testid="stFormSubmitButton"] button[kind="secondaryFormSubmit"]){order:1;margin-top:58px!important;}
body:has(.auth-split-marker) .st-key-auth_form_panel [data-testid="stForm"]:has(.auth-login-actions) [data-testid="stFormSubmitButton"] button[kind="secondaryFormSubmit"]{background:transparent!important;color:#b34c11!important;border:0!important;min-height:29px!important;width:auto!important;padding:4px 0!important;justify-content:flex-start!important;}
body:has(.auth-split-marker) .st-key-auth_form_panel [data-testid="stForm"]:has(.auth-login-actions) [data-testid="stFormSubmitButton"] button[kind="secondaryFormSubmit"] p{font-size:.94rem!important;color:#b34c11!important;text-decoration:underline;font-weight:500!important;}
body:has(.auth-split-marker) .st-key-auth_form_panel [data-testid="stForm"]:has(.auth-login-actions) [data-testid="stFormSubmitButton"] button[kind="secondaryFormSubmit"]:hover{transform:none!important;background:transparent!important;color:#923d0b!important;}
body:has(.auth-split-marker) .st-key-auth_form_panel [data-testid="stElementContainer"]:has(.auth-login-actions){display:none!important;}
@media(max-width:849px){
 body:has(.auth-split-marker) .st-key-auth_right{padding:32px 24px 42px!important;}
 .auth-visual{min-height:90px!important;padding:20px 24px!important;}
 .auth-visual-brand{position:static!important;}
 .auth-visual-body{display:none!important;}
 .auth-intro h1{font-size:1.55rem!important;}
 .auth-intro p{font-size:.9rem!important;}
 .st-key-auth_form_panel{gap:14px!important;}
 .auth-intro{margin-bottom:12px!important;}
 body:has(.auth-split-marker) .st-key-auth_form_panel [data-testid="stForm"]:has(.auth-login-actions) [data-testid="stVerticalBlock"] > :is([data-testid="stElementContainer"],[data-testid="stLayoutWrapper"]):has([data-testid="stFormSubmitButton"] button[kind="secondaryFormSubmit"]){margin-top:10px!important;}
 body:has(.auth-split-marker) .st-key-auth_form_panel [role="radiogroup"]{width:100%!important;}
}

/* Dashboard alignment and theme polish. The logged-out portal is deliberately excluded. */
body:has(:is(.workspace-dashboard-marker,.admin-workspace-marker)) [data-testid="stHeader"]{
  height:3rem!important;min-height:3rem!important;background:#f4f6fa!important;border-bottom:1px solid #dde5ee!important;
}
body:has(:is(.workspace-dashboard-marker,.admin-workspace-marker)) [data-testid="stMainBlockContainer"]{
  box-sizing:border-box!important;width:100%!important;max-width:1700px!important;
  padding:3.6rem clamp(.85rem,1.35vw,1.5rem) 1.1rem!important;margin-inline:auto!important;
}
body:has(:is(.workspace-dashboard-marker,.admin-workspace-marker)) [data-testid="stMainBlockContainer"] [data-testid="stVerticalBlock"]{gap:.72rem!important;}
body:has(:is(.workspace-dashboard-marker,.admin-workspace-marker)) [data-testid="stMainBlockContainer"] [data-testid="stHorizontalBlock"]{gap:.8rem!important;align-items:stretch!important;}
body:has(:is(.workspace-dashboard-marker,.admin-workspace-marker)) [data-testid="stMainBlockContainer"] [data-testid="stColumn"]{min-width:0!important;}
body:has(.admin-workspace-marker) :is([data-testid="stElementContainer"],[data-testid="stLayoutWrapper"],.element-container):has(> [data-testid="stMarkdown"] .admin-workspace-marker){display:none!important;}
/* Let native block wrappers take the content's natural height, not an old heading minimum. */
body:has(:is(.workspace-dashboard-marker,.admin-workspace-marker)) [data-testid="stMainBlockContainer"] :is([data-testid="stElementContainer"],.element-container):has(h1,h2,h3,[data-testid="stCaptionContainer"]){min-height:0!important;}
body:has(:is(.workspace-dashboard-marker,.admin-workspace-marker)) [data-testid="stMainBlockContainer"] [data-testid="stHeadingWithActionElements"]{padding-bottom:0!important;}

/* Both authenticated sidebars: consistent left edge, full-width selection, account and buttons separated. */
body:not(:has(.auth-split-marker)) [data-testid="stSidebar"] [data-testid="stVerticalBlock"]{gap:.55rem!important;}
body:not(:has(.auth-split-marker)) [data-testid="stSidebar"] [role="radiogroup"]{display:flex!important;flex-direction:column!important;align-items:stretch!important;width:100%!important;gap:3px!important;}
body:not(:has(.auth-split-marker)) [data-testid="stSidebar"] [role="radiogroup"]>div,
body:not(:has(.auth-split-marker)) [data-testid="stSidebar"] [data-testid="stRadioOption"]{width:100%!important;min-width:0!important;align-self:stretch!important;}
body:not(:has(.auth-split-marker)) [data-testid="stSidebar"] [role="radiogroup"] label{width:100%!important;max-width:none!important;min-height:2.45rem!important;align-items:center!important;box-sizing:border-box!important;}
body:not(:has(.auth-split-marker)) [data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked),
body:not(:has(.auth-split-marker)) [data-testid="stSidebar"] [role="radiogroup"] label[data-selected="true"]{
  background:#29425e!important;border:1px solid #3f5870!important;border-left:3px solid #ff964d!important;box-shadow:none!important;
}
body:not(:has(.auth-split-marker)) [data-testid="stSidebar"] .st-brand-shell{padding-bottom:.3rem!important;}
body:not(:has(.auth-split-marker)) [data-testid="stSidebar"] .sidebar-user{margin:0 0 .35rem!important;padding:.65rem .55rem!important;min-height:3.2rem!important;border-color:#39516b!important;}
body:not(:has(.auth-split-marker)) [data-testid="stSidebar"] .sidebar-user-copy b{line-height:1.35!important;}
body:not(:has(.auth-split-marker)) [data-testid="stSidebar"] .sidebar-user-copy small{line-height:1.35!important;margin-top:3px!important;}
body:not(:has(.auth-split-marker)) [data-testid="stSidebar"] .stButton button{min-height:2.25rem!important;box-shadow:none!important;}

/* Employee workspace: align breadcrumb, search, profile and action buttons. */
body:has(.workspace-dashboard-marker) [data-testid="stHorizontalBlock"]:has(.workspace-topline),
body:has(.workspace-dashboard-marker) .st-key-workspace_actionbar [data-testid="stHorizontalBlock"]{align-items:center!important;}
body:has(.workspace-dashboard-marker) .workspace-topline{font-size:.76rem!important;min-height:2.25rem!important;line-height:1.4!important;margin:0!important;}
body:has(.workspace-dashboard-marker) .workspace-topline strong{color:#092b55!important;}
body:has(.workspace-dashboard-marker) [data-testid="stHorizontalBlock"]:has(.workspace-topline) [data-baseweb="input"],
body:has(.workspace-dashboard-marker) [data-testid="stHorizontalBlock"]:has(.workspace-topline) [data-testid="stPopover"] button{height:2.3rem!important;min-height:2.3rem!important;border:1px solid #d6e0eb!important;border-radius:8px!important;background:#fff!important;}
body:has(.workspace-dashboard-marker) [data-testid="stHorizontalBlock"]:has(.workspace-topline) [data-testid="stTextInput"] input{height:2.15rem!important;min-height:2.15rem!important;}
body:has(.workspace-dashboard-marker) .st-key-workspace_actionbar{padding:.45rem .6rem!important;border:1px solid #d7e1ed!important;background:linear-gradient(100deg,#eef3f9 0%,#fff 48%)!important;border-radius:10px!important;box-shadow:0 2px 8px #13263d08!important;}
body:has(.workspace-dashboard-marker) .workspace-action-context{color:#123456!important;min-height:2.25rem!important;font-size:.77rem!important;}
body:has(.workspace-dashboard-marker) .st-key-workspace_actionbar button{min-height:2.25rem!important;height:auto!important;white-space:normal!important;box-shadow:none!important;}
body:has(.workspace-dashboard-marker) .st-key-workspace_actionbar button:not([kind="primary"]){background:#fff!important;border:1px solid #b7cbe0!important;color:#163957!important;}
body:has(.workspace-dashboard-marker) .st-key-workspace_actionbar button[kind="primary"]{background:#b94d13!important;border-color:#b94d13!important;}
body:has(.workspace-dashboard-marker) .st-key-workspace_actionbar button[kind="primary"]:hover{background:#9e410f!important;}
body:has(.workspace-dashboard-marker) .workspace-welcome{padding:3px 0 5px!important;margin:0!important;min-height:0!important;}
body:has(.workspace-dashboard-marker) .workspace-welcome h1{font-size:clamp(1.25rem,1.5vw,1.65rem)!important;line-height:1.23!important;margin:0 0 .28rem!important;color:#132f4f!important;}
body:has(.workspace-dashboard-marker) .workspace-welcome h1 :is(a.anchor-link,[data-testid="stHeadingLink"],a:has(svg)){display:none!important;}
body:has(.workspace-dashboard-marker) .workspace-welcome p{line-height:1.4!important;margin:0!important;}
body:has(.workspace-dashboard-marker) .workspace-role{background:#e9f1fa!important;border-color:#c7d8eb!important;color:#163957!important;}

/* Equal KPI rows, with restrained DataPattern accents instead of unstyled white blocks. */
body:has(.workspace-dashboard-marker) .workspace-kpi-grid{gap:.75rem!important;padding:0 0 .1rem!important;align-items:stretch;}
body:has(.workspace-dashboard-marker) .workspace-kpi{display:flex;flex-direction:column;box-sizing:border-box;min-height:6rem;height:100%;padding:.65rem .75rem!important;border:1px solid #d8e3ee;border-top:3px solid #1c4873;border-radius:10px!important;background:linear-gradient(180deg,#f3f7fb 0%,#fff 70%);box-shadow:0 3px 11px #13263d08;}
body:has(.workspace-dashboard-marker) .workspace-kpi:nth-child(1),body:has(.workspace-dashboard-marker) .workspace-kpi:nth-child(4){border-top-color:#d26621;background:linear-gradient(180deg,#fff5ec 0%,#fff 70%);}
body:has(.workspace-dashboard-marker) .workspace-kpi-top{align-items:center;min-height:1.65rem;color:#425a74;font-size:.74rem!important;gap:.4rem!important;}
body:has(.workspace-dashboard-marker) .workspace-kpi-symbol{display:grid;place-items:center;width:1.75rem!important;height:1.75rem!important;color:#315d88!important;background:#e9f1fa;border-radius:7px!important;font-size:1.05rem!important;line-height:1!important;}
body:has(.workspace-dashboard-marker) .workspace-kpi:nth-child(1) .workspace-kpi-symbol,body:has(.workspace-dashboard-marker) .workspace-kpi:nth-child(4) .workspace-kpi-symbol{background:#ffeadb;color:#b94d13!important;}
body:has(.workspace-dashboard-marker) .workspace-kpi-value{font-size:clamp(1.25rem,1.65vw,1.6rem)!important;margin:.22rem 0 .28rem!important;color:#143454;white-space:normal;line-height:1.2!important;}
body:has(.workspace-dashboard-marker) .workspace-kpi-note{margin-top:auto!important;line-height:1.4!important;min-height:1em!important;}

/* Panel rhythm, readable tables, correct control alignment and contained long filenames. */
body:has(.workspace-dashboard-marker) :is(.st-key-workspace_submissions,.st-key-workspace_delivery,.st-key-workspace_insights,.st-key-workspace_tasks,.st-key-workspace_trend){
  box-sizing:border-box!important;min-width:0!important;border:1px solid #d6e1ed!important;border-radius:11px!important;
  padding:.72rem!important;background:#fff!important;box-shadow:0 3px 10px #13263d09!important;
}
body:has(.workspace-dashboard-marker) :is(.st-key-workspace_submissions,.st-key-workspace_delivery,.st-key-workspace_insights,.st-key-workspace_tasks,.st-key-workspace_trend) [data-testid="stVerticalBlock"]{gap:.5rem!important;}
body:has(.workspace-dashboard-marker) .workspace-section-title{font-size:.94rem!important;color:#143454!important;line-height:1.4!important;margin:0!important;padding-left:.52rem;border-left:3px solid #e78039;}
body:has(.workspace-dashboard-marker) .st-key-workspace_submissions [role="radiogroup"]{width:100%!important;justify-content:flex-start;gap:.55rem!important;margin:0!important;padding:0 0 .15rem!important;border-bottom:1px solid #dfe6ef!important;}
body:has(.workspace-dashboard-marker) .st-key-workspace_submissions [role="radiogroup"] label{min-height:2rem!important;padding:.35rem .5rem!important;margin:0!important;}
body:has(.workspace-dashboard-marker) .st-key-workspace_submissions [role="radiogroup"] label:has(input:checked),body:has(.workspace-dashboard-marker) .st-key-workspace_submissions [role="radiogroup"] label[data-selected="true"]{background:#fff3e9!important;border-radius:6px 6px 0 0!important;border-bottom-color:#c65f1b!important;}
body:has(.workspace-dashboard-marker) .workspace-submission-table{margin:.15rem 0 0!important;border:1px solid #d9e3ed!important;border-radius:7px!important;max-width:100%;overflow-x:auto;}
body:has(.workspace-dashboard-marker) .workspace-submission-table table{font-size:.76rem!important;margin:0!important;}
body:has(.workspace-dashboard-marker) .workspace-submission-table th{background:#183957!important;color:#fff!important;font-size:.72rem!important;border-color:#35526b!important;padding:.52rem .6rem!important;text-align:left;}
body:has(.workspace-dashboard-marker) .workspace-submission-table td{padding:.38rem .6rem!important;line-height:1.3!important;border-color:#e2e9f0!important;vertical-align:middle!important;}
body:has(.workspace-dashboard-marker) .workspace-submission-table tr:nth-child(even) td{background:#f7f9fc;}
body:has(.workspace-dashboard-marker) .workspace-submission-table tr:hover td{background:#edf3fa!important;}
body:has(.workspace-dashboard-marker) .workspace-video-icon{background:#e6eff9;color:#315b81;width:1.4rem!important;height:1.4rem!important;}
body:has(.workspace-dashboard-marker) .workspace-submission-table :is(th:nth-child(4),td:nth-child(4)){text-align:right!important;}
body:has(.workspace-dashboard-marker) .workspace-status{vertical-align:middle!important;font-size:.68rem!important;border-radius:5px!important;line-height:1.3!important;}
body:has(.workspace-dashboard-marker) .st-key-workspace_submissions [data-testid="stHorizontalBlock"]{align-items:center!important;}
body:has(.workspace-dashboard-marker) :is(.st-key-workspace_submissions,.st-key-workspace_insights) [data-baseweb="select"]>div{min-height:2.3rem!important;background:#f9fbfd!important;border:1px solid #cddbe9!important;}
body:has(.workspace-dashboard-marker) :is(.st-key-workspace_submissions,.st-key-workspace_insights,.st-key-workspace_tasks,.st-key-workspace_trend) .stButton button{
  min-height:2.3rem!important;background:#edf3fa!important;color:#173d62!important;border:1px solid #b8cee4!important;box-shadow:none!important;
}
body:has(.workspace-dashboard-marker) :is(.st-key-workspace_submissions,.st-key-workspace_insights,.st-key-workspace_tasks,.st-key-workspace_trend) .stButton button:hover{background:#dceaf8!important;border-color:#83a5c6!important;}
body:has(.workspace-dashboard-marker) .workspace-insight-row{padding:.2rem 0!important;gap:.7rem!important;}
body:has(.workspace-dashboard-marker) .workspace-ring{width:4.5rem!important;height:4.5rem!important;background:conic-gradient(#d06424 var(--meter),#e2ebf4 0)!important;}
body:has(.workspace-dashboard-marker) .workspace-ring>div{width:3.75rem!important;height:3.75rem!important;}
body:has(.workspace-dashboard-marker) .workspace-feedback-preview{background:#eef4fa!important;border:1px solid #dee8f3!important;border-left:3px solid #4c7ba7!important;padding:.46rem .57rem!important;margin:0!important;}
body:has(.workspace-dashboard-marker) .workspace-feedback-preview p{line-height:1.4!important;-webkit-line-clamp:2;}
body:has(.workspace-dashboard-marker) .workspace-task-row{min-height:1.85rem!important;padding:.35rem 0!important;align-items:center!important;}
body:has(.workspace-dashboard-marker) .workspace-task-row:last-child{padding-bottom:.28rem!important;}
body:has(.workspace-dashboard-marker) .workspace-delivery-item{background:#f1f6fa!important;border-color:#dce7f0!important;border-top:2px solid #6d94b9!important;padding:.48rem .55rem!important;}
body:has(.workspace-dashboard-marker) .workspace-delivery-item:nth-child(even){border-top-color:#dc8b54!important;}
body:has(.workspace-dashboard-marker) :is([data-testid="stVegaLiteChart"],[data-testid="stArrowVegaLiteChart"]){padding:0!important;overflow:visible!important;}

/* Administrator: same card rhythm, compact deliberate chart padding and aligned headings. */
body:has(.admin-workspace-marker) [data-testid="stMainBlockContainer"] h1{font-size:1.6rem!important;line-height:1.25!important;margin:0!important;color:#143454!important;}
body:has(.admin-workspace-marker) [data-testid="stMainBlockContainer"] [data-testid="stCaptionContainer"] p{margin:0!important;line-height:1.4!important;}
body:has(.admin-workspace-marker) .st-key-admin_metrics [data-testid="stHorizontalBlock"]{align-items:stretch!important;}
body:has(.admin-workspace-marker) .st-key-admin_metrics [data-testid="stMetric"]{box-sizing:border-box;min-height:5.8rem!important;height:100%!important;display:flex!important;flex-direction:column!important;justify-content:center!important;gap:.35rem!important;border:1px solid #d8e3ee!important;border-top:3px solid #1c4873!important;border-radius:10px!important;background:linear-gradient(180deg,#f2f7fc,#fff 70%)!important;padding:.65rem .85rem!important;box-shadow:0 3px 10px #13263d08!important;}
body:has(.admin-workspace-marker) .st-key-admin_metrics [data-testid="stColumn"]:nth-child(1) [data-testid="stMetric"],
body:has(.admin-workspace-marker) .st-key-admin_metrics [data-testid="stColumn"]:nth-child(4) [data-testid="stMetric"]{border-top-color:#d26621!important;background:linear-gradient(180deg,#fff5ed,#fff 70%)!important;}
body:has(.admin-workspace-marker) [data-testid="stMetricLabel"] p{color:#425a74!important;font-weight:650!important;}
body:has(.admin-workspace-marker) [data-testid="stMetricValue"] div{color:#143454!important;font-weight:750!important;font-size:1.55rem!important;}
body:has(.admin-workspace-marker) :is(.st-key-admin_daily_activity,.st-key-admin_pipeline,.st-key-admin_quality){box-sizing:border-box;min-width:0!important;background:#fff!important;border:1px solid #d6e1ed!important;border-radius:11px!important;padding:.75rem!important;box-shadow:0 3px 10px #13263d08!important;}
body:has(.admin-workspace-marker) :is(.st-key-admin_daily_activity,.st-key-admin_pipeline,.st-key-admin_quality) [data-testid="stVerticalBlock"]{gap:.55rem!important;}
body:has(.admin-workspace-marker) :is(.admin-chart-title,.admin-panel-title){font-size:.95rem;color:#143454;font-weight:730;line-height:1.4;padding-left:.55rem;border-left:3px solid #e78039;margin:0!important;}
body:has(.admin-workspace-marker) :is([data-testid="stVegaLiteChart"],[data-testid="stArrowVegaLiteChart"]){box-sizing:border-box!important;border:0!important;padding:0!important;background:#fff!important;min-width:0!important;border-radius:6px!important;}
body:has(.admin-workspace-marker) .st-key-admin_quality [data-testid="stDataFrame"]{border:1px solid #dbe5ee!important;border-radius:7px!important;overflow:hidden!important;}
@media(max-width:1100px){
  body:has(.workspace-dashboard-marker) .workspace-kpi-grid{grid-template-columns:repeat(2,minmax(0,1fr));}
  body:has(.workspace-dashboard-marker) .workspace-kpi-value{font-size:1.4rem!important;}
}
@media(max-width:760px){
  body:has(:is(.workspace-dashboard-marker,.admin-workspace-marker)) [data-testid="stMainBlockContainer"]{padding:3.6rem .8rem 1rem!important;}
  body:has(.workspace-dashboard-marker) .workspace-welcome{align-items:flex-start;}
  body:has(.workspace-dashboard-marker) .workspace-kpi-grid{gap:.55rem!important;}
  body:has(.workspace-dashboard-marker) .workspace-kpi{min-height:5.5rem;}
  body:has(.workspace-dashboard-marker) .workspace-submission-table table{min-width:430px;}
  body:has(.admin-workspace-marker) .st-key-admin_metrics [data-testid="stHorizontalBlock"]{flex-wrap:wrap!important;}
}

/* Streamlit 1.x compensates Markdown paragraphs with a negative bottom margin.
   Custom dashboard HTML has no paragraph margin to compensate. Reset it only
   for these visual blocks so their reported height matches the actual content. */
body:has(.workspace-dashboard-marker) [data-testid="stMarkdownContainer"]:has(:is(
  .workspace-topline,.workspace-action-context,.workspace-welcome,.workspace-kpi-grid,
  .workspace-section-title,.workspace-submission-table,.workspace-insight-row,
  .workspace-feedback-preview,.workspace-task-row,.workspace-delivery-grid)){
  margin-bottom:0!important;
}
body:has(.admin-workspace-marker) [data-testid="stMainBlockContainer"] :is(
  [data-testid="stMarkdownContainer"],[data-testid="stCaptionContainer"]){
  margin-bottom:0!important;
}
body:not(:has(.auth-split-marker)) [data-testid="stSidebar"] [data-testid="stMarkdownContainer"]:has(:is(.st-brand-shell,.sidebar-caption,.sidebar-user)){
  margin-bottom:0!important;
}
body:not(:has(.auth-split-marker)) [data-testid="stSidebar"] :is(.st-key-employee_nav,.st-key-admin_nav,[data-testid="stRadio"]){width:100%!important;max-width:none!important;align-self:stretch!important;}
body:not(:has(.auth-split-marker)) [data-testid="stSidebar"] .sidebar-user-copy{flex:1;min-width:0;}
body:not(:has(.auth-split-marker)) [data-testid="stSidebar"] .sidebar-user-copy b{white-space:normal!important;overflow-wrap:anywhere;font-size:.82rem!important;}
body:not(:has(.auth-split-marker)) [data-testid="stSidebar"] .sidebar-user-copy small{white-space:normal!important;overflow-wrap:anywhere;}
body:not(:has(.auth-split-marker)) [data-testid="stSidebar"] [role="radiogroup"] label{min-height:2.25rem!important;padding:.34rem .58rem!important;}
body:not(:has(.auth-split-marker)) [data-testid="stSidebar"] .sidebar-user{margin-bottom:0!important;}
body:has(:is(.workspace-dashboard-marker,.admin-workspace-marker)) [data-testid="stMainBlockContainer"]{
  padding-top:3.35rem!important;
}
body:has(:is(.workspace-dashboard-marker,.admin-workspace-marker)) [data-testid="stMainBlockContainer"] [data-testid="stVerticalBlock"]{gap:.65rem!important;}
body:has(.workspace-dashboard-marker) .workspace-kpi{min-height:5.85rem;height:auto!important;padding:.52rem .68rem!important;}
body:has(.workspace-dashboard-marker) .workspace-kpi-top{min-height:1.4rem!important;}
body:has(.workspace-dashboard-marker) .workspace-kpi-symbol{width:1.5rem!important;height:1.5rem!important;}
body:has(.workspace-dashboard-marker) .workspace-kpi-value{margin:.18rem 0 .21rem!important;}
body:has(.workspace-dashboard-marker) .workspace-welcome{padding:0 0 2px!important;}
body:has(.workspace-dashboard-marker) :is(.st-key-workspace_submissions,.st-key-workspace_delivery,.st-key-workspace_insights,.st-key-workspace_tasks,.st-key-workspace_trend),
body:has(.workspace-dashboard-marker) :is(.st-key-workspace_submissions,.st-key-workspace_delivery,.st-key-workspace_insights,.st-key-workspace_tasks,.st-key-workspace_trend) [data-testid="stVerticalBlock"]{gap:.43rem!important;}
body:has(.workspace-dashboard-marker) :is(.st-key-workspace_submissions,.st-key-workspace_delivery,.st-key-workspace_insights,.st-key-workspace_tasks,.st-key-workspace_trend){padding:.63rem!important;}
body:has(.workspace-dashboard-marker) .workspace-submission-table td{padding:.31rem .55rem!important;}
body:has(.workspace-dashboard-marker) .workspace-feedback-preview{padding:.42rem .53rem!important;}
body:has(.workspace-dashboard-marker) .workspace-task-row{min-height:1.75rem!important;padding:.22rem 0!important;}
body:has(.admin-workspace-marker) :is(.st-key-admin_daily_activity,.st-key-admin_pipeline,.st-key-admin_quality){gap:.5rem!important;}

</style>
""", unsafe_allow_html=True)


# --------------------------------------------------
# DATABASE CONNECTION
# --------------------------------------------------

def get_connection():
    if not WAREHOUSE_ID:
        raise RuntimeError(
            "Set SPEAKTRACK_WAREHOUSE_ID in the app environment."
        )

    cfg = Config()
    host = cfg.host.replace("https://", "").replace("http://", "")

    return sql.connect(
        server_hostname=host,
        http_path=f"/sql/1.0/warehouses/{WAREHOUSE_ID}",
        credentials_provider=lambda: cfg.authenticate,
    )


def execute(query, params=None, fetch=False):
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(query, params or ())
            if fetch:
                return cursor.fetchall()
            return None
# --------------------------------------------------
# ANALYSIS AND FEEDBACK RETRIEVAL
# --------------------------------------------------

def _analysis_history_sql():
    return f"""
        WITH combined AS (
            SELECT video_id, emp_id, analysis_json, analyzed_at, 1 AS priority
            FROM {ANALYSIS_V2}
            UNION ALL
            SELECT video_id, emp_id, analysis_json, analyzed_at, 2 AS priority
            FROM {ANALYSIS}
        ), ranked AS (
            SELECT *, ROW_NUMBER() OVER (
                PARTITION BY video_id, emp_id
                ORDER BY priority, analyzed_at DESC
            ) AS rn
            FROM combined
        )
    """


def get_employee_analyses(emp_id):
    return execute(
        _analysis_history_sql() + """
        SELECT video_id, analysis_json, analyzed_at
        FROM ranked WHERE rn = 1 AND emp_id = ?
        ORDER BY analyzed_at DESC
        """, (emp_id,), fetch=True
    )


def get_all_analyses():
    return execute(
        _analysis_history_sql() + """
        SELECT video_id, emp_id, analysis_json, analyzed_at
        FROM ranked WHERE rn = 1
        ORDER BY analyzed_at DESC
        """, fetch=True
    )


def get_video_feedback(video_id):
    return execute(
        f"""
        SELECT category, observation, suggestion
        FROM {FEEDBACK_V2} f WHERE f.video_id = ?
        AND EXISTS (SELECT 1 FROM {ANALYSIS_V2} a
                    WHERE a.video_id = f.video_id AND a.emp_id = f.emp_id)
        UNION ALL
        SELECT category, observation, suggestion
        FROM {FEEDBACK} f WHERE f.video_id = ?
        AND NOT EXISTS (SELECT 1 FROM {ANALYSIS_V2} a
                        WHERE a.video_id = f.video_id AND a.emp_id = f.emp_id)
        ORDER BY category
        """, (video_id, video_id), fetch=True
    )


def parse_analysis(analysis_json):
    if isinstance(analysis_json, dict):
        return analysis_json

    return json.loads(analysis_json)



def _first_numeric(mapping, keys):
    """Return a real numeric metric from a saved analysis payload, if present."""
    if not isinstance(mapping, dict):
        return None
    for key in keys:
        value = mapping.get(key)
        if isinstance(value, dict):
            value = value.get("value", value.get("count", value.get("score")))
        try:
            if value is not None and value != "":
                return float(value)
        except (TypeError, ValueError):
            continue
    return None


def analysis_metric(analysis, keys):
    metrics = analysis.get("metrics", {}) if isinstance(analysis, dict) else {}
    value = _first_numeric(metrics, keys)
    if value is not None:
        return value
    return _first_numeric(analysis, keys)


def normalized_skill_scores(analysis):
    """Read the five stored category scores using their real V2 maxima.

    Do not infer missing scores from an overall score or stale nested metrics.
    Historical aliases are supported; each category is returned only once.
    """
    scores = analysis.get("scores", {}) if isinstance(analysis, dict) else {}
    specs = [
        ("Grammar", ("grammar",), 30),
        ("Vocabulary", ("vocabulary",), 20),
        ("Fluency", ("fluency",), 20),
        ("Filler-word control", ("filler_words", "filler_word_control"), 15),
        ("Repetition control", ("repetition", "repetitions"), 15),
    ]
    result = []
    for label, keys, maximum in specs:
        raw = _first_numeric(scores, keys)
        if raw is None or not 0.0 <= raw <= maximum:
            continue
        result.append((label, raw / maximum * 100.0, raw, maximum))
    return result


def render_saved_skill_grid(skills):
    """Render one progress track and one numeric score for each category."""
    cards = []
    for label, percent, raw, maximum in skills:
        safe_label = html.escape(label, quote=True)
        value = f"{raw:g}/{maximum:g}"
        cards.append(
            '<div class="performance-skill-item">'
            f'<div class="performance-skill-label"><span>{safe_label}</span>'
            f'<span class="performance-skill-value">{value}</span></div>'
            f'<div class="performance-skill-track" role="progressbar" '
            f'aria-label="{safe_label}" aria-valuemin="0" aria-valuemax="{maximum:g}" '
            f'aria-valuenow="{raw:g}" aria-valuetext="{value}">'
            f'<div class="performance-skill-fill" style="width:{percent:.4f}%"></div></div></div>'
        )
    st.markdown(
        '<div class="performance-skill-grid">' + "".join(cards) + '</div>',
        unsafe_allow_html=True,
    )


def get_employee_video_metadata(emp_id):
    """Return only the signed-in employee's uploaded-video metadata."""
    rows = execute(
        f"SELECT video_id, original_filename, upload_status, volume_path FROM {VIDEOS} WHERE emp_id = ? ORDER BY uploaded_at DESC",
        (emp_id,), fetch=True,
    ) or []
    return {row[0]: {"filename": row[1], "status": row[2], "volume_path": row[3]} for row in rows}


def render_page_header(title, subtitle):
    st.markdown(
        f'<div class="section-heading"><div><h3>{html.escape(title)}</h3>'
        f'<div class="section-subtitle">{html.escape(subtitle)}</div></div></div>',
        unsafe_allow_html=True,
    )

# --------------------------------------------------
# PASSWORD HASHING
# --------------------------------------------------

def hash_password(password, salt=None):
    salt = salt or secrets.token_bytes(16)

    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        600_000,
    )

    return f"{salt.hex()}${digest.hex()}"


def verify_password(password, stored_hash):
    try:
        salt_hex, digest_hex = stored_hash.split("$", 1)
        candidate = hash_password(password, bytes.fromhex(salt_hex))
        return hmac.compare_digest(
            candidate.split("$", 1)[1],
            digest_hex,
        )
    except (ValueError, TypeError):
        return False


# --------------------------------------------------
# INITIAL ADMIN ACCOUNT
# --------------------------------------------------

def initialize_admin():
    # Do not permit an open, default admin account.
    if not ADMIN_USERNAME or not ADMIN_PASSWORD:
        return

    rows = execute(
        f"SELECT user_id FROM {USERS} WHERE username = ? LIMIT 1",
        (ADMIN_USERNAME,),
        fetch=True,
    )

    if not rows:
        execute(
            f"""
            INSERT INTO {USERS}
            (user_id, username, password_hash, emp_id, name,
             team, role, created_at, is_active)
            VALUES (?, ?, ?, ?, ?, ?, 'ADMIN', current_timestamp(), true)
            """,
            (
                str(uuid.uuid4()),
                ADMIN_USERNAME,
                hash_password(ADMIN_PASSWORD),
                "ADMIN-001",
                "SpeakTrack Administrator",
                "Administration",
            ),
        )


# --------------------------------------------------
# SESSION STATE
# --------------------------------------------------

if "account" not in st.session_state:
    st.session_state.account = None

if "login_page" not in st.session_state:
    st.session_state.login_page = "Login"

if "analysis_job_runs" not in st.session_state:
    st.session_state.analysis_job_runs = {}


# --------------------------------------------------
# LOGIN / REGISTRATION
# --------------------------------------------------

def login(username, password):
    rows = execute(
        f"""
        SELECT user_id, username, password_hash, emp_id,
               name, team, role, is_active
        FROM {USERS}
        WHERE username = ?
        LIMIT 1
        """,
        (username.strip(),),
        fetch=True,
    )

    if not rows:
        return False

    row = rows[0]

    if not row[7] or not verify_password(password, row[2]):
        return False

    st.session_state.account = {
        "user_id": row[0],
        "username": row[1],
        "emp_id": row[3],
        "name": row[4],
        "team": row[5],
        "role": row[6],
    }
    return True


def register(username, password, emp_id, name, team):
    username = username.strip()
    emp_id = emp_id.strip()
    name = name.strip()

    if not all([username, password, emp_id, name, team.strip()]):
        return False, "Please complete every field."

    if len(password) < 10:
        return False, "Password must be at least 10 characters."

    if len(username) < 3:
        return False, "Username must contain at least 3 characters."

    existing = execute(
        f"""
        SELECT username FROM {USERS}
        WHERE username = ? OR emp_id = ?
        LIMIT 1
        """,
        (username, emp_id),
        fetch=True,
    )

    if existing:
        return False, "Username or employee ID already exists."

    execute(
        f"""
        INSERT INTO {USERS}
        (user_id, username, password_hash, emp_id, name,
         team, role, created_at, is_active)
        VALUES (?, ?, ?, ?, ?, ?, 'USER', current_timestamp(), true)
        """,
        (
            str(uuid.uuid4()),
            username,
            hash_password(password),
            emp_id,
            name,
            team.strip(),
        ),
    )

    return True, "Registration successful. Please log in."


# --------------------------------------------------
# UPLOAD VIDEO
# --------------------------------------------------


def save_video(uploaded_file, account):
    import os
    import tempfile
    import uuid
    import hashlib
    from pathlib import Path
    from databricks.sdk import WorkspaceClient

    video_id = str(uuid.uuid4())
    safe_name = Path(uploaded_file.name).name
    extension = Path(safe_name).suffix.lower()

    if extension not in {".mp4", ".mov", ".webm", ".m4v"}:
        raise ValueError("Supported formats: MP4, MOV, WEBM, M4V.")

    stored_name = f"{video_id}{extension}"

    employee_folder = hashlib.sha256(
        account["emp_id"].encode("utf-8")
    ).hexdigest()[:20]

    volume_root = (
        "/Volumes/speak-track-ai/speaktrack-ai/videos_uploaded"
    )
    directory = f"{volume_root}/{employee_folder}"
    destination = f"{directory}/{stored_name}"

    w = WorkspaceClient()
    temp_path = None
    file_size = 0

    try:
        # Create the employee directory in the Volume
        try:
            w.files.create_directory(directory)
        except Exception as exc:
            # Continue only if the directory already exists
            if "already exists" not in str(exc).lower():
                raise

        # Save temporarily, not under /Volumes
        with tempfile.NamedTemporaryFile(delete=False) as temp:
            temp_path = temp.name
            uploaded_file.seek(0)

            while True:
                chunk = uploaded_file.read(1024 * 1024)
                if not chunk:
                    break
                temp.write(chunk)
                file_size += len(chunk)

        # Upload through the Databricks SDK
        with open(temp_path, "rb") as video:
            w.files.upload(
                destination,
                video,
                overwrite=True
            )

        # Save metadata after successful upload
        execute(
            f"""
            INSERT INTO {VIDEOS}
            (video_id, emp_id, original_filename, stored_filename,
             volume_path, uploaded_at, file_size_bytes, upload_status)
            VALUES (?, ?, ?, ?, ?, current_timestamp(), ?, 'UPLOADED')
            """,
            (
                video_id,
                account["emp_id"],
                safe_name,
                stored_name,
                destination,
                file_size,
            ),
        )

    finally:
        if temp_path and os.path.exists(temp_path):
            os.remove(temp_path)

    return video_id

    
import tempfile
import subprocess
import wave
from databricks.sdk import WorkspaceClient

TRANSCRIPTS = "`speak-track-ai`.`speaktrack-ai`.`video_transcripts`"

logger = logging.getLogger("speaktrack.transcription")


def trigger_analysis_job(video_id, emp_id):
    """Submit the existing Databricks analysis job for a saved transcript."""
    w = WorkspaceClient()
    response = w.jobs.run_now(
        job_id=ANALYSIS_JOB_ID,
        notebook_params={
            "video_id": str(video_id),
            "emp_id": str(emp_id),
            "dry_run": "false",
            "allow_external_api": "true",
        },
    )

    run_id = getattr(response, "run_id", None)
    if run_id is None:
        raise RuntimeError(
            "Databricks accepted no run ID for the analysis workflow."
        )

    return run_id


def get_analysis_job_status(run_id):
    """Read the latest lifecycle/result state for a submitted workflow run."""
    run = WorkspaceClient().jobs.get_run(run_id=int(run_id))
    state = getattr(run, "state", None)

    return {
        "life_cycle_state": str(getattr(getattr(state, "life_cycle_state", None), "value", None) or "UNKNOWN"),
        "result_state": getattr(getattr(state, "result_state", None), "value", None),
        "state_message": getattr(state, "state_message", None),
    }


@st.cache_resource(show_spinner=False)
def load_whisper_model():
    """Load CrisperWhisper once per app process."""
    from crisperwhisper import CrisperWhisperModel

    logger.info("Loading CrisperWhisper small model on CPU")
    return CrisperWhisperModel(
        "small",
        backend="transformers",
        device="cpu",
    )


def transcribe_video(video_id, emp_id, volume_path, progress=None):
    """Download a stored video, extract audio, transcribe, and save to Delta."""

    def stage(message):
        logger.info("video_id=%s | %s", video_id, message)
        if progress is not None:
            progress.info(message)

    w = WorkspaceClient()

    with tempfile.TemporaryDirectory() as temp_dir:
        local_video = os.path.join(temp_dir, "video_input")
        local_audio = os.path.join(temp_dir, "audio.wav")

        # 1. Download the video from the Unity Catalog Volume via SDK.
        stage("Stage 1/5 — Downloading video from Unity Catalog...")
        started = time.time()
        response = w.files.download(volume_path)
        with open(local_video, "wb") as output:
            output.write(response.contents.read())
        logger.info("Video download completed in %.1f seconds", time.time() - started)

        # 2. Extract mono, 16 kHz WAV audio using FFmpeg.
        stage("Stage 2/5 — Extracting audio with FFmpeg...")
        ffmpeg_path = imageio_ffmpeg.get_ffmpeg_exe()
        subprocess.run(
            [
                ffmpeg_path,
                "-y",
                "-i", local_video,
                "-vn",
                "-ac", "1",
                "-ar", "16000",
                "-c:a", "pcm_s16le",
                local_audio,
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=900,
        )

        # 3. Read the WAV header to calculate audio duration.
        with wave.open(local_audio, "rb") as audio_file:
            sample_rate = audio_file.getframerate()
            frame_count = audio_file.getnframes()

        if sample_rate <= 0 or frame_count <= 0:
            raise ValueError("FFmpeg produced an empty or invalid audio file.")

        duration_seconds = frame_count / sample_rate
        logger.info("Extracted audio duration: %.1f seconds", duration_seconds)
        # Save extracted WAV permanently in Unity Catalog Volume
        audio_volume_path = (
            f"{volume_path.rsplit('/', 1)[0]}/{video_id}.wav"
        )

        stage("Saving extracted audio to Unity Catalog Volume...")

        with open(local_audio, "rb") as audio_file:
            w.files.upload(
                audio_volume_path,
                audio_file,
                overwrite=True
            )

        logger.info(
            "Extracted audio saved: %s",
            audio_volume_path
        )

        # 4. Load CrisperWhisper and request verbatim transcription.
        stage("Stage 3/5 — Loading CrisperWhisper. First load may take several minutes...")
        started = time.time()
        model = load_whisper_model()
        logger.info("Model loading completed in %.1f seconds", time.time() - started)

        stage(f"Stage 4/5 — Transcribing {duration_seconds / 60:.1f} minutes of audio. CPU processing may take time...")
        started = time.time()
        result = model.transcribe(
            local_audio,
            language="en",
            mode="verbatim",
            word_timestamps=True,
        )
        logger.info("Result type: %s", type(result))
        logger.info("Result attributes: %s", dir(result))
        logger.info("Result segments: %s", getattr(result, "segments", None))
        logger.info("Result words: %s", getattr(result, "words", None))
        transcript = (result.text or "").strip()
        language = getattr(result, "language", None) or "en"
        logger.info("Transcription completed in %.1f seconds", time.time() - started)

        if not transcript:
            raise RuntimeError(
                "The model returned an empty transcript. Check the audio and app logs."
            )

        # Extract word-level timestamps from CrisperWhisper
        def _word_prob(value):
            """Probability can be missing or explicitly None; fall back to 1.0."""
            if value is None:
                return 1.0
            try:
                return round(float(value), 3)
            except (TypeError, ValueError):
                return 1.0

        def _word_time(value):
            """Timestamps can also arrive as None; fall back to 0.0."""
            if value is None:
                return 0.0
            try:
                return round(float(value), 3)
            except (TypeError, ValueError):
                return 0.0

        raw_words = getattr(result, "words", None) or []
        word_timestamps = []
        for w_item in raw_words:
            if isinstance(w_item, dict):
                prob_value = w_item.get("probability")
                if prob_value is None:
                    prob_value = w_item.get("prob", 1.0)
                word_timestamps.append({
                    "word": str(w_item.get("word", "")).strip(),
                    "start": _word_time(w_item.get("start", 0.0)),
                    "end": _word_time(w_item.get("end", 0.0)),
                    "prob": _word_prob(prob_value),
                })
            else:
                prob_value = getattr(w_item, "probability", None)
                if prob_value is None:
                    prob_value = getattr(w_item, "prob", 1.0)
                word_timestamps.append({
                    "word": str(getattr(w_item, "word", "")).strip(),
                    "start": _word_time(getattr(w_item, "start", 0.0)),
                    "end": _word_time(getattr(w_item, "end", 0.0)),
                    "prob": _word_prob(prob_value),
                })

        word_timestamps_json = json.dumps(word_timestamps, ensure_ascii=False)

        # 5. Save transcript + word timestamps in Unity Catalog Delta table.
        stage("Stage 5/5 — Saving transcript to the Delta table...")
        execute(
            f"""
            INSERT INTO {TRANSCRIPTS}
            (video_id, emp_id, transcript_text,
             detected_language, audio_duration_seconds,
             word_timestamps_json, processing_status, error_message, created_at)
            VALUES (?, ?, ?, ?, ?, ?, 'COMPLETED', NULL,
                    current_timestamp())
            """,
            (
                video_id,
                emp_id,
                transcript,
                language,
                duration_seconds,
                word_timestamps_json,
            ),
        )

        return {
            "transcript": transcript,
            "language": language,
            "duration": duration_seconds,
        }


# --------------------------------------------------
# LOGIN SCREEN
# --------------------------------------------------

def _set_auth_page(view):
    st.session_state.login_page = view


def login_screen():
    """Split-screen access portal using the original login and registration handlers."""
    options = ("Login", "First-time Registration")
    if st.session_state.get("login_page") not in options:
        st.session_state.login_page = options[0]
    st.markdown('<span class="auth-split-marker" aria-hidden="true"></span>', unsafe_allow_html=True)
    left, right = st.columns([1, 1], gap="small")
    with left:
        with st.container(key="auth_left"):
            art = brand_image_uri(AUTH_ART_PATH)
            visual = (f'<img class="auth-illustration" src="{art}" alt="A professional practising a presentation with a microphone">' if art else '')
            st.markdown(
                f'<section class="auth-visual"><div class="auth-visual-brand">{brand_lockup(auth=True)}</div>'
                f'<div class="auth-visual-body">{visual}</div></section>',
                unsafe_allow_html=True,
            )
    with right:
        with st.container(key="auth_right"):
            with st.container(key="auth_form_panel"):
                if st.session_state.login_page == "Login":
                    st.markdown(
                        '<div class="auth-intro"><h1>Welcome to SpeakTrack AI</h1>'
                        '<p>An Enterprise Communication Practice &amp; AI Feedback Platform</p></div>',
                        unsafe_allow_html=True,
                    )
                    radio_layout = {"width": "stretch"} if "width" in inspect.signature(st.radio).parameters else {}
                    role_choice = st.radio(
                        "Login as", ["Employee", "Administrator"], horizontal=True,
                        key="auth_role", label_visibility="collapsed", **radio_layout,
                    )
                    with st.form("login_form", border=False):
                        st.markdown('<span class="auth-login-actions" aria-hidden="true"></span>', unsafe_allow_html=True)
                        username = st.text_input("Username", placeholder="Enter your username")
                        password = st.text_input("Password", type="password", placeholder="Enter your password")
                        submitted = st.form_submit_button(
                            "Sign in", use_container_width=True, type="primary"
                        )
                        st.form_submit_button("First time here? Register instead.", type="secondary",
                                              on_click=_set_auth_page, args=("First-time Registration",))
                    if submitted:
                        try:
                            if login(username, password):
                                account = st.session_state.account
                                expected_role = "ADMIN" if role_choice == "Administrator" else "USER"
                                if account["role"] != expected_role:
                                    st.session_state.account = None
                                    st.error("This account cannot use that login type.")
                                else:
                                    st.rerun()
                            else:
                                st.error("Invalid username or password.")
                        except Exception as exc:
                            st.error(f"Login failed. Check app configuration: {exc}")
                else:
                    st.markdown(
                        '<div class="auth-intro"><h1>Create your account</h1>'
                        '<p>Register with your employee details.</p></div>', unsafe_allow_html=True,
                    )
                    with st.form("register_form", border=False):
                        a, b = st.columns(2)
                        name = a.text_input("Full name")
                        emp_id = b.text_input("Employee ID")
                        team = a.text_input("Team")
                        username = b.text_input("Create username")
                        password = a.text_input("Create password", type="password")
                        confirm = b.text_input("Confirm password", type="password")
                        submitted = st.form_submit_button(
                            ":material/person_add: Create account", use_container_width=True, type="primary"
                        )
                    if submitted:
                        if password != confirm:
                            st.error("Passwords do not match.")
                        else:
                            try:
                                ok, message = register(username, password, emp_id, name, team)
                                (st.success if ok else st.error)(message)
                            except Exception as exc:
                                st.error(f"Registration failed: {exc}")
                    st.button(":material/arrow_back: Back to sign in", key="back_to_login",
                              use_container_width=True, on_click=_set_auth_page, args=("Login",))


# --------------------------------------------------
# PERSONALIZED COMMUNICATION PLANNING MODULE
# --------------------------------------------------

PLAN_TASK_TEMPLATES = {
    "JAM Speaking": [
        ("Explain a skill you want to master", "Speak continuously for one minute. Organize your answer with an opening, two supporting points and a closing."),
        ("Describe a challenge you solved", "Explain the situation, the action you took and the result. Keep your response structured and specific."),
        ("Why is teamwork important?", "Give your opinion, support it with a workplace example and finish with one practical takeaway."),
        ("Talk about a technology you use", "Describe what it does, how you use it and why it is useful. Avoid unnecessary repetition."),
    ],
    "Paragraph Writing": [
        ("Write about effective workplace communication", "Write 100–150 words with a clear topic sentence, supporting details and a concise conclusion."),
        ("Describe your professional goal", "Write 100–150 words. Use complete sentences, appropriate transitions and specific examples."),
        ("Summarize a recent learning experience", "Write 100–150 words explaining what you learned, how you applied it and what you would improve."),
    ],
    "Workplace Role-play": [
        ("Give a concise project update", "Imagine your manager asks for a project update. Explain progress, one challenge and your next action in 90 seconds."),
        ("Ask a colleague for clarification", "Practise asking clear, polite follow-up questions when a task requirement is unclear."),
        ("Explain a delay professionally", "Explain a work delay, its impact and your recovery plan using a calm and constructive tone."),
    ],
    "Vocabulary Practice": [
        ("Use five professional action words", "Choose five workplace action words and create one meaningful sentence for each."),
        ("Practise concise business phrases", "Write five short, professional phrases for meetings, updates and clarification requests."),
        ("Replace vague words with precise words", "Rewrite five vague sentences using specific, professional vocabulary."),
    ],
    "Presentation Practice": [
        ("Present an idea in two minutes", "Introduce the idea, explain two benefits and close with a clear recommendation."),
        ("Explain a process step by step", "Describe a familiar process in logical order. Use signposting phrases such as first, next and finally."),
        ("Summarize a meeting topic", "Deliver a short summary with the key point, supporting detail and proposed next step."),
    ],
}


def ensure_planning_tables():
    """Create the planning tables on first use; existing application tables are untouched."""
    if st.session_state.get("planning_tables_ready"):
        return
    execute(f"""CREATE TABLE IF NOT EXISTS {LEARNING_PLANS} (
        plan_id STRING, emp_id STRING, duration_days INT, skill_level STRING,
        focus_area STRING, status STRING, start_date DATE, end_date DATE,
        created_at TIMESTAMP
    ) USING DELTA""")
    execute(f"""CREATE TABLE IF NOT EXISTS {DAILY_TASKS} (
        task_id STRING, plan_id STRING, emp_id STRING, day_number INT,
        due_date DATE, task_type STRING, title STRING, prompt STRING,
        instructions STRING, target_skill STRING, estimated_minutes INT,
        status STRING, created_at TIMESTAMP, completed_at TIMESTAMP
    ) USING DELTA""")
    execute(f"""CREATE TABLE IF NOT EXISTS {SKILL_PROFILES} (
        profile_id STRING, emp_id STRING, skill_level STRING,
        overall_score DOUBLE, grammar_score DOUBLE, vocabulary_score DOUBLE,
        fluency_score DOUBLE, filler_score DOUBLE, focus_area STRING,
        assessed_at TIMESTAMP
    ) USING DELTA""")
    st.session_state.planning_tables_ready = True


def _score_value(raw, maximum):
    if isinstance(raw, dict):
        raw = raw.get("score", 0)
    try:
        value = float(raw or 0)
    except (TypeError, ValueError):
        return 0.0
    # Existing analysis stores category scores on their category-specific scales.
    return max(0.0, min(100.0, value / maximum * 100.0 if value <= maximum else value))


def assess_employee_skills(history):
    """Build a transparent score-based profile from the latest saved analysis."""
    latest = history[0] if history else None
    analysis = latest.get("analysis", {}) if latest else {}
    scores = analysis.get("scores", {}) if isinstance(analysis, dict) else {}
    category_specs = {
        "Grammar": ("grammar", 30),
        "Vocabulary": ("vocabulary", 20),
        "Fluency": ("fluency", 20),
        "Filler-word control": ("filler_words", 15),
    }
    normalized = {
        label: _score_value(scores.get(key, 0), maximum)
        for label, (key, maximum) in category_specs.items()
    }
    overall = float(latest.get("score", 0)) if latest else 0.0
    if not latest:
        level = "Beginner"
        focus = "Speaking confidence"
    else:
        level = "Beginner" if overall < 50 else "Intermediate" if overall < 75 else "Advanced"
        focus = min(normalized, key=normalized.get) if any(normalized.values()) else "Fluency"
    return {
        "level": level,
        "overall": overall,
        "grammar": normalized["Grammar"],
        "vocabulary": normalized["Vocabulary"],
        "fluency": normalized["Fluency"],
        "filler": normalized["Filler-word control"],
        "focus": focus,
        "has_analysis": bool(latest),
    }


def _task_sequence(focus, level):
    focus_map = {
        "Grammar": ["Paragraph Writing", "Workplace Role-play", "Vocabulary Practice"],
        "Vocabulary": ["Vocabulary Practice", "Paragraph Writing", "JAM Speaking"],
        "Fluency": ["JAM Speaking", "Presentation Practice", "Workplace Role-play"],
        "Filler-word control": ["JAM Speaking", "Presentation Practice", "Workplace Role-play"],
        "Speaking confidence": ["JAM Speaking", "Workplace Role-play", "Vocabulary Practice"],
    }
    sequence = focus_map.get(focus, ["JAM Speaking", "Paragraph Writing", "Workplace Role-play"])
    if level == "Beginner":
        return sequence + ["Vocabulary Practice"]
    if level == "Advanced":
        return ["Presentation Practice", "Workplace Role-play", "Paragraph Writing", "JAM Speaking"]
    return sequence + ["Presentation Practice"]


# ---- AI-assisted planning (optional; falls back to curated templates) ----
LLM_ENDPOINT = os.getenv("SPEAKTRACK_LLM_ENDPOINT", "")
AI_CHUNK_DAYS = 10
PLAN_FOCUS_OPTIONS = ["Grammar", "Vocabulary", "Fluency", "Filler-word control", "Speaking confidence"]


def _llm_chat(system_prompt, user_prompt, max_tokens=2500):
    """Query the Databricks Model Serving endpoint named in SPEAKTRACK_LLM_ENDPOINT."""
    from databricks.sdk import WorkspaceClient
    from databricks.sdk.service.serving import ChatMessage, ChatMessageRole
    response = WorkspaceClient().serving_endpoints.query(
        name=LLM_ENDPOINT,
        messages=[
            ChatMessage(role=ChatMessageRole.SYSTEM, content=system_prompt),
            ChatMessage(role=ChatMessageRole.USER, content=user_prompt),
        ],
        max_tokens=max_tokens,
        temperature=0.4,
    )
    return response.choices[0].message.content


def build_plan_context(history):
    """Measured facts from saved analyses that the AI may use (no raw transcripts)."""
    if not history:
        return {}
    latest = history[0]
    analysis = latest.get("analysis", {})
    context = {
        "recent_scores": [round(float(h["score"])) for h in history[:3]],
        "filler_words": analysis_metric(analysis, ("filler_word_count", "filler_words_count", "filler_count")),
        "repetitions": analysis_metric(analysis, ("repetition_count", "repetitions_count", "repeated_word_count")),
        "pauses": analysis_metric(analysis, ("pause_count", "pauses_count", "long_pause_count")),
        "words_per_minute": analysis_metric(analysis, ("words_per_minute", "wpm")),
    }
    context = {k: v for k, v in context.items() if v is not None}
    try:
        rows = get_video_feedback(latest["video_id"]) or []
    except Exception:
        logger.exception("Could not load feedback for plan context")
        rows = []
    context["saved_feedback"] = [
        {"area": str(r[0]), "observation": str(r[1])[:200], "suggestion": str(r[2] or "")[:200]}
        for r in rows[:4]
    ]
    return context


def _parse_ai_tasks(text, allowed_days):
    start, end = text.find("["), text.rfind("]")
    if start < 0 or end <= start:
        raise ValueError("No JSON array in model response")
    parsed = {}
    for item in json.loads(text[start:end + 1]):
        try:
            day = int(item["day"])
            task_type = str(item["task_type"]).strip()
            title = str(item["title"]).strip()[:90]
            instructions = str(item["instructions"]).strip()[:400]
            prompt = str(item.get("prompt") or title).strip()[:260]
            minutes = max(3, min(20, int(item.get("minutes", 8))))
        except (KeyError, TypeError, ValueError):
            continue
        if day not in allowed_days or task_type not in PLAN_TASK_TEMPLATES or not title or not instructions:
            continue
        parsed[day] = (task_type, title, prompt, instructions, minutes)
    return parsed


def ai_generate_tasks(profile, duration_days, context, progress=None, days=None, update_note=None, completed_titles=None):
    """Ask the LLM for daily tasks in blocks of 10 days (all days, or only `days` when re-planning).
    Any block that fails is left to the curated templates."""
    system_prompt = (
        "You are a workplace communication coach creating a daily practice plan. "
        "Return ONLY a JSON array, no commentary. Describe only observable speaking and writing behaviour. "
        "Never comment on personality, intelligence, confidence or professional suitability, and never give medical or speech-disorder advice."
    )
    allowed_types = list(PLAN_TASK_TEMPLATES.keys())
    day_list = sorted(days) if days else list(range(1, duration_days + 1))
    tasks, used_titles = {}, list(completed_titles or [])
    for offset in range(0, len(day_list), AI_CHUNK_DAYS):
        block = day_list[offset:offset + AI_CHUNK_DAYS]
        position = block[-1] / duration_days
        phase = ("Foundation: short structured exercises" if position <= .25 else
                 "Skill building: varied activities on the focus area" if position <= .5 else
                 "Applied communication: workplace scenarios, longer responses" if position <= .75 else
                 "Independent practice and review: apply feedback, final practice cycle")
        payload = {
            "learner": {"level": profile["level"], "focus_area": profile["focus"],
                        "category_scores_percent": {"grammar": round(profile["grammar"]), "vocabulary": round(profile["vocabulary"]),
                                                    "fluency": round(profile["fluency"]), "filler_word_control": round(profile["filler"])},
                        "latest_analysis": context},
            "plan": {"total_days": duration_days, "write_days": block, "phase": phase},
            "rules": [
                f"task_type must be one of {allowed_types}",
                "one task per day, 5-15 minutes, doable alone without equipment",
                "each task needs a concrete workplace prompt and a measurable target (for example: fewer than 3 filler words in 60 seconds)",
                "difficulty rises gradually; do not repeat these earlier titles: " + "; ".join(used_titles[-15:]),
            ],
            "output_format": [{"day": block[0], "task_type": "JAM Speaking", "title": "short title",
                               "prompt": "what to speak or write about", "instructions": "how to do it and the target", "minutes": 8}],
        }
        if update_note:
            payload["plan_update"] = update_note
            payload["rules"].append("this is an update to a plan already in progress: target the areas that changed and build on completed work")
        try:
            tasks.update(_parse_ai_tasks(_llm_chat(system_prompt, json.dumps(payload, ensure_ascii=False)), set(block)))
        except Exception:
            logger.exception("AI plan block for days %s-%s failed; templates will be used for these days", block[0], block[-1])
        used_titles.extend(tasks[d][1] for d in block if d in tasks)
        if progress:
            progress(min(offset + len(block), len(day_list)), len(day_list))
    return tasks


def _template_task(profile, sequence, day):
    """Curated task for a plan day: (task_type, title, prompt, instructions, minutes)."""
    task_type = sequence[(day - 1) % len(sequence)]
    templates = PLAN_TASK_TEMPLATES[task_type]
    title, instructions = templates[(day - 1) % len(templates)]
    # Increase practice complexity gradually while retaining achievable daily tasks.
    if profile["level"] == "Beginner":
        minutes = 5 if task_type == "Vocabulary Practice" else 8
    elif profile["level"] == "Intermediate":
        minutes = 10 if task_type in ("Presentation Practice", "JAM Speaking") else 8
    else:
        minutes = 12 if task_type in ("Presentation Practice", "JAM Speaking") else 10
    if day > 7:
        instructions += " Include one specific example and review your response for clarity."
    if day > 21:
        instructions += " Finish with a concise summary and one improvement you will apply next time."
    return task_type, title, title, instructions, minutes


def record_skill_profile(emp_id, profile):
    execute(f"""INSERT INTO {SKILL_PROFILES}
        (profile_id, emp_id, skill_level, overall_score, grammar_score, vocabulary_score,
         fluency_score, filler_score, focus_area, assessed_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, current_timestamp())""",
        (str(uuid.uuid4()), emp_id, profile["level"], profile["overall"], profile["grammar"],
         profile["vocabulary"], profile["fluency"], profile["filler"], profile["focus"]))


def load_plan_baseline(emp_id):
    """The most recent saved skill snapshot: what the plan was last built or reviewed against."""
    rows = execute(f"""SELECT skill_level, overall_score, grammar_score, vocabulary_score,
        fluency_score, filler_score, focus_area, assessed_at
        FROM {SKILL_PROFILES} WHERE emp_id = ? ORDER BY assessed_at DESC LIMIT 1""",
        (emp_id,), fetch=True)
    return rows[0] if rows else None


def compute_plan_review(profile, baseline, history):
    """Return before/after changes when a newer analysis exists than the plan's last snapshot, else None."""
    if not baseline or not history:
        return None
    latest_at = pd.to_datetime(history[0].get("date"), utc=True, errors="coerce")
    snapshot_at = pd.to_datetime(baseline[7], utc=True, errors="coerce")
    if pd.isna(latest_at) or pd.isna(snapshot_at) or latest_at <= snapshot_at:
        return None

    def _num(value):
        try:
            return float(value or 0)
        except (TypeError, ValueError):
            return 0.0

    rows = [
        ("Overall score", _num(baseline[1]), profile["overall"]),
        ("Grammar", _num(baseline[2]), profile["grammar"]),
        ("Vocabulary", _num(baseline[3]), profile["vocabulary"]),
        ("Fluency", _num(baseline[4]), profile["fluency"]),
        ("Filler-word control", _num(baseline[5]), profile["filler"]),
    ]
    return {"rows": [(label, before, now, now - before) for label, before, now in rows],
            "overall_delta": profile["overall"] - _num(baseline[1])}


def adapt_plan(account, plan_id, duration_days, tasks, profile, use_ai=False, context=None, update_note=None, progress=None):
    """Re-target the REMAINING tasks of the active plan. Completed tasks are never changed."""
    ensure_planning_tables()
    pending = [t for t in tasks if t[8] != "COMPLETED"]
    if not pending:
        return 0
    emp_id = account["emp_id"]
    ai_tasks = {}
    if use_ai and LLM_ENDPOINT:
        try:
            ai_tasks = ai_generate_tasks(profile, duration_days, context or {}, progress,
                                         days=[t[1] for t in pending], update_note=update_note,
                                         completed_titles=[str(t[4]) for t in tasks if t[8] == "COMPLETED"])
        except Exception:
            logger.exception("AI plan update failed; using templates")
    st.session_state.last_plan_ai_count = len(ai_tasks)
    sequence = _task_sequence(profile["focus"], profile["level"])
    execute(f"UPDATE {LEARNING_PLANS} SET skill_level = ?, focus_area = ? WHERE plan_id = ? AND emp_id = ?",
            (profile["level"], profile["focus"], plan_id, emp_id))
    record_skill_profile(emp_id, profile)
    for task in pending:
        task_type, title, prompt, instructions, minutes = ai_tasks.get(task[1]) or _template_task(profile, sequence, task[1])
        execute(f"""UPDATE {DAILY_TASKS} SET task_type = ?, title = ?, prompt = ?, instructions = ?,
            target_skill = ?, estimated_minutes = ?
            WHERE task_id = ? AND emp_id = ? AND status <> 'COMPLETED'""",
            (task_type, title, prompt, instructions, profile["focus"], minutes, task[0], emp_id))
    return len(pending)


def generate_personalized_plan(account, profile, duration_days, use_ai=False, context=None, progress=None):
    """Generate a progressive, score-driven plan (AI-assisted when enabled, curated templates otherwise)."""
    ensure_planning_tables()
    ai_tasks = {}
    if use_ai and LLM_ENDPOINT:
        try:
            ai_tasks = ai_generate_tasks(profile, duration_days, context or {}, progress)
        except Exception:
            logger.exception("AI plan generation failed; using templates")
    st.session_state.last_plan_ai_count = len(ai_tasks)
    emp_id = account["emp_id"]
    plan_id = str(uuid.uuid4())
    start_date = datetime.now(timezone.utc).date()
    end_date = start_date + timedelta(days=duration_days - 1)

    # Keep one active plan per employee. Older plans remain available for reporting.
    execute(f"UPDATE {LEARNING_PLANS} SET status = 'SUPERSEDED' WHERE emp_id = ? AND status = 'ACTIVE'", (emp_id,))
    execute(f"""INSERT INTO {LEARNING_PLANS}
        (plan_id, emp_id, duration_days, skill_level, focus_area, status, start_date, end_date, created_at)
        VALUES (?, ?, ?, ?, ?, 'ACTIVE', ?, ?, current_timestamp())""",
        (plan_id, emp_id, duration_days, profile["level"], profile["focus"], start_date, end_date))
    execute(f"""INSERT INTO {SKILL_PROFILES}
        (profile_id, emp_id, skill_level, overall_score, grammar_score, vocabulary_score,
         fluency_score, filler_score, focus_area, assessed_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, current_timestamp())""",
        (str(uuid.uuid4()), emp_id, profile["level"], profile["overall"], profile["grammar"],
         profile["vocabulary"], profile["fluency"], profile["filler"], profile["focus"]))

    sequence = _task_sequence(profile["focus"], profile["level"])
    for day in range(1, duration_days + 1):
        task_type, title, prompt, instructions, minutes = ai_tasks.get(day) or _template_task(profile, sequence, day)
        execute(f"""INSERT INTO {DAILY_TASKS}
            (task_id, plan_id, emp_id, day_number, due_date, task_type, title, prompt,
             instructions, target_skill, estimated_minutes, status, created_at, completed_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'PENDING', current_timestamp(), NULL)""",
            (str(uuid.uuid4()), plan_id, emp_id, day, start_date + timedelta(days=day - 1),
             task_type, title, prompt, instructions, profile["focus"], minutes))
    return plan_id


def load_active_plan(emp_id):
    rows = execute(f"""SELECT plan_id, duration_days, skill_level, focus_area, start_date, end_date
        FROM {LEARNING_PLANS} WHERE emp_id = ? AND status = 'ACTIVE'
        ORDER BY created_at DESC LIMIT 1""", (emp_id,), fetch=True)
    return rows[0] if rows else None


def load_plan_tasks(plan_id):
    # Column 9 (prompt) is appended last so existing index positions are unchanged.
    return execute(f"""SELECT task_id, day_number, due_date, task_type, title, instructions,
        target_skill, estimated_minutes, status, prompt
        FROM {DAILY_TASKS} WHERE plan_id = ? ORDER BY day_number""",
        (plan_id,), fetch=True) or []


# ---- Learning plan UI helpers ----
def _plan_bar(percent):
    percent = max(0.0, min(100.0, float(percent)))
    return f'<div class="plan-bar"><div class="plan-bar-fill" style="width:{percent:.0f}%"></div></div>'


def _plan_kpi(label, value, foot, small=False):
    size = " sm" if small else ""
    return (f'<div class="kpi-card"><div class="kpi-label">{html.escape(label)}</div>'
            f'<div class="kpi-value{size}">{html.escape(str(value))}</div>'
            f'<div class="kpi-foot">{html.escape(foot)}</div></div>')


def _render_plan_create(account, profile, history, active_plan):
    left, right = st.columns([1.25, 1], gap="large")
    with left:
        render_page_header("Build your communication plan", "Choose a duration and focus area. Tasks are scheduled one per day.")
        duration = st.radio("Plan duration", [30, 60], horizontal=True,
                            format_func=lambda x: f"{x}-day plan", key="plan_duration_choice")
        default_focus = PLAN_FOCUS_OPTIONS.index(profile["focus"]) if profile["focus"] in PLAN_FOCUS_OPTIONS else len(PLAN_FOCUS_OPTIONS) - 1
        focus = st.selectbox("Focus area", PLAN_FOCUS_OPTIONS, index=default_focus, key="plan_focus_choice",
                             help="Recommended from your lowest-scoring category. You can choose a different focus.")
        use_ai = st.toggle("AI-personalised tasks", value=bool(LLM_ENDPOINT), disabled=not LLM_ENDPOINT, key="plan_use_ai",
                           help="Writes each daily task from your saved analysis results. Falls back to the standard task library if unavailable.")
        if not LLM_ENDPOINT:
            st.caption("AI personalisation is off until a language-model endpoint is configured for this app. The standard task library will be used.")
        if active_plan:
            st.caption("Creating a new plan replaces your current active plan. Your completed-task history is kept.")
        if st.button("Generate My Personalized Plan", type="primary", use_container_width=True, key="generate_plan_btn"):
            chosen = dict(profile, focus=focus)
            bar = st.progress(0.0, text="Preparing your plan…")

            def _update(done, total):
                bar.progress(done / total, text=f"Designing your tasks… day {done} of {total}")

            new_plan_id = generate_personalized_plan(
                account, chosen, duration, use_ai=bool(use_ai and LLM_ENDPOINT),
                context=build_plan_context(history) if (use_ai and LLM_ENDPOINT) else None, progress=_update)
            bar.empty()
            ai_count = st.session_state.get("last_plan_ai_count", 0)
            note = f"Your {duration}-day learning plan has been created."
            if use_ai and LLM_ENDPOINT:
                note += f" {ai_count} of {duration} tasks were personalised by AI; the rest use the standard task library."
            st.session_state.plan_notice = note
            st.session_state.active_plan_id = new_plan_id
            st.rerun()
    with right:
        render_page_header("Skill snapshot", "Category scores from your latest saved analysis")
        if profile["has_analysis"]:
            rows = "".join(
                f'<div class="skill-label"><span>{label}</span><span>{value:.0f}%</span></div>{_plan_bar(value)}'
                for label, value in (("Grammar", profile["grammar"]), ("Vocabulary", profile["vocabulary"]),
                                     ("Fluency", profile["fluency"]), ("Filler-word control", profile["filler"])))
            st.markdown(f'<div class="section-card">{rows}</div>', unsafe_allow_html=True)
        else:
            st.info("Complete your first video analysis to see your skill snapshot. You can still start a beginner plan.")
        mix = " · ".join(dict.fromkeys(_task_sequence(focus, profile["level"])))
        st.markdown(
            f'<div class="section-card"><b>What your plan includes</b>'
            f'<ul class="plan-list"><li>One short task per day (about 5–15 minutes)</li>'
            f'<li>Practice mix: {html.escape(mix)}</li>'
            f'<li>Difficulty increases gradually through the plan</li></ul></div>',
            unsafe_allow_html=True)


def _render_plan_today(account, tasks):
    today = datetime.now(timezone.utc).date()
    pending_due = [r for r in tasks if r[8] != "COMPLETED" and str(r[2])[:10] <= today.isoformat()]
    if pending_due:
        task = pending_due[0]
        label = "Today's task" if str(task[2])[:10] == today.isoformat() else "Pending task"
        practice = str(task[9]).strip() if len(task) > 9 and task[9] else ""
        prompt_html = (f'<div class="task-prompt"><span>PRACTICE PROMPT</span>{html.escape(practice)}</div>'
                       if practice and practice != str(task[4]) else "")
        st.markdown(
            f'<div class="section-card task-card"><div class="chip-row"><span class="chip">{html.escape(label.upper())}</span>'
            f'<span class="chip soft">Day {task[1]}</span><span class="chip soft">{html.escape(str(task[3]))}</span>'
            f'<span class="chip soft">{task[7]} min</span></div><h3>{html.escape(str(task[4]))}</h3>'
            f'<p>{html.escape(str(task[5]))}</p>{prompt_html}'
            f'<div class="task-focus">Focus skill: {html.escape(str(task[6]))}</div></div>', unsafe_allow_html=True)
        if st.button("Mark Task Complete", type="primary", use_container_width=True, key="complete_today_task"):
            execute(f"UPDATE {DAILY_TASKS} SET status = 'COMPLETED', completed_at = current_timestamp() WHERE task_id = ? AND emp_id = ?", (task[0], account["emp_id"]))
            st.success("Task marked as completed.")
            st.rerun()
    elif all(r[8] == "COMPLETED" for r in tasks):
        st.success("You have completed every task in this plan. Renew your plan to keep practising.")
    else:
        st.success("No task is due today. Your next tasks are listed below.")
    upcoming = [r for r in tasks if r[8] != "COMPLETED" and r not in pending_due[:1]][:3]
    if upcoming:
        render_page_header("Up next", "Your next scheduled tasks")
        body = "".join(f"<tr><td>Day {r[1]}</td><td>{html.escape(str(r[2])[:10])}</td><td>{html.escape(str(r[4]))}</td><td>{html.escape(str(r[3]))}</td></tr>" for r in upcoming)
        st.markdown(f'<div class="dp-table-wrap"><table class="dp-table"><thead><tr><th>Day</th><th>Due</th><th>Task</th><th>Type</th></tr></thead><tbody>{body}</tbody></table></div>', unsafe_allow_html=True)


def _render_plan_task_list(tasks):
    choice = st.radio("Show tasks", ["Upcoming", "Completed", "All"], horizontal=True, key="plan_task_filter", label_visibility="collapsed")
    rows = [r for r in tasks if choice == "All" or (choice == "Completed") == (r[8] == "COMPLETED")]
    if not rows:
        st.info(f"No {choice.lower()} tasks to show.")
        return
    body = "".join(
        f"<tr><td>{r[1]}</td><td>{html.escape(str(r[2])[:10])}</td><td>{html.escape(str(r[4]))}</td>"
        f"<td>{html.escape(str(r[3]))}</td><td>{r[7]} min</td>"
        f"<td><span class='status {'done' if r[8] == 'COMPLETED' else 'todo'}'>{'Completed' if r[8] == 'COMPLETED' else 'Pending'}</span></td></tr>"
        for r in rows)
    st.markdown(f'<div class="dp-table-wrap tall"><table class="dp-table"><thead><tr><th>Day</th><th>Due</th><th>Task</th><th>Type</th><th>Time</th><th>Status</th></tr></thead><tbody>{body}</tbody></table></div>', unsafe_allow_html=True)
    st.caption(f"{len(rows)} task(s) shown")


def _render_plan_roadmap(tasks):
    phases = [
        ("Foundation", "Build consistency with short, structured exercises."),
        ("Skill building", "Practise your primary improvement area with varied activities."),
        ("Applied communication", "Use workplace scenarios and longer responses."),
        ("Independent practice", "Apply feedback and improve clarity and confidence."),
        ("Review and consolidation", "Demonstrate progress through a final practice cycle."),
    ]
    total, body, current_set = len(tasks), "", False
    for i, (name, objective) in enumerate(phases):
        first, last = total * i // 5 + 1, total * (i + 1) // 5
        if last < first:
            continue
        in_phase = [t for t in tasks if first <= t[1] <= last]
        done = sum(1 for t in in_phase if t[8] == "COMPLETED")
        if done == len(in_phase):
            state, cls = "Completed", "done"
        elif not current_set:
            state, cls, current_set = "In progress", "active", True
        else:
            state, cls = "Upcoming", "todo"
        body += (f"<tr><td>Day {first}–{last}</td><td><b>{html.escape(name)}</b></td><td>{html.escape(objective)}</td>"
                 f"<td>{done} / {len(in_phase)}</td><td><span class='status {cls}'>{state}</span></td></tr>")
    st.markdown(f'<div class="dp-table-wrap"><table class="dp-table"><thead><tr><th>Days</th><th>Milestone</th><th>Objective</th><th>Tasks done</th><th>Status</th></tr></thead><tbody>{body}</tbody></table></div>', unsafe_allow_html=True)
    st.caption("Your roadmap is divided into five progressive practice cycles. Tasks are scheduled daily.")


def _render_plan_review(account, profile, history, review, active_plan, tasks):
    plan_id, duration, plan_level, plan_focus, _start, _end = active_plan
    pending = [t for t in tasks if t[8] != "COMPLETED"]
    recommended = profile["focus"]
    delta = review["overall_delta"]
    body = "".join(
        f"<tr><td><b>{html.escape(label)}</b></td><td>{before:.0f}</td><td>{now:.0f}</td>"
        f"<td><span class='status {'done' if change > 0.5 else 'active' if change < -0.5 else 'todo'}'>"
        f"{'▲ ' if change > 0.5 else '▼ ' if change < -0.5 else '● '}{change:+.0f}</span></td></tr>"
        for label, before, now, change in review["rows"])
    with st.container(border=True):
        st.markdown(
            f'<span class="chip">PLAN REVIEW</span><h3 style="margin:8px 0 2px">A new analysis is available</h3>'
            f'<div class="section-subtitle">Your latest session scored {profile["overall"]:.0f}/100 ({delta:+.0f} since your plan was last reviewed). '
            f'Compare the results and choose whether to adjust your {len(pending)} remaining tasks.</div>'
            f'<div class="dp-table-wrap"><table class="dp-table"><thead><tr><th>Category</th><th>Before</th><th>Now</th><th>Change</th></tr></thead>'
            f'<tbody>{body}</tbody></table></div>', unsafe_allow_html=True)
        notes = []
        if recommended != plan_focus:
            notes.append(f"Your lowest-scoring area is now <b>{html.escape(recommended)}</b> (current plan focus: {html.escape(str(plan_focus))}).")
        else:
            notes.append(f"Your lowest-scoring area is still <b>{html.escape(str(plan_focus))}</b>.")
        if profile["level"] != plan_level:
            notes.append(f"Skill level: {html.escape(str(plan_level))} → <b>{html.escape(profile['level'])}</b>.")
        st.markdown('<div class="review-note">' + " ".join(notes) + " Completed tasks and your progress are kept; only unfinished tasks change.</div>", unsafe_allow_html=True)
        focus = plan_focus
        if recommended != plan_focus:
            focus = st.radio("Focus for the remaining tasks", [recommended, plan_focus], horizontal=True, key="adapt_focus_choice",
                             format_func=lambda f: f"{f} (recommended)" if f == recommended else f"{f} (keep current)")
        use_ai = False
        if LLM_ENDPOINT:
            use_ai = st.toggle("AI-personalise the remaining tasks", value=True, key="adapt_use_ai",
                               help="Rewrites the unfinished tasks from your newest results. Falls back to the standard task library if unavailable.")
        no_effect = focus == plan_focus and profile["level"] == plan_level and not use_ai
        if no_effect:
            st.caption("Your focus area and level are unchanged, so the standard task library would give the same tasks. "
                       "Turn on AI personalisation (when configured) to re-tune the remaining tasks to your new scores.")
        c1, c2 = st.columns(2)
        update = c1.button("Update remaining tasks", type="primary", use_container_width=True, disabled=no_effect, key="adapt_plan_btn")
        keep = c2.button("Keep current plan", use_container_width=True, key="keep_plan_btn")
        if update:
            chosen = dict(profile, focus=focus)
            note = {"reason": "a newer analysis is available",
                    "focus_change": f"{plan_focus} -> {focus}",
                    "score_changes_points": {label: round(change) for label, _b, _n, change in review["rows"]},
                    "completed_tasks": len(tasks) - len(pending)}
            bar = st.progress(0.0, text="Preparing your update…")

            def _update(done, total):
                bar.progress(done / total, text=f"Re-designing your remaining tasks… {done} of {total}")

            count = adapt_plan(account, plan_id, duration, tasks, chosen, use_ai=use_ai,
                               context=build_plan_context(history) if use_ai else None, update_note=note, progress=_update)
            bar.empty()
            message = f"Updated {count} remaining tasks. Focus: {focus}."
            if use_ai:
                message += f" {st.session_state.get('last_plan_ai_count', 0)} of {count} were personalised by AI; the rest use the standard task library."
            st.session_state.plan_notice = message
            st.rerun()
        if keep:
            record_skill_profile(account["emp_id"], dict(profile, focus=plan_focus))
            st.session_state.plan_notice = "Plan kept as it is. You will be prompted to review it again after your next analysis."
            st.rerun()


def render_learning_plan(account, history):
    st.title("Personalized learning plan")
    st.caption("A structured communication development plan based on your latest saved analysis.")
    try:
        ensure_planning_tables()
        notice = st.session_state.pop("plan_notice", None)
        if notice:
            st.success(notice)
        profile = assess_employee_skills(history)
        active_plan = load_active_plan(account["emp_id"])
        tasks, completed = [], 0
        if active_plan:
            plan_id, duration, level, focus, start_date, end_date = active_plan
            tasks = load_plan_tasks(plan_id)
            completed = sum(1 for row in tasks if row[8] == "COMPLETED")
        total = len(tasks)
        percent = completed / max(total, 1) * 100

        k1, k2, k3, k4 = st.columns(4, gap="medium")
        k1.markdown(_plan_kpi("Skill level", profile["level"], "From your latest analysis" if profile["has_analysis"] else "Starter profile"), unsafe_allow_html=True)
        k2.markdown(_plan_kpi("Latest score", f"{profile['overall']:.0f}/100" if profile["has_analysis"] else "Not assessed",
                              "Most recent saved session" if profile["has_analysis"] else "Upload a video to begin"), unsafe_allow_html=True)
        k3.markdown(_plan_kpi("Primary focus", profile["focus"], "Lowest-scoring category" if profile["has_analysis"] else "Recommended starting point", small=True), unsafe_allow_html=True)
        k4.markdown(_plan_kpi("Plan progress", f"{completed} / {total} tasks" if active_plan else "No active plan",
                              f"{percent:.0f}% complete" if active_plan else "Create a plan below", small=not active_plan), unsafe_allow_html=True)

        if active_plan:
            st.markdown(
                f'<div class="section-card plan-summary"><div class="plan-summary-head"><div>'
                f'<span class="chip">ACTIVE PLAN</span><h3>{duration}-day plan · {html.escape(str(focus))}</h3>'
                f'<div class="section-subtitle">Level: {html.escape(str(level))} · {html.escape(str(start_date))} to {html.escape(str(end_date))}</div></div>'
                f'<div class="plan-pct">{percent:.0f}%</div></div>{_plan_bar(percent)}'
                f'<div class="section-subtitle">{completed} of {total} tasks completed · {total - completed} remaining</div></div>',
                unsafe_allow_html=True)
            if profile["has_analysis"] and any(row[8] != "COMPLETED" for row in tasks):
                try:
                    plan_review = compute_plan_review(profile, load_plan_baseline(account["emp_id"]), history)
                except Exception:
                    logger.exception("Could not compare plan with latest analysis")
                    plan_review = None
                if plan_review:
                    _render_plan_review(account, profile, history, plan_review, active_plan, tasks)
        else:
            if not profile["has_analysis"]:
                st.info("Complete your first video analysis to personalize the learning plan. You can still start a beginner plan based on the initial profile.")
            else:
                st.info("You do not have an active learning plan yet. Choose a duration to create your personalized roadmap.")

        if active_plan:
            today_tab, tasks_tab, roadmap_tab, create_tab = st.tabs(["Today", "All tasks", "Roadmap", "Renew plan"])
            with today_tab:
                if tasks:
                    _render_plan_today(account, tasks)
                else:
                    st.info("No tasks found for this plan.")
            with tasks_tab:
                if tasks:
                    _render_plan_task_list(tasks)
                else:
                    st.info("No tasks found for this plan.")
            with roadmap_tab:
                if tasks:
                    _render_plan_roadmap(tasks)
                else:
                    st.info("Your roadmap will appear after you generate a plan.")
        else:
            (create_tab,) = st.tabs(["Create plan"])
        with create_tab:
            _render_plan_create(account, profile, history, active_plan)
    except Exception as exc:
        logger.exception("Personalized learning plan failed")
        st.error(f"Could not load the learning planner: {type(exc).__name__}: {exc}")
        st.caption("Check that the app service principal has CREATE TABLE, MODIFY and SELECT permissions on the configured Unity Catalog schema.")


# --------------------------------------------------
# EMPLOYEE WORKSPACE - SEPARATE SIDEBAR PAGES
# --------------------------------------------------

def load_employee_history(emp_id):
    rows = get_employee_analyses(emp_id)
    history = []
    for row in rows or []:
        try:
            data = parse_analysis(row[1])
            score = data.get("overall_score")
            if score is None or data.get("assessment_status", "COMPLETED") != "COMPLETED":
                continue
            try:
                score = float(score)
            except (TypeError, ValueError):
                score = 0.0
            history.append({
                "video_id": row[0],
                "analysis": data,
                "date": row[2],
                "score": score,
                "level": data.get("performance_level", "Not available"),
            })
        except Exception:
            logger.exception("Could not parse analysis for video %s", row[0])
    return history


def weekly_progress_frame(history):
    points = []
    for item in history:
        value = item.get("date")
        if value is None:
            continue
        try:
            stamp = pd.to_datetime(value, utc=True, errors="coerce")
            if pd.isna(stamp):
                continue
            day = stamp.date()
            monday = day - timedelta(days=day.weekday())
            points.append({"Week starting": pd.Timestamp(monday), "Score": item["score"]})
        except Exception:
            continue
    if not points:
        return pd.DataFrame(columns=["Week", "Average score"])
    frame = pd.DataFrame(points)
    weekly = (frame.groupby("Week starting", as_index=False)["Score"]
                   .mean()
                   .sort_values("Week starting"))
    weekly["Average score"] = weekly["Score"].round(1)
    weekly["Week"] = weekly["Week starting"].dt.strftime("%b %d")
    return weekly[["Week", "Average score"]]


def render_score_chart(chart, height=285):
    """Readable light-theme score chart (same data, same colours as before)."""
    data = chart.reset_index()
    if "Date" not in data.columns:
        data = data.rename(columns={data.columns[0]: "Date"})
    available_columns = [c for c in ("Score", "Previous session")
                         if c in data.columns and data[c].notna().any()]
    if data.empty or not available_columns:
        st.caption("No score trend is available for this period.")
        return
    long = data.melt(id_vars="Date", value_vars=available_columns,
                     var_name="Series", value_name="Value").dropna(subset=["Value"])
    long["Date"] = pd.to_datetime(long["Date"], utc=True, errors="coerce")
    long["Value"] = pd.to_numeric(long["Value"], errors="coerce")
    long = long.dropna(subset=["Date", "Value"])
    if long.empty:
        st.caption("No dated score trend is available.")
        return
    available_columns = [c for c in available_columns if c in set(long["Series"])]
    series_colors = {"Score": "#ef741f", "Previous session": "#3B82F6"}
    ink = "#172B4D"
    grid = "#E3EAF3"
    compact = height < 120
    plot = (
        alt.Chart(long)
        .mark_line(strokeWidth=2.6, point=alt.OverlayMarkDef(size=75, filled=True))
        .encode(
            x=alt.X("Date:T", title=None, axis=alt.Axis(format="%b %d", labelColor=ink, labelFontSize=10 if compact else 12, labelOverlap="greedy", tickCount=3 if compact else alt.Undefined, grid=False, domainColor=grid, tickColor=grid)),
            y=alt.Y("Value:Q", title=None if compact else "Score", scale=alt.Scale(domain=[0, 100]), axis=alt.Axis(labelColor=ink, titleColor=ink, labelFontSize=10 if compact else 12, titleFontSize=12, gridColor=grid, domain=False, tickCount=3 if compact else 5)),
            color=alt.Color("Series:N", scale=alt.Scale(domain=available_columns, range=[series_colors[c] for c in available_columns]),
                            legend=None if compact and len(available_columns) == 1 else alt.Legend(orient="bottom", title=None, labelColor=ink, labelFontSize=12, symbolType="stroke")),
            tooltip=[alt.Tooltip("Date:T", format="%d %b %Y"), alt.Tooltip("Series:N"), alt.Tooltip("Value:Q", title="Score", format=".1f")],
        )
        .properties(height=height)
        .configure(background="#FFFFFF")
        .configure_view(strokeWidth=0)
    )
    st.altair_chart(plot, use_container_width=True, theme=None)


def render_hero(name, subtitle="Track • Analyze • Improve your communication skills with SpeakTrack AI"):
    safe_name = html.escape(str(name or "there"))
    safe_subtitle = html.escape(str(subtitle))
    heights = [12, 22, 15, 30, 19, 27, 13, 23, 16, 31, 18, 25, 12]
    bars = "".join(f'<span style="height:{h}px"></span>' for h in heights)
    st.markdown(
        f'<section class="hero-banner"><div class="hero-copy"><h1>Welcome back, {safe_name}!</h1>'
        f'<p>{safe_subtitle}</p></div><div class="hero-brand"><div class="hero-mic">🎙️</div>'
        f'<div>SpeakTrack AI</div><div class="waveform">{bars}</div></div></section>',
        unsafe_allow_html=True,
    )


def render_top_header(account, selected_page):
    home = selected_page == "🏠 Dashboard"
    title = EMPLOYEE_NAV_ICONS.get(selected_page, ("dashboard", selected_page))[1]
    if home:
        left, search, right = st.columns([1.45, 1.8, .55])
    else:
        left, right = st.columns([5, 1])
    with left:
        st.markdown(
            f'<div class="workspace-topline">DataPattern <span> / </span> SpeakTrack AI <span> / </span><strong>{html.escape(title)}</strong></div>',
            unsafe_allow_html=True,
        )
    if home:
        with search:
            st.text_input("Search sessions", placeholder="Search by video name or ID…",
                          key="global_session_search", label_visibility="collapsed")
    with right:
        if home:
            with st.popover(":material/person: Profile", use_container_width=True):
                st.markdown(f"**{html.escape(str(account.get('name') or 'Employee'))}**")
                st.caption(f"{account.get('emp_id') or '—'} · {account.get('team') or 'Team not set'}")
                st.button(":material/settings: Account settings", key="top_profile_settings", use_container_width=True,
                          on_click=lambda: st.session_state.update(employee_nav="⚙️ Settings"))
                if st.button(":material/refresh: Refresh page", key="page_refresh", use_container_width=True):
                    st.rerun()
        else:
            with st.popover(":material/more_horiz:", use_container_width=True):
                if st.button(":material/refresh: Refresh page", key="page_refresh", use_container_width=True):
                    st.rerun()
    if home:
        with st.container(key="workspace_actionbar"):
            info, record_col, upload_col, settings_col = st.columns([2.05, 1.2, 1.15, .8], gap="small")
            with info:
                st.markdown('<div class="workspace-action-context"><span class="workspace-context-dot"></span>Communication workspace</div>', unsafe_allow_html=True)
            record_col.button(":material/videocam: Record practice video", key="workspace_record",
                              use_container_width=True, type="primary",
                              on_click=open_workspace_page, args=("📝 Transcription", "Record video"))
            upload_col.button(":material/upload: Upload recording", key="workspace_upload",
                              use_container_width=True, on_click=open_workspace_page,
                              args=("📝 Transcription", "Upload video"))
            settings_col.button(":material/settings: Settings", key="workspace_settings",
                                use_container_width=True, on_click=open_workspace_page, args=("⚙️ Settings",))


def _metric_display(analysis, keys, suffix=""):
    value = analysis_metric(analysis, keys)
    if value is None:
        return "—"
    return f"{value:g}{suffix}"


def render_coach_insight(latest):
    if not latest:
        st.info("AI Coach insights will appear after your first completed communication analysis.")
        return
    try:
        rows = get_video_feedback(latest["video_id"]) or []
    except Exception:
        logger.exception("Could not load AI coach insight")
        rows = []
    if not rows:
        st.info("No saved AI feedback is available for the latest session yet.")
        return
    strengths = [r for r in rows if str(r[0]).lower() in ("strength", "strengths")]
    improvements = [r for r in rows if "improvement" in str(r[0]).lower()]
    suggestions = [r for r in rows if str(r[0]).lower() in ("suggestion", "recommendation", "next step")]
    parts = [
        '<div class="insight-card"><span class="insight-pill">AI COACH INSIGHT</span>',
        '<h3>Personalised session guidance</h3>',
        f'<p class="muted">Based on your latest saved session · {html.escape(str(latest["score"]))}/100</p>',
    ]
    if strengths:
        parts.append(f'<p><b>What is working well</b><br>{html.escape(str(strengths[0][1]))}</p>')
    if improvements:
        parts.append(f'<p><b>Opportunity to improve</b><br>{html.escape(str(improvements[0][1]))}</p>')
    if suggestions and suggestions[0][2]:
        parts.append(f'<p><b>Next action</b><br>{html.escape(str(suggestions[0][2]))}</p>')
    elif improvements and improvements[0][2]:
        parts.append(f'<p><b>Recommended action</b><br>{html.escape(str(improvements[0][2]))}</p>')
    parts.append('</div>')
    st.markdown(''.join(parts), unsafe_allow_html=True)


def render_recent_sessions(account, history):
    if not history:
        st.caption("Completed speaking sessions will appear here.")
        return
    try:
        metadata = get_employee_video_metadata(account["emp_id"])
    except Exception:
        logger.exception("Could not load employee video metadata")
        metadata = {}
    rows = []
    for item in history:
        analysis = item.get("analysis", {})
        meta = metadata.get(item["video_id"], {})
        rows.append({
            "Date": str(item.get("date") or "—")[:10],
            "Video": str(meta.get("filename") or item["video_id"]),
            "Video ID": str(item["video_id"]),
            "Score": round(float(item["score"]), 1),
            "Filler words": _metric_display(analysis, ("filler_word_count", "filler_words_count", "filler_count")),
            "Repetitions": _metric_display(analysis, ("repetition_count", "repetitions_count", "repeated_word_count")),
            "Pauses": _metric_display(analysis, ("pause_count", "pauses_count", "long_pause_count")),
        })
    query = str(st.session_state.get("global_session_search") or "").strip().lower()
    if query:
        rows = [r for r in rows if query in r["Video"].lower() or query in r["Video ID"].lower()]
    if not rows:
        st.info("No sessions match your search.")
        return
    st.dataframe(rows, use_container_width=True, hide_index=True,
                 height=min(245, 44 + len(rows) * 36), column_config={
                     "Video ID": None,
                     "Score": st.column_config.NumberColumn("Score", format="%.1f/100"),
                 })
    st.caption(f"{len(rows)} completed session(s) · Open Transcription to view the saved video and transcript.")


def render_analysis_tracker(account, history, scope):
    emp = account["emp_id"]
    with st.expander("Analysis status & refresh", expanded=False):
        try:
            rows = execute(f"""SELECT v.video_id,v.original_filename,
                EXISTS(SELECT 1 FROM {TRANSCRIPTS} t WHERE t.video_id=v.video_id AND t.emp_id=v.emp_id AND upper(t.processing_status)='COMPLETED') AS ready
                FROM {VIDEOS} v WHERE v.emp_id=? ORDER BY v.uploaded_at DESC""", (emp,), fetch=True) or []
            if not rows:
                st.caption("No uploaded videos yet."); return
            names = {r[0]:r[1] for r in rows}
            vid = st.selectbox("Speaking session", list(names),format_func=lambda x:f"{names[x]} · {x[:8]}",key=scope+"_track")
            ready = next(r[2] for r in rows if r[0]==vid)
            saved = next((h for h in history if h["video_id"]==vid),None)
            if saved: st.success(f'Saved score: {saved["score"]:.1f}/100')
            elif not ready: st.info("Waiting for transcription.")
            else: st.info("Transcript saved. Score pending; analysis typically takes 2–5 minutes.")
            if st.button("Refresh scores from tables",key=scope+"_refresh"): st.rerun()
            if not ready or saved: return
            run_id = st.session_state.analysis_job_runs.get(vid)
            # Recover submitted runs across sessions, using exact employee/video parameters.
            try:
                runs = WorkspaceClient().jobs.list_runs(job_id=ANALYSIS_JOB_ID,expand_tasks=True)
                for run in runs:
                    params = getattr(getattr(run,"overriding_parameters",None),"notebook_params",None) or {}
                    if str(params.get("video_id"))==str(vid) and str(params.get("emp_id"))==str(emp):
                        run_id = run.run_id; break
                if not run_id:
                    st.caption("No matching run could be verified. Retry is disabled to avoid duplicate jobs."); return
                status = get_analysis_job_status(run_id)
                st.caption(f'Job: {status["life_cycle_state"]} · {status["result_state"] or "Pending"}')
                terminal = status["life_cycle_state"] in ("TERMINATED","SKIPPED","INTERNAL_ERROR")
                if terminal:
                    st.warning("Job ended without a visible score. Refresh first; a review-required assessment may not have a score.")
                    if st.button("Restart analysis",key=scope+"_retry"):
                        fresh = execute(f"SELECT 1 FROM {ANALYSIS_V2} WHERE video_id=? AND emp_id=? LIMIT 1",(vid,emp),fetch=True)
                        if fresh: st.rerun()
                        if get_analysis_job_status(run_id)["life_cycle_state"] not in ("TERMINATED","SKIPPED","INTERNAL_ERROR"): return
                        st.session_state.analysis_job_runs[vid]=trigger_analysis_job(vid,emp)
                        st.rerun()
            except Exception:
                st.caption("Job status unavailable. Refresh or contact your administrator; retry disabled.")
        except Exception:
            logger.exception("Analysis tracker failed")
            st.warning("Session status temporarily unavailable.")

def open_workspace_page(page, video_mode=None, feedback_id=None):
    st.session_state.employee_nav = page
    if video_mode:
        st.session_state.workspace_video_mode = video_mode
    if feedback_id:
        st.session_state.workspace_feedback_id = feedback_id


def load_workspace_snapshot(account, history):
    """Read-only dashboard summary. Missing or inaccessible data stays unknown."""
    emp = account["emp_id"]
    metadata, durations, tasks, plan = None, None, None, None
    try:
        metadata = get_employee_video_metadata(emp)
    except Exception:
        logger.exception("Dashboard upload metadata unavailable")
    try:
        rows = execute(
            f"""SELECT video_id, MAX(audio_duration_seconds)
                FROM {TRANSCRIPTS}
                WHERE emp_id = ? AND upper(processing_status) = 'COMPLETED'
                    AND audio_duration_seconds > 0
                GROUP BY video_id""",
            (emp,), fetch=True,
        ) or []
        durations = {}
        for video_id, seconds in rows:
            try:
                seconds = float(seconds)
                if 0 < seconds < float("inf"):
                    durations[video_id] = seconds
            except (TypeError, ValueError):
                continue
    except Exception:
        logger.exception("Dashboard practice duration unavailable")
    try:
        # Read the same adaptive-plan records used by the existing Learning Plan page.
        from adaptive_plan import load_active_plan as load_adaptive_active_plan
        tables = make_tables(CATALOG, SCHEMA)
        plan = load_adaptive_active_plan(execute, tables, emp)
        tasks = []
        if plan:
            task_rows = execute(
                f"""SELECT title, status, due_date FROM {tables['tasks']}
                    WHERE plan_id = ? AND emp_id = ? ORDER BY day_number""",
                (plan["plan_id"], emp), fetch=True,
            ) or []
            tasks = [{"title": r[0], "status": r[1], "due": r[2]} for r in task_rows]
    except Exception:
        tasks = None
        logger.exception("Dashboard learning task summary unavailable")
    saved = {h["video_id"]: h for h in history}
    entries = []
    for vid in dict.fromkeys([*(metadata or {}), *saved]):
        analysis = saved.get(vid)
        meta = (metadata or {}).get(vid, {})
        entries.append({
            "id": vid, "name": str(meta.get("filename") or vid),
            "score": analysis.get("score") if analysis else None,
            "status": "Evaluated" if analysis else "Awaiting score",
            "duration": (durations or {}).get(vid),
            "analysis": analysis,
        })
    return metadata, durations, tasks, plan, entries


def format_practice_duration(seconds):
    if seconds is None:
        return "—"
    value = int(round(seconds))
    hours, minute_seconds = divmod(value, 3600)
    minutes, secs = divmod(minute_seconds, 60)
    return f"{hours}h {minutes}m" if hours else f"{minutes}m {secs:02d}s"


def workspace_kpi(label, value, note, symbol):
    return (f'<div class="workspace-kpi"><div class="workspace-kpi-top"><span>{html.escape(label)}</span>'
            f'<span class="workspace-kpi-symbol" aria-hidden="true">{html.escape(symbol)}</span></div>'
            f'<div class="workspace-kpi-value">{html.escape(str(value))}</div>'
            f'<div class="workspace-kpi-note">{html.escape(str(note))}</div></div>')


def render_workspace_submissions(entries, metadata_available):
    st.markdown('<div class="workspace-section-title">Practice &amp; video submissions</div>', unsafe_allow_html=True)
    filter_name = st.radio("Submission status", ["All submissions", "Evaluated", "Awaiting score"],
                           horizontal=True, key="workspace_submissions_filter", label_visibility="collapsed")
    query = str(st.session_state.get("global_session_search") or "").strip().lower()
    visible = [row for row in entries if
               (filter_name == "All submissions" or row["status"] == filter_name)
               and (not query or query in row["name"].lower() or query in str(row["id"]).lower())]
    if not metadata_available:
        st.caption("Upload inventory unavailable. Showing saved assessments only.")
    if not visible:
        st.info("No matching video submissions." if query or entries else "Record or upload a video to get started.")
        return
    # The table contains real filenames, transcript durations, and persisted scores only.
    parts = ['<div class="workspace-submission-table"><table><thead><tr>'
             '<th>Session name</th><th>Duration</th><th>Status</th><th>Score</th>'
             '</tr></thead><tbody>']
    shown = visible[:6]
    for row in shown:
        safe_name = html.escape(row["name"], quote=True)
        status_cls = "evaluated" if row["status"] == "Evaluated" else "waiting"
        score_text = f'{row["score"]:.1f}/100' if row["score"] is not None else "—"
        parts.append(f'<tr><td><div class="workspace-session-cell"><span class="workspace-video-icon" aria-hidden="true">▶</span>'
                     f'<span class="workspace-session-name" title="{safe_name}">{safe_name}</span></div></td>'
                     f'<td>{format_practice_duration(row["duration"])}</td>'
                     f'<td><span class="workspace-status {status_cls}">{row["status"]}</span></td>'
                     f'<td class="workspace-score">{score_text}</td></tr>')
    parts.append('</tbody></table></div>')
    st.markdown("".join(parts), unsafe_allow_html=True)
    if len(visible) > len(shown):
        st.caption(f"Showing {len(shown)} of {len(visible)} matching sessions. Open Transcription for the full library.")
    choice_col, action_col = st.columns([3, 1.35], gap="small")
    lookup = {r["id"]: r for r in visible}
    with choice_col:
        selected = st.selectbox("Open session", list(lookup), key="workspace_open_session",
                                format_func=lambda v: lookup[v]["name"], label_visibility="collapsed")
    with action_col:
        row = lookup[selected]
        if row["analysis"]:
            st.button("View AI report", key="workspace_open_report", use_container_width=True,
                      on_click=open_workspace_page, args=("🤖 AI Feedback", None, selected))
        else:
            st.button("Open submissions", key="workspace_open_submission", use_container_width=True,
                      on_click=open_workspace_page, args=("📝 Transcription", "Upload video"))


def render_workspace_insights(latest):
    st.markdown('<div class="workspace-section-title">Communication insights</div>', unsafe_allow_html=True)
    if not latest:
        st.caption("Your skill scores will appear after a completed assessment.")
        st.button("Open AI feedback", key="workspace_insight_empty", use_container_width=True,
                  on_click=open_workspace_page, args=("🤖 AI Feedback",))
        return
    skills = normalized_skill_scores(latest["analysis"])
    if skills:
        by_label = {r[0]: r for r in skills}
        chosen = st.selectbox("Assessment category", list(by_label), key="workspace_insight_skill",
                              index=list(by_label).index("Fluency") if "Fluency" in by_label else 0,
                              label_visibility="collapsed")
        label, pct, raw, maximum = by_label[chosen]
        st.markdown(
            f'<div class="workspace-insight-row"><div class="workspace-ring" style="--meter:{pct:.3f}%">'
            f'<div><strong>{pct:.0f}%</strong><small>{raw:g}/{maximum:g}</small></div></div>'
            f'<div class="workspace-insight-copy"><b>{html.escape(label)}</b>'
            f'<span>Latest completed assessment</span><small>{html.escape(str(latest.get("level") or "Not available"))} · overall {latest["score"]:.1f}/100</small></div></div>',
            unsafe_allow_html=True,
        )
    else:
        st.caption("Category scores are not available for the latest assessment.")
    try:
        feedback = get_video_feedback(latest["video_id"]) or []
    except Exception:
        feedback = []
        logger.exception("Dashboard saved feedback unavailable")
    if feedback:
        row = next((r for r in feedback if "improvement" in str(r[0]).lower()), feedback[0])
        text = str(row[1] or row[2] or "").strip()
        if text:
            st.markdown(f'<div class="workspace-feedback-preview"><b>Saved feedback</b>'
                        f'<p title="{html.escape(text, quote=True)}">{html.escape(text)}</p></div>', unsafe_allow_html=True)
    st.button("View full AI feedback", key="workspace_insight_report", use_container_width=True,
              on_click=open_workspace_page, args=("🤖 AI Feedback", None, latest["video_id"]))


def render_workspace_tasks(tasks, plan):
    st.markdown('<div class="workspace-section-title">Personalized learning tasks</div>', unsafe_allow_html=True)
    if tasks is None:
        st.caption("Learning task summary is unavailable.")
    elif not plan:
        st.caption("Create your personalized learning plan to see assigned tasks here.")
    elif not tasks:
        st.caption("No tasks have been assigned to your plan yet.")
    else:
        pending = [x for x in tasks if str(x["status"]).upper() == "PENDING"]
        completed = [x for x in tasks if str(x["status"]).upper() == "COMPLETED"]
        display = (pending + [x for x in tasks if x not in pending])[:3]
        parts = []
        for task in display:
            state = str(task["status"] or "Unknown").upper()
            state_cls = "evaluated" if state == "COMPLETED" else "waiting"
            name = html.escape(str(task["title"] or "Learning task"), quote=True)
            parts.append(f'<div class="workspace-task-row"><span class="workspace-task-name" title="{name}">{name}</span>'
                         f'<span class="workspace-status {state_cls}">{html.escape(state.title())}</span></div>')
        st.markdown("".join(parts), unsafe_allow_html=True)
    st.button("Open learning plan", key="workspace_plan_button", use_container_width=True,
              on_click=open_workspace_page, args=("🎯 Learning Plan",))


def render_workspace_delivery(latest):
    st.markdown('<div class="workspace-section-title">Speech delivery metrics</div>', unsafe_allow_html=True)
    if not latest:
        st.caption("Measured delivery metrics will appear when your first analysis is complete.")
        return
    analysis = latest["analysis"]
    fields = [
        ("Speaking pace", ("words_per_minute", "wpm"), " WPM"),
        ("Filler words", ("filler_word_count", "filler_words_count", "filler_count"), ""),
        ("Repetitions", ("repetition_count", "repetitions_count", "repeated_word_count"), ""),
        ("Pauses", ("pause_count", "pauses_count", "long_pause_count"), ""),
    ]
    items = "".join(
        f'<div class="workspace-delivery-item"><small>{html.escape(label)}</small>'
        f'<b>{html.escape(_metric_display(analysis, keys, suffix))}</b></div>'
        for label, keys, suffix in fields
    )
    st.markdown(f'<div class="workspace-delivery-grid">{items}</div>', unsafe_allow_html=True)


def render_overview(account, history):
    st.markdown('<span class="workspace-dashboard-marker" aria-hidden="true"></span>', unsafe_allow_html=True)
    metadata, durations, tasks, plan, entries = load_workspace_snapshot(account, history)
    latest = history[0] if history else None
    name = html.escape(str(account.get("name") or "Employee"))
    st.markdown(f'<div class="workspace-welcome"><div><h1>Welcome back, {name}</h1>'
                '<p>Practice speaking, track your progress and review evidence-based feedback.</p></div>'
                '<span class="workspace-role">Employee workspace</span></div>', unsafe_allow_html=True)
    if metadata is not None:
        upload_count = len(metadata)
        evaluated = sum(vid in {item["video_id"] for item in history} for vid in metadata)
        upload_note = f"{evaluated} evaluated · {upload_count - evaluated} awaiting score"
    else:
        upload_count, upload_note = "—", "Upload inventory unavailable"
    if durations is not None:
        # Sum the measured durations of distinct employee recordings.
        practice = format_practice_duration(sum(durations.values())) if durations else "—"
        practice_note = f"{len(durations)} recordings with measured duration" if durations else "No measured duration yet"
    else:
        practice, practice_note = "—", "Duration unavailable"
    avg = sum(x["score"] for x in history) / len(history) if history else None
    plan_value = f'{sum(str(x["status"]).upper() == "COMPLETED" for x in tasks)}/{len(tasks)}' if tasks is not None and plan else "—"
    plan_note = "Tasks completed" if tasks is not None and plan else ("No learning plan yet" if tasks is not None else "Task summary unavailable")
    items = [
        ("Total practice time", practice, practice_note, "timer"),
        ("Video submissions", upload_count, upload_note, "video_library"),
        ("Average communication score", f"{avg:.1f}/100" if avg is not None else "—",
         f'Latest {latest["score"]:.1f}/100 · {latest["level"]}' if latest else "No evaluated recordings yet", "insights"),
        ("Learning tasks", plan_value, plan_note, "checklist"),
    ]
    st.markdown('<div class="workspace-kpi-grid">' + "".join(workspace_kpi(*x) for x in items) + '</div>', unsafe_allow_html=True)
    left, right = st.columns([1.95, 1], gap="medium")
    with left:
        with st.container(border=True, key="workspace_submissions"):
            render_workspace_submissions(entries, metadata is not None)
        with st.container(border=True, key="workspace_delivery"):
            render_workspace_delivery(latest)
        render_analysis_tracker(account, history, "home")
    with right:
        with st.container(border=True, key="workspace_insights"):
            render_workspace_insights(latest)
        with st.container(border=True, key="workspace_tasks"):
            render_workspace_tasks(tasks, plan)
        with st.container(border=True, key="workspace_trend"):
            st.markdown('<div class="workspace-section-title">Progress timeline</div>', unsafe_allow_html=True)
            if history:
                frame = pd.DataFrame([{"Date": pd.to_datetime(x["date"], utc=True, errors="coerce"),
                                       "Score": x["score"]} for x in history]).dropna(subset=["Date"]).sort_values("Date")
                render_score_chart(frame.set_index("Date"), height=83)
            else:
                st.caption("Your score trend will appear after a completed session.")
            st.button("View my progress", key="workspace_progress", use_container_width=True,
                      on_click=open_workspace_page, args=("📈 My Progress",))


def render_communication_performance(history):
    st.title("Communication performance")
    st.caption("Explore the actual category scores and metrics stored for each analysed session.")
    if not history:
        st.info("No communication analysis is available yet. Complete a video analysis first.")
        return
    choices = history
    selected_id = st.selectbox("Choose an analysed session", [item["video_id"] for item in choices],
        format_func=lambda vid: next((f'{item["date"]} · {item["score"]:.0f}/100' for item in choices if item["video_id"] == vid), vid), key="performance_session")
    selected = next(item for item in choices if item["video_id"] == selected_id)
    score_col, level_col, date_col = st.columns(3)
    score_col.metric("Overall score", f'{selected["score"]:.0f}/100')
    level_col.metric("Performance level", selected["level"])
    date_col.metric("Analysis date", str(selected["date"])[:10] if selected["date"] else "—")
    st.subheader("Speaking skills breakdown")
    skills = normalized_skill_scores(selected["analysis"])
    if skills:
        render_saved_skill_grid(skills)
    else:
        st.info("Category-level scores are not present in this saved analysis record.")
    metrics = selected["analysis"].get("metrics", {}) if isinstance(selected["analysis"], dict) else {}
    metric_specs = [
        ("Filler words", ("filler_word_count", "filler_words_count", "filler_count")),
        ("Repetitions", ("repetition_count", "repetitions_count", "repeated_word_count")),
        ("Pauses", ("pause_count", "pauses_count", "long_pause_count")),
        ("Words per minute", ("words_per_minute", "wpm")),
    ]
    metric_cols = st.columns(4)
    for col, (label, keys) in zip(metric_cols, metric_specs):
        value = analysis_metric(selected["analysis"], keys)
        col.metric(label, f"{value:g}" if value is not None else "—")
    st.subheader("Session history")
    st.dataframe([{"Date": item["date"], "Score": round(item["score"], 1), "Performance": item["level"], "Video ID": item["video_id"]} for item in history], use_container_width=True, hide_index=True)


def render_progress(history):
    st.title("My progress")
    render_analysis_tracker(st.session_state.account, history, "progress")
    st.caption("Compare your communication performance over time using saved analysis records.")
    if not history:
        st.info("Your progress chart will appear after your first completed analysis.")
        return
    frame = pd.DataFrame([{"Date": pd.to_datetime(x["date"], utc=True, errors="coerce"), "Score": float(x["score"]), "Video ID": x["video_id"], "Performance": x["level"]} for x in history]).dropna(subset=["Date"]).sort_values("Date")
    filter_col, info_col = st.columns([1, 2])
    with filter_col:
        period = st.selectbox("Show period", ["1 week", "1 month", "3 months", "6 months", "All time"], index=4, key="progress_date_range")
    days = {"1 week": 7, "1 month": 30, "3 months": 90, "6 months": 180}.get(period)
    visible = frame[frame["Date"] >= pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=days)] if days else frame
    with info_col:
        st.caption(f"{len(visible)} saved session(s) in the selected period")
    if visible.empty:
        st.info("No saved analysis records fall within this date range.")
        return
    visible = visible.copy()
    visible["Previous session"] = visible["Score"].shift(1)
    render_score_chart(visible.set_index("Date")[["Score", "Previous session"]], height=225)
    latest_avg = float(visible["Score"].mean())
    a, b, c = st.columns(3)
    a.metric("Average score", f"{latest_avg:.1f}/100")
    b.metric("Latest score", f"{visible.iloc[-1]['Score']:.1f}/100")
    if len(visible) > 1:
        c.metric("Change since previous session", f"{visible.iloc[-1]['Score'] - visible.iloc[-2]['Score']:+.1f} pts")
    else:
        c.metric("Change since previous session", "—")
    st.subheader("Session report")
    st.dataframe(visible.sort_values("Date", ascending=False).rename(columns={"Date": "Analysis date", "Score": "Overall score", "Video ID": "Video ID", "Performance": "Performance level"}), use_container_width=True, hide_index=True)


def render_ai_feedback(history):
    st.title("AI communication feedback")
    st.caption("A clear, session-by-session view of your strengths, improvement areas and recommended actions.")
    if not history:
        st.info("AI feedback will appear after a video has been analysed.")
        return
    metadata = get_employee_video_metadata(st.session_state.account["emp_id"])
    requested = st.session_state.pop("workspace_feedback_id", None)
    if requested in {item["video_id"] for item in history}:
        st.session_state.feedback_session = requested
    selected_video = st.selectbox(
        "Choose an analysed session", [item["video_id"] for item in history],
        format_func=lambda vid: f"{metadata.get(vid, {}).get('filename', 'Saved video')} · {vid[:8]}",
        key="feedback_session",
    )
    selected = next(item for item in history if item["video_id"] == selected_video)
    feedback_rows = get_video_feedback(selected_video) or []
    top = st.columns(3)
    top[0].metric("Session score", f'{selected["score"]:.0f}/100')
    top[1].metric("Feedback items", len(feedback_rows))
    top[2].metric("Performance level", selected["level"])
    if not feedback_rows:
        st.info("No AI feedback is saved for this session yet. The page will populate when feedback records are available.")
        return

    def render_feedback_group(rows, empty_message):
        if not rows:
            st.info(empty_message)
            return
        for category, observation, suggestion in rows:
            safe_category = html.escape(str(category or "Feedback"))
            safe_observation = html.escape(str(observation or "No observation text was saved."))
            card = f'<div class="feedback-item"><div class="feedback-tag">{safe_category}</div><p>{safe_observation}</p>'
            if suggestion:
                card += f'<div class="feedback-action"><b>Recommended action</b><br>{html.escape(str(suggestion))}</div>'
            card += '</div>'
            st.markdown(card, unsafe_allow_html=True)

    strengths = [r for r in feedback_rows if str(r[0]).lower() in ("strength", "strengths")]
    improvements = [r for r in feedback_rows if "improvement" in str(r[0]).lower()]
    suggestions = [r for r in feedback_rows if str(r[0]).lower() in ("suggestion", "recommendation", "next step")]
    other = [r for r in feedback_rows if r not in strengths + improvements + suggestions]
    tabs = st.tabs([f"Strengths ({len(strengths)})", f"Improvement areas ({len(improvements)})", f"Recommended actions ({len(suggestions)})", f"All feedback ({len(feedback_rows)})"])
    with tabs[0]:
        render_feedback_group(strengths, "No strength items were saved for this session.")
    with tabs[1]:
        render_feedback_group(improvements, "No improvement-area items were saved for this session.")
    with tabs[2]:
        render_feedback_group(suggestions, "No separate recommendation items were saved for this session.")
    with tabs[3]:
        render_feedback_group(feedback_rows, "No feedback is available.")


def render_transcription(account):
    st.title("Transcription")
    st.caption("Record or upload speaking videos, generate transcripts and start AI analysis.")
    upload_tab, library_tab = st.tabs([":material/video_call: Upload or record", ":material/video_library: Session library"])
    with upload_tab:
        requested = st.session_state.pop("workspace_video_mode", None)
        if requested in ("Upload video", "Record video"):
            st.session_state.employee_video_mode = requested
        mode = st.radio("Video source", ["Upload video", "Record video"], horizontal=True, key="employee_video_mode")
        uploaded = None
        if mode == "Record video":
            import base64
            import io
            import streamlit.components.v1 as components
            recorder = components.declare_component("speaktrack_recorder", path=str(Path(__file__).parent / "recorder"))
            recording = recorder(key="recorder_" + str(account["user_id"]) + str(st.session_state.get("recorder_reset", 0)), default=None)
            if recording:
                try:
                    if len(recording["data"]) > 12 * 1024 * 1024:
                        raise ValueError("Recording exceeds size limit.")
                    raw = base64.b64decode(recording["data"], validate=True)
                    if not raw or len(raw) > 8 * 1024 * 1024:
                        raise ValueError("Recording exceeds 8 MB or is empty.")
                    uploaded = io.BytesIO(raw)
                    uploaded.name = "Recording_" + datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S") + (".mp4" if recording.get("mime", "").startswith("video/mp4") else ".webm")
                except Exception:
                    st.error("Recording could not be loaded. Please record again.")
        else:
            uploaded = st.file_uploader(
                "Choose a video", type=["mp4", "mov", "webm", "m4v"],
                help="Accepted formats: MP4, MOV, WEBM and M4V.", key="employee_video_upload",
            )
        if uploaded:
            if mode != "Record video":
                with st.expander("Preview uploaded video", expanded=False):
                    preview, _ = st.columns([1, 1])
                    with preview:
                        st.video(uploaded.getvalue(),format="video/"+({"mov":"quicktime","m4v":"mp4"}.get(Path(uploaded.name).suffix[1:].lower(),Path(uploaded.name).suffix[1:].lower())))
            if st.button("Save recorded video to workspace" if mode == "Record video" else "Upload video", type="primary"):
                try:
                    with st.spinner("Saving video and metadata..."):
                        video_id = save_video(uploaded, account)
                    st.success("Video uploaded successfully!")
                    st.code(video_id, language=None)
                    st.caption("Video saved. Open Session library to generate the transcript.")
                    if mode == "Record video":
                        st.session_state.recorder_reset = st.session_state.get("recorder_reset", 0) + 1
                except Exception as exc:
                    st.error(f"Upload failed: {type(exc).__name__}: {exc}")

    with library_tab:
        try:
            rows = execute(
                f"""
                SELECT video_id, original_filename, uploaded_at,
                       file_size_bytes, upload_status, volume_path
                FROM {VIDEOS}
                WHERE emp_id = ?
                ORDER BY uploaded_at DESC
                """,
                (account["emp_id"],), fetch=True,
            )
            if not rows:
                st.info("You have not uploaded any videos yet.")
                return
            with st.expander("Uploaded video inventory", expanded=False):
                st.dataframe([
                    {"Filename": r[1], "Uploaded At": r[2], "Size (bytes)": r[3], "Status": r[4]}
                    for r in rows
                ], use_container_width=True, hide_index=True, height=min(260, 45 + len(rows) * 36))
            choices = [(r[0], r[1], r[5]) for r in rows if r[5]]
            if not choices:
                st.warning("No video paths are available for processing.")
                return
            st.subheader("Video and transcript")
            selected = st.selectbox(
                "Choose an uploaded video", choices,
                format_func=lambda item: f"{item[1]} ({item[0][:8]})",
                key="transcription_video_choice",
            )
            st.caption(f"Video ID: {selected[0]}")
            saved = execute(f"""SELECT transcript_text, detected_language, audio_duration_seconds, created_at
                FROM {TRANSCRIPTS} WHERE video_id = ? AND emp_id = ?
                AND upper(processing_status) = 'COMPLETED' ORDER BY created_at DESC LIMIT 1""",
                (selected[0], account["emp_id"]), fetch=True)
            if saved:
                st.success("Saved transcript available")
                with st.expander("View saved transcript", expanded=False):
                    st.caption(f"Language: {saved[0][1]} · Saved: {saved[0][3]}")
                    st.text_area("Saved transcript", value=str(saved[0][0]), disabled=True, height=160, key="saved_transcript_" + selected[0] + str(saved[0][3]))
                    st.download_button("Download transcript", str(saved[0][0]), file_name=selected[1] + ".txt", mime="text/plain")
            if st.checkbox("Show saved video preview",key="preview_"+selected[0]):
                with st.spinner("Loading video..."):
                    response = WorkspaceClient().files.download(selected[2])
                    try:
                        data = response.contents.read(200 * 1024 * 1024 + 1)
                    finally:
                        response.contents.close()
                    if len(data) > 200 * 1024 * 1024:
                        st.warning("Video exceeds preview size limit.")
                    else:
                        preview, _ = st.columns([1, 1])
                        with preview:
                            st.video(data, format={".webm":"video/webm", ".mov":"video/quicktime"}.get(Path(selected[1]).suffix.lower(), "video/mp4"))
            if selected[0] in st.session_state.analysis_job_runs:
                try:
                    status = get_analysis_job_status(st.session_state.analysis_job_runs[selected[0]])
                    st.caption("Analysis job: " + status["life_cycle_state"] + " / " + str(status["result_state"] or "Pending"))
                except Exception:
                    st.caption("Job status temporarily unavailable.")
            if st.button(":material/refresh: Refresh session status"):
                st.rerun()
            if st.button(":material/description: Extract Audio & Generate Transcript", type="primary"):
                progress = st.status("Starting transcription...", expanded=True)
                try:
                    result = transcribe_video(selected[0], account["emp_id"], selected[2], progress=progress)
                    progress.update(label="Transcript generated and saved!", state="complete")
                    st.success("Transcript generated and saved successfully!")
                    st.write(f'**Detected language:** {result["language"]}')
                    st.write(f'**Audio duration:** {result["duration"] / 60:.2f} minutes')
                    st.text_area("Generated transcript", value=result["transcript"], height=250)

                    # Trigger the existing analysis job only after transcript persistence succeeds.
                    if selected[0] not in st.session_state.analysis_job_runs:
                        try:
                            with st.spinner("Submitting communication analysis..."):
                                run_id = trigger_analysis_job(selected[0], account["emp_id"])
                            st.session_state.analysis_job_runs[selected[0]] = run_id
                            st.success("Communication analysis workflow submitted.")
                        except Exception as job_exc:
                            logger.exception("Could not trigger analysis workflow for video %s", selected[0])
                            st.error("Transcript was saved, but the analysis workflow could not be started: "
                                     f"{type(job_exc).__name__}: {job_exc}")
                    else:
                        run_id = st.session_state.analysis_job_runs[selected[0]]
                        st.info(f"An analysis workflow was already submitted for this video in this session. Run ID: {run_id}")

                    run_id = st.session_state.analysis_job_runs.get(selected[0])
                    if run_id is not None:
                        st.caption(f"Databricks analysis run ID: {run_id}")
                        try:
                            job_status = get_analysis_job_status(run_id)
                            lifecycle = job_status["life_cycle_state"]
                            result_state = job_status["result_state"]
                            st.info("Analysis workflow status: " + lifecycle + (f" — {result_state}" if result_state else ""))
                            if job_status["state_message"]:
                                st.caption(job_status["state_message"])
                        except Exception:
                            logger.exception("Could not retrieve analysis run status for %s", run_id)
                            st.caption("The run was submitted. Its latest status is temporarily unavailable; refresh the app to check again.")
                except Exception as exc:
                    logger.exception("SpeakTrack transcription failed")
                    progress.update(label="Transcription failed", state="error")
                    st.error(f"Transcription failed: {type(exc).__name__}: {exc}")
                    with st.expander("Technical details"):
                        st.code(traceback.format_exc())
        except Exception as exc:
            st.error(f"Could not load your submissions: {type(exc).__name__}: {exc}")


def render_settings(account):
    st.title("Settings")
    st.caption("Manage your account details.")
    with st.form("profile_edit"):
        a, b = st.columns(2)
        name = a.text_input("Employee name", value=str(account.get("name") or ""))
        username = b.text_input("Login username", value=str(account.get("username") or ""))
        a.text_input("Employee ID", value=str(account.get("emp_id") or ""), disabled=True)
        b.text_input("Team", value=str(account.get("team") or ""), disabled=True)
        a.text_input("Role", value=str(account.get("role") or "USER"), disabled=True)
        st.caption("Employee ID changes require administrator approval because your records are linked to this ID.")
        password = st.text_input("Confirm current password", type="password")
        submitted = st.form_submit_button("Save changes", type="primary")
    if submitted:
        name, username = name.strip(), username.strip()
        if not name or len(name) > 120 or not 3 <= len(username) <= 80:
            st.error("Enter a valid name and username (3–80 characters).")
            return
        try:
            rows = execute(f"SELECT password_hash FROM {USERS} WHERE user_id = ? AND is_active = true", (account["user_id"],), fetch=True)
            if len(rows) != 1 or not verify_password(password, rows[0][0]):
                st.error("Current password is incorrect.")
                return
            existing = execute(f"SELECT user_id FROM {USERS} WHERE lower(username) = lower(?) AND user_id <> ? LIMIT 1", (username, account["user_id"]), fetch=True)
            if existing:
                st.error("Username already exists.")
                return
            execute(f"UPDATE {USERS} SET name = ?, username = ? WHERE user_id = ? AND is_active = true", (name, username, account["user_id"]))
            st.session_state.account = dict(account, name=name, username=username)
            st.success("Profile updated. Use your new username next time you log in.")
        except Exception:
            logger.exception("Profile update failed")
            st.error("Profile could not be updated. Check application permissions.")


def employee_dashboard(account, selected_page):
    try:
        history = load_employee_history(account["emp_id"])
    except Exception as exc:
        logger.exception("Employee analysis history failed to load")
        history = []
        st.warning(f"Could not load analysis history: {type(exc).__name__}: {exc}")

    render_top_header(account, selected_page)
    if selected_page == "🏠 Dashboard":
        render_overview(account, history)
    elif selected_page == "🎯 Learning Plan":
        # Adaptive weekly plan (Gemini/Groq free tier). The legacy planner stays available below.
        _profile = assess_employee_skills(history)
        render_adaptive_plan(
            account, execute, make_tables(CATALOG, SCHEMA),
            base_level=_profile["level"], suggested_focus=_profile["focus"],
        )
        if st.session_state.get("show_legacy_plan"):
            render_learning_plan(account, history)
    elif selected_page == "📊 Performance":
        render_communication_performance(history)
    elif selected_page == "📈 My Progress":
        render_progress(history)
    elif selected_page == "🤖 AI Feedback":
        render_ai_feedback(history)
    elif selected_page == "📝 Transcription":
        render_transcription(account)
    elif selected_page == "⚙️ Settings":
        render_settings(account)


# --------------------------------------------------
# MAIN
# --------------------------------------------------

# Embedded reference login assets (exact source bytes).
_AUTH_ASSETS = {
    'speaktrack_login_art.png': (
        'data:image/png;base64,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'
        'gZ2sX5Wq3y/o9/vFYKhJPznmRBBmEAipN2GIbW8nvfc1OlrJ5/4Y0jR4+Mj4+B9sj3H3rst1OzCydPzs5MnRwfm/ji577YqFBz0RLzB2+5ZXFm5tXXXv3r73'
        '3na1/56m9+85tX3nw9KJW/9IWvTI5U39x7PO10tI8AZFiUoNaaQRQBANssjbPm7LRUtP7w+9//5tGZY0enyqWK3+NTz23GRTa1L4EPcONNN9br9TAMcxuJAA'
        'Cd1Emzk4gwsiLqrtfdv+yaZC2A7d5sridYRByxVXeYHJcVA1B1YhKEmFiQLVjoRqqMNVrpdti54YYbCrsYuL8xz9HwssqepeO/wkOxjCHn1ChOMxf76m1d2L'
        'DuFxnye50QAZVIL5RrhZWnPaVUTy7cBc4tGMtxnBhrjx09ysyzC/O7d+32PAXIAqCJVrMqvq+JwieeeOL3fvf3tm/fWa/Xx8dH64362NBYuVIZajTKlUq1Ul'
        'Fae57nh4EmBADmfNFhrckyg2jpnNW+vu2jXVj1iwgIIKJGMsylUgQ2s8JMZMR6oQLxXUNBVyeXncuugZUYJUazVJUmAq6UN01ObN286b03XXf5jklCIO75zd'
        'ItxFti7gfGEBGr1ep7b7r5zZ8+AFmmgJjt3r37vVIJADrtxAIDIRFZstblTQBALIHxMilnJkolJPns+997zz0fIoTE9lOejhEhf+/GAQBWYqY7EyATUblcEh'
        'Hf83ftOfY3P/lZVIrmFxbGJ7fOzs6OjW+enVk8eWymWq5+8b4vlXzKOlIJladUlsGnPvoRT+OLr7725//xf2m3W1u2b/3al79eKoXHjsyTlc2Tm6ZmFzztZZ'
        'lhoCAKURHYlI3tmCQzZvP2y1oCBsD3A8/zfN/XJJC9e1ri5trpUGPI9/1mq+l7PnSte5Jm7r1z6BWRMRYAolJE3TZ0lC5lJ/V6ZHKSphX3lSTJatY9gaTZbE'
        '1MTObXfDCiJiIZc79mHvtkYm6/RRtf3HcuRSTFWpa+tb5YZ5lzCCxWxG5Y9wsJRV9Wa82n02aIyv2KX2Oh1WzNzs22mq1mqzk3N3fi+Im5+bnpqamFhcWTJ0'
        '8uLCyYLLPMQRTOzc5VG3VhQQXGGhTpaXAXt2+M0Voj4t69ew8dOgLgZEeJBIhIaa2I6vV6rVYbHR2t1WpjI6ONRmNsbKwx1GjU61FUKpVK1tpSqfROD+05gH'
        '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'
    ),
    'speaktrack_logo.webp': (
        'data:image/webp;base64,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'
        'uvrXvv+puvX57zx1fOqmETUcbt2+vbtv/32uy+8Y3Ozy8PpMSTruPHavlytH/bzl8/7m5fT/bMrBEV5nl/3wus7X/75pLMD3BDFao+xskDqqOsn5ze9/P7IM'
        'x/Pf3BYlx09PYZnbzfnl7/2+sgLb6e729nleuWQ511l9PlmctsYt83l4X1+/vIlX/1626MXZSHDd9c6bq+///6yz/653L37+bIcgpWlGk1Qcp/r5foJ7zzXM'
        'eMibglmQEkqWtHXbl1f8am/t8++2WHBHGeVBpe5jP36rpdj3PFo++yfPH/IP/zDl8Io9MTI8+3nS17//tALPzmXZU0/DlXYbMdGuDJpDw6f8MPftpvdqt569'
        '/MVr75t7l589trTtoXtvu4mWfejrOk5Cudr3/7zx0eu77c9yjc++/ai597Ldt9E1ViXZdpyXcxyiHUu3gdfE6WcLzd/8PDI9U/P8ry/4eXPl73+92Z3UfR5r'
        'cvsyjpiI69lbLDH46afPz9y/aaw3ajj+gcvfrz4839eunXZXh3LITnbsBFlTOUdV+OJH56+4htfn/D2ryeHB5CuORIA1cY2h++u59uPV37x9bs/+/reu7dtx'
        'bKOsk/L0Oltm41DfuB7D1/6N7/d9ujpdH90VmlRZsLnfXd/fP+vv7/ouVffTR6X2ovN0K6221tpt50dP+Xtp4/5m183x2f24tlWoSi4vfGpny/71J8nd88P1'
        '/L+73yp47I5flGUMAmgFLUulz989edvvv6dz3ycZdz51tPVazcoRcHdc3/vvc9Xvv66uf+5csebp/c8/fGoD182h9VBFKhBS9dRb3vx49c+++f1596YTt55e'
        'uDu2bN8lGIq5nufubzq0z/KGu+6c1uX3hwPbMQzDEXXMd/z1OVNr71ePsTZjYtnlzkMuD987/ONn/zO22/lqn/is3/8+X//757FbJcEuILraz/x482n1w/6l'
        '1/Yex2Tx4PFoqg3vvj68tuXx37wqLgp9rXnppNRNWNd5r33/vze3/j58qd/YlvLxWnZ5yUe2d7rtR0zbnt8+vLvPD/3+9/K8UExKKkEq7cjyLXTy++8/tcfv'
        'Phatvjg8Q9f+/jg77xcujpaTwD7W545v/yVnzy5l820osXJcqVSp9bF5nrWC2qeXK7Lg+P9dz6hPOveZz/f8Nobs+979m27uRMrmF3CuuyPXP/4jV/9+SOf/'
        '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'
        '0vn6/apy8ueuijuHHONpcwmbAAgAIUCqhnDIYKtTAWLYQUKoNtqWdanz/vO49f/we/vvff+mqffv+G//P7CN5+f/cPTsm7gkev3X/qF91955VXX5ubD4x//+'
        'cutj49lrpCurEpRjPIMJqAggNWyrI8v/Pbjo86Xd736es92YnvXiGXFtu+YOOaWM5W1uxrGxI11tPYz+HFe+eRhkCVaeEIZFtmTzG+Jrvn4/QrWrO4z+0aKI'
        '2XjM7xX6+eXCrhHjrDRtpU5R2IggijUcT8Zd97Yf+vlt3/6//vP9bAUZdQsZ83B48DZ9sK3nz7573/bHDegjBqUkjJ2WD2+z3ceP+SDx9/45Pdbnj4rqkQpi'
        's0Kannsu4dP+enzj7z29t4X3r/5l//r8efrrcdxmXdt5j3Xd6Hz5X3fev5j//C8OZ6WNVZp2bc+Xj//Oy/f+Imf11/4eMkn//jH/4f/7+5DXl7j+tLvPJm+B'
        'Fc3vf/4Fd9+Pjk8WS1A0VZl1Ta7FGLVBgMBbFbLXVdxPqP2vLqjaEWzS1E1e11cf+r+H/63/1X2m+Go98J2pJW14o6fP/35f/i3J771LIOd6kmQ4ahZTQBqj'
        'Hr7/huf//vv////0w5qATX3hzelpVV56cHjZ//k6+0ff13W1brY7dlLRbm2//4nf/7L/+f/nB9jUxbOIVZZO+3Dw0f/+JfP+/bj5njEXJERD5ya4VF1YIOSo'
        'iTIAILVmA2FJTyzIoQCNIASAFj19uR9qb601HZ3+/Ff/G6Xqw5xqWZlG+uCZ/j5cvrR6Sv+5ek5P/hWZrCnRlQ8htVQDKtQJGE3NMRZxZKxjYaGEqxAhgMEY'
        'HWN0uKm8+NX/c0v//6XX9/50vtbXv3xDf/6/797n3cctrXnu3fz2q42PS99ePozP/z1iW/9qjgUxOaYy/ry2V/79bt+68/fffH9ofvv3/el/7z9cLxtHSfq3'
        's39Xaf3Stlvj3vv4U9/47dbH38rczBaGUARyFCoIzxDAR3s5QMeHk8ebZv7F6v4oA8Pm+MJFkVBUwFleHbsHPsYdSw1Rh0Jltns5f1/8Hjzw4fzlz42nR/y3'
        'uHKxQMMBWBoCVtaUXUEgESOddn/yN/+8i2/8fo7n/r7+r337/zSfzxhv9x2NS7x+tP7fZu97Mo+PH7GT74+7SffylxIBQabqDFqhmeAMptrQpWZJ4flo75xf'
        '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'
        'AIwAsbRBNzVtd28Ddbv+dXq4nDReq5BIWFREgzuiam+XF9+x8INF/Utqx/r12qBWSB7AjAtN8AiiqJgx4KleO1Lcsh6WZaOSGQAlu9l3XOIIqXVjBJobz5PP'
        'Hb8W2LZ/i1XfcyjY3BhZFkOcgAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAZHBhZDJGAAAAAAAAZXJWYWxzoWhvY3NwVmFsc4JZA/QwggPwCgEAoIID6TCCA+UGCSsGAQUFBzABAQSCA9Ywg'
        'gPSMIHsoUIwQDELMAkGA1UEBhMCVVMxEzARBgNVBAoTCkdvb2dsZSBMTEMxHDAaBgNVBAMTE0MyUEEgT0NTUCBSZXNwb25kZXIYDzIwMjYxMjIwMTcyOTAwW'
        'jCBlDCBkTBpMA0GCWCGSAFlAwQCAQUABCCyzJDJqZ8y8FdeUIK804O40QnQxljge5odxuiqFRbtKgQgnBr9Xz5+XIJHlrV08lM/44Jpb64Nt0b2cBCxlTmx2'
        'z0CFADvO7KUd7s2VlZVeV83uVlvskv6gAAYDzIwMjYxMjIwMTcyOTA0WqARGA8yMDI2MTIyNzE3MjkwNFowCgYIKoZIzj0EAwIDSQAwRgIhAKA/MzsjLbTnS'
        'htQnGX66sUvSmh1ppceQXKLmlaqJlPcAiEA8+6ZBN/Jc4SKcCMyMDWLeq3PugHO5yCTJ369ltlqa46gggKIMIIChDCCAoAwggIHoAMCAQICFAC5+6/29b+1C'
        'mukS8aG1xTL5Z1RMAoGCCqGSM49BAMDMFExCzAJBgNVBAYTAlVTMRMwEQYDVQQKDApHb29nbGUgTExDMS0wKwYDVQQDDCRHb29nbGUgQzJQQSBNZWRpYSBTZ'
        'XJ2aWNlcyAxUCBJQ0EgRzMwHhcNMjYxMjE3MTc0NzA3WhcNMjcwMTE2MTc0NzA2WjBAMQswCQYDVQQGEwJVUzETMBEGA1UEChMKR29vZ2xlIExMQzEcMBoGA'
        '1UEAxMTQzJQQSBPQ1NQIFJlc3BvbmRlcjBZMBMGByqGSM49AgEGCCqGSM49AwEHA0IABJdD23Mskf4n+Xk8sDI07E3LH0afgB873HKoFMg7OIHgHzFVlyiPN'
        'F2Zx4OhYUZms0h664vAtsx4ke//IeR2rc+jgc0wgcowDgYDVR0PAQH/BAQDAgeAMBMGA1UdJQQMMAoGCCsGAQUFBwMJMAwGA1UdEwEB/wQCMAAwHQYDVR0OB'
        'BYEFIOuLkwdInCv1qAhihzSjBIsQ+67MB8GA1UdIwQYMBaAFNp74b20LIqF4BDWa5rHSvH63/Y3MEQGCCsGAQUFBwEBBDgwNjA0BggrBgEFBQcwAoYoaHR0c'
        'DovL3BraS5nb29nL2MycGEvbWVkaWEtMXAtaWNhLWczLmNydDAPBgkrBgEFBQcwAQUEAgUAMAoGCCqGSM49BAMDA2cAMGQCMF3ahlpboqi3CEr6rZVJp8vh6'
        'YvgjBrHMDyVUxpSXpBvT2N1HtkCK4QGKFFsx9GZYwIwPnI2XDg9KE7CaVtCo8rzVdGjI2lpNl/UYZvZ+4QcBcVC8iRVKSJOoZh9pUJ37nOQ9vZYQHfGHq5p4'
        'W0X+/gysjVQZXQrY0Qx9cDo6dLVKSD6Iy/EzGwtAIpoQkTPynDxNb+AV96GskL602NrqpTerkMGzmoAAAK4anVtYgAAACdqdW1kYzJjbAARABCAAACqADibc'
        'QNjMnBhLmNsYWltLnYyAAAAAoljYm9ypWppbnN0YW5jZUlEeCQwNmUwYmQ3YS1mZTBkLTg3N2MtMDVlYy00YzJiNjA2NjU5MTl0Y2xhaW1fZ2VuZXJhdG9yX'
        '2luZm+jZG5hbWV4Ikdvb2dsZSBDMlBBIENvcmUgR2VuZXJhdG9yIExpYnJhcnlndmVyc2lvbnUxMDQ0ODcwMDAzOjEwNDcyOTkxOTlrc3BlY1ZlcnNpb25lM'
        'i40LjByY3JlYXRlZF9hc3NlcnRpb25zhKJjdXJseC1zZWxmI2p1bWJmPWMycGEuYXNzZXJ0aW9ucy9jMnBhLmluZ3JlZGllbnQudjNkaGFzaFgg3uKWd5Prd'
        'oJjSKRmXahrHDr1QgFYI4Kagil2mcMh9jiiY3VybHgwc2VsZiNqdW1iZj1jMnBhLmFzc2VydGlvbnMvYzJwYS5pbmdyZWRpZW50LnYzX18xZGhhc2hYIMVnk'
        '6Xr/54kEANspYEO5viZimMdP9rRnpfrPVO7xI3+omN1cmx4KnNlbGYjanVtYmY9YzJwYS5hc3NlcnRpb25zL2MycGEuYWN0aW9ucy52MmRoYXNoWCCmc1NQE'
        '09cOuj3KP1tV4jz60B6HQKA8rGFdCRMJUyttqJjdXJseClzZWxmI2p1bWJmPWMycGEuYXNzZXJ0aW9ucy9jMnBhLmhhc2guZGF0YWRoYXNoWCDXjZG6iZnI9'
        'W3bMXsZSSp7MBzhCMdiZi29mnQsYlSi6GlzaWduYXR1cmV4TXNlbGYjanVtYmY9L2MycGEvdXJuOmMycGE6MmVhYmJiNmUtODVmNy1hZDc3LTViZTQtNDdlM'
        '2YwMGZhMWNjL2MycGEuc2lnbmF0dXJlY2FsZ2ZzaGEyNTYAAAPDanVtYgAAAClqdW1kYzJhcwARABCAAACqADibcQNjMnBhLmFzc2VydGlvbnMAAAAAtGp1b'
        'WIAAABAanVtZGNib3IAEQAQgAAAqgA4m3ETYzJwYS5oYXNoLmRhdGEAAAAAGGMyc2iOeuVZ21Uzc873E/gzrDpcAAAAbGNib3KkamV4Y2x1c2lvbnOBomVzd'
        'GFydBRmbGVuZ3RoGSA0Y2FsZ2ZzaGEyNTZkaGFzaFggMJzN1jqborjKU6DGLSjA56O3bXmeZb2BxarFwxB6QC1jcGFkTgAAAAAAAAAAAAAAAAAAAAAB3mp1b'
        'WIAAABBanVtZGNib3IAEQAQgAAAqgA4m3ETYzJwYS5hY3Rpb25zLnYyAAAAABhjMnNoU7tdILXx4r/SJVAbzXoLJgAAAZVjYm9yomdhY3Rpb25zgaRmYWN0a'
        'W9ubGMycGEuY3JlYXRlZGtkZXNjcmlwdGlvbnggQ3JlYXRlZCBieSBHb29nbGUgR2VuZXJhdGl2ZSBBSS5xZGlnaXRhbFNvdXJjZVR5cGV4Rmh0dHA6Ly9jd'
        'i5pcHRjLm9yZy9uZXdzY29kZXMvZGlnaXRhbHNvdXJjZXR5cGUvdHJhaW5lZEFsZ29yaXRobWljTWVkaWFqcGFyYW1ldGVyc6FraW5ncmVkaWVudHOComN1c'
        'mx4LXNlbGYjanVtYmY9YzJwYS5hc3NlcnRpb25zL2MycGEuaW5ncmVkaWVudC52M2RoYXNoWCDe4pZ3k+t2gmNIpGZdqGscOvVCAVgjgpqCKXaZwyH2OKJjd'
        'XJseDBzZWxmI2p1bWJmPWMycGEuYXNzZXJ0aW9ucy9jMnBhLmluZ3JlZGllbnQudjNfXzFkaGFzaFggxWeTpev/niQQA2ylgQ7m+JmKYx0/2tGel+s9U7vEj'
        'f5yYWxsQWN0aW9uc0luY2x1ZGVk9QAAAIFqdW1iAAAAR2p1bWRjYm9yABEAEIAAAKoAOJtxE2MycGEuaW5ncmVkaWVudC52M19fMQAAAAAYYzJzaPld7JmCB'
        '/c6O6MYJCfU54gAAAAyY2JvcqJpZGM6Zm9ybWF0aWltYWdlL3BuZ2xyZWxhdGlvbnNoaXBnaW5wdXRUbwAAAH9qdW1iAAAARGp1bWRjYm9yABEAEIAAAKoAO'
        'JtxE2MycGEuaW5ncmVkaWVudC52MwAAAAAYYzJzaFGEYpTvWdkWG9i+O0pCMbEAAAAzY2JvcqJpZGM6Zm9ybWF0amltYWdlL2pwZWdscmVsYXRpb25zaGlwZ'
        '2lucHV0VG8AACR5anVtYgAAAEdqdW1kYzJtYQARABCAAACqADibcQN1cm46YzJwYTo1YTFmODRjMi1kZmJmLTNhMzItYzgyMS00NTU4ODFkZDA3OWEAAAAZO'
        'Gp1bWIAAAAoanVtZGMyY3MAEQAQgAAAqgA4m3EDYzJwYS5zaWduYXR1cmUAAAAZCGNib3LShFkGKqIBJhghglkDPjCCAzowggK/oAMCAQICEziPHFyn1/UDu'
        'qeJfEn0ZV5qxo4wCgYIKoZIzj0EAwMwUTELMAkGA1UEBhMCVVMxEzARBgNVBAoMCkdvb2dsZSBMTEMxLTArBgNVBAMMJEdvb2dsZSBDMlBBIE1lZGlhIFNlc'
        'nZpY2VzIDFQIElDQSBHMzAeFw0yNjA5MDExNTI2NTBaFw0yNzA4MjcxNTI2NDlaMGsxCzAJBgNVBAYTAlVTMRMwEQYDVQQKEwpHb29nbGUgTExDMRwwGgYDV'
        'QQLExNHb29nbGUgU3lzdGVtIDE3MTU2MSkwJwYDVQQDEyBHb29nbGUgTWVkaWEgUHJvY2Vzc2luZyBTZXJ2aWNlczBZMBMGByqGSM49AgEGCCqGSM49AwEHA'
        '0IABBWBsm9fyzc8bEdEUX02OkZxbT989bjiN3l9taVZci2lg1aeyfNGHGVKBcwmdenNQ7eoM+pXdh6be23QdjMHy6GjggFaMIIBVjAOBgNVHQ8BAf8EBAMCB'
        'sAwHwYDVR0lBBgwFgYIKwYBBQUHAwQGCisGAQQBg+heAgEwDAYDVR0TAQH/BAIwADAdBgNVHQ4EFgQUGtmspFuM51+ALynmIt5iCavajukwHwYDVR0jBBgwF'
        'oAU2nvhvbQsioXgENZrmsdK8frf9jcwbAYIKwYBBQUHAQEEYDBeMCYGCCsGAQUFBzABhhpodHRwOi8vYzJwYS1vY3NwLnBraS5nb29nLzA0BggrBgEFBQcwA'
        'oYoaHR0cDovL3BraS5nb29nL2MycGEvbWVkaWEtMXAtaWNhLWczLmNydDAXBgNVHSAEEDAOMAwGCisGAQQBg+heAQEwGQYJKwYBBAGD6F4DBAwGCisGAQQBg'
        '+heAwowMwYJKwYBBAGD6F4EBCYMJDAxOWYxOWU3LTM1ODItNzY3MC05ZGY4LWY5MGMyNGZkZDBmZTAKBggqhkjOPQQDAwNpADBmAjEA+cX6FFedFWDXagoo6'
        'PghbP3CtNPxlMDDBG0hbH8/li+BwQZKPdQfV7IS3wzgF+82AjEA7Q7/ay0YWkbDXnvI6McGNDygqMvc+4lHWcSYiWZavED01BD5Qx3LrlAiSriHj401WQLgM'
        'IIC3DCCAmOgAwIBAgIUQfqlIUd2IVjaf5ss/439Fgke7j4wCgYIKoZIzj0EAwMwQzELMAkGA1UEBhMCVVMxEzARBgNVBAoMCkdvb2dsZSBMTEMxHzAdBgNVB'
        'AMMFkdvb2dsZSBDMlBBIFJvb3QgQ0EgRzMwHhcNMjUwNTA4MjIzNjI2WhcNMzAwNTA4MjIzNjI2WjBRMQswCQYDVQQGEwJVUzETMBEGA1UECgwKR29vZ2xlI'
        'ExMQzEtMCsGA1UEAwwkR29vZ2xlIEMyUEEgTWVkaWEgU2VydmljZXMgMVAgSUNBIEczMHYwEAYHKoZIzj0CAQYFK4EEACIDYgAEuCPlUxSiltqnB2lx2ES7F'
        'K+TVZWmAxRzzDjTzKZ8umoqyvCqSLOkZBrOieaLqrp+rnzt0EADWWH3X62NqzEXRewW6rb/lS7VXkVCM02gC0ZgJW7+PCsZgLoUBUQ+nkN5o4IBCDCCAQQwF'
        'wYDVR0gBBAwDjAMBgorBgEEAYPoXgEBMA4GA1UdDwEB/wQEAwIBBjAfBgNVHSUEGDAWBggrBgEFBQcDBAYKKwYBBAGD6F4CATASBgNVHRMBAf8ECDAGAQH/A'
        'gEAMGQGCCsGAQUFBwEBBFgwVjAsBggrBgEFBQcwAoYgaHR0cDovL3BraS5nb29nL2MycGEvcm9vdC1nMy5jcnQwJgYIKwYBBQUHMAGGGmh0dHA6Ly9jMnBhL'
        'W9jc3AucGtpLmdvb2cvMB8GA1UdIwQYMBaAFJxc2IlTQ+da1YHbA94ZfwQqKi2qMB0GA1UdDgQWBBTae+G9tCyKheAQ1muax0rx+t/2NzAKBggqhkjOPQQDA'
        'wNnADBkAjACxtEE3NW13bwN1u/51ericNF6rkEhYVESDO6Jqb5cX37Hwg0X9S2rH+vXaoFZIHsCMC03wCKKomDHgqV47UtyyHpZlo5IZACW72Xdc4gipdWME'
        'mhvPk88dvxbYtn+LVd9zKRjcGFkWQZ4AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        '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'
        '1Hmdi6IdmkoWFBxAjBwC6Yt0x6bxekQmwAR51P07SWj6Sxq5/Bsn3cFWHkcbeHfuvGKPycTTri6GlI+Iy0xggF8MIIBeAIBATBpMFIxCzAJBgNVBAYTAlVTM'
        'RMwEQYDVQQKDApHb29nbGUgTExDMS4wLAYDVQQDDCVHb29nbGUgQzJQQSBDb3JlIFRpbWUtU3RhbXBpbmcgSUNBIEczAhNsJu7t0Jzc7HZw1UPm2lBOOpxeM'
        'AsGCWCGSAFlAwQCAaCBpDAaBgkqhkiG9w0BCQMxDQYLKoZIhvcNAQkQAQQwHAYJKoZIhvcNAQkFMQ8XDTI2MTIyMTEwMzUxN1owLwYJKoZIhvcNAQkEMSIEI'
        'Dpka2ig/zsi41lVS/qG6GLqwthh4NWHsOL8fbROwqAVMDcGCyqGSIb3DQEJEAIvMSgwJjAkMCIEIHkIgdw9M5jxM+VMLtaqvNF2bX/FFBi0oqyfTBmWbOVtM'
        'AoGCCqGSM49BAMCBEgwRgIhAMPtl3mjjNblX5c4SnI7eKRy21i9M/dX3+3qxW8+/sSgAiEA1f8QZ4b49z9prt57dtGSRf3MQQB44pQm+S16XwXG0nL2WEA6L'
        'q2w9pD7W2Cr0JRdFx05o9jiGnmwWMTh3g4+MMOczO/dZj8sFhy03xnhdtWchIkFv+lEvRSe8kn6Gix27gaqAAACSGp1bWIAAAAnanVtZGMyY2wAEQAQgAAAq'
        'gA4m3EDYzJwYS5jbGFpbS52MgAAAAIZY2JvcqVqaW5zdGFuY2VJRHgkZTVkMjk3ODEtYmNjNy02YTEyLTZiMTUtNDBkNjY5MzhmYzg4dGNsYWltX2dlbmVyY'
        'XRvcl9pbmZvomRuYW1leCJHb29nbGUgQzJQQSBDb3JlIEdlbmVyYXRvciBMaWJyYXJ5Z3ZlcnNpb251MTA0NDg3MDAwMzoxMDQ3Mjk5MTk5cmNyZWF0ZWRfY'
        'XNzZXJ0aW9uc4OiY3VybHgtc2VsZiNqdW1iZj1jMnBhLmFzc2VydGlvbnMvYzJwYS5pbmdyZWRpZW50LnYzZGhhc2hYINOCnTDKAKFeTHCiaIxflZNR7C7GG'
        '/sXBwQRlsbYxF99omN1cmx4KnNlbGYjanVtYmY9YzJwYS5hc3NlcnRpb25zL2MycGEuYWN0aW9ucy52MmRoYXNoWCB+/JPkXP6nYt/FDk9AGktVLsmZ/fa0U'
        'HcLuxGqxOSMh6JjdXJseClzZWxmI2p1bWJmPWMycGEuYXNzZXJ0aW9ucy9jMnBhLmhhc2guZGF0YWRoYXNoWCBjSCkhz7XmfW5IT6TfB5kfbW1/B4mY7+JCS'
        '/fYZNvbRGlzaWduYXR1cmV4TXNlbGYjanVtYmY9L2MycGEvdXJuOmMycGE6NWExZjg0YzItZGZiZi0zYTMyLWM4MjEtNDU1ODgxZGQwNzlhL2MycGEuc2lnb'
        'mF0dXJlY2FsZ2ZzaGEyNTYAAAiqanVtYgAAAClqdW1kYzJhcwARABCAAACqADibcQNjMnBhLmFzc2VydGlvbnMAAAAAtGp1bWIAAABAanVtZGNib3IAEQAQg'
        'AAAqgA4m3ETYzJwYS5oYXNoLmRhdGEAAAAAGGMyc2guXqx01WZ1Dc53HAui97m3AAAAbGNib3KkamV4Y2x1c2lvbnOBomVzdGFydBRmbGVuZ3RoGUStY2FsZ'
        '2ZzaGEyNTZkaGFzaFggtpGvewFUH9cqS/wMr/8ygnaUQchhQ2XOFhKNybAFm6xjcGFkTgAAAAAAAAAAAAAAAAAAAAABhWp1bWIAAABBanVtZGNib3IAEQAQg'
        'AAAqgA4m3ETYzJwYS5hY3Rpb25zLnYyAAAAABhjMnNoUmkVWGPNIhxSdr/sMUwtkgAAATxjYm9yoWdhY3Rpb25zgqJmYWN0aW9ua2MycGEub3BlbmVkanBhc'
        'mFtZXRlcnOha2luZ3JlZGllbnRzgaJjdXJseC1zZWxmI2p1bWJmPWMycGEuYXNzZXJ0aW9ucy9jMnBhLmluZ3JlZGllbnQudjNkaGFzaFgg04KdMMoAoV5Mc'
        'KJojF+Vk1HsLsYb+xcHBBGWxtjEX32jZmFjdGlvbmtjMnBhLmVkaXRlZGtkZXNjcmlwdGlvbngmQWRkZWQgaW1wZXJjZXB0aWJsZSBTeW50aElkIHdhdGVyb'
        'WFyay5xZGlnaXRhbFNvdXJjZVR5cGV4Rmh0dHA6Ly9jdi5pcHRjLm9yZy9uZXdzY29kZXMvZGlnaXRhbHNvdXJjZXR5cGUvdHJhaW5lZEFsZ29yaXRobWljT'
        'WVkaWEAAAZAanVtYgAAAERqdW1kY2JvcgARABCAAACqADibcRNjMnBhLmluZ3JlZGllbnQudjMAAAAAGGMyc2jKH05xWl8hR9I11qxM07NQAAAF9GNib3Kla'
        'WRjOmZvcm1hdGppbWFnZS9qcGVnbHJlbGF0aW9uc2hpcGhwYXJlbnRPZnF2YWxpZGF0aW9uUmVzdWx0c6FuYWN0aXZlTWFuaWZlc3SjZ2ZhaWx1cmWAZ3N1Y'
        '2Nlc3OIomRjb2RleBlzaWduaW5nQ3JlZGVudGlhbC50cnVzdGVkY3VybHhNc2VsZiNqdW1iZj0vYzJwYS91cm46YzJwYToyZWFiYmI2ZS04NWY3LWFkNzctN'
        'WJlNC00N2UzZjAwZmExY2MvYzJwYS5zaWduYXR1cmWiZGNvZGV4HWNsYWltU2lnbmF0dXJlLmluc2lkZVZhbGlkaXR5Y3VybHhNc2VsZiNqdW1iZj0vYzJwY'
        'S91cm46YzJwYToyZWFiYmI2ZS04NWY3LWFkNzctNWJlNC00N2UzZjAwZmExY2MvYzJwYS5zaWduYXR1cmWiZGNvZGV4GGNsYWltU2lnbmF0dXJlLnZhbGlkY'
        'XRlZGN1cmx4TXNlbGYjanVtYmY9L2MycGEvdXJuOmMycGE6MmVhYmJiNmUtODVmNy1hZDc3LTViZTQtNDdlM2YwMGZhMWNjL2MycGEuc2lnbmF0dXJlomRjb'
        '2RleBlhc3NlcnRpb24uaGFzaGVkVVJJLm1hdGNoY3VybHhhc2VsZiNqdW1iZj0vYzJwYS91cm46YzJwYToyZWFiYmI2ZS04NWY3LWFkNzctNWJlNC00N2UzZ'
        'jAwZmExY2MvYzJwYS5hc3NlcnRpb25zL2MycGEuaW5ncmVkaWVudC52M6JkY29kZXgZYXNzZXJ0aW9uLmhhc2hlZFVSSS5tYXRjaGN1cmx4ZHNlbGYjanVtY'
        'mY9L2MycGEvdXJuOmMycGE6MmVhYmJiNmUtODVmNy1hZDc3LTViZTQtNDdlM2YwMGZhMWNjL2MycGEuYXNzZXJ0aW9ucy9jMnBhLmluZ3JlZGllbnQudjNfX'
        'zGiZGNvZGV4GWFzc2VydGlvbi5oYXNoZWRVUkkubWF0Y2hjdXJseF5zZWxmI2p1bWJmPS9jMnBhL3VybjpjMnBhOjJlYWJiYjZlLTg1ZjctYWQ3Ny01YmU0L'
        'TQ3ZTNmMDBmYTFjYy9jMnBhLmFzc2VydGlvbnMvYzJwYS5hY3Rpb25zLnYyomRjb2RleBlhc3NlcnRpb24uaGFzaGVkVVJJLm1hdGNoY3VybHhdc2VsZiNqd'
        'W1iZj0vYzJwYS91cm46YzJwYToyZWFiYmI2ZS04NWY3LWFkNzctNWJlNC00N2UzZjAwZmExY2MvYzJwYS5hc3NlcnRpb25zL2MycGEuaGFzaC5kYXRhomRjb'
        '2RleBhhc3NlcnRpb24uZGF0YUhhc2gubWF0Y2hjdXJseF1zZWxmI2p1bWJmPS9jMnBhL3VybjpjMnBhOjJlYWJiYjZlLTg1ZjctYWQ3Ny01YmU0LTQ3ZTNmM'
        'DBmYTFjYy9jMnBhLmFzc2VydGlvbnMvYzJwYS5oYXNoLmRhdGFtaW5mb3JtYXRpb25hbIGiZGNvZGV4HnNpZ25pbmdDcmVkZW50aWFsLm9jc3Auc2tpcHBlZ'
        'GN1cmx4TXNlbGYjanVtYmY9L2MycGEvdXJuOmMycGE6MmVhYmJiNmUtODVmNy1hZDc3LTViZTQtNDdlM2YwMGZhMWNjL2MycGEuc2lnbmF0dXJlbmFjdGl2Z'
        'U1hbmlmZXN0omN1cmx4PnNlbGYjanVtYmY9L2MycGEvdXJuOmMycGE6MmVhYmJiNmUtODVmNy1hZDc3LTViZTQtNDdlM2YwMGZhMWNjZGhhc2hYIMLTTekml'
        'jnlmfFkCfncSgZgHJ+KICh8QvOhoXPZtU0JbmNsYWltU2lnbmF0dXJlomN1cmx4TXNlbGYjanVtYmY9L2MycGEvdXJuOmMycGE6MmVhYmJiNmUtODVmNy1hZ'
        'Dc3LTViZTQtNDdlM2YwMGZhMWNjL2MycGEuc2lnbmF0dXJlZGhhc2hYIB7d4vLdteWxqQ4lQ0oe2dBAVwU9LEdJ7cidINmHPwsvAAAmMmp1bWIAAABHanVtZ'
        'GMybWEAEQAQgAAAqgA4m3EDdXJuOmMycGE6ZGEzMmExZjMtZmQ0ZC0zOWI5LWM3ZmUtNDMxM2U0NjhlNjM4AAAAGThqdW1iAAAAKGp1bWRjMmNzABEAEIAAA'
        'KoAOJtxA2MycGEuc2lnbmF0dXJlAAAAGQhjYm9y0oRZBiuiASYYIYJZAz8wggM7MIICwKADAgECAhQAlvc3BlXYQAcOGUfgpWO/sWzqJTAKBggqhkjOPQQDA'
        'zBRMQswCQYDVQQGEwJVUzETMBEGA1UECgwKR29vZ2xlIExMQzEtMCsGA1UEAwwkR29vZ2xlIEMyUEEgTWVkaWEgU2VydmljZXMgMVAgSUNBIEczMB4XDTI2M'
        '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'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        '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'
        'WNib3Klamluc3RhbmNlSUR4JGY2NjI5ODY5LTYxNWQtMWIxZi03YTc4LTQxNjkyZjljNTA1NXRjbGFpbV9nZW5lcmF0b3JfaW5mb6JkbmFtZXgiR29vZ2xlI'
        'EMyUEEgQ29yZSBHZW5lcmF0b3IgTGlicmFyeWd2ZXJzaW9udTEwNDAxMzQ1NzU6MTA0MDEzNDU3NXJjcmVhdGVkX2Fzc2VydGlvbnODomN1cmx4LXNlbGYja'
        'nVtYmY9YzJwYS5hc3NlcnRpb25zL2MycGEuaW5ncmVkaWVudC52M2RoYXNoWCB6znvz4PhMXwl0bZjdQyFZGyDqL8AXSdYZbNNKcCx1nqJjdXJseCpzZWxmI'
        '2p1bWJmPWMycGEuYXNzZXJ0aW9ucy9jMnBhLmFjdGlvbnMudjJkaGFzaFgg9g6NnFI+Apk/U4MtA1lPepxvw7aCL1lp8HTSTAXUblyiY3VybHgpc2VsZiNqd'
        'W1iZj1jMnBhLmFzc2VydGlvbnMvYzJwYS5oYXNoLmRhdGFkaGFzaFggCVo8X7HcjfKPFqn+JUiWgWTb5n51Skmu3LfKHy9tUbNpc2lnbmF0dXJleE1zZWxmI'
        '2p1bWJmPS9jMnBhL3VybjpjMnBhOmRhMzJhMWYzLWZkNGQtMzliOS1jN2ZlLTQzMTNlNDY4ZTYzOC9jMnBhLnNpZ25hdHVyZWNhbGdmc2hhMjU2AAAKY2p1b'
        'WIAAAApanVtZGMyYXMAEQAQgAAAqgA4m3EDYzJwYS5hc3NlcnRpb25zAAAAALRqdW1iAAAAQGp1bWRjYm9yABEAEIAAAKoAOJtxE2MycGEuaGFzaC5kYXRhA'
        'AAAABhjMnNo8gIXCradJQGceG5LGv0MsgAAAGxjYm9ypGpleGNsdXNpb25zgaJlc3RhcnQYIWZsZW5ndGgZat9jYWxnZnNoYTI1NmRoYXNoWCBUt9R7dcl3o'
        'VOHEO5wK7k0JRzOEwx2FoYqWVc6dun6V2NwYWRNAAAAAAAAAAAAAAAAAAAAAZxqdW1iAAAAQWp1bWRjYm9yABEAEIAAAKoAOJtxE2MycGEuYWN0aW9ucy52M'
        'gAAAAAYYzJzaK8Nsq0UB2RU3/015JFaKOAAAAFTY2JvcqFnYWN0aW9uc4OiZmFjdGlvbmtjMnBhLm9wZW5lZGpwYXJhbWV0ZXJzoWtpbmdyZWRpZW50c4GiY'
        '3VybHgtc2VsZiNqdW1iZj1jMnBhLmFzc2VydGlvbnMvYzJwYS5pbmdyZWRpZW50LnYzZGhhc2hYIHrOe/Pg+ExfCXRtmN1DIVkbIOovwBdJ1hls00pwLHWeo'
        '2ZhY3Rpb25rYzJwYS5lZGl0ZWRrZGVzY3JpcHRpb253QWRkZWQgdmlzaWJsZSB3YXRlcm1hcmtxZGlnaXRhbFNvdXJjZVR5cGV4OGh0dHA6Ly9jdi5pcHRjL'
        'm9yZy9uZXdzY29kZXMvZGlnaXRhbHNvdXJjZXR5cGUvY29tcG9zaXRlomZhY3Rpb25uYzJwYS5jb252ZXJ0ZWRrZGVzY3JpcHRpb25xQ29udmVydGVkIHRvI'
        'C5wbmcAAAfianVtYgAAAERqdW1kY2JvcgARABCAAACqADibcRNjMnBhLmluZ3JlZGllbnQudjMAAAAAGGMyc2i4ShIeHVQVXwQEIgKapGkYAAAHlmNib3Kla'
        'WRjOmZvcm1hdGppbWFnZS9qcGVnbHJlbGF0aW9uc2hpcGhwYXJlbnRPZnF2YWxpZGF0aW9uUmVzdWx0c6JuYWN0aXZlTWFuaWZlc3SjZ2ZhaWx1cmWAZ3N1Y'
        '2Nlc3OLomRjb2Rlc3RpbWVTdGFtcC52YWxpZGF0ZWRjdXJseE1zZWxmI2p1bWJmPS9jMnBhL3VybjpjMnBhOjVhMWY4NGMyLWRmYmYtM2EzMi1jODIxLTQ1N'
        'Tg4MWRkMDc5YS9jMnBhLnNpZ25hdHVyZaJkY29kZXF0aW1lU3RhbXAudHJ1c3RlZGN1cmx4TXNlbGYjanVtYmY9L2MycGEvdXJuOmMycGE6NWExZjg0YzItZ'
        'GZiZi0zYTMyLWM4MjEtNDU1ODgxZGQwNzlhL2MycGEuc2lnbmF0dXJlomRjb2RleCFzaWduaW5nQ3JlZGVudGlhbC5vY3NwLm5vdFJldm9rZWRjdXJseE1zZ'
        'WxmI2p1bWJmPS9jMnBhL3VybjpjMnBhOjVhMWY4NGMyLWRmYmYtM2EzMi1jODIxLTQ1NTg4MWRkMDc5YS9jMnBhLnNpZ25hdHVyZaJkY29kZXgZc2lnbmluZ'
        '0NyZWRlbnRpYWwudHJ1c3RlZGN1cmx4TXNlbGYjanVtYmY9L2MycGEvdXJuOmMycGE6NWExZjg0YzItZGZiZi0zYTMyLWM4MjEtNDU1ODgxZGQwNzlhL2Myc'
        'GEuc2lnbmF0dXJlomRjb2RleB1jbGFpbVNpZ25hdHVyZS5pbnNpZGVWYWxpZGl0eWN1cmx4TXNlbGYjanVtYmY9L2MycGEvdXJuOmMycGE6NWExZjg0YzItZ'
        'GZiZi0zYTMyLWM4MjEtNDU1ODgxZGQwNzlhL2MycGEuc2lnbmF0dXJlomRjb2RleBhjbGFpbVNpZ25hdHVyZS52YWxpZGF0ZWRjdXJseE1zZWxmI2p1bWJmP'
        'S9jMnBhL3VybjpjMnBhOjVhMWY4NGMyLWRmYmYtM2EzMi1jODIxLTQ1NTg4MWRkMDc5YS9jMnBhLnNpZ25hdHVyZaJkY29kZXgZYXNzZXJ0aW9uLmhhc2hlZ'
        'FVSSS5tYXRjaGN1cmx4YXNlbGYjanVtYmY9L2MycGEvdXJuOmMycGE6NWExZjg0YzItZGZiZi0zYTMyLWM4MjEtNDU1ODgxZGQwNzlhL2MycGEuYXNzZXJ0a'
        'W9ucy9jMnBhLmluZ3JlZGllbnQudjOiZGNvZGV4GWFzc2VydGlvbi5oYXNoZWRVUkkubWF0Y2hjdXJseF5zZWxmI2p1bWJmPS9jMnBhL3VybjpjMnBhOjVhM'
        'WY4NGMyLWRmYmYtM2EzMi1jODIxLTQ1NTg4MWRkMDc5YS9jMnBhLmFzc2VydGlvbnMvYzJwYS5hY3Rpb25zLnYyomRjb2RleBlhc3NlcnRpb24uaGFzaGVkV'
        'VJJLm1hdGNoY3VybHhdc2VsZiNqdW1iZj0vYzJwYS91cm46YzJwYTo1YTFmODRjMi1kZmJmLTNhMzItYzgyMS00NTU4ODFkZDA3OWEvYzJwYS5hc3NlcnRpb'
        '25zL2MycGEuaGFzaC5kYXRhomRjb2RleCNpbmdyZWRpZW50LmNsYWltU2lnbmF0dXJlLnZhbGlkYXRlZGN1cmx4YXNlbGYjanVtYmY9L2MycGEvdXJuOmMyc'
        'GE6NWExZjg0YzItZGZiZi0zYTMyLWM4MjEtNDU1ODgxZGQwNzlhL2MycGEuYXNzZXJ0aW9ucy9jMnBhLmluZ3JlZGllbnQudjOiZGNvZGV4GGFzc2VydGlvb'
        'i5kYXRhSGFzaC5tYXRjaGN1cmx4XXNlbGYjanVtYmY9L2MycGEvdXJuOmMycGE6NWExZjg0YzItZGZiZi0zYTMyLWM4MjEtNDU1ODgxZGQwNzlhL2MycGEuY'
        'XNzZXJ0aW9ucy9jMnBhLmhhc2guZGF0YW1pbmZvcm1hdGlvbmFsgHBpbmdyZWRpZW50RGVsdGFzgaJ2aW5ncmVkaWVudEFzc2VydGlvblVSSXhhc2VsZiNqd'
        'W1iZj0vYzJwYS91cm46YzJwYTo1YTFmODRjMi1kZmJmLTNhMzItYzgyMS00NTU4ODFkZDA3OWEvYzJwYS5hc3NlcnRpb25zL2MycGEuaW5ncmVkaWVudC52M'
        '3B2YWxpZGF0aW9uRGVsdGFzo2dmYWlsdXJlgGdzdWNjZXNzgG1pbmZvcm1hdGlvbmFsgG5hY3RpdmVNYW5pZmVzdKJjdXJseD5zZWxmI2p1bWJmPS9jMnBhL'
        '3VybjpjMnBhOjVhMWY4NGMyLWRmYmYtM2EzMi1jODIxLTQ1NTg4MWRkMDc5YWRoYXNoWCBDY7HBVgxISEmSLTel3I/5FH1VVAuqITEjsbspouy3J25jbGFpb'
        'VNpZ25hdHVyZaJjdXJseE1zZWxmI2p1bWJmPS9jMnBhL3VybjpjMnBhOjVhMWY4NGMyLWRmYmYtM2EzMi1jODIxLTQ1NTg4MWRkMDc5YS9jMnBhLnNpZ25hd'
        'HVyZWRoYXNoWCAxYHD0LFjFnnmLouXpTxETt7K66n8+R6urPW8HFGusJgAAIQVqdW1iAAAAR2p1bWRjMm1hABEAEIAAAKoAOJtxA3VybjpjMnBhOmZmZTBhY'
        'zBjLWVmZmQtZDc2ZC1hMjQxLTQ1YWVlZmNhZDUwOAAAABMAanVtYgAAAChqdW1kYzJjcwARABCAAACqADibcQNjMnBhLnNpZ25hdHVyZQAAABLQY2JvctKEW'
        'QYqogEmGCGCWQM+MIIDOjCCAr+gAwIBAgITFY3IcrpnFQgnInA1yvtRsBovLDAKBggqhkjOPQQDAzBRMQswCQYDVQQGEwJVUzETMBEGA1UECgwKR29vZ2xlI'
        'ExMQzEtMCsGA1UEAwwkR29vZ2xlIEMyUEEgTWVkaWEgU2VydmljZXMgMVAgSUNBIEczMB4XDTI2MDgxMjEyMDQyNVoXDTI3MDgwNzEyMDQyNFowazELMAkGA'
        '1UEBhMCVVMxEzARBgNVBAoTCkdvb2dsZSBMTEMxHDAaBgNVBAsTE0dvb2dsZSBTeXN0ZW0gOTAyOTExKTAnBgNVBAMTIEdvb2dsZSBNZWRpYSBQcm9jZXNza'
        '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'
        'cfWHi3QRnvdYsrpidKdYHtIx9wACipKFdt6DebF9Hx29G0nAAACSGp1bWIAAAAnanVtZGMyY2wAEQAQgAAAqgA4m3EDYzJwYS5jbGFpbS52MgAAAAIZY2Jvc'
        'qVqaW5zdGFuY2VJRHgkYTQ0ZDlkMzktMzY5Ny1jNmJkLTM2YjQtNDY0YTkxNDdkMjgydGNsYWltX2dlbmVyYXRvcl9pbmZvomRuYW1leCJHb29nbGUgQzJQQ'
        'SBDb3JlIEdlbmVyYXRvciBMaWJyYXJ5Z3ZlcnNpb251MTA0NzM0MTg5OToxMDQ3MzQxODk5cmNyZWF0ZWRfYXNzZXJ0aW9uc4OiY3VybHgtc2VsZiNqdW1iZ'
        'j1jMnBhLmFzc2VydGlvbnMvYzJwYS5pbmdyZWRpZW50LnYzZGhhc2hYIDy7//74Ea94mOImml3ZpfswIXs7H7WH7zN6iRlqPwQfomN1cmx4KnNlbGYjanVtY'
        'mY9YzJwYS5hc3NlcnRpb25zL2MycGEuYWN0aW9ucy52MmRoYXNoWCCVdWHs5XNe7RTqlDfp86hmeaUWiBDOOx63TW+X0nkF5qJjdXJseClzZWxmI2p1bWJmP'
        'WMycGEuYXNzZXJ0aW9ucy9jMnBhLmhhc2guZGF0YWRoYXNoWCBoUCRsERdNluuakuyYbn1a3f8mv6DyzMu7J6tS8/mmRmlzaWduYXR1cmV4TXNlbGYjanVtY'
        'mY9L2MycGEvdXJuOmMycGE6ZmZlMGFjMGMtZWZmZC1kNzZkLWEyNDEtNDVhZWVmY2FkNTA4L2MycGEuc2lnbmF0dXJlY2FsZ2ZzaGEyNTYAAAtuanVtYgAAA'
        'ClqdW1kYzJhcwARABCAAACqADibcQNjMnBhLmFzc2VydGlvbnMAAAAAtGp1bWIAAABAanVtZGNib3IAEQAQgAAAqgA4m3ETYzJwYS5oYXNoLmRhdGEAAAAAG'
        'GMyc2jtv6CW1Jn8TCxVjSgYO4VXAAAAbGNib3KkamV4Y2x1c2lvbnOBomVzdGFydBoABJMsZmxlbmd0aBmL4GNhbGdmc2hhMjU2ZGhhc2hYIKmHIY9cIJ2b2'
        'hiHA6P7SDiNjYPjnZ/4UGvD15BgGeaqY3BhZEoAAAAAAAAAAAAAAAAB+mp1bWIAAABBanVtZGNib3IAEQAQgAAAqgA4m3ETYzJwYS5hY3Rpb25zLnYyAAAAA'
        'BhjMnNoqtaO86JcO/+4osHB1NB2AwAAAbFjYm9yomdhY3Rpb25zgqNmYWN0aW9ua2MycGEub3BlbmVka2Rlc2NyaXB0aW9ucE9wZW5lZCBieSBHb29nbGVqc'
        'GFyYW1ldGVyc6FraW5ncmVkaWVudHOBomN1cmx4LXNlbGYjanVtYmY9YzJwYS5hc3NlcnRpb25zL2MycGEuaW5ncmVkaWVudC52M2RoYXNoWCA8u//++BGve'
        'JjiJppd2aX7MCF7Ox+1h+8zeokZaj8EH6NmYWN0aW9ub2MycGEudHJhbnNjb2RlZHFkaWdpdGFsU291cmNlVHlwZXhGaHR0cDovL2N2LmlwdGMub3JnL25ld'
        '3Njb2Rlcy9kaWdpdGFsc291cmNldHlwZS9hbGdvcml0aG1pY2FsbHlFbmhhbmNlZGpwYXJhbWV0ZXJzoWtpbmdyZWRpZW50c4GiY3VybHgtc2VsZiNqdW1iZ'
        'j1jMnBhLmFzc2VydGlvbnMvYzJwYS5pbmdyZWRpZW50LnYzZGhhc2hYIDy7//74Ea94mOImml3ZpfswIXs7H7WH7zN6iRlqPwQfcmFsbEFjdGlvbnNJbmNsd'
        'WRlZPUAAAiPanVtYgAAAERqdW1kY2JvcgARABCAAACqADibcRNjMnBhLmluZ3JlZGllbnQudjMAAAAAGGMyc2gI9/WuC6v/3SyzAmc/SzCwAAAIQ2Nib3Kla'
        'WRjOmZvcm1hdGlpbWFnZS9wbmdscmVsYXRpb25zaGlwaHBhcmVudE9mcXZhbGlkYXRpb25SZXN1bHRzom5hY3RpdmVNYW5pZmVzdKNnZmFpbHVyZYBnc3VjY'
        '2Vzc4uiZGNvZGVzdGltZVN0YW1wLnZhbGlkYXRlZGN1cmx4TXNlbGYjanVtYmY9L2MycGEvdXJuOmMycGE6ZGEzMmExZjMtZmQ0ZC0zOWI5LWM3ZmUtNDMxM'
        '2U0NjhlNjM4L2MycGEuc2lnbmF0dXJlomRjb2RlcXRpbWVTdGFtcC50cnVzdGVkY3VybHhNc2VsZiNqdW1iZj0vYzJwYS91cm46YzJwYTpkYTMyYTFmMy1mZ'
        'DRkLTM5YjktYzdmZS00MzEzZTQ2OGU2MzgvYzJwYS5zaWduYXR1cmWiZGNvZGV4IXNpZ25pbmdDcmVkZW50aWFsLm9jc3Aubm90UmV2b2tlZGN1cmx4TXNlb'
        'GYjanVtYmY9L2MycGEvdXJuOmMycGE6ZGEzMmExZjMtZmQ0ZC0zOWI5LWM3ZmUtNDMxM2U0NjhlNjM4L2MycGEuc2lnbmF0dXJlomRjb2RleBlzaWduaW5nQ'
        '3JlZGVudGlhbC50cnVzdGVkY3VybHhNc2VsZiNqdW1iZj0vYzJwYS91cm46YzJwYTpkYTMyYTFmMy1mZDRkLTM5YjktYzdmZS00MzEzZTQ2OGU2MzgvYzJwY'
        'S5zaWduYXR1cmWiZGNvZGV4HWNsYWltU2lnbmF0dXJlLmluc2lkZVZhbGlkaXR5Y3VybHhNc2VsZiNqdW1iZj0vYzJwYS91cm46YzJwYTpkYTMyYTFmMy1mZ'
        'DRkLTM5YjktYzdmZS00MzEzZTQ2OGU2MzgvYzJwYS5zaWduYXR1cmWiZGNvZGV4GGNsYWltU2lnbmF0dXJlLnZhbGlkYXRlZGN1cmx4TXNlbGYjanVtYmY9L'
        '2MycGEvdXJuOmMycGE6ZGEzMmExZjMtZmQ0ZC0zOWI5LWM3ZmUtNDMxM2U0NjhlNjM4L2MycGEuc2lnbmF0dXJlomRjb2RleBlhc3NlcnRpb24uaGFzaGVkV'
        'VJJLm1hdGNoY3VybHhhc2VsZiNqdW1iZj0vYzJwYS91cm46YzJwYTpkYTMyYTFmMy1mZDRkLTM5YjktYzdmZS00MzEzZTQ2OGU2MzgvYzJwYS5hc3NlcnRpb'
        '25zL2MycGEuaW5ncmVkaWVudC52M6JkY29kZXgZYXNzZXJ0aW9uLmhhc2hlZFVSSS5tYXRjaGN1cmx4XnNlbGYjanVtYmY9L2MycGEvdXJuOmMycGE6ZGEzM'
        'mExZjMtZmQ0ZC0zOWI5LWM3ZmUtNDMxM2U0NjhlNjM4L2MycGEuYXNzZXJ0aW9ucy9jMnBhLmFjdGlvbnMudjKiZGNvZGV4GWFzc2VydGlvbi5oYXNoZWRVU'
        'kkubWF0Y2hjdXJseF1zZWxmI2p1bWJmPS9jMnBhL3VybjpjMnBhOmRhMzJhMWYzLWZkNGQtMzliOS1jN2ZlLTQzMTNlNDY4ZTYzOC9jMnBhLmFzc2VydGlvb'
        'nMvYzJwYS5oYXNoLmRhdGGiZGNvZGV4I2luZ3JlZGllbnQuY2xhaW1TaWduYXR1cmUudmFsaWRhdGVkY3VybHhhc2VsZiNqdW1iZj0vYzJwYS91cm46YzJwY'
        'TpkYTMyYTFmMy1mZDRkLTM5YjktYzdmZS00MzEzZTQ2OGU2MzgvYzJwYS5hc3NlcnRpb25zL2MycGEuaW5ncmVkaWVudC52M6JkY29kZXgYYXNzZXJ0aW9uL'
        'mRhdGFIYXNoLm1hdGNoY3VybHhdc2VsZiNqdW1iZj0vYzJwYS91cm46YzJwYTpkYTMyYTFmMy1mZDRkLTM5YjktYzdmZS00MzEzZTQ2OGU2MzgvYzJwYS5hc'
        '3NlcnRpb25zL2MycGEuaGFzaC5kYXRhbWluZm9ybWF0aW9uYWyAcGluZ3JlZGllbnREZWx0YXOConZpbmdyZWRpZW50QXNzZXJ0aW9uVVJJeGFzZWxmI2p1b'
        'WJmPS9jMnBhL3VybjpjMnBhOmRhMzJhMWYzLWZkNGQtMzliOS1jN2ZlLTQzMTNlNDY4ZTYzOC9jMnBhLmFzc2VydGlvbnMvYzJwYS5pbmdyZWRpZW50LnYzc'
        'HZhbGlkYXRpb25EZWx0YXOjZ2ZhaWx1cmWAZ3N1Y2Nlc3OAbWluZm9ybWF0aW9uYWyAonZpbmdyZWRpZW50QXNzZXJ0aW9uVVJJeGFzZWxmI2p1bWJmPS9jM'
        'nBhL3VybjpjMnBhOjVhMWY4NGMyLWRmYmYtM2EzMi1jODIxLTQ1NTg4MWRkMDc5YS9jMnBhLmFzc2VydGlvbnMvYzJwYS5pbmdyZWRpZW50LnYzcHZhbGlkY'
        'XRpb25EZWx0YXOjZ2ZhaWx1cmWAZ3N1Y2Nlc3OAbWluZm9ybWF0aW9uYWyAbmFjdGl2ZU1hbmlmZXN0omN1cmx4PnNlbGYjanVtYmY9L2MycGEvdXJuOmMyc'
        'GE6ZGEzMmExZjMtZmQ0ZC0zOWI5LWM3ZmUtNDMxM2U0NjhlNjM4ZGhhc2hYIGRYxRfrpgGNCVMkFvpG4RViBrcg8aTycTC2idDyPu67bmNsYWltU2lnbmF0d'
        'XJlomN1cmx4TXNlbGYjanVtYmY9L2MycGEvdXJuOmMycGE6ZGEzMmExZjMtZmQ0ZC0zOWI5LWM3ZmUtNDMxM2U0NjhlNjM4L2MycGEuc2lnbmF0dXJlZGhhc'
        '2hYIJ/D+hjsbqfGbJ0e5xxq+djNn3hLAjKgZOJpkqAAGOlN'
    ),
}

if st.session_state.account:
    account = st.session_state.account
    if account["role"] == "ADMIN":
        st.markdown('<span class="admin-workspace-marker" aria-hidden="true"></span>', unsafe_allow_html=True)
        render_sidebar_brand()
        st.sidebar.divider()
        try:
            initialize_admin()
        except Exception as exc:
            st.error(f"Database initialization error: {exc}")
        render_admin(account, execute, parse_analysis, (USERS, VIDEOS, TRANSCRIPTS, ANALYSIS))
    else:
        render_sidebar_brand()
        st.sidebar.markdown('<div class="sidebar-caption">WORKSPACE</div>', unsafe_allow_html=True)
        pages = list(EMPLOYEE_NAV_ICONS)
        if "employee_nav" not in st.session_state or st.session_state.employee_nav not in pages:
            st.session_state.employee_nav = pages[0]
        selected_page = st.sidebar.radio(
            "Navigation", pages, key="employee_nav", label_visibility="collapsed",
            format_func=lambda p: f":material/{EMPLOYEE_NAV_ICONS[p][0]}: {EMPLOYEE_NAV_ICONS[p][1]}",
        )
        st.sidebar.divider()
        render_sidebar_account(account)
        if st.sidebar.button(":material/logout: Log out", use_container_width=True):
            st.session_state.account = None
            st.session_state.pop("employee_nav", None)
            for ui_key in ("global_session_search", "workspace_video_mode", "workspace_feedback_id",
                           "workspace_open_session", "workspace_submissions_filter", "workspace_insight_skill",
                           "employee_video_mode", "feedback_session"):
                st.session_state.pop(ui_key, None)
            st.rerun()
        employee_dashboard(account, selected_page)
else:
    login_screen()
