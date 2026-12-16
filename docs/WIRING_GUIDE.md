# Hardware Wiring & Troubleshooting Guide

## 1. ESP32-WROOM-32E (Active Setup)

### Complete Wiring Table

| Wire # | From (Component & Pin) | To (Destination & Pin) | Notes |
| :-: | :--- | :--- | :--- |
| **1** | `ESP32-E` → **`3V3`** | `Breadboard` → **`+` (Red rail)** | **3.3V sensors only** |
| **2** | `ESP32-E` → **`GND`** | `Breadboard` → **`–` (Blue rail)** | Shared common ground |
| **3** | `Capacitive Soil Sensor` → **`VCC`** | `Breadboard` → **`+` (3.3V rail)** | Never connect to 5V |
| **4** | `Capacitive Soil Sensor` → **`GND`** | `Breadboard` → **`–` (GND rail)** | — |
| **5** | `Capacitive Soil Sensor` → **`AOUT`** | `ESP32-E` → **`GPIO 34`** | ADC1 (Wi-Fi safe); labeled `34`/`IO34`/`D34` |
| **6** | `DHT22` → **`VCC`** *(`+` or Leg 1)* | `Breadboard` → **`+` (3.3V rail)** | — |
| **7** | `DHT22` → **`GND`** *(`–` or Leg 4)* | `Breadboard` → **`–` (GND rail)** | Leave bare Leg 3 empty |
| **8** | `DHT22` → **`DATA`** *(`OUT`/`S` or Leg 2)* | `ESP32-E` → **`GPIO 27`** | Labeled `27`/`IO27`/`D27` |
| **9** | `Relay (Control)` → **`DC+` / `VCC`** | `ESP32-E` → **`5V` / `VIN`** | Direct to ESP32 (**not** 3.3V rail) |
| **10** | `Relay (Control)` → **`DC–` / `GND`** | `Breadboard` → **`–` (GND rail)** | Or directly to ESP32 `GND` next to `5V/VIN` |
| **11** | `Relay (Control)` → **`IN`** | `ESP32-E` → **`GPIO 26`** | Labeled `26`/`IO26`/`D26` |
| **12** | `External Pump Supply` → **`+` (Red)** | `Relay (Screw)` → **`COM`** | Separate power bank/supply |
| **13** | `Relay (Screw)` → **`NO`** | `Submersible Pump` → **`+` (Red)** | Leave `NC` empty |
| **14** | `Submersible Pump` → **`–` (Black)** | `External Pump Supply` → **`–` (Black)** | Wrap twisted joint with electrical tape |
| **Diode** | `Flyback Diode` → **Silver/White Stripe** | **`Pump + (Red)` / `Relay NO`** | **Check stripe direction** |
| **Diode** | `Flyback Diode` → **Plain Black End** | **`Pump – (Black)` / `Ext Supply –`** | Placed across pump wires |

### Red 1-Channel High/Low Trigger Relay Checklist
1. **Use Male Pin Ends in Screw Terminals:** Do not clamp Female Dupont plastic housings under the blue `DC+ / DC– / IN` screw terminals — use bare **Male** jumper pins tightened securely under the screws.
2. **Bridge the `H / L` Trigger Header:** If the plastic jumper cap is missing, use a **Female-to-Female** jumper wire to connect **`H` → Middle pin** (High-level trigger works cleanly with ESP32 3.3V logic).
3. **Insulate Exposed Pump Ground Twist:** Tape the twisted `USB White (–)` + `Pump Black (–)` wire joint cleanly away from the `NO` screw terminal so it cannot short-circuit the power bank.

### Verified Hardware Diagnostic Output (`COM4`, 115200 baud)
- **Chip:** `ESP32-D0WD-V3 (revision v3.1)`, MAC `30:76:f5:a5:d1:98`
- **Soil Moisture (`GPIO 34`):** Detected (`raw=2555`, `2173 mV` in dry air)
- **DHT22 (`GPIO 27`):** Detected (`Temp=32.2 °C`, `Humidity=76.5 %`, checksum valid)

---

## 2. Raspberry Pi 3 Model B v1.2 (Reference Pinout)

*Note: Raspberry Pi 3B has no built-in ADC, so reading `0–100%` from a capacitive soil sensor requires an external **ADS1115 (I2C)** or **MCP3008 (SPI)** ADC (or bridging the ESP32 over USB).*

Hold the Pi 3B with the **40-pin header along the TOP edge** and **USB/Ethernet on the RIGHT** (Pin 1 = bottom-left, square solder pad on the back):

| Component | Pin | Pi 3B Physical Pin | Position (Count From Left) |
| :--- | :--- | :--- | :--- |
| **Breadboard 3.3V Rail** | `+` | **Pin 1 (`3.3V`)** | 1st from left, BOTTOM row |
| **Breadboard GND Rail** | `–` | **Pin 6 (`GND`)** | 3rd from left, TOP row |
| **DHT11 / DHT22** | `DATA` | **Pin 7 (`GPIO 4`)** | 4th from left, BOTTOM row |
| **Relay Module** | `VCC` | **Pin 2 (`5V`)** | 1st from left, TOP row |
| **Relay Module** | `IN` | **Pin 11 (`GPIO 17`)** | 6th from left, BOTTOM row |
| **ADS1115 ADC** *(if added)* | `SDA` / `SCL` | **Pin 3 (`GPIO 2`)** / **Pin 5 (`GPIO 3`)** | 2nd & 3rd from left, BOTTOM row |
