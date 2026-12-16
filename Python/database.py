
import os
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path


def resolve_db_path() -> Path:
    """Resolve the SQLite database path for both dev and PyInstaller frozen builds."""
    env_path = os.environ.get("AURA_DB_PATH")
    if env_path:
        return Path(env_path).expanduser().resolve()
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / "Database" / "voice_assistive.db"
    return Path(__file__).resolve().parent.parent / "Database" / "voice_assistive.db"


DB_PATH = resolve_db_path()
DB_DIR = DB_PATH.parent


def get_connection():
    DB_DIR.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(DB_PATH, timeout=10.0)
    conn.row_factory = sqlite3.Row

    return conn


def initialize_database():

    with get_connection() as conn:
        conn.execute("PRAGMA journal_mode=WAL")

        conn.execute("""
            CREATE TABLE IF NOT EXISTS sensor_readings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                project_id TEXT,
                sensor_name TEXT NOT NULL,
                value INTEGER NOT NULL,
                unit TEXT,
                quality_flag TEXT
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS predictions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                model_name TEXT,
                predicted_label TEXT,
                confidence REAL,
                inference_ms REAL
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                event_type TEXT,
                severity TEXT,
                description TEXT
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS actuator_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                actuator TEXT,
                command TEXT,
                state TEXT,
                reason TEXT
            )
        """)

def current_timestamp():
    return datetime.now(timezone.utc).isoformat()

def log_sensor(value, condition):

    with get_connection() as conn:
        conn.execute("""
            INSERT INTO sensor_readings
            (timestamp, project_id, sensor_name, value, unit, quality_flag)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            current_timestamp(),
            "Voice_Assistive_System",
            "LDR",
            value,
            "digital",
            "valid" if value in (0, 1) else "invalid"
        ))

def log_prediction(text, inference_ms):

    with get_connection() as conn:
        conn.execute("""
            INSERT INTO predictions
            (timestamp, model_name, predicted_label, confidence, inference_ms)
            VALUES (?, ?, ?, ?, ?)
        """, (
            current_timestamp(),
            "faster-whisper-tiny.en",
            text,
            None,
            inference_ms
        ))

def log_event(event_type, severity, description):

    with get_connection() as conn:
        conn.execute("""
            INSERT INTO events
            (timestamp, event_type, severity, description)
            VALUES (?, ?, ?, ?)
        """, (
            current_timestamp(),
            event_type,
            severity,
            description
        ))

def log_actuator(command, state, reason):

    with get_connection() as conn:
        conn.execute("""
            INSERT INTO actuator_logs
            (timestamp, actuator, command, state, reason)
            VALUES (?, ?, ?, ?, ?)
        """, (
            current_timestamp(),
            "LEDs",
            command,
            state,
            reason
        ))

def get_table_counts():

    with get_connection() as conn:

        tables = [
            "sensor_readings",
            "predictions",
            "events",
            "actuator_logs"
        ]

        return {
            table: conn.execute(
                f"SELECT COUNT(*) FROM {table}"
            ).fetchone()[0]
            for table in tables
        }

if __name__ == "__main__":

    initialize_database()

    print("Database initialized successfully!")
    print("Database location:", DB_PATH)

    print("\nDatabase tables:")

    for table, count in get_table_counts().items():
        print(f"{table}: {count} records")