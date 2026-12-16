
from fastapi import FastAPI
from pydantic import BaseModel, Field, ConfigDict
from typing import Literal
from datetime import datetime, timezone

app = FastAPI(
    title="AI Voice Assistive Lighting API",
    description="API for voice and light-sensor decision integration",
    version="1.0.0"
)


class PredictionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ldr_value: Literal[0, 1]
    voice_intent: Literal["TURN_ON", "TURN_OFF", "IDLE"]


class PredictionResponse(BaseModel):
    model_type: str
    room_condition: str
    voice_intent: str
    decision: str
    led_command: str
    message: str
    timestamp: str


@app.get("/")
def home():
    return {
        "project": "AI Voice Assistive Lighting System",
        "status": "Running",
        "documentation": "/docs"
    }


@app.get("/health")
def health():
    return {
        "status": "healthy",
        "model": "Rule-Based Decision Baseline",
        "version": "1.0.0",
        "timestamp": datetime.now(timezone.utc).isoformat()
    }


@app.post("/predict", response_model=PredictionResponse)
def predict(data: PredictionRequest):

    if data.ldr_value == 0:
        room = "Bright"
    else:
        room = "Dark"

    if data.voice_intent == "TURN_OFF":

        decision = "ALLOWED"
        led_command = "LED,OFF"
        message = "Lights turned OFF."

    elif data.voice_intent == "TURN_ON":

        if data.ldr_value == 1:

            decision = "ALLOWED"
            led_command = "LED,ON"
            message = "Room is dark. Lights turned ON."

        else:

            decision = "BLOCKED"
            led_command = "LED,OFF"
            message = "Room is bright. Lights remain OFF."

    else:

        decision = "NO_ACTION"
        led_command = "NONE"
        message = "No valid lighting command requested."

    return PredictionResponse(
        model_type="Rule-Based Decision Baseline",
        room_condition=room,
        voice_intent=data.voice_intent,
        decision=decision,
        led_command=led_command,
        message=message,
        timestamp=datetime.now(timezone.utc).isoformat()
    )
