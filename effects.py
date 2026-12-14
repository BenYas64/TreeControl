"""LED effects.

Each effect is a class with a render(t, dt, color) method that returns one
(r, g, b) tuple (0-255) per pixel.
  t     = seconds since the effect started (already multiplied by speed)
  dt    = seconds since the last frame (already multiplied by speed)
  color = the color picked in the web UI, as (r, g, b)

Effects follow the real 3D shape of the tree (coords.csv), not the order of the wire:
  self.x[i], self.y[i] = position of light i across the tree: x left/right as seen from the
                         front, y front (-) to back (+), 0 at the trunk
  self.z[i]      = height of light i, 0 (lowest light) to 1 (top)
  self.angle[i]  = angle of light i around the trunk, in turns (0 to 1)
  self.radius[i] = distance of light i from the trunk (same units as z: 1 = tree height)

To add an effect: write a class below and add it to EFFECTS at the bottom, then add
the same math to FX in static/index.html so preview mode matches.
"""
import colorsys
import math
import random

import config
from coords import angle_turns, tree_points
from power import GAMMA_LUT, estimate_watts, limit_color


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
        points, _ = tree_points(n)
        self.x = [x for x, y, z in points]
        self.y = [y for x, y, z in points]
        self.z = [z for x, y, z in points]
        self.angle = [angle_turns(x, y) for x, y, z in points]
        self.radius = [math.hypot(x, y) for x, y, z in points]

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


class Wipe(Effect):
    """A random color wipes across the tree in a random direction, then the next one."""
    label = "Wipe"
    WIPE_TIME = 1.5   # seconds for the edge to cross the tree
    HOLD = 0.75       # seconds the full color stays before the next wipe
    EDGE = 0.08       # width of the soft edge, in tree-heights (about 4 inches)

    def __init__(self, n):
        super().__init__(n)
        self.count = -1               # which wipe we're on
        self.hue = 0.0
        self.old = self.new = (0, 0, 0)   # the first wipe comes in from dark

    def _next_wipe(self):
        # The random draws happen in the same order as nextWipe() in index.html
        # Random color, at least 1/6 of the color wheel away from the last one so the wipe shows
        self.hue = (self.hue + 1 / 6 + random.random() * 2 / 3) % 1.0
        # Colors near pure yellow, cyan and magenta light two LEDs per bulb and would go over
        # MAX_WATTS once they fill the tree, so just those get dimmed slightly (real tree only)
        self.old, self.new = self.new, limit_color(hsv(self.hue), self.n, config.MAX_WATTS)
        # Random direction in 3D, spread evenly over all directions
        heading = random.random() * 2 * math.pi
        up = 2 * random.random() - 1      # -1 = straight down, 0 = sideways, 1 = straight up
        flat = math.sqrt(1 - up * up)
        dx, dy, dz = flat * math.cos(heading), flat * math.sin(heading), up
        # How far along that direction each light is; the edge sweeps from lowest to highest
        self.pos = [x * dx + y * dy + z * dz for x, y, z in zip(self.x, self.y, self.z)]
        self.start = min(self.pos) - self.EDGE
        self.end = max(self.pos) + self.EDGE

    def render(self, t, dt, color):
        period = self.WIPE_TIME + self.HOLD
        count = int(t // period)
        if count != self.count:
            self.count = count
            self._next_wipe()
        progress = min(1.0, (t % period) / self.WIPE_TIME)
        edge = self.start + (self.end - self.start) * progress
        out = []
        for p in self.pos:
            k = min(1.0, max(0.0, (edge - p) / self.EDGE + 0.5))   # 0 = old color, 1 = new
            out.append(tuple(o + (nw - o) * k for o, nw in zip(self.old, self.new)))
        return out


class Rainbow(Effect):
    """Horizontal rainbow bands that rise up the tree."""
    label = "Rainbow"
    SPEED = 0.2  # tree-heights per second

    def render(self, t, dt, color):
        return [hsv(z - t * self.SPEED) for z in self.z]


class Chase(Effect):
    """A comet that spirals up around the tree, leaving a fading tail."""
    label = "Comet chase"
    uses_color = True
    TURNS = 5      # times the comet goes around the tree on its way up
    CLIMB = 0.2    # tree-heights per second (5 seconds from bottom to top)
    SIZE = 0.12    # radius of the comet's head, in tree-heights (about 6 inches; smaller flickers
                   # between lights, because they're about 3.5 inches apart)
    FADE = 4.0     # how fast the tail fades (higher = shorter tail)

    def __init__(self, n):
        super().__init__(n)
        self.level = [0.0] * n   # each light's glow, so the tail follows the comet's real path

    def render(self, t, dt, color):
        head_z = (t * self.CLIMB) % 1.0
        head_angle = head_z * self.TURNS
        fade = math.exp(-dt * self.FADE)
        out = []
        for i in range(self.n):
            # Distance from the head, measured over the surface of the tree:
            # up/down, plus the arc around the trunk at this light's distance from it
            da = (self.angle[i] - head_angle + 0.5) % 1.0 - 0.5    # -0.5 to 0.5 turns
            arc = da * 2 * math.pi * self.radius[i]
            d = math.hypot(self.z[i] - head_z, arc)
            glow = max(0.0, 1.0 - d / self.SIZE)
            self.level[i] = max(self.level[i] * fade, glow)
            out.append(scale(color, self.level[i] ** 2))
        return out


class CandyCane(Effect):
    """Red and white barber-pole stripes turning around the tree."""
    label = "Candy cane"
    STRIPES = 2     # red/white pairs around the tree
    TWISTS = 2.0    # times each stripe wraps around from bottom to top
    SPEED = 0.5     # stripes per second
    RED, WHITE = (255, 0, 0), (255, 255, 255)

    def __init__(self, n):
        super().__init__(n)
        # Each light's place in the stripe pattern (0 to 1); as the stripes turn, the lights
        # in one half-turn window are white, so the number of white lights changes over time.
        self.base = [(a * self.STRIPES + z * self.TWISTS) % 1.0 for z, a in zip(self.z, self.angle)]
        # At the moment the most lights are white, the tree must still stay within MAX_WATTS,
        # so dim the white just enough for that (real tree only; red stays as it is)
        most_white = most_in_half_turn(self.base)
        red_watts = estimate_watts([self.RED], config.MAX_BRIGHTNESS, GAMMA_LUT) * (n - most_white)
        self.white = limit_color(self.WHITE, most_white, config.MAX_WATTS, red_watts)

    def render(self, t, dt, color):
        shift = t * self.SPEED
        return [self.RED if (b - shift) % 1.0 < 0.5 else self.white for b in self.base]


def most_in_half_turn(values):
    """The most of these values (0 to 1, wrapping around like angles) that fit inside any
    window half a turn wide. Sorted, so each window is a run of neighbours: slide a window
    start along the values and see how far its end reaches."""
    v = sorted(values)
    wrapped = v + [x + 1.0 for x in v]   # go round twice so a window can cross from 1 back to 0
    best = end = 0
    for start in range(len(v)):
        while end < start + len(v) and wrapped[end] < wrapped[start] + 0.5:
            end += 1
        best = max(best, end - start)
    return best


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
    "wipe": Wipe,
    "rainbow": Rainbow,
    "chase": Chase,
    "candycane": CandyCane,
    "twinkle": Twinkle,
    "spaz": RainbowSpaz,
}
