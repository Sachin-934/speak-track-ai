"""Administrator workspace for SpeakTrack AI."""
import logging
import html
import altair as alt
import pandas as pd
import streamlit as st

log = logging.getLogger("speaktrack.admin")
NAVY, ORANGE, BLUE = "#183957", "#C75C17", "#527EAB"


@st.cache_data(ttl=120, show_spinner="Loading workspace data...")
def load_data(_execute, _parse, users_t, videos_t, transcripts_t, analysis_t):
    def frame(sql, cols):
        return pd.DataFrame([list(r) for r in (_execute(sql, fetch=True) or [])], columns=cols)

    users = frame(f"SELECT emp_id, username, name, team, role, is_active, created_at FROM {users_t}",
                  ["emp_id", "Username", "Name", "Team", "Role", "Active", "date"])
    videos = frame(f"SELECT video_id, emp_id, original_filename, uploaded_at, file_size_bytes, upload_status FROM {videos_t}",
                   ["video_id", "emp_id", "Filename", "date", "bytes", "Status"])
    trans = frame(f"SELECT video_id, emp_id, detected_language, audio_duration_seconds, processing_status, created_at FROM {transcripts_t}",
                  ["video_id", "emp_id", "Language", "seconds", "Status", "date"])
    raw = frame(f"SELECT video_id, emp_id, analysis_json, analyzed_at FROM {analysis_t}",
                ["video_id", "emp_id", "json", "date"])
    scored = []
    for r in raw.itertuples():
        try:
            d = _parse(r.json)
            scored.append([r.video_id, r.emp_id, float(d.get("overall_score", 0) or 0),
                           d.get("performance_level", "Not available"), r.date])
        except Exception:
            log.exception("Bad analysis payload for video %s", r.video_id)
    scores = pd.DataFrame(scored, columns=["video_id", "emp_id", "Score", "Level", "date"])

    for df in (users, videos, trans, scores):
        df["date"] = pd.to_datetime(df["date"], utc=True, errors="coerce")
    # "DataTeam", "Data team" and "Data Team" are one team.
    key = users["Team"].fillna("Unassigned").str.replace(r"\s+", "", regex=True).str.lower()
    preferred = users["Team"].fillna("Unassigned").groupby(key).agg(
        lambda s: max(s, key=lambda t: (" " in t, t.istitle()))).str.title().replace({"Hr": "HR"})
    users["Team (raw)"], users["Team"] = users["Team"], key.map(preferred)
    people = users.drop_duplicates("emp_id").set_index("emp_id")
    for df in (videos, trans, scores):
        df["Employee"] = df["emp_id"].map(people["Name"]).fillna(df["emp_id"])
    return users, videos, trans, scores


def latest(df):
    """Keep only the newest record for each video."""
    return df.sort_values("date").drop_duplicates("video_id", keep="last")


def draw(chart, title, height=225):
    st.markdown(f'<div class="admin-chart-title">{html.escape(str(title))}</div>',
                unsafe_allow_html=True)
    st.altair_chart(
        chart.properties(height=height, padding={"left": 3, "top": 6, "right": 12, "bottom": 4})
        .configure(background="#FFFFFF")
        .configure_view(strokeWidth=0)
        .configure_axis(labelColor=NAVY, titleColor=NAVY, labelFontSize=11,
                        titleFontSize=11, domainColor="#D4E0EB", tickColor="#D4E0EB",
                        tickSize=4, labelPadding=5, gridColor="#E4EBF2")
        .configure_legend(labelColor=NAVY, labelFontSize=11, symbolSize=100,
                          padding=5, orient="bottom"),
        use_container_width=True, theme=None,
    )


def bars(df, field, title, value=None, color=ORANGE):
    if df.empty:
        st.info(f"No data yet for: {title.lower()}.")
        return
    g = df.groupby(field)
    data = (g[value].sum() if value else g.size()).reset_index(name="Total")
    draw(alt.Chart(data).mark_bar(color=color, cornerRadiusEnd=5).encode(
        x=alt.X("Total:Q", title=value or "Count"), y=alt.Y(f"{field}:N", sort="-x", title=None),
        tooltip=[field, alt.Tooltip("Total:Q", format=".1f")]), title)


def table(df, name, **kwargs):
    st.dataframe(df, use_container_width=True, hide_index=True, **kwargs)
    # Neutralise spreadsheet formulas typed into names or filenames.
    safe = df.apply(lambda c: c.map(lambda v: "'" + v if isinstance(v, str) and v.startswith(("=", "+", "-", "@")) else v))
    st.download_button(":material/download: Export CSV", safe.to_csv(index=False), f"{name}.csv", "text/csv",
                       key=f"dl_{name}")


def pick(df, column, label):
    chosen = st.multiselect(label, sorted(df[column].dropna().unique()), placeholder="All", key=f"f_{label}")
    return df[df[column].isin(chosen)] if chosen else df


def metrics(*items):
    with st.container(key="admin_metrics"):
        for col, (label, value) in zip(st.columns(len(items), gap="small"), items):
            col.metric(label, value)


def overview(users, videos, trans, scores):
    ids = set(videos.video_id)
    done, analysed = ids & set(trans.video_id), ids & set(scores.video_id)
    avg = latest(scores).Score.mean()
    metrics(("Accounts", len(users)), ("Videos uploaded", len(videos)),
            ("Videos transcribed", len(done)), ("Average score", "—" if pd.isna(avg) else f"{avg:.1f}/100"))
    left, right = st.columns([1.5, 1], gap="medium")
    with left:
        with st.container(border=True, key="admin_daily_activity"):
            activity = pd.concat([d[["date"]].assign(Activity=n) for d, n in
                                  ((videos, "Uploads"), (trans, "Transcript runs"), (scores, "Analyses"))]).dropna()
            if not activity.empty:
                activity["Day"] = activity.date.dt.strftime("%Y-%m-%d")
                data = activity.groupby(["Day", "Activity"]).size().reset_index(name="Count")
                draw(alt.Chart(data).mark_bar(cornerRadiusEnd=3).encode(
                    x=alt.X("Day:O", title=None, axis=alt.Axis(
                        labelAngle=-25, labelOverlap="greedy",
                        labelExpr="utcFormat(toDate(datum.label), '%d %b')")),
                    y=alt.Y("Count:Q", axis=alt.Axis(tickMinStep=1, format="d")),
                    xOffset="Activity:N", tooltip=["Day", "Activity", "Count"],
                    color=alt.Color("Activity:N",
                        scale=alt.Scale(domain=["Analyses", "Transcript runs", "Uploads"],
                                        range=[BLUE, NAVY, ORANGE]),
                        legend=alt.Legend(orient="bottom", title=None))), "Daily activity (UTC)")
            else:
                st.markdown('<div class="admin-chart-title">Daily activity (UTC)</div>',
                            unsafe_allow_html=True)
                st.info("No activity records yet.")
    with right:
        with st.container(border=True, key="admin_pipeline"):
            stages = pd.DataFrame({"Stage": ["Uploaded", "Transcribed", "Analysed"],
                                   "Videos": [len(ids), len(done), len(analysed)]})
            draw(alt.Chart(stages).mark_bar(cornerRadiusEnd=5).encode(
                x=alt.X("Videos:Q", axis=alt.Axis(tickMinStep=1, format="d")),
                y=alt.Y("Stage:N", sort=["Uploaded", "Transcribed", "Analysed"], title=None),
                color=alt.Color("Stage:N",
                                scale=alt.Scale(domain=["Uploaded", "Transcribed", "Analysed"],
                                                range=[NAVY, BLUE, ORANGE]), legend=None),
                tooltip=["Stage", "Videos"]), "Processing pipeline")
    with st.container(border=True, key="admin_quality"):
        st.markdown('<div class="admin-panel-title">Data quality</div>', unsafe_allow_html=True)
        checks = [
            ("Repeat transcript runs for the same video", len(trans) - trans.video_id.nunique()),
            ("Uploaded videos without a transcript", len(ids - done)),
            ("Transcribed videos without an analysis", len(done - analysed)),
            ("Transcripts with no matching upload", len(set(trans.video_id) - ids)),
            ("Team names with inconsistent spelling", int((users["Team"] != users["Team (raw)"]).sum())),
        ]
        st.dataframe([{"Check": c, "Records": n, "Result": "Review" if n else "Passed"} for c, n in checks],
                     use_container_width=True, hide_index=True,
                     column_config={"Check": st.column_config.TextColumn("Check", width="large"),
                                    "Records": st.column_config.NumberColumn("Records", format="%d"),
                                    "Result": st.column_config.TextColumn("Result", width="medium")})



def accounts(users, *_):
    query = st.text_input("Search", placeholder="Name, username or employee ID")
    a, b = st.columns(2)
    with a:
        view = pick(users, "Team", "Team")
    with b:
        view = pick(view, "Role", "Role")
    if query:
        hit = view[["Name", "Username", "emp_id"]].fillna("").agg(" ".join, axis=1)
        view = view[hit.str.contains(query, case=False, regex=False)]
    metrics(("Shown", len(view)), ("Active", int(view.Active.fillna(False).sum())), ("Teams", view.Team.nunique()))
    bars(view, "Team", "Accounts by team")
    table(view.drop(columns="Team (raw)").rename(columns={"emp_id": "Employee ID", "date": "Created (UTC)"}), "accounts")


def uploads(users, videos, *_):
    a, b = st.columns(2)
    with a:
        view = pick(videos, "Employee", "Employee")
    with b:
        view = pick(view, "Status", "Upload status")
    view = view.assign(MB=(view.bytes.fillna(0) / 1048576).round(2))
    metrics(("Videos", len(view)), ("Storage used", f"{view.MB.sum():.1f} MB"), ("Uploaders", view.emp_id.nunique()))
    a, b = st.columns(2)
    with a:
        bars(view, "Employee", "Videos per employee")
    with b:
        bars(view, "Employee", "Storage per employee", "MB", NAVY)
    table(view[["Employee", "emp_id", "Filename", "date", "MB", "Status", "video_id"]], "video_uploads")


def transcripts(users, videos, trans, scores):
    only_latest = st.toggle("Show only the latest run for each video", value=True)
    view = pick(latest(trans) if only_latest else trans, "Employee", "Employee")
    view = view.assign(Minutes=(view.seconds.fillna(0) / 60).round(2))
    view = view.merge(videos[["video_id", "Filename"]].drop_duplicates("video_id"), on="video_id", how="left")
    metrics(("Records", len(view)), ("Unique videos", view.video_id.nunique()), ("Audio minutes", f"{view.Minutes.sum():.1f}"))
    bars(view, "Employee", "Audio minutes per employee", "Minutes", BLUE)
    table(view[["Employee", "Filename", "Language", "Minutes", "Status", "date", "video_id"]], "transcripts")


def performance(users, videos, trans, scores):
    if scores.empty:
        st.info("No analyses yet. Scores appear after an employee's video is analysed.")
        return
    data = latest(scores).sort_values("date")
    summary = data.groupby(["emp_id", "Employee"], as_index=False).agg(
        Sessions=("Score", "size"), Average=("Score", "mean"), Latest=("Score", "last"), Best=("Score", "max"))
    summary = summary.sort_values("Average", ascending=False).round(1)
    metrics(("Team average", f"{data.Score.mean():.1f}"), ("Highest score", f"{data.Score.max():.0f}"),
            ("Employees assessed", len(summary)), ("Below 50", int((summary.Latest < 50).sum())))
    st.caption("Select a row to see that employee's trend.")
    event = st.dataframe(summary, use_container_width=True, hide_index=True, on_select="rerun",
                         selection_mode="single-row", key="perf_table", column_config={
                             c: st.column_config.ProgressColumn(c, min_value=0, max_value=100, format="%.0f")
                             for c in ("Average", "Latest")})
    rows = [i for i in event.selection.rows if i < len(summary)]
    person = summary.iloc[rows[0] if rows else 0]
    left, right = st.columns([1.5, 1])
    with left:
        draw(alt.Chart(data[data.emp_id == person.emp_id]).mark_line(color=ORANGE, point=True).encode(
            x=alt.X("date:T", title=None), y=alt.Y("Score:Q", scale=alt.Scale(domain=[0, 100])),
            tooltip=[alt.Tooltip("date:T", title="Analysed"), "Score", "Level"]), f"Score trend: {person.Employee}")
    with right:
        bars(data, "Level", "Sessions by performance level", color=NAVY)
    table(data[["Employee", "emp_id", "Score", "Level", "date", "video_id"]], "performance")


PAGES = {
    ":material/dashboard: Overview": (overview, "Activity, pipeline health and data quality."),
    ":material/group: Accounts": (accounts, "Registered employees and administrators."),
    ":material/video_library: Video uploads": (uploads, "Submitted videos and storage use."),
    ":material/description: Transcripts": (transcripts, "Transcription runs and audio volume."),
    ":material/monitoring: Performance": (performance, "Communication scores by employee."),
}


def render_admin(account, execute, parse_analysis, tables):
    page = st.sidebar.radio("Navigation", list(PAGES), key="admin_nav", label_visibility="collapsed")
    st.sidebar.divider()
    name = str(account.get("name") or "Administrator")
    initials = "".join(part[0].upper() for part in name.split()[:2]) or "A"
    st.sidebar.markdown(
        f'<div class="sidebar-user"><div class="sidebar-avatar">{html.escape(initials)}</div>'
        f'<div class="sidebar-user-copy"><b title="{html.escape(name, quote=True)}">{html.escape(name)}</b>'
        '<small>Administrator</small></div></div>', unsafe_allow_html=True)
    if st.sidebar.button(":material/refresh: Refresh data", use_container_width=True):
        load_data.clear()
    if st.sidebar.button(":material/logout: Log out", use_container_width=True):
        st.session_state.account = None
        st.session_state.pop("admin_nav", None)
        st.rerun()
    view, subtitle = PAGES[page]
    st.title(page)
    st.caption(subtitle)
    try:
        view(*load_data(execute, parse_analysis, *tables))
    except Exception as exc:
        log.exception("Admin page failed")
        st.error(f"Could not load this page: {type(exc).__name__}: {exc}")
