/*
 * bench_z_oscillate.ino — Safe Z-axis (h) endstop-to-endstop oscillation test
 *
 * Target:  Arduino Uno R4 WiFi (arduino:renesas_uno:unor4wifi)
 * Shield:  Arduino CNC Shield v3.0 — Z axis (TMC2209 @ 1/8 = 400 steps/mm on T8x4)
 * Wiring:  Z_STEP=D4, Z_DIR=D7, ENABLE=D8 (active LOW)
 *          Z_LIMIT=D11 (INPUT_PULLUP; top Z_Home_Switch + bottom Switch_SS-5GL:3 in parallel)
 *
 * Behavior:
 *   - Moves Z at a gentle speed until D11 pulls LOW (debounced).
 *   - Immediately stops, prints measured microsteps & mm since last bounce, reverses,
 *     and waits for D11 to release HIGH (+ clear margin) before re-arming.
 *   - Safety halt if travel exceeds MAX_SPAN_STEPS (180 mm) without hitting a switch.
 *
 * Serial Monitor (115200 baud, newline):
 *   s   Pause / resume
 *   r   Reverse direction manually
 *   +   Speed +400 steps/s (+1 mm/s)
 *   -   Speed -400 steps/s (-1 mm/s)
 */

#include <AccelStepper.h>

#define Z_STEP_PIN   4
#define Z_DIR_PIN    7
#define ENABLE_PIN   8    // Active LOW
#define Z_LIMIT_PIN  11   // INPUT_PULLUP (LOW = switch triggered)

constexpr float STEPS_PER_MM   = 400.0f;  // T8x4 leadscrew @ 1/8 microsteps (200 * 8 / 4)
constexpr long  MAX_SPAN_STEPS = 72000L;  // 180 mm safety limit
constexpr long  CLEAR_EXTRA    = 200L;    // 0.5 mm extra clearance after switch releases
constexpr unsigned long DEBOUNCE_MS = 15;

AccelStepper stepperZ(AccelStepper::DRIVER, Z_STEP_PIN, Z_DIR_PIN);

float speedStepsPerSec = 1200.0f; // Gentle 3.0 mm/s starting speed
int dir = 1;                      // +1 or -1
bool running = true;
bool safetyHalted = false;
bool waitingForRelease = false;

long lastBouncePos = 0;
bool haveFirstBounce = false;
long releaseStartPos = 0;
unsigned long lowSinceMs = 0;
bool prevRawLow = false;
unsigned long bounceCount = 0;

void applySpeed() {
  stepperZ.setMaxSpeed(speedStepsPerSec);
  stepperZ.setSpeed(speedStepsPerSec * (float)dir);
}

void printStatus(const char* prefix) {
  Serial.print(prefix);
  Serial.print(" | dir=");
  Serial.print(dir > 0 ? "+" : "-");
  Serial.print(" | speed=");
  Serial.print(speedStepsPerSec, 0);
  Serial.print(" steps/s (");
  Serial.print(speedStepsPerSec / STEPS_PER_MM, 2);
  Serial.print(" mm/s) | D11=");
  Serial.println(digitalRead(Z_LIMIT_PIN) == LOW ? "TRIGGERED" : "open");
}

void handleSerial() {
  while (Serial.available()) {
    char c = (char)Serial.read();
    if (c == '\r' || c == '\n') continue;
    if (c == 's' || c == 'S') {
      if (safetyHalted) {
        safetyHalted = false;
        lastBouncePos = stepperZ.currentPosition();
      }
      running = !running;
      printStatus(running ? "RESUMED" : "PAUSED");
    } else if (c == 'r' || c == 'R') {
      dir = -dir;
      waitingForRelease = (digitalRead(Z_LIMIT_PIN) == LOW);
      releaseStartPos = stepperZ.currentPosition();
      applySpeed();
      printStatus("REVERSED");
    } else if (c == '+') {
      speedStepsPerSec = min(6000.0f, speedStepsPerSec + 400.0f);
      applySpeed();
      printStatus("FASTER");
    } else if (c == '-') {
      speedStepsPerSec = max(400.0f, speedStepsPerSec - 400.0f);
      applySpeed();
      printStatus("SLOWER");
    }
  }
}

void setup() {
  Serial.begin(115200);
  unsigned long t0 = millis();
  while (!Serial && (millis() - t0 < 2000)) {
    delay(10);
  }

  pinMode(ENABLE_PIN, OUTPUT);
  digitalWrite(ENABLE_PIN, LOW); // Enable drivers

  pinMode(Z_LIMIT_PIN, INPUT_PULLUP);
  delay(10);

  lastBouncePos = 0;
  stepperZ.setCurrentPosition(0);
  // Verified on hardware: default non-inverted Z ($3=0): +1 = UP, -1 = DOWN
  stepperZ.setPinsInverted(false, false, false);
  applySpeed();

  Serial.println("============================================================");
  Serial.println("  Z-Axis (h) Limit-to-Limit Oscillation Test (Uno R4 WiFi)");
  Serial.println("  Commands: s=pause/resume, r=reverse, +/-=speed (1 mm/s)");
  Serial.println("============================================================");

  if (digitalRead(Z_LIMIT_PIN) == LOW) {
    // Booted already pressing a switch: start paused so operator confirms safe direction!
    running = false;
    waitingForRelease = true;
    Serial.println("NOTE: Z limit (D11) is ALREADY TRIGGERED at boot.");
    Serial.println("      Press 's' to move away, or 'r' then 's' to flip direction first.");
  } else {
    printStatus("STARTING");
  }
}

void loop() {
  handleSerial();
  if (!running || safetyHalted) {
    return;
  }

  stepperZ.runSpeed();

  long pos = stepperZ.currentPosition();
  long spanSteps = labs(pos - lastBouncePos);

  // Safety stop if switch wire broke or mechanical travel exceeded 180 mm
  if (spanSteps > MAX_SPAN_STEPS) {
    safetyHalted = true;
    running = false;
    Serial.print("!!! SAFETY HALT: moved ");
    Serial.print((float)spanSteps / STEPS_PER_MM, 2);
    Serial.println(" mm without hitting a Z switch! Check wiring. ('s' to clear)");
    return;
  }

  bool rawLow = (digitalRead(Z_LIMIT_PIN) == LOW);
  unsigned long now = millis();

  if (waitingForRelease) {
    // Wait until the switch opens (HIGH) AND carriage has moved CLEAR_EXTRA steps off it
    if (!rawLow) {
      if (releaseStartPos == lastBouncePos) {
        releaseStartPos = pos;
      }
      if (labs(pos - releaseStartPos) >= CLEAR_EXTRA) {
        waitingForRelease = false;
        prevRawLow = false;
      }
    } else {
      releaseStartPos = lastBouncePos;
    }
    return;
  }

  // Armed: debounce LOW trigger
  if (rawLow) {
    if (!prevRawLow) {
      prevRawLow = true;
      lowSinceMs = now;
    } else if ((now - lowSinceMs) >= DEBOUNCE_MS) {
      ++bounceCount;
      Serial.print(">>> BOUNCE #");
      Serial.print(bounceCount);
      if (haveFirstBounce) {
        Serial.print(" | span = ");
        Serial.print(spanSteps);
        Serial.print(" steps (");
        Serial.print((float)spanSteps / STEPS_PER_MM, 2);
        Serial.print(" mm)");
      } else {
        Serial.print(" | first endstop reached (span starts now)");
        haveFirstBounce = true;
      }

      dir = -dir;
      lastBouncePos = pos;
      releaseStartPos = pos;
      waitingForRelease = true;
      prevRawLow = false;
      applySpeed();

      Serial.print(" -> reversing to dir=");
      Serial.println(dir > 0 ? "+" : "-");
    }
  } else {
    prevRawLow = false;
  }
}
