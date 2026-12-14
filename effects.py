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
import bisect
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
    # The speed slider normally speeds an effect up (t and dt are scaled by it). An effect with
    # a rate_label runs in real time instead, and the engine puts the slider's value in
    # self.rate (e.g. fireworks per second). The page shows rate_label in place of "Speed".
    rate_label = ""

    def __init__(self, n):
        self.n = n
        self.rate = 1.0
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


class Fireworks(Effect):
    """Rockets rise and burst into rings of colored sparks over a dim gray sky with slowly
    drifting lighter patches. Port of fireworks.py from the Tree Scripts folder."""
    label = "Fireworks"
    rate_label = "Fireworks per second"   # the speed slider sets self.rate (0.1 to 5)
    # Colors are in LED output units, like in fireworks.py, which sends them to the strip
    # as they are. The engine gamma-corrects every color, so render() converts its result
    # with _from_led() and the real tree shows the same colors as the script did.
    SKY_GRAY = 4                # the dim sky (all three channels)
    SKY_WHITE = 6               # the lighter patches
    CLOUD_COVER = 0.35          # share of the tree covered by lighter patches
    CLOUD_EDGE = 0.25           # softness of the patch edges (smaller = crisper)
    RIPPLE_SIZE = 0.35          # size of the patches, in tree-heights
    RIPPLE_SPEED = 0.06         # how fast the patches drift, in tree-heights per second
    COLORS = [                  # (r, g, b), percent of fireworks
        ((0, 30, 255), 40),     # blue   40%
        ((255, 0, 10), 30),     # red    30%
        ((40, 255, 0), 20),     # green  20%
        ((255, 140, 0), 10),    # gold   10%
    ]
    LAUNCH_TIME = 0.7           # seconds for the rocket to rise to its burst point
    BURST_TIME = 1.6            # seconds the burst lasts
    BURST_SIZE = (0.18, 0.32)   # final burst radius, in tree-heights
    BURST_HEIGHT = (0.45, 0.9)  # where bursts happen (0 = bottom light, 1 = top)
    SHELL = 0.10                # thickness of the expanding ring of sparks
    ROCKET_SIZE = 0.09          # radius of the rising rocket's glow
    GLITTER = 0.4               # random twinkle in the sparks (0 = smooth, 1 = very sparkly)
    BOLDNESS = 2.0              # how solidly a firework's color covers the sky

    def __init__(self, n):
        super().__init__(n)
        self.fireworks = []
        self.wait = 0.0             # until the next launch; the first one goes up right away
        # The lights sorted by height, so a firework only checks the lights near its height
        self.by_height = sorted(range(n), key=lambda i: self.z[i])
        self.heights = [self.z[i] for i in self.by_height]
        self.gray = self._from_led(self.SKY_GRAY)
        self.white = self._from_led(self.SKY_WHITE)
        # A few random waves drifting through the tree, added up, make the soft sky patches.
        # The random draws happen in the same order as in index.html.
        self.waves = []
        for _ in range(4):
            heading = random.random() * 2 * math.pi       # random 3D direction, as in Wipe
            up = 2 * random.random() - 1
            flat = math.sqrt(1 - up * up)
            dx, dy, dz = flat * math.cos(heading), flat * math.sin(heading), up * 0.6  # wider than tall
            k = 2 * math.pi / self.RIPPLE_SIZE / math.sqrt(dx * dx + dy * dy + dz * dz)
            phase = random.random() * 2 * math.pi
            speed = (0.5 + random.random()) * self.RIPPLE_SPEED / self.RIPPLE_SIZE * 2 * math.pi
            # where each light sits along this wave, so render() only adds the drift
            along = [(x * dx + y * dy + z * dz) * k + phase for x, y, z in zip(self.x, self.y, self.z)]
            self.waves.append((along, speed))

    @staticmethod
    def _from_led(v):
        """LED output level -> the color to give the engine, which applies gamma to it."""
        return 255 * (v / 255) ** (1 / config.GAMMA)

    @staticmethod
    def _to_led(v):
        return 255 * (v / 255) ** config.GAMMA

    def render(self, t, dt, color):
        # Launch at random moments (a Poisson process, like the original), so sometimes two go
        # up together and sometimes there's a pause. Each wait is drawn at random and counted
        # in launches, not seconds, so moving the slider changes the rate right away.
        self.wait -= self.rate * dt
        while self.wait <= 0:
            self._launch(t)
            self.wait += -math.log(1.0 - random.random())   # on average 1 launch
        self.fireworks = [fw for fw in self.fireworks
                          if t - fw.t0 <= self.LAUNCH_TIME + self.BURST_TIME]

        # Add up the fireworks over each light. Where they overlap, their colors mix
        # (red + blue = purple) and together they hide more of the sky.
        n = self.n
        red, green, blue = [0.0] * n, [0.0] * n, [0.0] * n
        dark = [1.0] * n   # how much of the sky still shows through
        for fw in self.fireworks:
            fr, fg, fb = fw.color
            for i, w in self._glow(fw, t):
                red[i] += w * fr
                green[i] += w * fg
                blue[i] += w * fb
                dark[i] *= 1 - w

        sky = self._sky(t)
        out = []
        for i in range(n):
            if dark[i] == 1.0:   # no firework here, just sky
                out.append((sky[i], sky[i], sky[i]))
                continue
            # The blend is scaled up so its brightest channel is 255, as vivid as a pure color,
            # then laid over the sky in LED output units, as fireworks.py does
            mix = (red[i], green[i], blue[i])
            peak = max(mix)
            cover = 1 - dark[i]
            sky_led = self._to_led(sky[i]) * (1 - cover)
            out.append(tuple(self._from_led(sky_led + m * 255 / peak * cover) for m in mix))
        return out

    def _sky(self, t):
        """The sky's color at each light (the same on all three channels)."""
        s = [0.0] * self.n
        for along, speed in self.waves:
            s = [v + math.sin(a + speed * t) for v, a in zip(s, along)]
        spread = math.sqrt(len(self.waves) / 2)   # makes the sum spread out about -1 to 1
        s = [v / spread for v in s]
        # The highest CLOUD_COVER share of the lights are inside a patch, with soft edges
        threshold = quantile(s, 1 - self.CLOUD_COVER)
        gray, white, edge = self.gray, self.white, self.CLOUD_EDGE
        sky = []
        for v in s:
            c = (v - threshold) / edge + 0.5
            c = 0.0 if c < 0 else 1.0 if c > 1 else c
            sky.append(gray + (white - gray) * c * c * (3 - 2 * c))   # smoothstep: soft edges
        return sky

    def _launch(self, t0):
        # The random draws happen in the same order as launch() in index.html
        color = self._pick_color()
        z = random.uniform(*self.BURST_HEIGHT)
        # Burst somewhere inside the tree: within 70% of how wide the tree is at that height
        layer = [r for r, lz in zip(self.radius, self.z) if abs(lz - z) < 0.08]
        r_max = max(layer) * 0.7 if layer else 0.1
        r = r_max * math.sqrt(random.random())   # sqrt spreads bursts evenly over the area
        a = random.random() * 2 * math.pi
        size = random.uniform(*self.BURST_SIZE)
        self.fireworks.append(Firework(t0, color, r * math.cos(a), r * math.sin(a), z, size))

    def _pick_color(self):
        """A random firework color; colors with a bigger weight come up more often."""
        pick = random.random() * sum(weight for c, weight in self.COLORS)
        for c, weight in self.COLORS:
            pick -= weight
            if pick < 0:
                return c
        return self.COLORS[-1][0]

    def _glow(self, fw, t):
        """The lights this firework colors right now, as (light, strength 0 to 1) pairs.
        Lights it doesn't reach are left out."""
        # (This runs 40 times a second for every firework, up to about 20 at once, so it only
        # looks at lights near the firework's height, and uses if/else instead of the slower
        # min()/max() to keep the Pi fast enough.)
        age = t - fw.t0
        bold = self.BOLDNESS
        out = []
        if age < self.LAUNCH_TIME:
            # The rocket rises from the bottom of the tree, fast at first, slowing near the top
            f = age / self.LAUNCH_TIME
            cz = fw.bz * (1 - (1 - f) ** 2)
            reach = self.ROCKET_SIZE
            for i in self._at_height(cz, reach):
                dx, dy, dz = self.x[i] - fw.bx, self.y[i] - fw.by, self.z[i] - cz
                d = math.sqrt(dx * dx + dy * dy + dz * dz)
                if d < reach:
                    glow = (1 - d / reach) * bold
                    out.append((i, glow if glow < 1 else 1.0))
            return out
        b = (age - self.LAUNCH_TIME) / self.BURST_TIME     # 0 to 1 through the burst
        radius = fw.size * (1 - (1 - b) ** 3)              # flies out fast, then slows down
        cz = fw.bz - 0.12 * b * b                          # the sparks droop with gravity
        fade = max(0.0, 1 - b) ** 1.5
        reach = radius + self.SHELL                        # lights farther out stay dark
        inner = max(radius, 1e-3)
        for i in self._at_height(cz, reach):
            dx, dy, dz = self.x[i] - fw.bx, self.y[i] - fw.by, self.z[i] - cz
            d = math.sqrt(dx * dx + dy * dy + dz * dz)
            if d >= reach:
                continue
            sparkle = 1 - self.GLITTER * random.random()   # glitter
            shell = 1 - abs(d - radius) / self.SHELL       # the bright expanding ring
            core = (1 - d / inner) * 0.35                  # a dimmer fill inside it
            glow = (shell if shell > core else core) * fade * sparkle * bold
            out.append((i, glow if glow < 1 else 1.0))
        return out

    def _at_height(self, cz, reach):
        """The lights less than `reach` above or below height cz, lowest first. Only these
        can be within `reach` of a point at that height."""
        lo = bisect.bisect_left(self.heights, cz - reach)
        hi = bisect.bisect_left(self.heights, cz + reach)
        return self.by_height[lo:hi]


class Firework:
    """One firework: launched at time t0, bursts at (bx, by, bz) into a ring `size` wide."""

    def __init__(self, t0, color, bx, by, bz, size):
        self.t0, self.color = t0, color
        self.bx, self.by, self.bz = bx, by, bz
        self.size = size


def quantile(values, q):
    """The value that a share q (0 to 1) of the values are below, like numpy.quantile."""
    v = sorted(values)
    pos = q * (len(v) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (pos - lo)


EFFECTS = {
    "off": Off,
    "solid": Solid,
    "wipe": Wipe,
    "rainbow": Rainbow,
    "chase": Chase,
    "candycane": CandyCane,
    "twinkle": Twinkle,
    "spaz": RainbowSpaz,
    "fireworks": Fireworks,
}
