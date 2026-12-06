"""TreeControl - FastAPI web app that controls the WS2811 LED tree.

Run locally (simulator):  uvicorn app:app --reload --port 8077
On the Pi it runs as the treecontrol systemd service (see deploy.sh).
"""
import logging
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException # type: ignore
from fastapi.responses import FileResponse # type: ignore
from fastapi.staticfiles import StaticFiles # type: ignore
from pydantic import BaseModel, Field # type: ignore

import config
from effects import EFFECTS
from engine import HARDWARE, LedEngine

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

STATIC = Path(__file__).parent / "static"
engine = LedEngine()


@asynccontextmanager
async def lifespan(app: FastAPI):
    engine.start()
    yield
    engine.stop()  # turns the lights off when the service stops


app = FastAPI(title="TreeControl", description="Control Ben's LED tree", lifespan=lifespan)


# ---------- auth ----------
def require_passcode(x_passcode: str = Header(default="")):
    if config.PASSCODE and not secrets.compare_digest(x_passcode, config.PASSCODE):
        raise HTTPException(status_code=401, detail="Wrong passcode")


# ---------- request bodies ----------
class EffectIn(BaseModel):
    name: str


class ColorIn(BaseModel):
    hex: str = Field(pattern=r"^#?[0-9a-fA-F]{6}$")


class BrightnessIn(BaseModel):
    value: int = Field(ge=0, le=255)


class SpeedIn(BaseModel):
    value: float = Field(ge=0.1, le=5.0)


def full_state():
    return {
        **engine.state(),
        "hardware": HARDWARE,
        "max_brightness": config.MAX_BRIGHTNESS,
        "led_count": config.LED_COUNT,
        "locked": bool(config.PASSCODE),
    }


# ---------- read-only routes ----------
@app.get("/api/effects")
def list_effects():
    return [
        {"name": name, "label": cls.label, "uses_color": cls.uses_color}
        for name, cls in EFFECTS.items()
    ]


@app.get("/api/state")
def get_state():
    return full_state()


@app.get("/api/frame")
def get_frame():
    return {"pixels": engine.frame_hex()}


# ---------- control routes (passcode protected) ----------
@app.post("/api/auth", dependencies=[Depends(require_passcode)])
def check_passcode():
    return {"ok": True}


@app.post("/api/effect", dependencies=[Depends(require_passcode)])
def set_effect(body: EffectIn):
    try:
        engine.set_effect(body.name)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Unknown effect '{body.name}'")
    return full_state()


@app.post("/api/color", dependencies=[Depends(require_passcode)])
def set_color(body: ColorIn):
    engine.set_color(body.hex)
    return full_state()


@app.post("/api/brightness", dependencies=[Depends(require_passcode)])
def set_brightness(body: BrightnessIn):
    engine.set_brightness(body.value)
    return full_state()


@app.post("/api/speed", dependencies=[Depends(require_passcode)])
def set_speed(body: SpeedIn):
    engine.set_speed(body.value)
    return full_state()


# ---------- web page ----------
@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")
