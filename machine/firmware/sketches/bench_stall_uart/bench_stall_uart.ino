/*
 * bench_stall_uart.ino — Phase A3 pure-UART SG_RESULT stall tuner (no DIAG wire)
 *
 * Target:  Arduino Uno R4 WiFi (arduino:renesas_uno:unor4wifi)
 * Shield:  Arduino CNC Shield v3.0 — Y axis (Theta)
 * UART:    Hardware Serial1: D0 (RX) direct to PDN_UART,
 *                            D1 (TX) via 1 kOhm resistor to PDN_UART
 *          DIAG pin is NOT connected.
 *
 * Features:
 *   - Smooth acceleration ramp (4000 steps/s^2) on startup, reversal, and speed changes
 *     so high speeds (2500-2600 steps/s) never buzz or slip from rest.
 *   - Rolling-average SG_RESULT stall detection over a configurable window (default 250 ms),
 *     armed only once the motor reaches >= 85% of target cruise speed, ignoring CRCerror reads.
 *   - Continuous live UART health verification (ver=0x21) with auto-recovery.
 *
 * Serial Monitor / machine.stall_tuner (115200 baud, newline) controls:
 *   <number>   Set SG_TRIP_THRESHOLD live (e.g. "180")
 *   + / -      Nudge threshold by +10 / -10
 *   c <mA>     Set TMC2209 RMS current live (e.g. "c 400")
 *   f <speed>  Set cruise speed live in steps/s (e.g. "f 2500")
 *   w <ms>     Set rolling average window in ms (30..600, default 250)
 *   s          Toggle motor pause / resume
 */

#include <AccelStepper.h>
#include <TMCStepper.h>

// CNC Shield v3.0 Y-Axis (Theta) Pinout (No DIAG wire required)
#define Y_STEP_PIN   3
#define Y_DIR_PIN    6
#define ENABLE_PIN   8   // Active LOW

// TMC2209 UART Settings
#define DRIVER_ADDR  0b00
#define R_SENSE      0.11f

constexpr float ACCEL_STEPS_S2      = 4000.0f; // Smooth ramp: 0 -> 2600 steps/s in ~0.65 s
constexpr unsigned long POLL_MS     = 15;
constexpr uint8_t MAX_WIN_SAMPLES   = 40;      // Up to 600 ms @ 15 ms/sample
constexpr long LONG_TARGET_STEPS    = 100000000L;

// Uno R4 WiFi Hardware UART: D0 (RX) direct to PDN, D1 (TX) via 1k resistor to PDN
TMC2209Stepper driverY(&Serial1, R_SENSE, DRIVER_ADDR);
AccelStepper stepperY(AccelStepper::DRIVER, Y_STEP_PIN, Y_DIR_PIN);

float testSpeed = 2600.0f;       // Bench-verified Theta cruise speed (steps/s)
uint16_t sgTripThreshold = 140;  // Bench-verified rolling-average SG_RESULT trip threshold
uint16_t currentRmsMa = 600;
uint16_t avgWindowMs = 250;      // Rolling average duration (ms)
uint8_t windowSamples = 17;      // ~250 ms / 15 ms

int spinDir = 1;
bool running = true;
bool uartHealthy = false;
uint8_t lastUartVer = 0;

// Rolling window ring buffer
uint16_t sgRing[MAX_WIN_SAMPLES];
uint8_t sgHead = 0;
uint8_t sgCount = 0;
uint32_t sgSum = 0;

unsigned long spinStartMs = 0;
unsigned long lastSgPollMs = 0;
unsigned long lastPrintMs = 0;
String inputBuf;

void resetAvgWindow() {
  sgHead = 0;
  sgCount = 0;
  sgSum = 0;
}

void updateWindowSamples() {
  int n = (int)lroundf((float)avgWindowMs / (float)POLL_MS);
  windowSamples = (uint8_t)constrain(n, 1, (int)MAX_WIN_SAMPLES);
  resetAvgWindow();
}

void initTmcY() {
  driverY.begin();
  driverY.toff(4);
  driverY.blank_time(24);
  driverY.rms_current(currentRmsMa);
  driverY.microsteps(8);
  driverY.en_spreadCycle(false);
  driverY.pwm_autoscale(true);
  lastUartVer = driverY.version();
  uartHealthy = (!driverY.CRCerror && lastUartVer == 0x21);
}

void commandSpin(int newDirection) {
  spinDir = newDirection;
  resetAvgWindow();
  // Reset speed to 0 at current position so AccelStepper smoothly ramps in newDirection
  stepperY.setCurrentPosition(stepperY.currentPosition());
  stepperY.setMaxSpeed(testSpeed);
  stepperY.setAcceleration(ACCEL_STEPS_S2);
  stepperY.moveTo(stepperY.currentPosition() + (long)spinDir * LONG_TARGET_STEPS);
  spinStartMs = millis();
}

void reverseAndStart(int newDirection, int triggerAvgSg = -1) {
  commandSpin(newDirection);
  Serial.print(">>> STALL DETECTED (UART");
  if (triggerAvgSg >= 0) {
    Serial.print(" avgSG=");
    Serial.print(triggerAvgSg);
    Serial.print(" over ");
    Serial.print(avgWindowMs);
    Serial.print("ms");
  }
  Serial.print(")! Reversing -> ");
  Serial.println(spinDir == 1 ? "FORWARD (+)" : "REVERSE (-)");
}

void handleSerialInput() {
  while (Serial.available()) {
    char c = (char)Serial.read();
    if (c == '\r') continue;
    if (c != '\n') {
      if (inputBuf.length() < 32) inputBuf += c;
      continue;
    }
    inputBuf.trim();
    if (inputBuf.length() == 0) {
      inputBuf = "";
      continue;
    }
    if (inputBuf == "+") {
      sgTripThreshold = min<uint16_t>(500, sgTripThreshold + 10);
      Serial.print("SG_TRIP_THRESHOLD = ");
      Serial.println(sgTripThreshold);
    } else if (inputBuf == "-") {
      sgTripThreshold = (sgTripThreshold > 10) ? (sgTripThreshold - 10) : 1;
      Serial.print("SG_TRIP_THRESHOLD = ");
      Serial.println(sgTripThreshold);
    } else if (inputBuf == "s" || inputBuf == "S") {
      running = !running;
      if (running) {
        commandSpin(spinDir);
        Serial.println("RESUMED");
      } else {
        stepperY.setCurrentPosition(stepperY.currentPosition());
        resetAvgWindow();
        Serial.println("PAUSED");
      }
    } else if ((inputBuf[0] == 'c' || inputBuf[0] == 'C') && inputBuf.length() > 2) {
      int ma = inputBuf.substring(2).toInt();
      if (ma >= 150 && ma <= 1500) {
        currentRmsMa = (uint16_t)ma;
        driverY.rms_current(currentRmsMa);
        resetAvgWindow();
        Serial.print("RMS current = ");
        Serial.print(currentRmsMa);
        Serial.println(" mA");
      }
    } else if ((inputBuf[0] == 'f' || inputBuf[0] == 'F') && inputBuf.length() > 2) {
      float spd = inputBuf.substring(2).toFloat();
      if (spd >= 400.0f && spd <= 6000.0f) {
        testSpeed = spd;
        stepperY.setMaxSpeed(testSpeed);
        resetAvgWindow();
        Serial.print("Speed = ");
        Serial.print(testSpeed, 0);
        Serial.println(" steps/s");
      }
    } else if ((inputBuf[0] == 'w' || inputBuf[0] == 'W') && inputBuf.length() > 2) {
      int ms = inputBuf.substring(2).toInt();
      if (ms >= 30 && ms <= 600) {
        avgWindowMs = (uint16_t)ms;
        updateWindowSamples();
        Serial.print("Avg window = ");
        Serial.print(avgWindowMs);
        Serial.println(" ms");
      }
    } else {
      int val = inputBuf.toInt();
      if (val > 0 && val <= 510) {
        sgTripThreshold = (uint16_t)val;
        Serial.print("SG_TRIP_THRESHOLD = ");
        Serial.println(sgTripThreshold);
      }
    }
    inputBuf = "";
  }
}

void setup() {
  Serial.begin(115200);
  Serial1.begin(115200);

  pinMode(ENABLE_PIN, OUTPUT);
  digitalWrite(ENABLE_PIN, LOW);

  updateWindowSamples();
  initTmcY();

  if (uartHealthy) {
    Serial.println("UART OK (0x21) - Pure UART rolling-avg stall tuner active (ramped).");
    Serial.println("Commands: <thresh>, +, -, c <mA>, f <steps/s>, w <ms>, s (pause/resume)");
  } else {
    Serial.print("UART FAILED. Read: 0x");
    Serial.println(lastUartVer, HEX);
  }

  commandSpin(1);
}

void loop() {
  handleSerialInput();
  if (!running) return;

  // Keep extending target far ahead so continuous ramped spinning never runs out
  if (labs(stepperY.distanceToGo()) < 1000000L) {
    stepperY.moveTo(stepperY.currentPosition() + (long)spinDir * LONG_TARGET_STEPS);
  }
  stepperY.run();

  unsigned long now = millis();
  if (now - lastSgPollMs < POLL_MS) {
    return;
  }
  lastSgPollMs = now;

  // Check if motor has finished ramping up to cruise speed (>= 85% of testSpeed)
  float curSpeed = fabsf(stepperY.speed());
  bool atCruise = (curSpeed >= testSpeed * 0.85f) && ((now - spinStartMs) >= 250);

  uint16_t sg = 0;
  bool validRead = false;
  if (uartHealthy) {
    stepperY.run();
    sg = driverY.SG_RESULT();
    validRead = !driverY.CRCerror;
    stepperY.run();
  }

  uint16_t avgSg = sg;
  if (uartHealthy && validRead && atCruise) {
    if (sgCount < windowSamples) {
      sgRing[sgHead] = sg;
      sgSum += sg;
      sgHead = (uint8_t)((sgHead + 1) % windowSamples);
      ++sgCount;
    } else {
      sgSum -= sgRing[sgHead];
      sgRing[sgHead] = sg;
      sgSum += sg;
      sgHead = (uint8_t)((sgHead + 1) % windowSamples);
    }
    avgSg = (uint16_t)(sgSum / sgCount);
  } else if (!atCruise) {
    resetAvgWindow();
  }

  if (now - lastPrintMs >= 150) {
    lastPrintMs = now;
    stepperY.run();
    lastUartVer = driverY.version();
    bool nowHealthy = (!driverY.CRCerror && lastUartVer == 0x21);
    stepperY.run();
    if (nowHealthy && !uartHealthy) {
      initTmcY();
    } else {
      uartHealthy = nowHealthy;
    }

    if (validRead || !uartHealthy) {
      Serial.print("SG=");
      Serial.print(sg);
      Serial.print("  avgSG=");
      Serial.print(sgCount > 0 ? avgSg : sg);
      Serial.print("  win=");
      Serial.print(avgWindowMs);
      Serial.print("  thresh=");
      Serial.print(sgTripThreshold);
      Serial.print("  rms_mA=");
      Serial.print(currentRmsMa);
      Serial.print("  spd=");
      Serial.print(testSpeed, 0);
      Serial.print("  ver=0x");
      if (lastUartVer < 0x10) Serial.print('0');
      Serial.println(lastUartVer, HEX);
    }
  }

  // Trigger only once the full rolling average window is populated AND below threshold
  if (uartHealthy && validRead && atCruise && sgCount >= windowSamples) {
    if (avgSg < sgTripThreshold) {
      reverseAndStart(-spinDir, (int)avgSg);
    }
  }
}
