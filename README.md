# Smart Plant Monitoring System (Smart Greenhouse)

Smart greenhouse monitoring and automated irrigation system built around an **ESP32-WROOM-32E** (with a companion Raspberry Pi web/GPIO version under `pi/`).

## Repository Contents

- `index.html` — Embedded Smart Greenhouse Web UI extracted from the ESP32 firmware (`SmartGreenhouse` SoftAP, `192.168.4.1`).
- `server.py` — Local Python HTTP server (`http://localhost:8080`) that previews `index.html` while streaming live soil moisture readings from the ESP32 over `COM4`.
- `firmware/wiring_check/wiring_check.ino` — Self-contained ESP32-E wiring diagnostic sketch (verifies Capacitive Soil Sensor on `GPIO 34`, auto-detects DHT11/DHT22 on `GPIO 27`, and tests Relay on `GPIO 26`).
- `docs/WIRING_GUIDE.md` — Complete pin-by-pin wiring tables for ESP32-E (active setup) and Raspberry Pi 3 Model B v1.2 (reference), plus relay troubleshooting notes.
- `pi/` — Raspberry Pi server (`greenhouse.py`) and web UI (`index.html`).

## Hardware (ESP32-E Setup)

| Component | ESP32-E Pin | Notes |
| :--- | :--- | :--- |
| **Capacitive Soil Moisture Sensor** | `GPIO 34` (`3V3`, `GND`) | ADC1 pin (Wi-Fi safe) |
| **DHT22 Temperature & Humidity** | `GPIO 27` (`3V3`, `GND`) | Auto-detected by `wiring_check.ino` |
| **1-Channel 5V Relay Module** | `GPIO 26` (`5V/VIN`, `GND`) | Bridge `H` + Middle pin for High-level trigger |
| **Submersible Pump + Flyback Diode** | Relay `COM` / `NO` | Powered by separate 5V supply (diode stripe on `+`) |

See [`docs/WIRING_GUIDE.md`](docs/WIRING_GUIDE.md) for the complete 14-wire checklist and safety notes.

## Quick Start

### 1. Run Localhost UI Preview (Reads Live ESP32 Serial on `COM4`)
```powershell
python server.py
```
Then open `http://localhost:8080` in your browser.

### 2. Flash the Wiring Diagnostic Sketch to ESP32-E
```powershell
arduino-cli compile --upload -p COM4 --fqbn esp32:esp32:esp32 firmware/wiring_check
```
Open a serial monitor at `115200` baud to verify Soil Moisture, DHT22 Temperature/Humidity, and Relay toggling.
