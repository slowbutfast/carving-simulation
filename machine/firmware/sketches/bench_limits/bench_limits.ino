/*
 * bench_limits.ino — Live limit-switch edge monitor for Uno R4 WiFi + CNC Shield v3.0
 *
 * Target:  Arduino Uno R4 WiFi (arduino:renesas_uno:unor4wifi)
 * Wiring:  Normally-open switches wired to GND with INPUT_PULLUP ($5=0):
 *            D9  (X+ / X-)  -> r switches (Switch_SS-5GL:1 & Switch_SS-5GL:2 in parallel)
 *            D10 (Y+ / Y-)  -> theta optional fallback (Orbit_Limit_Switches)
 *            D11 (Z+ / Z-)  -> h switches (Z_Home_Switch & Switch_SS-5GL:3 in parallel)
 *            D12 (SpnEn)    -> monitored only to flag accidental Uno R3 pin-swap wiring
 *
 * Prints initial state on boot, then logs every debounced TRIGGERED / RELEASED transition.
 */

#include <Arduino.h>

struct LimitPin {
  uint8_t pin;
  const char* name;
  const char* hint;
  bool lastRaw;
  bool stableTriggered; // true when pulled LOW (switch closed)
  unsigned long lastChangeMs;
};

constexpr unsigned long DEBOUNCE_MS = 20;

LimitPin switches[] = {
  {9,  "X (r)",     "D9  / X+  [Switch_SS-5GL:1 & :2]",        true, false, 0},
  {10, "Y (theta)", "D10 / Y+  [optional Orbit_Limit_Switches]", true, false, 0},
  {11, "Z (h)",     "D11 / Z+  [Z_Home_Switch & Switch_SS-5GL:3]", true, false, 0},
  {12, "SpnEn",     "D12 / SpnEn [unused on R4 — move Z switch to D11!]", true, false, 0},
};
constexpr size_t NUM_SWITCHES = sizeof(switches) / sizeof(switches[0]);

void printSummary() {
  Serial.print("  State: ");
  for (size_t i = 0; i < NUM_SWITCHES; ++i) {
    if (i > 0) Serial.print(" | ");
    Serial.print(switches[i].name);
    Serial.print('=');
    Serial.print(switches[i].stableTriggered ? "TRIGGERED" : "open");
  }
  Serial.println();
}

void setup() {
  Serial.begin(115200);
  unsigned long t0 = millis();
  while (!Serial && (millis() - t0 < 2000)) {
    delay(10);
  }

  for (size_t i = 0; i < NUM_SWITCHES; ++i) {
    pinMode(switches[i].pin, INPUT_PULLUP);
  }
  delay(10);

  Serial.println("============================================================");
  Serial.println("  Carver Limit Switch Monitor (Uno R4 WiFi, INPUT_PULLUP)");
  Serial.println("  Press any switch to test (LOW = TRIGGERED, HIGH = open)");
  Serial.println("============================================================");

  for (size_t i = 0; i < NUM_SWITCHES; ++i) {
    bool rawHigh = (digitalRead(switches[i].pin) == HIGH);
    switches[i].lastRaw = rawHigh;
    switches[i].stableTriggered = !rawHigh;
    switches[i].lastChangeMs = millis();

    Serial.print("  ");
    Serial.print(switches[i].hint);
    Serial.print(" -> ");
    Serial.println(switches[i].stableTriggered ? "TRIGGERED (check NC/short!)" : "open");
  }
  Serial.println("------------------------------------------------------------");
  Serial.println("Waiting for switch events... (send '?' for current summary)");
}

void loop() {
  unsigned long now = millis();

  if (Serial.available()) {
    char c = (char)Serial.read();
    if (c == '?') {
      printSummary();
    }
  }

  for (size_t i = 0; i < NUM_SWITCHES; ++i) {
    bool rawHigh = (digitalRead(switches[i].pin) == HIGH);
    if (rawHigh != switches[i].lastRaw) {
      switches[i].lastRaw = rawHigh;
      switches[i].lastChangeMs = now;
    }

    if ((now - switches[i].lastChangeMs) >= DEBOUNCE_MS) {
      bool triggered = !rawHigh;
      if (triggered != switches[i].stableTriggered) {
        switches[i].stableTriggered = triggered;

        Serial.print('[');
        Serial.print(now);
        Serial.print(" ms] ");
        Serial.print(triggered ? ">>> TRIGGERED: " : "    released:  ");
        Serial.print(switches[i].name);
        Serial.print("  (");
        Serial.print(switches[i].hint);
        Serial.println(')');
        printSummary();
      }
    }
  }
}
