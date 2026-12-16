import os
import re
import sys
import threading
import time

import numpy as np
import requests
import serial
import sounddevice as sd
from faster_whisper import WhisperModel

try:
    from Python.database import (
        get_table_counts,
        initialize_database,
        log_actuator,
        log_event,
        log_prediction,
        log_sensor,
    )
except ImportError:
    from database import (
        get_table_counts,
        initialize_database,
        log_actuator,
        log_event,
        log_prediction,
        log_sensor,
    )

API_URL = os.environ.get("AURA_API_URL", "http://127.0.0.1:8000")
PORT = os.environ.get("AURA_SERIAL_PORT", "COM10")
BAUD_RATE = 9600
SAMPLE_RATE = 16000
DURATION = 4

BRIGHT = 0
DARK = 1


def _configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(line_buffering=True)
            except Exception:
                pass


def run_ai_service(
    port: str = PORT,
    baud_rate: int = BAUD_RATE,
    api_url: str = API_URL,
) -> int:
    """Start the Whisper + Arduino + FastAPI voice assistive lighting loop."""
    _configure_stdio()
    initialize_database()

    try:
        arduino = serial.Serial(port, baud_rate, timeout=1)
    except (serial.SerialException, OSError) as error:
        print(f"Could not open serial port {port}: {error}", flush=True)
        log_event("SERIAL_ERROR", "error", f"Failed to open {port}: {error}")
        return 1

    time.sleep(2)

    sensor_value = None
    sensor_lock = threading.Lock()
    stop_event = threading.Event()

    print("Loading Whisper AI model...", flush=True)
    model = WhisperModel(
        "tiny.en",
        device="cpu",
        compute_type="int8",
    )
    print("Whisper model loaded!", flush=True)
    print(f"Arduino connected successfully on {port}!", flush=True)

    def read_sensor() -> None:
        nonlocal sensor_value

        while not stop_event.is_set():
            try:
                line = arduino.readline().decode(
                    "utf-8", errors="ignore"
                ).strip()

                if line.startswith("SENSOR,"):
                    parts = line.split(",")
                    if len(parts) >= 2:
                        try:
                            value = int(parts[1])
                        except ValueError:
                            continue

                        if value not in (0, 1):
                            continue

                        with sensor_lock:
                            sensor_value = value

                        condition = "Bright" if value == BRIGHT else "Dark"
                        log_sensor(value, condition)

                elif line.startswith("ACK,"):
                    print("Arduino:", line, flush=True)

            except (serial.SerialException, OSError) as error:
                if not stop_event.is_set():
                    print("Sensor communication error:", error, flush=True)
                    log_event("SERIAL_ERROR", "error", str(error))
                break

    reader = threading.Thread(target=read_sensor, daemon=True)
    reader.start()

    def send_command(command: str, reason: str) -> None:
        arduino.write((command + "\n").encode())
        state = "ON" if command == "LED,ON" else "OFF"
        log_actuator(command, state, reason)

    def recognize_voice() -> str:
        print("\nListening... Speak your command.", flush=True)

        audio = sd.rec(
            int(DURATION * SAMPLE_RATE),
            samplerate=SAMPLE_RATE,
            channels=1,
            dtype="float32",
        )
        sd.wait()
        audio = np.squeeze(audio)

        start_time = time.perf_counter()
        segments, _info = model.transcribe(
            audio,
            beam_size=5,
            vad_filter=True,
        )
        transcription = " ".join(
            segment.text.strip() for segment in segments
        ).lower().strip()
        inference_ms = (time.perf_counter() - start_time) * 1000

        log_prediction(transcription, inference_ms)
        print("Recognized:", transcription, flush=True)
        print("ASR inference time:", round(inference_ms, 2), "ms", flush=True)
        return transcription

    def process_command(command: str) -> None:
        command = command.lower().strip()

        off_phrases = [
            "turn off",
            "switch off",
            "light off",
            "lights off",
            "turn the light off",
            "turn the lights off",
            "switch the light off",
            "switch the lights off",
        ]

        on_phrases = [
            "turn on",
            "switch on",
            "light on",
            "lights on",
            "turn the light on",
            "turn the lights on",
            "switch the light on",
            "switch the lights on",
        ]

        if re.search(r"\b(don't|dont|do not|not)\b", command):
            print("Negative command rejected.", flush=True)
            log_event("COMMAND_REJECTED", "warning", command)
            return

        if any(phrase in command for phrase in off_phrases):
            intent = "TURN_OFF"
        elif any(phrase in command for phrase in on_phrases):
            intent = "TURN_ON"
        else:
            intent = "IDLE"

        with sensor_lock:
            current_sensor = sensor_value

        if current_sensor is None:
            print("Waiting for valid LDR reading.", flush=True)
            log_event("SENSOR_UNAVAILABLE", "warning", "No valid sensor reading")
            return

        payload = {
            "ldr_value": current_sensor,
            "voice_intent": intent,
        }

        try:
            start_time = time.perf_counter()
            response = requests.post(
                f"{api_url}/predict",
                json=payload,
                timeout=5,
            )
            response.raise_for_status()
            result = response.json()
            api_time = (time.perf_counter() - start_time) * 1000

            print("\n========== API RESPONSE ==========", flush=True)
            print("Voice Intent:", result["voice_intent"], flush=True)
            print("Room:", result["room_condition"], flush=True)
            print("Decision:", result["decision"], flush=True)
            print("LED Command:", result["led_command"], flush=True)
            print("Message:", result["message"], flush=True)
            print("API Response Time:", round(api_time, 2), "ms", flush=True)

            led_command = result["led_command"]
            if led_command != "NONE":
                send_command(led_command, result["message"])

            log_event(
                "API_" + result["decision"],
                "warning" if result["decision"] == "BLOCKED" else "info",
                result["message"],
            )
            print("==================================", flush=True)

        except requests.RequestException as error:
            print("API communication error:", error, flush=True)
            log_event("API_ERROR", "error", str(error))
            print("No new LED command was sent.", flush=True)

    try:
        print("\n================================", flush=True)
        print("AI VOICE ASSISTIVE LIGHTING SYSTEM", flush=True)
        print("================================", flush=True)
        log_event("SYSTEM_STARTED", "info", f"AI service started on {port}")

        while True:
            print("\nPress ENTER to speak or type q to quit: ", end="", flush=True)
            try:
                choice = sys.stdin.readline()
            except (KeyboardInterrupt, OSError):
                break

            if not choice:
                break

            if choice.strip().lower() == "q":
                break

            command = recognize_voice()
            if command:
                process_command(command)
            else:
                print("No speech detected.", flush=True)

    except KeyboardInterrupt:
        pass
    finally:
        stop_event.set()
        reader.join(timeout=2)

        if arduino.is_open:
            try:
                send_command("LED,OFF", "Safe shutdown")
            except (serial.SerialException, OSError):
                pass
            arduino.close()

        log_event("SYSTEM_STOPPED", "info", "Application closed")

        print("\nFinal database records:", flush=True)
        for table, count in get_table_counts().items():
            print(table, ":", count, flush=True)

        print("\nSystem stopped.", flush=True)

    return 0


if __name__ == "__main__":
    raise SystemExit(run_ai_service())
