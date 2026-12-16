
import sounddevice as sd
import numpy as np
from faster_whisper import WhisperModel

SAMPLE_RATE = 16000
DURATION = 5

print("Loading Whisper model...")

model = WhisperModel(
    "tiny.en",
    device="cpu",
    compute_type="int8"
)

print("Whisper model loaded successfully!")

print("\nSpeak your command after recording starts.")

audio = sd.rec(
    int(DURATION * SAMPLE_RATE),
    samplerate=SAMPLE_RATE,
    channels=1,
    dtype="float32"
)

sd.wait()

audio = np.squeeze(audio)

print("\nProcessing speech...")

segments, info = model.transcribe(
    audio,
    beam_size=5,
    vad_filter=True
)

transcription = " ".join(
    segment.text.strip() for segment in segments
)

print("\n========== VOICE RECOGNITION ==========")
print("Recognized Text:", transcription)
print("Detected Language:", info.language)

print("=======================================")
