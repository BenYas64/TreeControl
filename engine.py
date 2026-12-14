"""LedEngine: the only thing that touches the LED strip.

A background thread renders the current effect ~FPS times a second.
The web API only changes settings (behind a lock); it never drives the LEDs
directly, so there's no flicker or fighting over the strip.

On a computer without rpi_ws281x (your Mac), it runs in SIMULATOR mode:
everything works the same, and the web page's preview shows the output.
"""
import logging
import threading
import time

import config
from effects import EFFECTS
from power import GAMMA_LUT, MovingAverage, estimate_watts, max_brightness_for

try:
    from rpi_ws281x import Color, PixelStrip, ws  # type: ignore
    HARDWARE = True
except ImportError:
    HARDWARE = False

log = logging.getLogger("treecontrol")


def hex_to_rgb(value):
    value = value.lstrip("#")
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))


def rgb_to_hex(rgb):
    return "#%02x%02x%02x" % rgb


def _clamp(x):
    x = int(x)
    return 0 if x < 0 else 255 if x > 255 else x


class LedEngine:
    def __init__(self):
        self.n = config.LED_COUNT
        self.lock = threading.Lock()
        self.effect_name = config.DEFAULT_EFFECT if config.DEFAULT_EFFECT in EFFECTS else "off"
        self.color = hex_to_rgb(config.DEFAULT_COLOR)
        self.brightness = min(config.DEFAULT_BRIGHTNESS, config.MAX_BRIGHTNESS)
        self.speed = 1.0
        self._effect = EFFECTS[self.effect_name](self.n)
        self._update_brightness_limit()   # sets self.brightness_max
        self._t = 0.0
        self._last_change = time.monotonic()  # for the idle auto-off
        self._frame = [(0, 0, 0)] * self.n
        self._watts = 0.0                                          # estimated, this frame
        self._avg_watts = MovingAverage(config.POWER_AVG_SECONDS)  # ...and recent average
        self._stop = threading.Event()
        self._thread = None
        self.strip = None

        if HARDWARE:
            self.strip = PixelStrip(
                self.n, config.LED_PIN, config.LED_FREQ_HZ, config.LED_DMA,
                config.LED_INVERT, self.brightness, config.LED_CHANNEL,
                ws.WS2811_STRIP_RGB,
            )
            self.strip.begin()
            log.info("LED strip started: %d pixels on GPIO%d", self.n, config.LED_PIN)
        else:
            log.warning("rpi_ws281x not found - running in SIMULATOR mode")

    # ---------- lifecycle ----------
    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="led-engine", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
        self._write([(0, 0, 0)] * self.n, 0)

    # ---------- settings (called from the API) ----------
    # Every setter restarts the idle timer, so the tree only turns itself off
    # once nobody has changed anything for IDLE_OFF_MINUTES.
    def set_effect(self, name):
        if name not in EFFECTS:
            raise KeyError(name)
        with self.lock:
            self._switch_effect(name)
            self._last_change = time.monotonic()

    def set_color(self, hex_value):
        with self.lock:
            self.color = hex_to_rgb(hex_value)
            self._update_brightness_limit()
            self._last_change = time.monotonic()

    def set_brightness(self, value):
        with self.lock:
            self.brightness = max(0, min(int(value), self.brightness_max))
            self._last_change = time.monotonic()

    def set_speed(self, value):
        with self.lock:
            self.speed = max(0.1, min(float(value), 5.0))
            self._last_change = time.monotonic()

    def _switch_effect(self, name):
        # Caller must hold self.lock
        self.effect_name = name
        self._effect = EFFECTS[name](self.n)
        self._t = 0.0
        self._update_brightness_limit()

    def _update_brightness_limit(self):
        # Caller must hold self.lock. Solid lights every LED in the same color, so its brightness
        # is capped to stay within MAX_WATTS for that color (white: 161 with the default
        # power model). Other effects only have MAX_BRIGHTNESS. Worked out once per effect or
        # color change, and lowers the current brightness if it's above the new limit.
        limit = config.MAX_BRIGHTNESS
        if self.effect_name == "solid" and config.MAX_WATTS > 0:
            limit = min(limit, max_brightness_for(self.color, self.n, config.MAX_WATTS, GAMMA_LUT))
        self.brightness_max = limit
        self.brightness = min(self.brightness, limit)

    def _turn_off_if_idle(self, now):
        # Caller must hold self.lock. Runs on the render thread, so it works
        # even when no one has the web page open.
        limit = config.IDLE_OFF_MINUTES * 60
        if limit > 0 and self.effect_name != "off" and now - self._last_change >= limit:
            log.info("No changes for %g minutes - turning the lights off", config.IDLE_OFF_MINUTES)
            self._switch_effect("off")

    def state(self):
        with self.lock:
            return {
                "effect": self.effect_name,
                "color": rgb_to_hex(self.color),
                "brightness": self.brightness,
                "brightness_max": self.brightness_max,   # the slider's limit right now
                "speed": self.speed,
            }

    def frame_hex(self):
        with self.lock:
            frame = self._frame
        return [rgb_to_hex(p) for p in frame]

    def power(self):
        with self.lock:
            return {"watts": round(self._watts, 2), "avg_watts": round(self._avg_watts.value(), 2)}

    # ---------- render loop ----------
    def _run(self):
        period = 1.0 / config.FPS
        last = time.monotonic()
        while not self._stop.is_set():
            now = time.monotonic()
            real_dt = min(now - last, 0.1)
            last = now

            with self.lock:
                self._turn_off_if_idle(now)
                effect = self._effect
                if effect.rate_label:
                    # This effect reads the speed slider as a rate (e.g. fireworks per
                    # second) and runs in real time
                    effect.rate = self.speed
                    dt = real_dt
                else:
                    dt = real_dt * self.speed
                self._t += dt
                t = self._t
                color = self.color
                brightness = self.brightness

            try:
                pixels = effect.render(t, dt, color)
                out = [(_clamp(r), _clamp(g), _clamp(b)) for r, g, b in pixels[: self.n]]
                out += [(0, 0, 0)] * (self.n - len(out))
            except Exception:
                log.exception("Effect %s crashed - showing black", self.effect_name)
                out = [(0, 0, 0)] * self.n

            watts = estimate_watts(out, brightness, GAMMA_LUT)
            with self.lock:
                self._frame = out
                self._watts = watts
                self._avg_watts.add(now, watts)
            self._write(out, brightness)

            elapsed = time.monotonic() - now
            self._stop.wait(max(0.0, period - elapsed))

    def _write(self, pixels, brightness):
        if not self.strip:
            return
        g = GAMMA_LUT
        self.strip.setBrightness(brightness)
        for i, (r, gr, b) in enumerate(pixels):
            self.strip.setPixelColor(i, Color(g[r], g[gr], g[b]))
        self.strip.show()
