"""Settings for TreeControl. Override any of these with a .env file on the Pi."""
import os

# --- LED hardware (matches your Tree Scripts setup) ---
LED_COUNT = int(os.getenv("TREE_LED_COUNT", "250"))
LED_PIN = 18            # GPIO18 (physical pin 12)
LED_FREQ_HZ = 800_000
LED_DMA = 10
LED_INVERT = False
LED_CHANNEL = 0
GAMMA = 2.2

# --- Animation ---
FPS = int(os.getenv("TREE_FPS", "40"))

# --- Limits / defaults ---
MAX_BRIGHTNESS = int(os.getenv("TREE_MAX_BRIGHTNESS", "255"))
DEFAULT_BRIGHTNESS = int(os.getenv("TREE_DEFAULT_BRIGHTNESS", "128"))
DEFAULT_EFFECT = os.getenv("TREE_DEFAULT_EFFECT", "off")
DEFAULT_COLOR = os.getenv("TREE_DEFAULT_COLOR", "#ff3c00")
# Switch to "off" after this many minutes with no changes from the app (0 = never)
IDLE_OFF_MINUTES = float(os.getenv("TREE_IDLE_OFF_MINUTES", "15"))

# --- Power estimate (the wattage display) ---
# Watts one light draws at full white and full brightness, and when it's dark (its chip still
# draws a little). Defaults are typical for 12 V WS2811 bullet lights; measure yours to calibrate.
WATTS_PER_LIGHT = float(os.getenv("TREE_WATTS_PER_LIGHT", "0.3"))
IDLE_WATTS_PER_LIGHT = float(os.getenv("TREE_IDLE_WATTS_PER_LIGHT", "0.01"))
POWER_AVG_SECONDS = float(os.getenv("TREE_POWER_AVG_SECONDS", "10"))   # moving-average window
# Power limit, in (estimated) watts. 0 = no limit.
#  - Solid: the brightness slider stops at the highest level within it for the chosen color
#    (white stops at 161 with the defaults)
#  - Wipe and Candy cane: colors that would go over it at full brightness are dimmed slightly
MAX_WATTS = float(os.getenv("TREE_MAX_WATTS", "50"))

# --- Security ---
# If set, every change (POST) needs this passcode. Leave blank to disable.
PASSCODE = os.getenv("TREE_PASSCODE", "")
