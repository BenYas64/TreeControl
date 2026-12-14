"""Estimated LED power, for the wattage display on the page.

The Pi can't measure current, so this works it out from what is sent to the lights. Each
WS2811 chip switches its red, green and blue LEDs on and off very fast; a channel at level
128 (after gamma correction) is on about half the time and draws about half its full power.
rpi_ws281x also scales every channel by the overall brightness. A dark light still draws a
little power for its chip. The page shows the result only while connected to the tree.

Calibrate WATTS_PER_LIGHT / IDLE_WATTS_PER_LIGHT in .env with a power meter (see README).
"""
from collections import deque

import config

# Gamma correction: makes brightness steps look even to the eye. Applied to every color
# before it goes to the strip (engine.py), so the power estimate uses it too.
GAMMA_LUT = [round(((i / 255) ** config.GAMMA) * 255) for i in range(256)]


def estimate_watts(pixels, brightness, gamma_lut):
    """Watts the lights draw for one frame.

    pixels: one (r, g, b) per light, 0-255, before gamma correction
    brightness: the overall brightness, 0-255
    """
    scale = brightness + 1   # rpi_ws281x scales each channel by (brightness + 1) / 256, rounding down
    on = sum((gamma_lut[c] * scale) >> 8 for pixel in pixels for c in pixel) / 255   # channels fully on
    channel_watts = config.WATTS_PER_LIGHT / 3                                     # red, green, blue
    return len(pixels) * config.IDLE_WATTS_PER_LIGHT + on * channel_watts


def max_brightness_for(color, n, limit_watts, gamma_lut):
    """Highest brightness (0-255) at which n lights all showing `color` stay within limit_watts."""
    for brightness in range(255, -1, -1):
        # Every light is the same color, so the whole tree is n times one light
        if estimate_watts([color], brightness, gamma_lut) * n <= limit_watts:
            return brightness
    return 0


def limit_color(color, count, limit_watts, other_watts=0.0):
    """Dim `color` just enough that `count` lights showing it, plus `other_watts` for the rest
    of the tree, stay within limit_watts at the highest brightness allowed.
    Colors that are already within the limit come back unchanged."""
    def watts(c):
        light = estimate_watts([tuple(int(v) for v in c)], config.MAX_BRIGHTNESS, GAMMA_LUT)
        return light * count + other_watts

    if limit_watts <= 0 or watts(color) <= limit_watts:
        return color
    for k in range(254, -1, -1):   # dim in small steps until it fits
        dimmed = tuple(v * k / 255 for v in color)
        if watts(dimmed) <= limit_watts:
            return dimmed
    return (0, 0, 0)


class MovingAverage:
    """Average of the values added during the last `seconds` seconds."""

    def __init__(self, seconds):
        self.seconds = seconds
        self.samples = deque()   # (time, value), oldest first
        self.total = 0.0

    def add(self, now, value):
        self.samples.append((now, value))
        self.total += value
        while now - self.samples[0][0] > self.seconds:   # drop samples older than the window
            self.total -= self.samples.popleft()[1]

    def value(self):
        return self.total / len(self.samples) if self.samples else 0.0
