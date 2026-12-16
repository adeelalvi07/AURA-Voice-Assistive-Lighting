"""
AI Voice Assistive Lighting System - Control Center
Arduino + Whisper + FastAPI + SQLite + Streamlit

Screen 1 (no scrolling): live LED state, room condition, API health,
                          latest command, latest decision, summary figures.
Below the fold         : analytics charts and database records (tabs).

Tip: a dark theme is forced through .streamlit/config.toml (shipped with this
file). Keep that folder next to where you run `streamlit run`.
"""

import html
import os
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd
import plotly.express as px
import requests
import streamlit as st


def resolve_db_path() -> Path:
    """Resolve the SQLite database path for both dev and PyInstaller frozen builds."""
    env_path = os.environ.get("AURA_DB_PATH")
    if env_path:
        return Path(env_path).expanduser().resolve()
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / "Database" / "voice_assistive.db"
    return Path(__file__).resolve().parent.parent / "Database" / "voice_assistive.db"


# ----------------------------------------------------------------------------
# Configuration
# ----------------------------------------------------------------------------
DB_PATH = resolve_db_path()
API_URL = os.environ.get("AURA_API_URL", "http://127.0.0.1:8000")

# Chart colours (kept in sync with the CSS variables below)
C_GREEN = "#3ddc84"
C_RED = "#ef6461"
C_AMBER = "#e8b04a"
C_SLATE = "#8fa3c7"
C_LINE = "#6aa9d8"
C_TEXT = "#e8eaed"

st.set_page_config(
    page_title="AI Assistive Lighting | Control Center",
    page_icon="💡",
    layout="wide",
    initial_sidebar_state="collapsed",
)


# ----------------------------------------------------------------------------
# Styling
# ----------------------------------------------------------------------------
CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;500;600&display=swap');

:root {
    --bg: #12151a;
    --panel: #1a1e25;
    --panel-2: #20252d;
    --line: #2c323c;
    --text: #e8eaed;
    --muted: #9aa3b2;
    --green: #3ddc84;
    --red: #ef6461;
    --amber: #e8b04a;
    --slate: #8fa3c7;
    color-scheme: dark;
}

html, body, .stApp, [class*="css"] {
    font-family: 'IBM Plex Sans', 'Segoe UI', system-ui, -apple-system, sans-serif;
}
.stApp { background: var(--bg); color: var(--text); }
.stApp p, .stApp label, .stApp h1, .stApp h2, .stApp h3, .stApp li { color: var(--text); }
section[data-testid="stSidebar"] { background: var(--panel); border-right: 1px solid var(--line); }

#MainMenu, footer { visibility: hidden; }
header[data-testid="stHeader"] { background: transparent; }

.block-container {
    padding: 1.2rem 2rem 2rem 2rem !important;
    max-width: 1500px !important;
}
div[data-testid="stVerticalBlock"] { gap: 1rem; }

/* ---------- Screen 1 ---------- */
.stage { display: flex; flex-direction: column; gap: 18px; }
@media (min-width: 901px) and (min-height: 640px) {
    .stage { min-height: calc(100vh - 3rem); }
}

.top {
    display: flex; flex-wrap: wrap; align-items: center;
    justify-content: space-between; gap: 12px;
    padding-bottom: 16px; border-bottom: 1px solid var(--line);
}
.top h1 { font-size: 1.4rem; font-weight: 600; margin: 0; padding: 0; line-height: 1.25; }
.top .sub { font-size: 0.88rem; color: var(--muted); margin-top: 4px; }
.chips { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.chip {
    display: inline-flex; align-items: center; gap: 8px;
    border: 1px solid var(--line); border-radius: 6px;
    padding: 6px 12px; font-size: 0.82rem; color: var(--text); background: var(--panel);
}
.chip.quiet { color: var(--muted); }
.dot { width: 8px; height: 8px; border-radius: 50%; background: #566178; display: inline-block; flex-shrink: 0; }
.dot.green { background: var(--green); }
.dot.red { background: var(--red); }

.main {
    flex: 1; display: grid; gap: 18px;
    grid-template-columns: minmax(280px, 400px) 1fr;
}
@media (max-width: 900px) { .main { grid-template-columns: 1fr; } }

/* LED panel */
.led {
    border: 1px solid var(--line); border-radius: 16px; background: var(--panel);
    padding: 26px 28px; display: flex; flex-direction: column; gap: 18px;
    min-height: 340px;
}
.led .k { font-size: 0.9rem; color: var(--muted); }
.led .center { flex: 1; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 12px; }
.led svg { width: 150px; height: 150px; }
.led .state { font-size: 2.4rem; font-weight: 600; letter-spacing: 0.5px; line-height: 1; }
.led .note { font-size: 0.88rem; color: var(--muted); }
.led dl { margin: 0; display: grid; grid-template-columns: auto 1fr; gap: 6px 16px; font-size: 0.86rem;
          border-top: 1px solid var(--line); padding-top: 16px; }
.led dt { color: var(--muted); }
.led dd { margin: 0; color: var(--text); overflow-wrap: anywhere; text-align: right; }

.led .ray { stroke: var(--green); stroke-width: 4; stroke-linecap: round; opacity: 0; }
.led .bulb { fill: #262c35; stroke: #3a424e; stroke-width: 3; }
.led .base { fill: #323a46; }

.led.on { border-color: rgba(61,220,132,0.55); }
.led.on .bulb { fill: var(--green); stroke: #9bf0c0; animation: glow 3s ease-in-out infinite; }
.led.on .base { fill: #4b8a67; }
.led.on .ray { opacity: 1; }
.led.on .state { color: var(--green); }
.led.off .state, .led.unknown .state { color: #6b7587; }
@keyframes glow {
    0%, 100% { filter: drop-shadow(0 0 10px rgba(61,220,132,0.55)); }
    50% { filter: drop-shadow(0 0 22px rgba(61,220,132,0.85)); }
}
@media (prefers-reduced-motion: reduce) { .led.on .bulb { animation: none; } }

/* Status tiles */
.tiles {
    display: grid; gap: 18px;
    grid-template-columns: repeat(auto-fit, minmax(250px, 1fr));
    grid-auto-rows: minmax(150px, 1fr);
}
.tile {
    border: 1px solid var(--line); border-left-width: 5px; border-radius: 8px;
    background: var(--panel); padding: 22px 24px;
    display: flex; flex-direction: column; gap: 10px; min-width: 0;
}
.tile.green { border-left-color: var(--green); }
.tile.red { border-left-color: var(--red); }
.tile.amber { border-left-color: var(--amber); }
.tile.slate { border-left-color: var(--slate); }
.tile.none { border-left-color: #3a424e; }
.tile .k { font-size: 0.9rem; color: var(--muted); }
.tile .v { font-size: 1.7rem; font-weight: 600; line-height: 1.2; display: flex; align-items: center; gap: 10px; overflow-wrap: anywhere; }
.tile .v.txt { font-size: 1.35rem; }
.tile .v svg { width: 28px; height: 28px; flex-shrink: 0; }
.tile .meta { font-size: 0.86rem; color: var(--muted); line-height: 1.55; overflow-wrap: anywhere; }

/* Summary strip */
.summary {
    display: grid; gap: 1px; background: var(--line);
    border: 1px solid var(--line); border-radius: 10px; overflow: hidden;
    grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
}
.summary .cell { background: var(--panel); padding: 18px 24px; }
.summary .k { font-size: 0.86rem; color: var(--muted); margin-bottom: 4px; }
.summary .v { font-size: 1.6rem; font-weight: 600; line-height: 1.2; }
.summary .v small { font-size: 0.85rem; font-weight: 400; color: var(--muted); margin-left: 6px; }

.hint { text-align: center; font-size: 0.82rem; color: var(--muted); padding: 2px 0 0 0; }

/* ---------- Below the fold ---------- */
.sec-title { font-size: 1.25rem; font-weight: 600; margin: 10px 0 2px 0; }
.sec-note { font-size: 0.88rem; color: var(--muted); margin-bottom: 8px; }
.sub-title { font-size: 1rem; font-weight: 600; margin: 0 0 2px 0; }

button[data-baseweb="tab"] { font-weight: 500; font-size: 0.95rem; }
div[data-testid="stPlotlyChart"] {
    background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 6px;
}

/* Let Streamlit columns wrap instead of squeezing on tablets/phones */
div[data-testid="stHorizontalBlock"] { flex-wrap: wrap !important; gap: 1rem !important; }
div[data-testid="stHorizontalBlock"] > div[data-testid="stColumn"],
div[data-testid="stHorizontalBlock"] > div[data-testid="column"] {
    flex: 1 1 340px !important; min-width: min(100%, 340px) !important; width: auto !important;
}

.footer { text-align: center; font-size: 0.8rem; color: #6b7587; padding: 18px 0 4px 0; }

@media (max-width: 640px) {
    .block-container { padding: 0.8rem 0.9rem 1.5rem 0.9rem !important; }
    .top h1 { font-size: 1.2rem; }
    .led { padding: 20px; min-height: 300px; }
    .led svg { width: 120px; height: 120px; }
    .led .state { font-size: 2rem; }
    .tile { padding: 18px 20px; }
    .tile .v { font-size: 1.5rem; }
    .summary .cell { padding: 14px 18px; }
}
</style>
"""
st.markdown(CSS, unsafe_allow_html=True)


# ----------------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------------
def load_data(query):
    """Run a query and return a DataFrame. Never raises: returns empty on failure."""
    try:
        with sqlite3.connect(DB_PATH) as conn:
            return pd.read_sql_query(query, conn)
    except Exception:
        return pd.DataFrame()


def scalar(query, column, default=0):
    df = load_data(query)
    if df.empty or column not in df.columns:
        return default
    value = df.iloc[0][column]
    return default if pd.isna(value) else value


def get_api_status():
    try:
        return requests.get(f"{API_URL}/health", timeout=2).status_code == 200
    except requests.RequestException:
        return False


def val(row, key, default="-"):
    """Safely read a field from a pandas row (or None)."""
    if row is None:
        return default
    try:
        value = row[key] if key in row.index else default
    except Exception:
        return default
    if value is None or (not isinstance(value, str) and pd.isna(value)):
        return default
    return value


def esc(value):
    return html.escape(str(value))


def fmt_ts(value):
    if value in (None, "-"):
        return "-"
    parsed = pd.to_datetime(value, errors="coerce")
    if pd.isna(parsed):
        return str(value)
    return parsed.strftime("%d %b %Y, %H:%M:%S")


def prettify(value):
    return str(value).replace("_", " ").strip().title()


def parse_led_state(raw):
    """Return 'on', 'off' or 'unknown' for whatever the actuator log stored."""
    if raw is None:
        return "unknown"
    text = str(raw).strip().upper()
    if text in ("ON", "1", "TRUE", "HIGH", "TURN_ON", "LIGHT_ON") or text.endswith("_ON"):
        return "on"
    if text in ("OFF", "0", "FALSE", "LOW", "TURN_OFF", "LIGHT_OFF") or text.endswith("_OFF"):
        return "off"
    return "unknown"


def safe_columns(df, wanted):
    return [c for c in wanted if c in df.columns]


def show_table(df, columns, key, filename):
    cols = safe_columns(df, columns)
    if df.empty or not cols:
        st.info("No records yet.")
        return
    data = df[cols].copy()
    try:
        st.dataframe(data, width="stretch", hide_index=True, height=440)
    except Exception:
        st.dataframe(data, use_container_width=True, hide_index=True, height=440)
    st.download_button(
        "Download CSV",
        data.to_csv(index=False).encode("utf-8"),
        file_name=filename,
        mime="text/csv",
        key=key,
    )


def style_fig(fig, height=320):
    fig.update_layout(
        template="plotly_dark",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        height=height,
        margin=dict(l=14, r=14, t=50, b=14),
        font=dict(color=C_TEXT, family="IBM Plex Sans, Segoe UI, sans-serif"),
        title=dict(font=dict(size=15)),
        legend=dict(orientation="h", yanchor="bottom", y=-0.22, xanchor="center", x=0.5),
    )
    fig.update_xaxes(gridcolor="#262c35", zeroline=False)
    fig.update_yaxes(gridcolor="#262c35", zeroline=False)
    return fig


def plot(fig):
    st.plotly_chart(fig)


def rerun():
    if hasattr(st, "rerun"):
        st.rerun()
    else:
        st.experimental_rerun()


# ---- Inline icons ----------------------------------------------------------
ICON_SUN = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="#e8b04a" stroke-width="2" stroke-linecap="round">'
    '<circle cx="12" cy="12" r="4"/>'
    '<path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M4.9 19.1L7 17M17 7l2.1-2.1"/>'
    "</svg>"
)
ICON_MOON = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="#8fa3c7" stroke-width="2" stroke-linecap="round" '
    'stroke-linejoin="round"><path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z"/></svg>'
)
ICON_NONE = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="#6b7587" stroke-width="2" stroke-linecap="round">'
    '<circle cx="12" cy="12" r="9"/><path d="M8 12h8"/></svg>'
)

BULB_SVG = (
    '<svg viewBox="0 0 120 120" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">'
    '<line class="ray" x1="60" y1="16" x2="60" y2="6"/>'
    '<line class="ray" x1="31.7" y1="27.7" x2="24.6" y2="20.6"/>'
    '<line class="ray" x1="88.3" y1="27.7" x2="95.4" y2="20.6"/>'
    '<line class="ray" x1="20" y1="56" x2="10" y2="56"/>'
    '<line class="ray" x1="100" y1="56" x2="110" y2="56"/>'
    '<circle class="bulb" cx="60" cy="56" r="32"/>'
    '<rect class="base" x="44" y="91" width="32" height="10" rx="3"/>'
    '<rect class="base" x="50" y="103" width="20" height="7" rx="3"/>'
    "</svg>"
)


# ---- HTML builders ---------------------------------------------------------
def build_led(state, reason, when):
    labels = {"on": "ON", "off": "OFF", "unknown": "UNKNOWN"}
    notes = {
        "on": "Light is switched on",
        "off": "Light is switched off",
        "unknown": "No LED command recorded yet",
    }
    return (
        f'<div class="led {state}">'
        f'<div class="k">LED status (last commanded)</div>'
        f'<div class="center">{BULB_SVG}'
        f'<div class="state">{labels[state]}</div>'
        f'<div class="note">{notes[state]}</div></div>'
        f"<dl><dt>Reason</dt><dd>{esc(reason)}</dd>"
        f"<dt>Commanded at</dt><dd>{esc(when)}</dd></dl>"
        f"</div>"
    )


def build_tile(label, value_html, meta, tone="none", text=False):
    cls = "v txt" if text else "v"
    return (
        f'<div class="tile {tone}">'
        f'<div class="k">{esc(label)}</div>'
        f'<div class="{cls}">{value_html}</div>'
        f'<div class="meta">{meta}</div>'
        f"</div>"
    )


def build_summary(items):
    cells = "".join(
        f'<div class="cell"><div class="k">{esc(label)}</div>'
        f'<div class="v">{esc(value)}{f"<small>{esc(unit)}</small>" if unit else ""}</div></div>'
        for label, value, unit in items
    )
    return f'<div class="summary">{cells}</div>'


# ----------------------------------------------------------------------------
# Pre-flight checks
# ----------------------------------------------------------------------------
if not DB_PATH.exists():
    st.error(f"Database file not found at: {DB_PATH}")
    st.info("Start the backend first so the database is created, then reload this page.")
    st.stop()


# ----------------------------------------------------------------------------
# Sidebar
# ----------------------------------------------------------------------------
with st.sidebar:
    st.markdown("### Dashboard settings")
    auto_refresh = st.toggle("Auto-refresh", value=True)
    refresh_seconds = st.select_slider("Refresh every (seconds)", options=[2, 3, 5, 10, 30], value=5)
    if st.button("Refresh now", key="manual_refresh"):
        rerun()
    st.markdown("---")
    st.caption(f"Database: {DB_PATH.name}")
    st.caption(f"API: {API_URL}")


# ----------------------------------------------------------------------------
# Dashboard body (a fragment, so it can refresh itself)
# ----------------------------------------------------------------------------
def render_dashboard():
    # ---- Data --------------------------------------------------------------
    sensors = load_data("SELECT * FROM sensor_readings ORDER BY id DESC LIMIT 500")
    predictions = load_data("SELECT * FROM predictions ORDER BY id DESC LIMIT 100")
    events = load_data("SELECT * FROM events ORDER BY id DESC LIMIT 100")
    actuators = load_data("SELECT * FROM actuator_logs ORDER BY id DESC LIMIT 100")

    latest_sensor = sensors.iloc[0] if not sensors.empty else None
    latest_prediction = predictions.iloc[0] if not predictions.empty else None
    latest_event = events.iloc[0] if not events.empty else None
    latest_actuator = actuators.iloc[0] if not actuators.empty else None

    api_online = get_api_status()

    total_commands = int(scalar("SELECT COUNT(*) AS total FROM predictions", "total"))
    allowed_commands = int(
        scalar("SELECT COUNT(*) AS total FROM events WHERE event_type = 'API_ALLOWED'", "total")
    )
    blocked_commands = int(
        scalar("SELECT COUNT(*) AS total FROM events WHERE event_type = 'API_BLOCKED'", "total")
    )
    average_inference = scalar(
        "SELECT AVG(inference_ms) AS average FROM predictions WHERE inference_ms IS NOT NULL",
        "average",
        default=None,
    )
    handled = allowed_commands + blocked_commands

    # ---- Derived values ----------------------------------------------------
    room_value = None
    if latest_sensor is not None:
        try:
            room_value = int(float(val(latest_sensor, "value", None)))
        except (TypeError, ValueError):
            room_value = None
    if room_value == 0:
        room_text, room_icon, room_tone = "Bright", ICON_SUN, "amber"
    elif room_value == 1:
        room_text, room_icon, room_tone = "Dark", ICON_MOON, "slate"
    else:
        room_text, room_icon, room_tone = "Unavailable", ICON_NONE, "none"

    led_raw = val(latest_actuator, "state", None)
    if led_raw is None or led_raw == "-":
        led_raw = val(latest_actuator, "command", None)
    led_state = parse_led_state(led_raw)

    decision_raw = val(latest_event, "event_type", "")
    decision_upper = str(decision_raw).upper()
    if not decision_raw:
        decision_text, decision_tone = "No decision yet", "none"
    else:
        decision_text = prettify(decision_raw)
        decision_tone = "red" if "BLOCK" in decision_upper else "green" if "ALLOW" in decision_upper else "slate"

    # ---- Screen 1 ----------------------------------------------------------
    api_dot = "green" if api_online else "red"
    api_label = "API online" if api_online else "API offline"

    header = (
        '<div class="top"><div>'
        "<h1>AI Voice Assistive Lighting System</h1>"
        '<div class="sub">Real-time monitoring and historical analytics</div></div>'
        '<div class="chips">'
        f'<span class="chip"><span class="dot {api_dot}"></span>{api_label}</span>'
        f'<span class="chip quiet">Synced {datetime.now().strftime("%d %b %Y, %H:%M:%S")}</span>'
        "</div></div>"
    )

    led_html = build_led(
        led_state,
        str(val(latest_actuator, "reason", "-")),
        fmt_ts(val(latest_actuator, "timestamp", "-")),
    )

    tiles_html = (
        '<div class="tiles">'
        + build_tile(
            "Room condition",
            f"{room_icon}<span>{room_text}</span>",
            f"Last reading<br>{esc(fmt_ts(val(latest_sensor, 'timestamp', '-')))}",
            tone=room_tone,
        )
        + build_tile(
            "Backend API",
            f'<span class="dot {api_dot}"></span><span>{"Online" if api_online else "Offline"}</span>',
            esc(API_URL),
            tone="green" if api_online else "red",
        )
        + build_tile(
            "Latest recognised command",
            esc(val(latest_prediction, "predicted_label", "No command yet")),
            f"Model: {esc(val(latest_prediction, 'model_name', '-'))}<br>"
            f"{esc(fmt_ts(val(latest_prediction, 'timestamp', '-')))}",
            tone="slate" if latest_prediction is not None else "none",
            text=True,
        )
        + build_tile(
            "Latest decision",
            esc(decision_text),
            f"{esc(val(latest_event, 'description', 'No events recorded'))}<br>"
            f"{esc(fmt_ts(val(latest_event, 'timestamp', '-')))}",
            tone=decision_tone,
            text=True,
        )
        + "</div>"
    )

    allow_rate = f"{allowed_commands / handled * 100:.0f}%" if handled else "N/A"
    avg_text = f"{float(average_inference):.1f}" if average_inference is not None else "N/A"
    summary_html = build_summary(
        [
            ("Voice commands", f"{total_commands:,}", ""),
            ("Allowed", f"{allowed_commands:,}", ""),
            ("Blocked", f"{blocked_commands:,}", ""),
            ("Allow rate", allow_rate, ""),
            ("Average Whisper time", avg_text, "ms" if average_inference is not None else ""),
        ]
    )

    st.markdown(
        '<div class="stage">'
        + header
        + f'<div class="main">{led_html}{tiles_html}</div>'
        + summary_html
        + '<div class="hint">Analytics and database records are below. Scroll down.</div>'
        + "</div>",
        unsafe_allow_html=True,
    )

    # ---- Below the fold ----------------------------------------------------
    st.markdown(
        '<div class="sec-title">Analytics and records</div>'
        '<div class="sec-note">Charts and history from the most recent sensor readings, '
        "commands, events and LED actions.</div>",
        unsafe_allow_html=True,
    )

    tab_an, tab_voice, tab_events, tab_led = st.tabs(
        ["Analytics", "Voice commands", "Events", "LED log"]
    )

    # ------------------------------ Analytics ------------------------------
    with tab_an:
        row1 = st.columns(2)

        with row1[0]:
            if not sensors.empty and {"timestamp", "value"} <= set(sensors.columns):
                chart = sensors.copy()
                chart["timestamp"] = pd.to_datetime(chart["timestamp"], errors="coerce", utc=True)
                chart["value"] = pd.to_numeric(chart["value"], errors="coerce")
                chart = chart.dropna(subset=["timestamp", "value"]).sort_values("timestamp")
                chart["condition"] = chart["value"].map({0: "Bright", 1: "Dark"})
                if not chart.empty:
                    fig = px.line(
                        chart,
                        x="timestamp",
                        y="value",
                        title="LDR sensor history",
                        markers=True,
                        line_shape="hv",
                        hover_data=["condition"],
                    )
                    fig.update_traces(line_color=C_LINE, marker=dict(size=5, color=C_LINE))
                    fig.update_yaxes(
                        tickmode="array",
                        tickvals=[0, 1],
                        ticktext=["Bright", "Dark"],
                        title=None,
                        range=[-0.2, 1.2],
                    )
                    fig.update_xaxes(title=None)
                    plot(style_fig(fig))
                else:
                    st.info("Sensor timestamps could not be read.")
            else:
                st.info("No sensor readings yet.")

        with row1[1]:
            if not sensors.empty and "value" in sensors.columns:
                counts = (
                    pd.to_numeric(sensors["value"], errors="coerce")
                    .map({0: "Bright", 1: "Dark"})
                    .dropna()
                    .value_counts()
                    .rename_axis("Condition")
                    .reset_index(name="Readings")
                )
                if not counts.empty:
                    fig = px.pie(
                        counts,
                        names="Condition",
                        values="Readings",
                        hole=0.62,
                        title="Bright vs dark readings",
                        color="Condition",
                        color_discrete_map={"Bright": C_AMBER, "Dark": C_SLATE},
                    )
                    plot(style_fig(fig))
                else:
                    st.info("No room condition data yet.")
            else:
                st.info("No room condition data yet.")

        row2 = st.columns(2)

        with row2[0]:
            if not predictions.empty and "inference_ms" in predictions.columns:
                inf = predictions.copy()
                inf["inference_ms"] = pd.to_numeric(inf["inference_ms"], errors="coerce")
                if "timestamp" in inf.columns:
                    inf["timestamp"] = pd.to_datetime(inf["timestamp"], errors="coerce", utc=True)
                    inf = inf.sort_values("timestamp")
                    x_col = "timestamp"
                else:
                    inf = inf.iloc[::-1].reset_index(drop=True)
                    inf["order"] = inf.index
                    x_col = "order"
                inf = inf.dropna(subset=["inference_ms"])
                if not inf.empty:
                    fig = px.area(
                        inf, x=x_col, y="inference_ms", title="Whisper inference time (ms)", markers=True
                    )
                    fig.update_traces(line_color=C_SLATE, fillcolor="rgba(143,163,199,0.16)")
                    fig.update_xaxes(title=None)
                    fig.update_yaxes(title=None)
                    plot(style_fig(fig))
                else:
                    st.info("No inference timing recorded yet.")
            else:
                st.info("No inference timing recorded yet.")

        with row2[1]:
            if handled > 0:
                fig = px.pie(
                    pd.DataFrame(
                        {"Decision": ["Allowed", "Blocked"], "Count": [allowed_commands, blocked_commands]}
                    ),
                    names="Decision",
                    values="Count",
                    hole=0.62,
                    title="Allowed vs blocked commands",
                    color="Decision",
                    color_discrete_map={"Allowed": C_GREEN, "Blocked": C_RED},
                )
                plot(style_fig(fig))
            else:
                st.info("No allowed or blocked decisions yet.")

        row3 = st.columns(2)

        with row3[0]:
            if not predictions.empty and "predicted_label" in predictions.columns:
                freq = (
                    predictions["predicted_label"]
                    .astype(str)
                    .value_counts()
                    .head(10)
                    .rename_axis("Command")
                    .reset_index(name="Count")
                )
                fig = px.bar(freq, x="Command", y="Count", title="Most frequent commands")
                fig.update_traces(marker_color=C_LINE)
                fig.update_xaxes(title=None)
                plot(style_fig(fig))
            else:
                st.info("No voice commands recorded.")

        with row3[1]:
            if not events.empty and "event_type" in events.columns:
                ev = (
                    events["event_type"]
                    .astype(str)
                    .value_counts()
                    .rename_axis("Event")
                    .reset_index(name="Count")
                )
                fig = px.bar(ev, x="Event", y="Count", title="Events by type")
                fig.update_traces(marker_color=C_AMBER)
                fig.update_xaxes(title=None)
                plot(style_fig(fig))
            else:
                st.info("No system events recorded.")

    # --------------------------- Voice commands ----------------------------
    with tab_voice:
        st.markdown(
            '<div class="sub-title">Voice command history</div>'
            '<div class="sec-note">Latest 100 recognised commands</div>',
            unsafe_allow_html=True,
        )
        show_table(
            predictions,
            ["timestamp", "model_name", "predicted_label", "inference_ms"],
            key="dl_predictions",
            filename="voice_commands.csv",
        )

    # ------------------------------- Events --------------------------------
    with tab_events:
        st.markdown(
            '<div class="sub-title">Decision and event history</div>'
            '<div class="sec-note">Latest 100 system events</div>',
            unsafe_allow_html=True,
        )
        show_table(
            events,
            ["timestamp", "event_type", "severity", "description"],
            key="dl_events",
            filename="system_events.csv",
        )

    # ------------------------------ LED log --------------------------------
    with tab_led:
        st.markdown(
            '<div class="sub-title">LED command history</div>'
            '<div class="sec-note">Latest 100 actuator commands</div>',
            unsafe_allow_html=True,
        )
        show_table(
            actuators,
            ["timestamp", "actuator", "command", "state", "reason"],
            key="dl_actuators",
            filename="led_commands.csv",
        )

    st.markdown(
        '<div class="footer">AI Voice Assistive Lighting System &nbsp;|&nbsp; '
        "Arduino, Whisper, FastAPI, SQLite and Streamlit</div>",
        unsafe_allow_html=True,
    )


# ----------------------------------------------------------------------------
# Run (with optional auto-refresh)
# ----------------------------------------------------------------------------
if auto_refresh and hasattr(st, "fragment"):
    st.fragment(run_every=refresh_seconds)(render_dashboard)()
else:
    render_dashboard()
