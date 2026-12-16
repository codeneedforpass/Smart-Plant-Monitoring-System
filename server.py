import ctypes
from ctypes import wintypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import re
import threading
import time
from urllib.parse import parse_qs, urlparse

HOST = "127.0.0.1"
PORT = 8080
SERIAL_PORT = "COM4"
BAUD_RATE = 115200
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
INDEX_PATH = os.path.join(BASE_DIR, "index.html")

state_lock = threading.Lock()
state = {
    "moisture": 24,
    "sensor": 2557,
    "sensorOK": True,
    "pump": "OFF",
    "mode": "MANUAL",
    "auto_phase": "IDLE",  # IDLE, WATERING, RESTING
    "phase_end": 0.0,
    "serial_connected": False,
    "last_serial_update": 0.0,
}

SENSOR_RE = re.compile(r"Sensor:\s*(\d+)\s*\|\s*Moisture:\s*(\d+)%")


class DCB(ctypes.Structure):
    _fields_ = [
        ("DCBlength", wintypes.DWORD),
        ("BaudRate", wintypes.DWORD),
        ("fBits", wintypes.DWORD),
        ("wReserved", wintypes.WORD),
        ("XonLim", wintypes.WORD),
        ("XoffLim", wintypes.WORD),
        ("ByteSize", wintypes.BYTE),
        ("Parity", wintypes.BYTE),
        ("StopBits", wintypes.BYTE),
        ("XonChar", ctypes.c_char),
        ("XoffChar", ctypes.c_char),
        ("ErrorChar", ctypes.c_char),
        ("EofChar", ctypes.c_char),
        ("EvtChar", ctypes.c_char),
        ("wReserved1", wintypes.WORD),
    ]


class COMMTIMEOUTS(ctypes.Structure):
    _fields_ = [
        ("ReadIntervalTimeout", wintypes.DWORD),
        ("ReadTotalTimeoutMultiplier", wintypes.DWORD),
        ("ReadTotalTimeoutConstant", wintypes.DWORD),
        ("WriteTotalTimeoutMultiplier", wintypes.DWORD),
        ("WriteTotalTimeoutConstant", wintypes.DWORD),
    ]


def serial_reader_loop():
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.CreateFileW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    ]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.GetCommState.argtypes = [wintypes.HANDLE, ctypes.POINTER(DCB)]
    kernel32.SetCommState.argtypes = [wintypes.HANDLE, ctypes.POINTER(DCB)]
    kernel32.SetCommTimeouts.argtypes = [wintypes.HANDLE, ctypes.POINTER(COMMTIMEOUTS)]
    kernel32.ReadFile.argtypes = [
        wintypes.HANDLE,
        wintypes.LPVOID,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        wintypes.LPVOID,
    ]

    GENERIC_READ = 0x80000000
    OPEN_EXISTING = 3
    INVALID_HANDLE_VALUE = wintypes.HANDLE(-1).value

    while True:
        handle = kernel32.CreateFileW(
            f"\\\\.\\{SERIAL_PORT}",
            GENERIC_READ,
            0,
            None,
            OPEN_EXISTING,
            0,
            None,
        )
        if handle == INVALID_HANDLE_VALUE:
            with state_lock:
                state["serial_connected"] = False
            time.sleep(2.0)
            continue

        try:
            dcb = DCB()
            dcb.DCBlength = ctypes.sizeof(DCB)
            if kernel32.GetCommState(handle, ctypes.byref(dcb)):
                dcb.BaudRate = BAUD_RATE
                dcb.ByteSize = 8
                dcb.Parity = 0
                dcb.StopBits = 0
                # Enable binary mode, disable DTR & RTS control lines
                dcb.fBits = (dcb.fBits | 0x1) & ~((0x3 << 4) | (0x3 << 12))
                kernel32.SetCommState(handle, ctypes.byref(dcb))

            timeouts = COMMTIMEOUTS(50, 0, 500, 0, 0)
            kernel32.SetCommTimeouts(handle, ctypes.byref(timeouts))

            with state_lock:
                state["serial_connected"] = True
            print(f"[serial] Connected to ESP32 on {SERIAL_PORT} at {BAUD_RATE} baud", flush=True)

            buf = ctypes.create_string_buffer(256)
            bytes_read = wintypes.DWORD(0)
            line_buf = ""

            while True:
                ok = kernel32.ReadFile(handle, buf, 256, ctypes.byref(bytes_read), None)
                if not ok:
                    break
                if bytes_read.value == 0:
                    continue
                chunk = buf.raw[: bytes_read.value].decode("utf-8", errors="ignore")
                line_buf += chunk
                while "\n" in line_buf:
                    line, line_buf = line_buf.split("\n", 1)
                    line = line.strip()
                    m = SENSOR_RE.search(line)
                    if m:
                        raw_val = int(m.group(1))
                        pct = int(m.group(2))
                        with state_lock:
                            state["sensor"] = raw_val
                            state["moisture"] = pct
                            state["sensorOK"] = 0 < raw_val < 4095
                            state["last_serial_update"] = time.time()
                    elif "PUMP ON" in line:
                        with state_lock:
                            state["pump"] = "ON"
                    elif "PUMP OFF" in line:
                        with state_lock:
                            state["pump"] = "OFF"
        finally:
            kernel32.CloseHandle(handle)
            with state_lock:
                state["serial_connected"] = False
            time.sleep(1.5)


def compute_payload():
    now = time.time()
    with state_lock:
        moisture = state["moisture"]
        sensor = state["sensor"]
        sensor_ok = state["sensorOK"]

        if state["mode"] == "AUTOMATIC":
            if state["auto_phase"] == "WATERING" and now >= state["phase_end"]:
                state["pump"] = "OFF"
                state["auto_phase"] = "RESTING"
                state["phase_end"] = now + 10.0
            elif state["auto_phase"] == "RESTING" and now >= state["phase_end"]:
                state["auto_phase"] = "IDLE"
                state["phase_end"] = 0.0

            if state["auto_phase"] == "IDLE" and sensor_ok and moisture <= 30:
                state["pump"] = "ON"
                state["auto_phase"] = "WATERING"
                state["phase_end"] = now + 5.0

        rest = 0
        if state["mode"] == "AUTOMATIC" and state["auto_phase"] == "RESTING":
            rest = max(0, int(state["phase_end"] - now + 0.999))

        if not sensor_ok:
            soil = "SENSOR ERROR"
        elif moisture <= 30:
            soil = "DRY SOIL"
        elif moisture >= 60:
            soil = "WET SOIL"
        else:
            soil = "MOIST SOIL"

        return {
            "moisture": moisture,
            "sensor": sensor,
            "sensorOK": sensor_ok,
            "soil": soil,
            "pump": state["pump"],
            "mode": state["mode"],
            "rest": rest,
        }


class GreenhouseHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        print(f"[http] {self.address_string()} - {format % args}", flush=True)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path in ("/", "/index.html"):
            with open(INDEX_PATH, "rb") as f:
                body = f.read()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif parsed.path == "/data":
            payload = json.dumps(compute_payload()).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        elif parsed.path == "/control":
            action = parse_qs(parsed.query).get("action", [""])[0]
            with state_lock:
                if action == "on":
                    state["mode"] = "MANUAL"
                    state["pump"] = "ON"
                    state["auto_phase"] = "IDLE"
                    state["phase_end"] = 0.0
                    resp = b"PUMP ON"
                    code = 200
                elif action == "off":
                    state["mode"] = "MANUAL"
                    state["pump"] = "OFF"
                    state["auto_phase"] = "IDLE"
                    state["phase_end"] = 0.0
                    resp = b"PUMP OFF"
                    code = 200
                elif action == "auto":
                    state["mode"] = "AUTOMATIC"
                    state["auto_phase"] = "IDLE"
                    state["phase_end"] = 0.0
                    resp = b"AUTOMATIC"
                    code = 200
                else:
                    resp = b"Invalid"
                    code = 400
            self.send_response(code)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(resp)))
            self.end_headers()
            self.wfile.write(resp)
        else:
            self.send_response(404)
            self.end_headers()


if __name__ == "__main__":
    t = threading.Thread(target=serial_reader_loop, daemon=True)
    t.start()
    server = ThreadingHTTPServer((HOST, PORT), GreenhouseHandler)
    print(f"Smart Greenhouse localhost server running at http://localhost:{PORT}", flush=True)
    server.serve_forever()
