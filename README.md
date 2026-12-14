# TreeControl

A Python web app that controls a 250-pixel WS2811 LED Christmas tree from any browser.
Live at **https://tree.dynastylr.site**.

Anyone can open the site and play with the effects in **preview mode**, which runs entirely in
their browser. Entering the passcode **connects them to the real tree**, and the same controls
then drive the physical lights.

## Features

- 9 effects: Off, Solid, Wipe, Rainbow, Comet chase, Candy cane, Twinkle, Rainbow spaz, Fireworks
- Effects follow the tree's real 3D shape (every light's position was mapped with a camera),
  not the order of the wire: random colors wipe across the tree in random directions, rainbow
  bands rise up it, the comet spirals around it, the candy cane stripes turn like a barber pole,
  and fireworks rise from the bottom and burst into spheres of sparks inside the tree
- Color picker with presets, brightness slider (0–255) and speed slider (0.1×–5×); for
  Fireworks the speed slider sets fireworks per second instead (0.1–5)
- Live preview canvas that draws every light at its real position and mirrors the real tree
  when connected
- Live power estimate of the real tree while connected: watts right now and a 10-second moving
  average
- 50 W power limit: for Solid, the brightness slider stops at the highest level that stays
  within it for the exact color (161 for white); Wipe and Candy cane slightly dim just the
  colors that would go over
- Photos of the real tree below the controls (resized to 1200 px, metadata stripped)
- Passcode-protected control; everyone else gets a browser-only preview
- Public HTTPS URL with no open ports on the home network (Cloudflare Tunnel)
- Starts automatically on boot with the lights off; they also turn off cleanly when the service stops
- Turns the lights off after 15 minutes with no changes from the app (set `TREE_IDLE_OFF_MINUTES`
  in `.env` to change it, or `0` to never turn off)
- Simulator mode for development on a Mac (no Pi or LEDs needed)
- Auto-generated API docs at `/docs`

## Architecture

```
Browser (phone / laptop)
 ├─ Preview mode: effects run in JavaScript, nothing sent to the tree
 └─ Connected mode: passcode → API calls below
   │  HTTPS  tree.dynastylr.site
   ▼
Cloudflare (DNS + TLS)
   ▼
Cloudflare Tunnel "tree"  (outbound-only connection from the Pi)
   ▼
Raspberry Pi 3 Model B  (Raspberry Pi OS, arm64)
 ├─ systemd service "cloudflared"  → forwards to http://localhost:8077
 └─ systemd service "treecontrol"
     └─ uvicorn → FastAPI app (app.py)
         ├─ GET  /               web UI (static/index.html)
         ├─ GET  /api/effects    list of effects
         ├─ GET  /api/state      current effect / color / brightness / speed
         ├─ GET  /api/frame      current color of every pixel + estimated watts
         ├─ GET  /api/coords     3D position of every light (coords.csv)
         ├─ POST /api/auth       check passcode                ┐
         ├─ POST /api/effect     {name}                        │ need
         ├─ POST /api/color      {hex}                         │ X-Passcode
         ├─ POST /api/brightness {value 0-255}                 │ header
         └─ POST /api/speed      {value 0.1-5}                 ┘
              │ (settings behind a lock)
              ▼
         LedEngine thread (engine.py) – renders effects.py at 40 fps
              ▼
         rpi_ws281x → GPIO18 → 250 × WS2811 (12 V)
```

### Design choices

- **Only the engine thread touches the LEDs.** API requests just change settings behind a lock,
  so many users can click at once without flicker, races or crashes.
- **Preview mode runs client-side.** The effects are mirrored in JavaScript, so visitors without
  the passcode can't affect the tree and put no animation load on the Pi.
- **Effects use the lights' 3D positions, not their order on the wire.** The wire is wrapped
  around the branches by hand, so "light 100" says little about where that light is. Each light's
  position (`coords.csv`, from photographing the tree from four sides) gives its height, its
  angle around the trunk and its distance from the trunk, and the effects are written in
  those terms. The server and the browser load the same file (via `/api/coords`), so the
  preview matches the real tree. If the file is missing, the app falls back to an even spiral.
- **Cloudflare Tunnel instead of port forwarding.** The Pi makes an outbound connection to
  Cloudflare, so the home router has no open ports and the Pi's IP address doesn't matter.
- **The tree has its own tunnel** on the Pi 3, separate from the DynastyLR server, so either
  project can go down without affecting the other.

## Tech stack

| Layer | Technology |
|---|---|
| Backend | Python 3, FastAPI, uvicorn, Pydantic |
| LED driver | rpi_ws281x (PWM/DMA on GPIO18) |
| Frontend | Plain HTML/CSS/JavaScript, Canvas 2D |
| Hosting | Raspberry Pi 3 Model B, systemd |
| Networking | Cloudflare Tunnel (cloudflared), Cloudflare DNS |

## Files

| File | Purpose |
|---|---|
| `app.py` | FastAPI routes, passcode check, starts/stops the engine |
| `engine.py` | Background render loop; simulator mode when not on a Pi |
| `effects.py` | The effects (each is a small class) |
| `coords.py` | Loads the lights' 3D positions from `coords.csv` (spiral fallback) |
| `coords.csv` | Mapped 3D position of every light (from `analyze_tree.py` in Tree Scripts) |
| `power.py` | Estimated LED power for each frame, and its moving average |
| `config.py` | Pixel count, pin, FPS, limits; reads `.env` values |
| `static/index.html` | Web UI: preview mode, connect flow, live tree canvas, photo gallery |
| `static/photos/` | Photos of the real tree shown on the page |
| `deploy.sh` | Mac → Pi: copy, install, restart service |
| `run_local.sh` | Run on the Mac in simulator mode |
| `stop.sh` / `logs.sh` | Stop the app / watch logs on the Pi |
| `treecontrol.service` | systemd unit (runs as root for GPIO access) |
| `.env.example` | Template for passcode and limits (real `.env` is git-ignored) |

## Run locally (no Pi needed)

```bash
./run_local.sh
# open http://localhost:8077  (API docs at /docs)
```

The badge shows "connected (simulator)" after connecting; the preview shows what the tree would do.

## Deploy to the Pi

1. create a `.env` and set `TREE_PASSCODE`.
2. Stop any running Tree Scripts (Ctrl+C) — only one program can drive the LEDs.
3. `./deploy.sh`
4. Open https://tree.dynastylr.site (the app only listens on the Pi itself, so it is reached through the tunnel).

To free the LEDs for other scripts later: `./stop.sh`. To bring the app back: `./deploy.sh`.

## Cloudflare Tunnel setup

The tunnel is dashboard-managed and runs on the same Pi as the app.

1. In **one.dash.cloudflare.com** (the account that owns `dynastylr.site`):
   **Networks → Tunnels → Create a tunnel → Cloudflared**, named `tree`.
2. On the Pi, install cloudflared (Debian / arm64 commands from the dashboard), then run the
   dashboard's `sudo cloudflared service install <token>` command.
3. Add a public hostname to the tunnel:

   | Field | Value |
   |---|---|
   | Subdomain | `tree` |
   | Domain | `dynastylr.site` |
   | Type | `HTTP` |
   | URL | `localhost:8077` |

Cloudflare creates the `tree` CNAME record automatically.

### Gotchas we hit

- **Commands ran on the Mac instead of the Pi.** SSH in first (`ssh benspi3@BensPi3.local`);
  the prompt should read `benspi3@BensPi3`.
- **"This domain isn't a zone on your account."** The tunnel was created in a different
  Cloudflare account from the domain. Recreate the tunnel in the account that owns the domain,
  then on the Pi: `sudo cloudflared service uninstall` and reinstall with the new token.
- **502 Bad Gateway.** The service type was `HTTPS`. It must be `HTTP`: Cloudflare handles
  HTTPS for visitors; the hop inside the Pi is plain HTTP. If it still fails, try
  `127.0.0.1:8077` instead of `localhost:8077`.

## Power estimate

The Pi can't measure current, so the wattage display is calculated from what is sent to the
lights. A WS2811 chip switches each of its red, green and blue LEDs on and off very fast, so a
channel's power is proportional to its level after gamma correction, scaled by the overall
brightness the same way the LED library does it. A dark light still draws a little for its
chip. `power.py` does this on the Pi for every frame (40 a second) and keeps a 10-second moving
average. The page shows it only while connected; preview mode has no wattage, since nothing
is running on the real tree.

The defaults are typical for 12 V WS2811 bullet lights: **0.3 W per light at full white**
(about 77 W for the whole tree with the chips) and **0.01 W per dark light** (2.5 W). To
calibrate them for this tree, put a plug-in power meter on the LED power supply (not the Pi's):

1. Select **Off** and note the reading: that's the dark power. Divide by 250 for
   `TREE_IDLE_WATTS_PER_LIGHT`.
2. Select **Solid**, white, brightness **127**, and note the reading. Brightness 127 is half
   power, so it's gentler on the supply than full white. `TREE_WATTS_PER_LIGHT` =
   (this reading − the Off reading) × 2 ÷ 250.
3. Put both values in `.env` and run `./deploy.sh`.

A meter at the wall also counts the supply's own losses, so the display will then show what
the tree costs to run, not just what the lights use. `TREE_POWER_AVG_SECONDS` changes the
averaging window.

**The 50 W limit** (`TREE_MAX_WATTS`, `0` = no limit) keeps the tree within 50 W by the same
estimate, so calibrating the power settings moves it. Three effects could go over it at full
brightness:

- **Solid** lights every LED in one color (77.5 W for full white). The engine works out the
  highest brightness that keeps the exact chosen color within the limit and won't go above
  it, however the request arrives; the page's slider stops there too. White stops at 161
  (49.85 W); colors close to white stop a little higher (`#f0f0f0` at 184).
- **Wipe** fills the tree with random colors. Colors near pure yellow, cyan and magenta light
  two LEDs per bulb (up to 52.5 W), so just those are dimmed slightly (by 2% at most) when
  they're picked.
- **Candy cane** is up to 140 lights white as the stripes turn (55.3 W), so its white is dimmed
  to 239 to stay within the limit at that moment; the red is unchanged.

The other effects peak well under 50 W (Fireworks: about 35 W at most, at 5 per second with up
to 20 bursts at once). The limit applies to the real tree; the browser preview shows the
undimmed colors.

## Availability

The site is served by the Pi, so it is up only while the Pi is on and online. Both `treecontrol`
and `cloudflared` are enabled in systemd and recover automatically after a reboot or power
loss (about 90 seconds). The Pi 3 draws roughly 1–2 W, so it can stay on all season.

| If this fails… | Effect |
|---|---|
| Pi 3 off / `cloudflared` stopped | Cloudflare error 1033 / 530 |
| `treecontrol` stopped | Cloudflare error 502 |
| Home internet down | Site unreachable |
| DynastyLR Pi down | No effect on the tree site |

## Security

- Changes require the passcode, sent as the `X-Passcode` header and checked with a
  constant-time comparison. Read-only routes are public.
- After 10 wrong passcodes in 10 minutes, that visitor's IP is locked out for 10 minutes (uses
  Cloudflare's `CF-Connecting-IP` header), which stops brute-forcing.
- The passcode lives only in `.env` on the Pi (git-ignored), never in the code.
- No inbound ports are open; all traffic comes through the Cloudflare Tunnel over HTTPS.
- The app listens on `127.0.0.1` only, so the sole way in is through the Cloudflare Tunnel;
  devices on the home Wi-Fi can't bypass it.
- Brightness can be capped with `TREE_MAX_BRIGHTNESS` to protect the power supply.
- The tunnel token is a secret and is not stored in this repository.

## Adding an effect

1. Write a class in `effects.py` with `render(self, t, dt, color)` returning one `(r, g, b)` per
   pixel, and add it to `EFFECTS`. It appears in the UI automatically. Use each light's
   position rather than its number: `self.x[i]` / `self.y[i]` (across the tree), `self.z[i]`
   (height, 0–1), `self.angle[i]` (around the trunk, 0–1 turns) and `self.radius[i]` (distance
   from the trunk).
2. For it to work in preview mode, add a matching JavaScript version to `FX` in
   `static/index.html` (same name as the `EFFECTS` key, same math). The positions there are
   `points[i]` (`[x, y, z]`), `Z[i]`, `ANGLE[i]` and `RADIUS[i]`.
3. To use the speed slider for something other than speed, give the class a `rate_label`
   (Fireworks: `"Fireworks per second"`). The engine then runs it in real time and puts the
   slider's value in `self.rate`, and the page shows the label in place of "Speed". The
   JavaScript version gets a `rate` property that the preview sets the same way.

Fireworks is a port of `fireworks.py` from Tree Scripts, rewritten without numpy (the app
doesn't install it). That script sends its colors to the strip without gamma correction, so the
effect keeps the script's numbers and converts its result back through the gamma curve; the
engine's gamma correction then turns them into the same LED levels the script used. The colors
are 40% blue, 30% red, 20% green and 10% gold, as in the script. With up to 20 fireworks at once,
each one only checks the lights near its own height, which keeps a frame under 25 ms on the Pi 3.

If the tree is re-mapped, copy the new `coords.csv` from Tree Scripts into this folder and deploy.