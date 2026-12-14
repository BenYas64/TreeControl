"""TreeControl - FastAPI web app that controls the WS2811 LED tree.

Run locally (simulator):  uvicorn app:app --reload --port 8077
On the Pi it runs as the treecontrol systemd service (see deploy.sh).
"""
import logging
import secrets
import threading
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Request # type: ignore
from fastapi.responses import FileResponse # type: ignore
from fastapi.staticfiles import StaticFiles # type: ignore
from pydantic import BaseModel, Field # type: ignore

import config
from coords import tree_points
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
MAX_FAILS = 10      # wrong passcodes allowed per IP...
FAIL_WINDOW = 600   # ...within this many seconds, before that IP is locked out
_fails = defaultdict(deque)  # IP -> time.monotonic() timestamps of recent wrong passcodes
_fails_lock = threading.Lock()


def client_ip(request: Request) -> str:
    # Trusting CF-Connecting-IP is safe because the app only listens on 127.0.0.1,
    # so every request arrives through the Cloudflare Tunnel, which sets this header.
    ip = request.headers.get("cf-connecting-ip")
    if ip:
        return ip
    return request.client.host if request.client else "?"


def require_passcode(request: Request, x_passcode: str = Header(default="")):
    if not config.PASSCODE:
        return  # no passcode configured: no auth
    ip = client_ip(request)
    with _fails_lock:
        fails = _fails[ip]
        now = time.monotonic()
        while fails and now - fails[0] > FAIL_WINDOW:
            fails.popleft()
        if not fails:
            del _fails[ip]  # don't keep an entry for every IP that ever connected
        elif len(fails) >= MAX_FAILS:
            raise HTTPException(status_code=429, detail="Too many wrong passcodes. Try again in 10 minutes.")
    # Compare bytes, so non-ASCII input can't make compare_digest raise
    if secrets.compare_digest(x_passcode.encode(), config.PASSCODE.encode()):
        return
    with _fails_lock:
        _fails[ip].append(time.monotonic())
    logging.warning("Wrong passcode from %s", ip)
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
        # So the browser can estimate preview-mode power with the same numbers
        "power_model": {
            "watts_per_light": config.WATTS_PER_LIGHT,
            "idle_watts_per_light": config.IDLE_WATTS_PER_LIGHT,
            "gamma": config.GAMMA,
            "avg_seconds": config.POWER_AVG_SECONDS,
        },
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
    return {"pixels": engine.frame_hex(), **engine.power()}   # power: estimated watts + average


@app.get("/api/coords")
def get_coords():
    # The browser uses these to draw the preview and to run the same effects in preview mode
    points, mapped = tree_points(config.LED_COUNT)
    return {"mapped": mapped, "points": [[round(v, 4) for v in p] for p in points]}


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
