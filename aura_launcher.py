"""AURA Desktop Launcher & Multi-Service Orchestrator.

Runs as the single entry point for both development (`py aura_launcher.py`)
and the packaged PyInstaller executable (`AURA.exe`).

Sub-processes are spawned using `--service <api|ai|dashboard>` so no external
Python interpreter is required when packaged.
"""

from __future__ import annotations

import argparse
import multiprocessing
import os
import queue
import signal
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

import requests


API_HOST = "127.0.0.1"
API_PORT = 8000
DASHBOARD_HOST = "127.0.0.1"
DASHBOARD_PORT = 8501
API_URL = f"http://{API_HOST}:{API_PORT}"
DASHBOARD_URL = f"http://{DASHBOARD_HOST}:{DASHBOARD_PORT}"
DEFAULT_SERIAL_PORT = os.environ.get("AURA_SERIAL_PORT", "COM10")


def get_project_root() -> Path:
    """Return the root directory containing project files or PyInstaller bundle."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent


def get_app_base_dir() -> Path:
    """Return the persistent directory next to the executable (or repo root in dev)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def get_resource_path(relative_path: str) -> Path:
    """Resolve a bundled resource file across dev and PyInstaller modes."""
    return get_project_root() / relative_path


def resolve_persistent_db_path() -> Path:
    """Resolve and export the canonical SQLite database path for all services."""
    from Python.database import resolve_db_path

    db_path = resolve_db_path()
    os.environ["AURA_DB_PATH"] = str(db_path)
    return db_path


def ensure_stdio() -> None:
    """Ensure stdout/stderr are non-None when launched in windowed (--noconsole) mode."""
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")


def run_api_service() -> int:
    """Start the FastAPI backend via Uvicorn."""
    ensure_stdio()
    import uvicorn

    from API.main import app

    resolve_persistent_db_path()
    uvicorn.run(
        app,
        host=API_HOST,
        port=API_PORT,
        log_level="info",
        use_colors=False,
    )
    return 0


def run_ai_worker(port: str) -> int:
    """Start the Whisper + Arduino + FastAPI voice service."""
    ensure_stdio()
    from Python.main import run_ai_service

    resolve_persistent_db_path()
    os.environ["AURA_API_URL"] = API_URL
    os.environ["AURA_SERIAL_PORT"] = port
    return run_ai_service(port=port, api_url=API_URL)


def run_dashboard_service() -> int:
    """Start the Streamlit dashboard in headless production mode."""
    ensure_stdio()
    from streamlit.web import cli as stcli

    resolve_persistent_db_path()
    os.environ["AURA_API_URL"] = API_URL
    os.environ["STREAMLIT_GLOBAL_DEVELOPMENT_MODE"] = "false"
    os.environ["STREAMLIT_BROWSER_GATHER_USAGE_STATS"] = "false"

    dashboard_script = get_resource_path("Dashboard/dashboard.py")
    if not dashboard_script.exists():
        print(f"Dashboard script not found: {dashboard_script}", file=sys.stderr)
        return 1

    sys.argv = [
        "streamlit",
        "run",
        str(dashboard_script),
        f"--server.port={DASHBOARD_PORT}",
        f"--server.address={DASHBOARD_HOST}",
        "--server.headless=true",
        "--browser.gatherUsageStats=false",
        "--theme.base=dark",
        "--global.developmentMode=false",
    ]
    stcli.main()
    return 0


def build_service_command(service: str, port: str | None = None) -> list[str]:
    """Build the subprocess command for a managed AURA service."""
    if getattr(sys, "frozen", False):
        cmd = [sys.executable, "--service", service]
    else:
        cmd = [sys.executable, str(Path(__file__).resolve()), "--service", service]

    if service == "ai" and port:
        cmd.extend(["--port", port])
    return cmd


def list_serial_ports() -> list[str]:
    """Return available Windows/POSIX serial port device names."""
    try:
        from serial.tools import list_ports

        ports = [p.device for p in list_ports.comports()]
        if DEFAULT_SERIAL_PORT not in ports:
            ports.insert(0, DEFAULT_SERIAL_PORT)
        return ports
    except Exception:
        return [DEFAULT_SERIAL_PORT]


def terminate_process(proc: subprocess.Popen[str] | None) -> None:
    """Terminate a child process cleanly, falling back to tree kill on Windows."""
    if proc is None or proc.poll() is not None:
        return
    try:
        proc.terminate()
        proc.wait(timeout=3)
    except Exception:
        try:
            if sys.platform == "win32":
                subprocess.run(
                    ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                )
            else:
                os.kill(proc.pid, signal.SIGKILL)
        except Exception:
            pass


def run_smoke_test(log_file: str | None = None) -> int:
    """Headless packaging verification: DB path, API health, and Streamlit HTTP."""
    from Python.database import initialize_database

    log_lines: list[str] = []

    def emit(msg: str) -> None:
        log_lines.append(msg)
        if sys.stdout is not None:
            print(msg, flush=True)
        if log_file:
            Path(log_file).write_text("\n".join(log_lines) + "\n", encoding="utf-8")

    emit("[SMOKE] Resolving database path...")
    db_path = resolve_persistent_db_path()
    initialize_database()
    emit(f"[SMOKE] Database initialized at: {db_path}")

    dashboard_script = get_resource_path("Dashboard/dashboard.py")
    if not dashboard_script.exists():
        emit(f"[SMOKE] ERROR: Missing bundled dashboard: {dashboard_script}")
        return 1
    emit(f"[SMOKE] Bundled dashboard found: {dashboard_script}")

    env = os.environ.copy()
    env["AURA_DB_PATH"] = str(db_path)
    env["AURA_API_URL"] = API_URL
    env["PYTHONUNBUFFERED"] = "1"

    creationflags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0

    api_proc = None
    dash_proc = None
    try:
        emit("[SMOKE] Starting FastAPI service...")
        api_proc = subprocess.Popen(
            build_service_command("api"),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            creationflags=creationflags,
        )

        api_ready = False
        for _ in range(30):
            if api_proc.poll() is not None:
                break
            try:
                r = requests.get(f"{API_URL}/health", timeout=1)
                if r.status_code == 200:
                    api_ready = True
                    emit(f"[SMOKE] FastAPI /health OK: {r.json()}")
                    break
            except requests.RequestException:
                time.sleep(0.5)

        if not api_ready:
            output = api_proc.stdout.read() if api_proc.stdout else ""
            emit(f"[SMOKE] ERROR: FastAPI did not become healthy.\n{output}")
            return 1

        # Exercise /predict endpoint
        pred = requests.post(
            f"{API_URL}/predict",
            json={"ldr_value": 1, "voice_intent": "TURN_ON"},
            timeout=3,
        )
        pred.raise_for_status()
        emit(f"[SMOKE] FastAPI /predict OK: {pred.json()['led_command']}")

        emit("[SMOKE] Starting Streamlit dashboard service...")
        dash_proc = subprocess.Popen(
            build_service_command("dashboard"),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            creationflags=creationflags,
        )

        dash_ready = False
        for _ in range(40):
            if dash_proc.poll() is not None:
                break
            try:
                r = requests.get(DASHBOARD_URL, timeout=1.5)
                if r.status_code == 200:
                    dash_ready = True
                    emit(f"[SMOKE] Streamlit HTTP 200 OK ({len(r.text)} bytes)")
                    break
            except requests.RequestException:
                time.sleep(0.5)

        if not dash_ready:
            output = dash_proc.stdout.read() if dash_proc.stdout else ""
            emit(f"[SMOKE] ERROR: Streamlit did not respond.\n{output}")
            return 1

        # Verify AI worker imports & Whisper load capability without requiring Arduino
        import serial  # noqa: F401
        import sounddevice  # noqa: F401
        from faster_whisper import WhisperModel  # noqa: F401

        emit("[SMOKE] AI worker dependencies verified (faster_whisper, sounddevice, serial).")
        emit("[SMOKE] ALL CHECKS PASSED.")
        return 0
    finally:
        terminate_process(dash_proc)
        terminate_process(api_proc)


class AuraLauncherApp:
    """Tkinter desktop launcher managing FastAPI, AI Voice Service, and Streamlit."""

    BG = "#12151a"
    PANEL = "#1a1e25"
    BORDER = "#2c323c"
    TEXT = "#e8eaed"
    MUTED = "#9aa3b2"
    GREEN = "#3ddc84"
    RED = "#ef6461"
    AMBER = "#e8b04a"
    BLUE = "#6aa9d8"

    def __init__(self) -> None:
        import tkinter as tk
        from tkinter import scrolledtext, ttk

        self.tk = tk
        self.ttk = ttk
        self.root = tk.Tk()
        self.root.title("AURA — AI Voice Assistive Lighting Launcher")
        self.root.geometry("920x660")
        self.root.minsize(780, 560)
        self.root.configure(bg=self.BG)

        from Python.database import initialize_database

        self.db_path = resolve_persistent_db_path()
        initialize_database()

        self.log_queue: queue.Queue[str] = queue.Queue()
        self.procs: dict[str, subprocess.Popen[str] | None] = {
            "api": None,
            "ai": None,
            "dashboard": None,
        }
        self.stopping = False
        self.browser_opened = False

        self.port_var = tk.StringVar(value=DEFAULT_SERIAL_PORT)
        self.auto_browser_var = tk.BooleanVar(value=True)

        self.status_vars = {
            "api": tk.StringVar(value="Starting..."),
            "ai": tk.StringVar(value="Waiting for API..."),
            "dashboard": tk.StringVar(value="Starting..."),
        }
        self.status_labels: dict[str, tk.Label] = {}

        self._build_ui(scrolledtext)
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

        self.root.after(150, self._drain_logs)
        self.root.after(500, self._poll_statuses)
        self.root.after(250, self.start_all_services)

    def _build_ui(self, scrolledtext) -> None:
        tk = self.tk
        ttk = self.ttk

        style = ttk.Style()
        style.theme_use("clam")
        style.configure(
            "TCombobox",
            fieldbackground=self.PANEL,
            background=self.PANEL,
            foreground=self.TEXT,
        )

        # Header
        header = tk.Frame(self.root, bg=self.BG, padx=20, pady=14)
        header.pack(fill="x")

        tk.Label(
            header,
            text="AURA Control Launcher",
            font=("Segoe UI", 18, "bold"),
            fg=self.TEXT,
            bg=self.BG,
        ).pack(anchor="w")

        tk.Label(
            header,
            text=f"Database: {self.db_path}",
            font=("Segoe UI", 9),
            fg=self.MUTED,
            bg=self.BG,
        ).pack(anchor="w", pady=(3, 0))

        # Service status cards
        cards = tk.Frame(self.root, bg=self.BG, padx=20)
        cards.pack(fill="x", pady=(0, 12))

        card_specs = [
            ("api", "1. FastAPI Backend", API_URL),
            ("ai", "2. AI Voice Service", "Whisper tiny.en + Arduino"),
            ("dashboard", "3. Streamlit Dashboard", DASHBOARD_URL),
        ]

        for idx, (key, title, subtitle) in enumerate(card_specs):
            card = tk.Frame(
                cards,
                bg=self.PANEL,
                highlightbackground=self.BORDER,
                highlightthickness=1,
                padx=14,
                pady=12,
            )
            card.grid(row=0, column=idx, sticky="nsew", padx=(0 if idx == 0 else 8, 0))
            cards.columnconfigure(idx, weight=1)

            tk.Label(
                card, text=title, font=("Segoe UI", 11, "bold"), fg=self.TEXT, bg=self.PANEL
            ).pack(anchor="w")
            tk.Label(
                card, text=subtitle, font=("Segoe UI", 9), fg=self.MUTED, bg=self.PANEL
            ).pack(anchor="w", pady=(2, 8))

            status_lbl = tk.Label(
                card,
                textvariable=self.status_vars[key],
                font=("Segoe UI", 10, "bold"),
                fg=self.AMBER,
                bg=self.PANEL,
            )
            status_lbl.pack(anchor="w")
            self.status_labels[key] = status_lbl

        # Controls bar
        ctrl = tk.Frame(
            self.root,
            bg=self.PANEL,
            highlightbackground=self.BORDER,
            highlightthickness=1,
            padx=14,
            pady=10,
        )
        ctrl.pack(fill="x", padx=20, pady=(0, 12))

        tk.Label(
            ctrl, text="Arduino Port:", font=("Segoe UI", 9), fg=self.MUTED, bg=self.PANEL
        ).pack(side="left")

        self.port_combo = ttk.Combobox(
            ctrl, textvariable=self.port_var, values=list_serial_ports(), width=10
        )
        self.port_combo.pack(side="left", padx=(6, 12))

        self._make_button(
            ctrl, "Speak Command", self.trigger_voice_command, bg=self.GREEN, fg="#0e1412"
        ).pack(side="left", padx=4)
        self._make_button(
            ctrl, "Restart AI", self.restart_ai_service, bg="#2b3340", fg=self.TEXT
        ).pack(side="left", padx=4)
        self._make_button(
            ctrl, "Open Dashboard", lambda: webbrowser.open(DASHBOARD_URL), bg=self.BLUE, fg="#0e1412"
        ).pack(side="left", padx=4)
        self._make_button(
            ctrl, "Open API Docs", lambda: webbrowser.open(f"{API_URL}/docs"), bg="#2b3340", fg=self.TEXT
        ).pack(side="left", padx=4)

        self._make_button(
            ctrl, "Stop All", self.stop_all_services, bg=self.RED, fg="#140e0e"
        ).pack(side="right", padx=4)
        self._make_button(
            ctrl, "Start All", self.start_all_services, bg="#2b3340", fg=self.TEXT
        ).pack(side="right", padx=4)

        # Options row
        opts = tk.Frame(self.root, bg=self.BG, padx=20)
        opts.pack(fill="x", pady=(0, 6))
        tk.Checkbutton(
            opts,
            text="Auto-open Streamlit Dashboard in browser when ready",
            variable=self.auto_browser_var,
            fg=self.MUTED,
            bg=self.BG,
            selectcolor=self.PANEL,
            activebackground=self.BG,
            activeforeground=self.TEXT,
            font=("Segoe UI", 9),
        ).pack(side="left")

        # Logs console
        log_frame = tk.Frame(self.root, bg=self.BG, padx=20)
        log_frame.pack(fill="both", expand=True, pady=(0, 16))

        tk.Label(
            log_frame, text="Live System Logs", font=("Segoe UI", 10, "bold"), fg=self.TEXT, bg=self.BG
        ).pack(anchor="w", pady=(0, 6))

        self.log_box = scrolledtext.ScrolledText(
            log_frame,
            bg="#0e1116",
            fg=self.TEXT,
            insertbackground=self.TEXT,
            font=("Consolas", 9),
            relief="flat",
            highlightbackground=self.BORDER,
            highlightthickness=1,
            state="disabled",
        )
        self.log_box.pack(fill="both", expand=True)

    def _make_button(self, parent, text: str, command, bg: str, fg: str):
        return self.tk.Button(
            parent,
            text=text,
            command=command,
            bg=bg,
            fg=fg,
            activebackground=bg,
            activeforeground=fg,
            relief="flat",
            font=("Segoe UI", 9, "bold"),
            padx=10,
            pady=5,
            cursor="hand2",
        )

    def log(self, source: str, message: str) -> None:
        stamp = time.strftime("%H:%M:%S")
        self.log_queue.put(f"[{stamp}] [{source}] {message.rstrip()}\n")

    def _drain_logs(self) -> None:
        while not self.log_queue.empty():
            line = self.log_queue.get_nowait()
            self.log_box.configure(state="normal")
            self.log_box.insert("end", line)
            self.log_box.see("end")
            self.log_box.configure(state="disabled")
        if not self.stopping:
            self.root.after(150, self._drain_logs)

    def _service_env(self) -> dict[str, str]:
        env = os.environ.copy()
        env["AURA_DB_PATH"] = str(self.db_path)
        env["AURA_API_URL"] = API_URL
        env["AURA_SERIAL_PORT"] = self.port_var.get().strip() or DEFAULT_SERIAL_PORT
        env["PYTHONUNBUFFERED"] = "1"
        return env

    def _spawn(self, name: str, port: str | None = None) -> None:
        existing = self.procs.get(name)
        if existing is not None and existing.poll() is None:
            return

        creationflags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        cmd = build_service_command(name, port=port)
        self.log("LAUNCHER", f"Starting {name}: {' '.join(cmd)}")

        proc = subprocess.Popen(
            cmd,
            env=self._service_env(),
            stdin=subprocess.PIPE if name == "ai" else subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            creationflags=creationflags,
        )
        self.procs[name] = proc

        def reader() -> None:
            assert proc.stdout is not None
            for line in proc.stdout:
                if line.strip():
                    self.log(name.upper(), line)
            code = proc.wait()
            self.log("LAUNCHER", f"{name} exited with code {code}.")

        threading.Thread(target=reader, daemon=True).start()

    def start_all_services(self) -> None:
        self.stopping = False
        threading.Thread(target=self._startup_sequence, daemon=True).start()

    def _startup_sequence(self) -> None:
        self.log("LAUNCHER", "Initializing AURA services...")
        self._spawn("api")
        self._spawn("dashboard")

        # Wait up to 15s for FastAPI health before starting AI worker
        api_ready = False
        for _ in range(30):
            if self.stopping:
                return
            try:
                if requests.get(f"{API_URL}/health", timeout=1).status_code == 200:
                    api_ready = True
                    break
            except requests.RequestException:
                time.sleep(0.5)

        if api_ready:
            self.log("LAUNCHER", "FastAPI backend is online.")
        else:
            self.log("LAUNCHER", "FastAPI health timed out; starting AI service anyway.")

        if not self.stopping:
            port = self.port_var.get().strip() or DEFAULT_SERIAL_PORT
            self._spawn("ai", port=port)

    def restart_ai_service(self) -> None:
        def _restart() -> None:
            self._stop_ai_gracefully()
            port = self.port_var.get().strip() or DEFAULT_SERIAL_PORT
            self._spawn("ai", port=port)

        threading.Thread(target=_restart, daemon=True).start()

    def trigger_voice_command(self) -> None:
        proc = self.procs.get("ai")
        if proc is None or proc.poll() is not None or proc.stdin is None:
            self.log("LAUNCHER", "AI service is not running. Click Start All or Restart AI.")
            return
        try:
            proc.stdin.write("\n")
            proc.stdin.flush()
        except OSError as exc:
            self.log("LAUNCHER", f"Failed to send trigger to AI service: {exc}")

    def _stop_ai_gracefully(self) -> None:
        proc = self.procs.get("ai")
        if proc is not None and proc.poll() is None:
            if proc.stdin is not None:
                try:
                    proc.stdin.write("q\n")
                    proc.stdin.flush()
                    proc.wait(timeout=4)
                except Exception:
                    pass
            terminate_process(proc)
        self.procs["ai"] = None

    def stop_all_services(self) -> None:
        def _stop() -> None:
            self.log("LAUNCHER", "Stopping all AURA services...")
            self._stop_ai_gracefully()
            terminate_process(self.procs.get("dashboard"))
            self.procs["dashboard"] = None
            terminate_process(self.procs.get("api"))
            self.procs["api"] = None
            self.log("LAUNCHER", "All services stopped.")

        threading.Thread(target=_stop, daemon=True).start()

    def _poll_statuses(self) -> None:
        if self.stopping:
            return

        threading.Thread(target=self._refresh_status_worker, daemon=True).start()
        self.root.after(1500, self._poll_statuses)

    def _refresh_status_worker(self) -> None:
        # API status
        api_proc = self.procs.get("api")
        api_up = False
        if api_proc is not None and api_proc.poll() is None:
            try:
                api_up = requests.get(f"{API_URL}/health", timeout=0.8).status_code == 200
            except requests.RequestException:
                api_up = False
            api_text = "Online" if api_up else "Starting..."
            api_color = self.GREEN if api_up else self.AMBER
        else:
            api_text = "Stopped"
            api_color = self.RED

        # AI status
        ai_proc = self.procs.get("ai")
        if ai_proc is not None and ai_proc.poll() is None:
            ai_text = f"Running ({self.port_var.get().strip() or DEFAULT_SERIAL_PORT})"
            ai_color = self.GREEN
        elif ai_proc is not None and ai_proc.returncode not in (None, 0):
            ai_text = f"Error (exit {ai_proc.returncode})"
            ai_color = self.RED
        else:
            ai_text = "Stopped"
            ai_color = self.MUTED if api_proc is None else self.AMBER

        # Dashboard status
        dash_proc = self.procs.get("dashboard")
        dash_up = False
        if dash_proc is not None and dash_proc.poll() is None:
            try:
                dash_up = requests.get(DASHBOARD_URL, timeout=0.8).status_code == 200
            except requests.RequestException:
                dash_up = False
            dash_text = "Online" if dash_up else "Starting..."
            dash_color = self.GREEN if dash_up else self.AMBER
            if dash_up and self.auto_browser_var.get() and not self.browser_opened:
                self.browser_opened = True
                webbrowser.open(DASHBOARD_URL)
        else:
            dash_text = "Stopped"
            dash_color = self.RED

        def apply() -> None:
            if self.stopping:
                return
            self.status_vars["api"].set(api_text)
            self.status_labels["api"].configure(fg=api_color)
            self.status_vars["ai"].set(ai_text)
            self.status_labels["ai"].configure(fg=ai_color)
            self.status_vars["dashboard"].set(dash_text)
            self.status_labels["dashboard"].configure(fg=dash_color)

        self.root.after(0, apply)

    def on_close(self) -> None:
        self.stopping = True
        self._stop_ai_gracefully()
        terminate_process(self.procs.get("dashboard"))
        terminate_process(self.procs.get("api"))
        self.root.destroy()

    def run(self) -> int:
        self.root.mainloop()
        return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="AURA Desktop Launcher")
    parser.add_argument(
        "--service",
        choices=["api", "ai", "dashboard"],
        help="Run a single internal service instead of the GUI launcher.",
    )
    parser.add_argument("--port", default=DEFAULT_SERIAL_PORT, help="Arduino serial port.")
    parser.add_argument(
        "--smoke-test",
        action="store_true",
        help="Run automated headless packaging verification and exit.",
    )
    parser.add_argument(
        "--smoke-log",
        default=None,
        help="Optional path to write smoke-test output when running windowed.",
    )
    return parser.parse_args()


def main() -> int:
    multiprocessing.freeze_support()
    args = parse_args()

    if args.service == "api":
        return run_api_service()
    if args.service == "ai":
        return run_ai_worker(args.port)
    if args.service == "dashboard":
        return run_dashboard_service()
    if args.smoke_test:
        return run_smoke_test(args.smoke_log)

    return AuraLauncherApp().run()


if __name__ == "__main__":
    raise SystemExit(main())
