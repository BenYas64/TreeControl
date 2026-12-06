"""LED effects.

Each effect is a class with a render(t, dt, color) method that returns one
(r, g, b) tuple (0-255) per pixel.
  t     = seconds since the effect started (already multiplied by speed)
  dt    = seconds since the last frame (already multiplied by speed)
  color = the color picked in the web UI, as (r, g, b)

To add an effect: write a class below and add it to EFFECTS at the bottom.
"""
import colorsys
import math
import random


def hsv(h, s=1.0, v=1.0):
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, s, v)
    return (r * 255, g * 255, b * 255)


def scale(color, k):
    return (color[0] * k, color[1] * k, color[2] * k)


class Effect:
    label = ""
    uses_color = False

    def __init__(self, n):
        self.n = n
        self._spawn_debt = 0.0

    def render(self, t, dt, color):
        raise NotImplementedError

    def _spawn_count(self, rate, dt):
        """How many new sparkles to start this frame for `rate` per second."""
        self._spawn_debt += rate * dt
        count = int(self._spawn_debt)
        self._spawn_debt -= count
        return count


class Off(Effect):
    label = "Off"

    def render(self, t, dt, color):
        return [(0, 0, 0)] * self.n


class Solid(Effect):
    label = "Solid"
    uses_color = True

    def render(self, t, dt, color):
        return [color] * self.n


class Breathe(Effect):
    label = "Breathe"
    uses_color = True

    def render(self, t, dt, color):
        k = 0.1 + 0.9 * (0.5 - 0.5 * math.cos(2 * math.pi * t / 3.0))
        return [scale(color, k)] * self.n


class Rainbow(Effect):
    label = "Rainbow"

    def render(self, t, dt, color):
        return [hsv(i / self.n + t * 0.2) for i in range(self.n)]


class Chase(Effect):
    label = "Comet chase"
    uses_color = True
    TAIL = 30

    def render(self, t, dt, color):
        head = (t * 60.0) % self.n
        out = []
        for i in range(self.n):
            d = (head - i) % self.n
            k = max(0.0, 1.0 - d / self.TAIL)
            out.append(scale(color, k * k))
        return out


class CandyCane(Effect):
    label = "Candy cane"
    BAND = 8

    def render(self, t, dt, color):
        shift = t * 10.0
        return [
            (255, 0, 0) if int((i + shift) // self.BAND) % 2 == 0 else (255, 255, 255)
            for i in range(self.n)
        ]


class Twinkle(Effect):
    label = "Twinkle"
    uses_color = True
    RATE = 40.0  # new sparkles per second

    def __init__(self, n):
        super().__init__(n)
        self.level = [0.0] * n

    def render(self, t, dt, color):
        for _ in range(self._spawn_count(self.RATE, dt)):
            self.level[random.randrange(self.n)] = 1.0
        fade = math.exp(-dt * 3.0)
        out = []
        for i in range(self.n):
            out.append(scale(color, 0.08 + 0.92 * self.level[i]))
            self.level[i] *= fade
        return out


class RainbowSpaz(Effect):
    """Web version of Rainbow_spaz.py."""
    label = "Rainbow spaz"
    RATE = 480.0        # 8 per frame at 60 fps, same as the original script
    DECAY = 0.80        # per 1/60 s, same as the original script
    WHITE_CHANCE = 0.05

    def __init__(self, n):
        super().__init__(n)
        self.level = [0.0] * n
        self.hue = [0.0] * n
        self.white = [False] * n

    def render(self, t, dt, color):
        for _ in range(self._spawn_count(self.RATE, dt)):
            i = random.randrange(self.n)
            self.level[i] = 1.0
            self.hue[i] = random.random()
            self.white[i] = random.random() < self.WHITE_CHANCE
        fade = self.DECAY ** (dt * 60.0)
        out = []
        for i in range(self.n):
            base = (255, 255, 255) if self.white[i] else hsv(self.hue[i])
            out.append(scale(base, self.level[i]))
            self.level[i] *= fade
            if self.level[i] < 0.01:
                self.level[i] = 0.0
        return out


EFFECTS = {
    "off": Off,
    "solid": Solid,
    "breathe": Breathe,
    "rainbow": Rainbow,
    "chase": Chase,
    "candycane": CandyCane,
    "twinkle": Twinkle,
    "spaz": RainbowSpaz,
}
