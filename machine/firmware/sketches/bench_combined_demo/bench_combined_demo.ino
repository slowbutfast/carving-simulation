/*
 * bench_combined_demo.ino — Simultaneous Theta (UART stall) + Height (Z limits) + Servo sweep
 *
 * Target:  Arduino Uno R4 WiFi (arduino:renesas_uno:unor4wifi)
 * Shield:  Arduino CNC Shield v3.0 + TMC2209 @ 1/8 microstepping (no MS jumpers)
 *
 * Motion:
 *   1. Y (theta): spins at 2600 steps/s, polls Serial1 SG_RESULT every 20 ms (after 300 ms
 *                 grace window), reverses whenever SG < 180 (bench-verified).
 *   2. Z (h):     oscillates at 1600 steps/s (4.0 mm/s, Z DIR inverted so + = UP), reverses
 *                 on D11 (Z+/Z- parallel switches) with release-before-rearm + 180 mm guard.
 *   3. Servo:     holds MG90D-270 on D13 at 2240 us (S870.0, ~0 deg flat pointing inward);
 *                 press 'v' in Serial Monitor to toggle a +/-30 deg sweep (2018..2462 us).
 *
 * Serial Monitor (115200 baud, newline):
 *   t         Toggle Theta (Y) movement ON / OFF
 *   h  (or z) Toggle Height (Z) movement ON / OFF
 *   v         Toggle Servo (D13) sweep ON / OFF (holds 2240 us when OFF)
 *   s         Pause / resume ALL
 *   fy        Flip Theta (Y) direction
 *   r  (or fz) Flip Height (Z) direction
 *   + / - / <num>  Adjust SG_TRIP_THRESHOLD live (1..510)
 *   ?         Print live status summary
 */

#include <AccelStepper.h>
#include <Servo.h>
#include <TMCStepper.h>

// CNC Shield v3.0 Pinout (Uno R4 WiFi)
#define Y_STEP_PIN   3
#define Y_DIR_PIN    6
#define Z_STEP_PIN   4
#define Z_DIR_PIN    7
#define ENABLE_PIN   8    // Active LOW
#define Z_LIMIT_PIN  11   // INPUT_PULLUP (LOW = top or bottom Z switch triggered)
#define SERVO_PIN    13   // SpnDir (MG90D-270)

// TMC2209 pure-UART on Serial1 (D0 RX direct, D1 TX via 1k resistor -> PDN_UART)
#define DRIVER_ADDR  0b00
#define R_SENSE      0.11f

// Bench-verified parameters
constexpr float Y_SPEED_STEPS_S = 2500.0f;
constexpr float Z_SPEED_STEPS_S = 1600.0f; // 4.0 mm/s on T8x4 @ 1/8 (400 steps/mm)
constexpr float Z_STEPS_PER_MM  = 400.0f;
constexpr long  Z_MAX_SPAN      = 72000L;  // 180 mm safety halt
constexpr long  Z_CLEAR_EXTRA   = 200L;    // 0.5 mm clearance after switch releases
constexpr unsigned long Z_DEBOUNCE_MS = 15;
constexpr unsigned long Y_GRACE_MS    = 300;
constexpr unsigned long Y_POLL_MS     = 20;

// Servo neutral: MG90D-270 (500..2500 us = 0..270 deg)
// Bench-measured flat inward (0 deg): 2240 us (GRBL S870.0)
// Optional +/-30 deg sweep: 2018..2462 us (stays safely inside 500..2500 us)
constexpr int SERVO_MID_US  = 2240; // Bench-measured flat inward (S870.0)
constexpr int SERVO_MIN_US  = 2018; // -30 deg from 2240 us
constexpr int SERVO_MAX_US  = 2462; // +30 deg from 2240 us
constexpr int SERVO_STEP_US = 4;    // ~0.54 deg per tick
constexpr unsigned long SERVO_TICK_MS = 30;

TMC2209Stepper driverY(&Serial1, R_SENSE, DRIVER_ADDR);
AccelStepper stepperY(AccelStepper::DRIVER, Y_STEP_PIN, Y_DIR_PIN);
AccelStepper stepperZ(AccelStepper::DRIVER, Z_STEP_PIN, Z_DIR_PIN);
Servo toolServo;

// Global & Y state
bool allRunning = true;
bool yRunning = true;
bool uartHealthy = false;
bool sgPrintEnabled = true;
uint16_t sgTripThreshold = 180;
uint16_t lastSgValue = 0;
int yDir = 1;
unsigned long yStartMs = 0;
unsigned long lastSgPollMs = 0;
unsigned long lastSgPrintMs = 0;
unsigned long lastUartRetryMs = 0;

// Z state
bool zRunning = true;
bool zWaitingRelease = false;
bool zPrevRawLow = false;
int zDir = 1; // +1 = UP, -1 = DOWN (with Z DIR inverted)
long zLastBouncePos = 0;
long zReleaseStartPos = 0;
unsigned long zLowSinceMs = 0;
unsigned long zBounceCount = 0;
bool zHaveFirstBounce = false;

// Servo state (holds flat inward at 2240 us by default; 'v' toggles sweep)
bool servoSweepEnabled = false;
int servoUs = SERVO_MID_US;
int servoDir = 1;
unsigned long lastServoMs = 0;

// Serial input buffer
String inputBuf;

void setYDir(int newDir, const char* reason) {
  yDir = newDir;
  stepperY.setSpeed(Y_SPEED_STEPS_S * (float)yDir);
  yStartMs = millis();
  Serial.print("[Y/theta] ");
  Serial.print(reason);
  Serial.print(" -> dir=");
  Serial.println(yDir > 0 ? "+" : "-");
}

void setZDir(int newDir) {
  zDir = newDir;
  stepperZ.setSpeed(Z_SPEED_STEPS_S * (float)zDir);
}

void initTmcY() {
  driverY.begin();
  driverY.toff(4);
  driverY.blank_time(24);
  driverY.rms_current(600);
  driverY.microsteps(8);
  driverY.en_spreadCycle(false);
  driverY.pwm_autoscale(true);
  uartHealthy = (driverY.version() == 0x21);
}

void printDemoStatus() {
  Serial.print("STATUS | ALL="); Serial.print(allRunning ? "RUN" : "PAUSE");
  Serial.print(" | Theta(t)="); Serial.print(yRunning ? "ON" : "OFF");
  Serial.print(" | Height(h)="); Serial.print(zRunning ? "ON" : "OFF");
  Serial.print(" | Servo(v)="); Serial.print(servoSweepEnabled ? "SWEEP" : "HOLD(2240us)");
  Serial.print(" | UART="); Serial.print(uartHealthy ? "OK(0x21)" : "FAIL");
  Serial.print(" | SG="); Serial.print(lastSgValue);
  Serial.print(" | SG_THR="); Serial.println(sgTripThreshold);
}

void handleSerial() {
  while (Serial.available()) {
    char c = (char)Serial.read();
    if (c == '\r') continue;
    if (c != '\n') {
      if (inputBuf.length() < 24) inputBuf += c;
      continue;
    }
    inputBuf.trim();
    if (inputBuf.length() == 0) {
      inputBuf = "";
      continue;
    }
    String low = inputBuf;
    low.toLowerCase();

    if (low == "s") {
      allRunning = !allRunning;
      if (allRunning && yRunning) yStartMs = millis();
      printDemoStatus();
    } else if (low == "t") {
      yRunning = !yRunning;
      if (yRunning) yStartMs = millis();
      printDemoStatus();
    } else if (low == "h" || low == "z") {
      zRunning = !zRunning;
      if (zRunning) zLastBouncePos = stepperZ.currentPosition();
      printDemoStatus();
    } else if (low == "v") {
      servoSweepEnabled = !servoSweepEnabled;
      if (!servoSweepEnabled) {
        servoUs = SERVO_MID_US;
        toolServo.writeMicroseconds(servoUs);
      }
      printDemoStatus();
    } else if (low == "r" || low == "fz") {
      setZDir(-zDir);
      zWaitingRelease = (digitalRead(Z_LIMIT_PIN) == LOW);
      zReleaseStartPos = stepperZ.currentPosition();
      Serial.print("[Z/h] Manual reverse -> dir=");
      Serial.println(zDir > 0 ? "+ (UP)" : "- (DOWN)");
    } else if (low == "fy" || low == "y") {
      setYDir(-yDir, "Manual reverse");
    } else if (low == "?") {
      printDemoStatus();
    } else if (low == "q") {
      sgPrintEnabled = !sgPrintEnabled;
      Serial.println(sgPrintEnabled ? "SG print ON" : "SG print OFF");
    } else if (low == "+") {
      sgTripThreshold = min<uint16_t>(500, sgTripThreshold + 10);
      Serial.print("SG_TRIP_THRESHOLD = ");
      Serial.println(sgTripThreshold);
    } else if (low == "-") {
      sgTripThreshold = (sgTripThreshold > 10) ? (sgTripThreshold - 10) : 1;
      Serial.print("SG_TRIP_THRESHOLD = ");
      Serial.println(sgTripThreshold);
    } else {
      int v = inputBuf.toInt();
      if (v >= 1 && v <= 510) {
        sgTripThreshold = (uint16_t)v;
        Serial.print("SG_TRIP_THRESHOLD = ");
        Serial.println(sgTripThreshold);
      }
    }
    inputBuf = "";
  }
}

void updateServo(unsigned long now) {
  if (!servoSweepEnabled) return;
  if (now - lastServoMs < SERVO_TICK_MS) return;
  lastServoMs = now;

  servoUs += servoDir * SERVO_STEP_US;
  if (servoUs >= SERVO_MAX_US) {
    servoUs = SERVO_MAX_US;
    servoDir = -1;
  } else if (servoUs <= SERVO_MIN_US) {
    servoUs = SERVO_MIN_US;
    servoDir = 1;
  }
  toolServo.writeMicroseconds(servoUs);
}

void updateZLimit(unsigned long now) {
  if (!zRunning) return;

  long pos = stepperZ.currentPosition();
  long span = labs(pos - zLastBouncePos);
  if (span > Z_MAX_SPAN) {
    zRunning = false;
    Serial.print("!!! [Z/h] SAFETY HALT: moved ");
    Serial.print((float)span / Z_STEPS_PER_MM, 1);
    Serial.println(" mm without hitting a switch (type 'z' to resume).");
    return;
  }

  bool rawLow = (digitalRead(Z_LIMIT_PIN) == LOW);
  if (zWaitingRelease) {
    if (!rawLow) {
      if (zReleaseStartPos == zLastBouncePos) zReleaseStartPos = pos;
      if (labs(pos - zReleaseStartPos) >= Z_CLEAR_EXTRA) {
        zWaitingRelease = false;
        zPrevRawLow = false;
      }
    } else {
      zReleaseStartPos = zLastBouncePos;
    }
    return;
  }

  if (rawLow) {
    if (!zPrevRawLow) {
      zPrevRawLow = true;
      zLowSinceMs = now;
    } else if (now - zLowSinceMs >= Z_DEBOUNCE_MS) {
      ++zBounceCount;
      Serial.print("[Z/h] BOUNCE #");
      Serial.print(zBounceCount);
      if (zHaveFirstBounce) {
        Serial.print(" | span=");
        Serial.print((float)span / Z_STEPS_PER_MM, 2);
        Serial.print(" mm");
      } else {
        zHaveFirstBounce = true;
      }
      setZDir(-zDir);
      zLastBouncePos = pos;
      zReleaseStartPos = pos;
      zWaitingRelease = true;
      zPrevRawLow = false;
      Serial.print(" -> dir=");
      Serial.println(zDir > 0 ? "+ (UP)" : "- (DOWN)");
    }
  } else {
    zPrevRawLow = false;
  }
}

void updateYStall(unsigned long now) {
  if (!yRunning) return;
  if (!uartHealthy) {
    if (now - lastUartRetryMs >= 1000) {
      lastUartRetryMs = now;
      initTmcY();
      if (uartHealthy) {
        Serial.println("[Y/theta] UART recovered (0x21) — stall detection active!");
        yStartMs = now;
      } else if (sgPrintEnabled) {
        Serial.print("[Y/theta] UART not ready (ver=0x");
        Serial.print(driverY.version(), HEX);
        Serial.println(") — retrying...");
      }
    }
    return;
  }
  if (now - yStartMs <= Y_GRACE_MS) return;
  if (now - lastSgPollMs < Y_POLL_MS) return;
  lastSgPollMs = now;

  // Step active axes right before & after the ~1.2 ms UART read to keep motion smooth
  if (yRunning) stepperY.runSpeed();
  if (zRunning) stepperZ.runSpeed();
  uint16_t sg = driverY.SG_RESULT();
  lastSgValue = sg;
  if (yRunning) stepperY.runSpeed();
  if (zRunning) stepperZ.runSpeed();

  if (sgPrintEnabled && (now - lastSgPrintMs >= 250)) {
    lastSgPrintMs = now;
    Serial.print("SG=");
    Serial.print(sg);
    Serial.print("  thresh=");
    Serial.println(sgTripThreshold);
  }

  if (sg < sgTripThreshold) {
    Serial.print("[Y/theta] STALL SG=");
    Serial.print(sg);
    Serial.print(" (<");
    Serial.print(sgTripThreshold);
    Serial.print(") ");
    setYDir(-yDir, "Reversing");
  }
}

void setup() {
  Serial.begin(115200);
  Serial1.begin(115200);
  unsigned long t0 = millis();
  while (!Serial && (millis() - t0 < 1500)) {
    delay(10);
  }

  pinMode(ENABLE_PIN, OUTPUT);
  digitalWrite(ENABLE_PIN, LOW); // Enable drivers

  pinMode(Z_LIMIT_PIN, INPUT_PULLUP);
  delay(10);

  // Servo starts at 135 deg neutral (1500 us)
  toolServo.attach(SERVO_PIN);
  toolServo.writeMicroseconds(SERVO_MID_US);

  // Y (theta) TMC2209 pure-UART setup
  initTmcY();

  stepperY.setMaxSpeed(Y_SPEED_STEPS_S);
  stepperZ.setMaxSpeed(Z_SPEED_STEPS_S);
  // Verified on hardware: default non-inverted Z ($3=0): +1 = UP, -1 = DOWN
  stepperZ.setPinsInverted(false, false, false);

  Serial.println("============================================================");
  Serial.println("  Combined Demo: Theta (UART stall) + Height (Z lim) + Servo");
  Serial.println("  Toggle: t=Theta, h=Height, v=Servo, s=ALL, ?=status");
  Serial.println("  Flip:   fy=flip Y, r=flip Z | SG thresh: +/-/<num>");
  Serial.println("============================================================");
  if (uartHealthy) {
    Serial.print("  Y UART OK (0x21) | speed=2500 steps/s | SG thresh=");
    Serial.println(sgTripThreshold);
  } else {
    Serial.println("  WARNING: Y UART failed (version != 0x21); Y stall disabled!");
  }
  Serial.println("  Servo D13: holding flat inward at 2240 us (S870.0); press 'v' to sweep +/-30 deg");

  setYDir(1, "Start");
  setZDir(1);

  if (digitalRead(Z_LIMIT_PIN) == LOW) {
    zRunning = false;
    zWaitingRelease = true;
    Serial.println("  NOTE: Z switch (D11) ALREADY TRIGGERED at boot — Z paused.");
    Serial.println("        Type 'z' to move UP, or 'r' then 'z' to move DOWN first.");
  }
}

void loop() {
  handleSerial();
  if (!allRunning) return;

  if (yRunning) stepperY.runSpeed();
  if (zRunning) stepperZ.runSpeed();

  unsigned long now = millis();
  updateServo(now);
  updateZLimit(now);
  updateYStall(now);
}
