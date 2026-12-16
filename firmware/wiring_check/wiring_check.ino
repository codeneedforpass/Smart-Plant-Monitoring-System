#include <Arduino.h>

const int SOIL_PIN = 34;
const int DHT_PIN  = 27;
const int RELAY_PIN = 26;

struct DhtResult {
  bool ok;
  const char* error;
  const char* type;
  float tempC;
  float humidity;
  uint8_t raw[5];
};

static uint32_t waitForLevel(int pin, int targetLevel, uint32_t timeoutUs) {
  uint32_t start = micros();
  while (digitalRead(pin) != targetLevel) {
    if ((uint32_t)(micros() - start) > timeoutUs) return 0;
  }
  return (uint32_t)(micros() - start) + 1;
}

DhtResult readDhtRaw(int pin, uint32_t startLowMs) {
  DhtResult res = {false, "unknown", "UNKNOWN", 0, 0, {0, 0, 0, 0, 0}};

  // Ensure line idles HIGH
  pinMode(pin, INPUT_PULLUP);
  delay(20);
  if (digitalRead(pin) == LOW) {
    res.error = "LINE_STUCK_LOW (check GND/DATA wiring or short)";
    return res;
  }

  // Send start signal
  pinMode(pin, OUTPUT);
  digitalWrite(pin, LOW);
  delay(startLowMs);

  noInterrupts();
  digitalWrite(pin, HIGH);
  delayMicroseconds(30);
  pinMode(pin, INPUT_PULLUP);

  // Wait for sensor response: ~80us LOW, then ~80us HIGH
  if (!waitForLevel(pin, LOW, 200)) {
    interrupts();
    res.error = "NO_RESPONSE_LOW (sensor not responding on GPIO 27)";
    return res;
  }
  if (!waitForLevel(pin, HIGH, 200)) {
    interrupts();
    res.error = "NO_RESPONSE_HIGH";
    return res;
  }
  if (!waitForLevel(pin, LOW, 200)) {
    interrupts();
    res.error = "NO_DATA_START";
    return res;
  }

  // Read 40 bits
  uint32_t highTimes[40];
  for (int i = 0; i < 40; i++) {
    if (!waitForLevel(pin, HIGH, 150)) {
      interrupts();
      res.error = "TIMEOUT_BIT_LOW";
      return res;
    }
    uint32_t tStart = micros();
    if (!waitForLevel(pin, LOW, 150)) {
      interrupts();
      res.error = "TIMEOUT_BIT_HIGH";
      return res;
    }
    highTimes[i] = (uint32_t)(micros() - tStart);
  }
  interrupts();

  for (int i = 0; i < 40; i++) {
    res.raw[i / 8] <<= 1;
    if (highTimes[i] > 45) {
      res.raw[i / 8] |= 1;
    }
  }

  uint8_t sum = (uint8_t)(res.raw[0] + res.raw[1] + res.raw[2] + res.raw[3]);
  if (sum != res.raw[4]) {
    res.error = "CHECKSUM_MISMATCH";
    return res;
  }

  // Distinguish DHT11 vs DHT22
  uint16_t h22 = ((uint16_t)res.raw[0] << 8) | res.raw[1];
  uint16_t t22 = (((uint16_t)(res.raw[2] & 0x7F)) << 8) | res.raw[3];
  bool looksLikeDht22 = (h22 <= 1000 && t22 <= 800 && (res.raw[0] <= 3));

  if (looksLikeDht22) {
    res.type = "DHT22";
    res.humidity = h22 / 10.0f;
    res.tempC = t22 / 10.0f;
    if (res.raw[2] & 0x80) res.tempC = -res.tempC;
  } else {
    res.type = "DHT11";
    res.humidity = res.raw[0] + res.raw[1] * 0.1f;
    res.tempC = res.raw[2] + (res.raw[3] & 0x7F) * 0.1f;
  }
  res.ok = true;
  res.error = "OK";
  return res;
}

void setup() {
  Serial.begin(115200);
  delay(800);

  pinMode(RELAY_PIN, OUTPUT);
  digitalWrite(RELAY_PIN, HIGH); // Default OFF for active-LOW relays

  analogReadResolution(12);
  analogSetAttenuation(ADC_11db);

  Serial.println();
  Serial.println("========================================");
  Serial.println("  ESP32-E WIRING DIAGNOSTIC CHECK");
  Serial.println("========================================");

  // 1. Check Soil Sensor on GPIO 34 + scan ADC1 pins
  long sumRaw = 0, sumMv = 0;
  int minRaw = 4095, maxRaw = 0;
  for (int i = 0; i < 16; i++) {
    int r = analogRead(SOIL_PIN);
    int mv = analogReadMilliVolts(SOIL_PIN);
    sumRaw += r;
    sumMv += mv;
    if (r < minRaw) minRaw = r;
    if (r > maxRaw) maxRaw = r;
    delay(15);
  }
  int avgRaw = sumRaw / 16;
  int avgMv = sumMv / 16;
  Serial.printf("[SOIL GPIO 34] raw=%d (min=%d, max=%d) voltage=%d mV\n", avgRaw, minRaw, maxRaw, avgMv);

  int adcPins[] = {32, 33, 34, 35, 36, 39};
  Serial.print("[ADC1 SCAN] ");
  for (int i = 0; i < 6; i++) {
    Serial.printf("GPIO%d=%d(%dmV) ", adcPins[i], analogRead(adcPins[i]), analogReadMilliVolts(adcPins[i]));
  }
  Serial.println();

  // 2. Check DHT on GPIO 27 (pull-up check + read attempts)
  pinMode(DHT_PIN, INPUT);
  delay(20);
  int idleNoPullup = digitalRead(DHT_PIN);
  pinMode(DHT_PIN, INPUT_PULLUP);
  delay(20);
  int idleWithPullup = digitalRead(DHT_PIN);
  Serial.printf("[DHT GPIO 27] idle_raw=%d idle_pullup=%d\n", idleNoPullup, idleWithPullup);

  delay(1200); // DHT needs >= 1s after power-on
  DhtResult d = readDhtRaw(DHT_PIN, 20); // 20ms start works for both DHT11 & DHT22
  if (!d.ok) {
    delay(1200);
    d = readDhtRaw(DHT_PIN, 2); // Retry with shorter pulse for DHT22
  }
  if (d.ok) {
    Serial.printf("[DHT GPIO 27] DETECTED %s | Temp=%.1f C | Humidity=%.1f %% | raw=%02X %02X %02X %02X %02X\n",
                  d.type, d.tempC, d.humidity, d.raw[0], d.raw[1], d.raw[2], d.raw[3], d.raw[4]);
  } else {
    Serial.printf("[DHT GPIO 27] FAILED: %s | raw=%02X %02X %02X %02X %02X\n",
                  d.error, d.raw[0], d.raw[1], d.raw[2], d.raw[3], d.raw[4]);
  }

  // 3. Relay toggle test on GPIO 26
  Serial.println("[RELAY GPIO 26] Setting LOW (turns ON active-LOW relay) for 1.5s...");
  digitalWrite(RELAY_PIN, LOW);
  delay(1500);
  Serial.println("[RELAY GPIO 26] Setting HIGH (turns OFF active-LOW relay)...");
  digitalWrite(RELAY_PIN, HIGH);
  delay(500);
  Serial.println("=== DIAGNOSTIC COMPLETE ===");
}

void loop() {
  delay(2500);
  int raw = analogRead(SOIL_PIN);
  int mv = analogReadMilliVolts(SOIL_PIN);
  DhtResult d = readDhtRaw(DHT_PIN, 20);
  if (d.ok) {
    Serial.printf("[LIVE] Soil(GPIO34)=%d (%dmV) | %s(GPIO27): Temp=%.1fC Hum=%.1f%%\n",
                  raw, mv, d.type, d.tempC, d.humidity);
  } else {
    Serial.printf("[LIVE] Soil(GPIO34)=%d (%dmV) | DHT(GPIO27): %s\n",
                  raw, mv, d.error);
  }
}
