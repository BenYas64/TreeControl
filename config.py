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

# --- Security ---
# If set, every change (POST) needs this passcode. Leave blank to disable.
PASSCODE = os.getenv("TREE_PASSCODE", "")
