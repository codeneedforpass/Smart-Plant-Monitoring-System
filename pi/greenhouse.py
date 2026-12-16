#!/usr/bin/env python3
"""Greenhouse monitor for a Raspberry Pi 3 Model B.

Uses only the parts on hand: the Pi, a capacitive soil sensor, a DHT11 or
DHT22, a relay, resistors, a diode, one power supply, and a submersible pump.

The soil sensor is analog. The Pi can only read it as dry or wet. Power the
sensor from 3.3 V. A high signal means dry unless DRY_IS_HIGH is set False
after the air and water test.

GPIO 17 stays high so an active-low relay stays off. The pump is fed from
header pin 4 (5 V), not from a GPIO pin.
"""

import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import board
import digitalio
import adafruit_dht

HOST = "0.0.0.0"
PORT = 8080

# Set this to "DHT22" if that is the sensor on the wires.
DHT_MODEL = "DHT11"
# Leave True when the pin reads high in air and low in water.
DRY_IS_HIGH = True

WATER_SECONDS = 5.0
REST_SECONDS = 10.0
MANUAL_MAX_SECONDS = 20.0

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
INDEX_PATH = os.path.join(BASE_DIR, "index.html")

state_lock = threading.Lock()
state = {
    "dry": None,
    "signal": None,
    "sensor_ok": False,
    "temperature": None,
    "humidity": None,
    "temp_ok": False,
    "last_dht_ok": 0.0,
    "pump": "OFF",
    "mode": "MANUAL",
    "manual_pump": "OFF",
    "phase": "IDLE",
    "phase_end": 0.0,
    "pump_on_since": 0.0,
}

relay = None
dht = None
soil = None


def soil_label(sensor_ok, dry):
    if not sensor_ok or dry is None:
        return "SENSOR ERROR"
    return "DRY SOIL" if dry else "WET SOIL"


def force_pump_off():
    if relay is not None:
        relay.value = True
    with state_lock:
        state["pump"] = "OFF"
        state["manual_pump"] = "OFF"
        state["pump_on_since"] = 0.0


def init_hardware():
    global relay, dht, soil
    soil = digitalio.DigitalInOut(board.D27)
    soil.direction = digitalio.Direction.INPUT
    soil.pull = digitalio.Pull.DOWN

    relay = digitalio.DigitalInOut(board.D17)
    relay.direction = digitalio.Direction.OUTPUT
    relay.value = True

    pin = board.D4
    if DHT_MODEL.upper() == "DHT22":
        dht = adafruit_dht.DHT22(pin, use_pulseio=False)
    else:
        dht = adafruit_dht.DHT11(pin, use_pulseio=False)


def read_soil():
    try:
        return bool(soil.value), True
    except Exception as exc:
        print(f"[soil] {exc}", flush=True)
        return False, False


def read_dht():
    try:
        temperature = dht.temperature
        humidity = dht.humidity
        if temperature is None or humidity is None:
            return None, None, False
        return round(float(temperature), 1), round(float(humidity), 1), True
    except RuntimeError:
        return None, None, False
    except Exception as exc:
        print(f"[dht] {exc}", flush=True)
        return None, None, False


def control_loop():
    next_dht = 0.0
    while True:
        try:
            now = time.time()
            high, sensor_ok = read_soil()
            fresh_temp = None
            if now >= next_dht:
                next_dht = now + 2.0
                fresh_temp = read_dht()

            with state_lock:
                if sensor_ok:
                    is_dry = high if DRY_IS_HIGH else not high
                    state["signal"] = "HIGH" if high else "LOW"
                    state["dry"] = is_dry
                    state["sensor_ok"] = True
                else:
                    state["sensor_ok"] = False
                    state["dry"] = None

                if fresh_temp is not None:
                    temperature, humidity, ok = fresh_temp
                    if ok:
                        state["temperature"] = temperature
                        state["humidity"] = humidity
                        state["temp_ok"] = True
                        state["last_dht_ok"] = now
                if now - state["last_dht_ok"] > 30:
                    state["temp_ok"] = False

                want_on = False
                if state["mode"] == "MANUAL":
                    want_on = state["manual_pump"] == "ON"
                    started = state["pump_on_since"]
                    if want_on and started and now - started >= MANUAL_MAX_SECONDS:
                        want_on = False
                        state["manual_pump"] = "OFF"
                else:
                    if not state["sensor_ok"]:
                        state["phase"] = "IDLE"
                        state["phase_end"] = 0.0
                    elif not state["dry"] and state["phase"] != "WATERING":
                        state["phase"] = "IDLE"
                        state["phase_end"] = 0.0
                    if state["phase"] == "WATERING" and now >= state["phase_end"]:
                        state["phase"] = "RESTING"
                        state["phase_end"] = now + REST_SECONDS
                    elif state["phase"] == "RESTING" and now >= state["phase_end"]:
                        state["phase"] = "IDLE"
                        state["phase_end"] = 0.0
                    if state["phase"] == "IDLE" and state["dry"]:
                        state["phase"] = "WATERING"
                        state["phase_end"] = now + WATER_SECONDS
                    want_on = state["phase"] == "WATERING"

                if want_on and state["pump"] != "ON":
                    state["pump_on_since"] = now
                if not want_on:
                    state["pump_on_since"] = 0.0
                state["pump"] = "ON" if want_on else "OFF"

            relay.value = not want_on
        except Exception as exc:
            print(f"[loop] {exc}", flush=True)
            force_pump_off()
        time.sleep(0.5)


def snapshot():
    now = time.time()
    with state_lock:
        rest = 0
        if state["mode"] == "AUTOMATIC" and state["phase"] == "RESTING":
            rest = max(0, int(state["phase_end"] - now + 0.999))
        return {
            "dry": state["dry"],
            "signal": state["signal"],
            "sensorOK": state["sensor_ok"],
            "soil": soil_label(state["sensor_ok"], state["dry"]),
            "pump": state["pump"],
            "mode": state["mode"],
            "rest": rest,
            "temperature": state["temperature"],
            "humidity": state["humidity"],
            "tempOK": state["temp_ok"],
        }


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        print(f"[http] {self.address_string()} - {fmt % args}", flush=True)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path in ("/", "/index.html"):
            with open(INDEX_PATH, "rb") as handle:
                body = handle.read()
            self._send(200, "text/html; charset=utf-8", body)
        elif parsed.path == "/data":
            body = json.dumps(snapshot()).encode("utf-8")
            self._send(200, "application/json", body)
        elif parsed.path == "/control":
            action = parse_qs(parsed.query).get("action", [""])[0]
            with state_lock:
                if action == "on":
                    state["mode"] = "MANUAL"
                    state["manual_pump"] = "ON"
                    state["phase"] = "IDLE"
                    state["phase_end"] = 0.0
                    body, code = b"PUMP ON", 200
                elif action == "off":
                    state["mode"] = "MANUAL"
                    state["manual_pump"] = "OFF"
                    state["phase"] = "IDLE"
                    state["phase_end"] = 0.0
                    body, code = b"PUMP OFF", 200
                elif action == "auto":
                    state["mode"] = "AUTOMATIC"
                    state["manual_pump"] = "OFF"
                    state["phase"] = "IDLE"
                    state["phase_end"] = 0.0
                    body, code = b"AUTOMATIC", 200
                else:
                    body, code = b"Invalid", 400
            self._send(code, "text/plain", body)
        else:
            self.send_response(404)
            self.end_headers()

    def _send(self, code, content_type, body):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def test_sensors():
    print("Sensor test. The pump stays off.", flush=True)
    print("Air should read DRY. A glass of water should read WET.", flush=True)
    print("If those are swapped, set DRY_IS_HIGH = False and run this again.", flush=True)
    next_dht = 0.0
    while True:
        high, ok = read_soil()
        now = time.time()
        extra = ""
        if now >= next_dht:
            next_dht = now + 2.0
            temperature, humidity, temp_ok = read_dht()
            if temp_ok:
                extra = f"  temp={temperature} C  humidity={humidity} %"
            else:
                extra = "  temp=--  humidity=--"
        if ok:
            is_dry = high if DRY_IS_HIGH else not high
            level = "HIGH" if high else "LOW"
            word = "DRY" if is_dry else "WET"
            print(f"signal={level}  reading={word}{extra}", flush=True)
        else:
            print("signal=--  soil sensor not reading" + extra, flush=True)
        time.sleep(1.0)


def lan_ip():
    import socket

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        sock.close()


def main():
    init_hardware()
    try:
        if "--test" in sys.argv:
            test_sensors()
            return
        thread = threading.Thread(target=control_loop, daemon=True)
        thread.start()
        server = ThreadingHTTPServer((HOST, PORT), Handler)
        ip = lan_ip()
        print(f"Dashboard at http://{ip}:{PORT}", flush=True)
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping. Pump off.", flush=True)
    finally:
        force_pump_off()
        if dht is not None:
            dht.exit()


if __name__ == "__main__":
    main()
