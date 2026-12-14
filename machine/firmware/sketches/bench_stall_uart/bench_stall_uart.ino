/*
 * bench_stall_uart.ino — Phase A3 pure-UART SG_RESULT stall tuner (no DIAG wire)
 *
 * Target:  Arduino Uno R4 WiFi (arduino:renesas_uno:unor4wifi)
 * Shield:  Arduino CNC Shield v3.0 — Y axis (Theta)
 * UART:    Hardware Serial1: D0 (RX) direct to PDN_UART,
 *                            D1 (TX) via 1 kOhm resistor to PDN_UART
 *          DIAG pin is NOT connected.
 *
 * Serial Monitor (115200 baud, newline) interactive controls:
 *   <number>   Set SG_TRIP_THRESHOLD live (e.g. "95")
 *   + / -      Nudge threshold by +10 / -10
 *   c <mA>     Set TMC2209 RMS current live (e.g. "c 400")
 *   f <speed>  Set stepping speed live in steps/s (e.g. "f 2080")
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

// Uno R4 WiFi Hardware UART: D0 (RX) direct to PDN, D1 (TX) via 1k resistor to PDN
TMC2209Stepper driverY(&Serial1, R_SENSE, DRIVER_ADDR);
AccelStepper stepperY(AccelStepper::DRIVER, Y_STEP_PIN, Y_DIR_PIN);

float testSpeed = 2600.0f; // Bench-verified Theta stall homing speed (steps/s)
uint16_t sgTripThreshold = 180; // Bench-verified SG_RESULT trip threshold @ 2600 steps/s
uint16_t currentRmsMa = 600;
int spinDir = 1;
bool running = true;
bool uartHealthy = false;
uint8_t lastUartVer = 0;

unsigned long spinStartMs = 0;
unsigned long lastSgPollMs = 0;
unsigned long lastPrintMs = 0;
String inputBuf;

void initTmcY() {
  driverY.begin();
  driverY.toff(4);
  driverY.blank_time(24);
  driverY.rms_current(currentRmsMa);
  driverY.microsteps(8);
  driverY.en_spreadCycle(false);
  driverY.pwm_autoscale(true);
  lastUartVer = driverY.version();
  uartHealthy = (lastUartVer == 0x21);
}

void reverseAndStart(int newDirection) {
  spinDir = newDirection;
  stepperY.setMaxSpeed(testSpeed);
  stepperY.setSpeed(testSpeed * spinDir);
  spinStartMs = millis(); // Reset 300ms startup/reversal grace window
  Serial.print(">>> STALL DETECTED (UART)! Reversing -> ");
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
      sgTripThreshold = (sgTripThreshold > 10) ? (sgTripThreshold - 10) : 0;
      Serial.print("SG_TRIP_THRESHOLD = ");
      Serial.println(sgTripThreshold);
    } else if (inputBuf == "s" || inputBuf == "S") {
      running = !running;
      Serial.println(running ? "RESUMED" : "PAUSED");
      if (running) spinStartMs = millis();
    } else if ((inputBuf[0] == 'c' || inputBuf[0] == 'C') && inputBuf.length() > 2) {
      int ma = inputBuf.substring(2).toInt();
      if (ma >= 150 && ma <= 1500) {
        currentRmsMa = (uint16_t)ma;
        driverY.rms_current(currentRmsMa);
        Serial.print("RMS current = ");
        Serial.print(currentRmsMa);
        Serial.println(" mA");
      }
    } else if ((inputBuf[0] == 'f' || inputBuf[0] == 'F') && inputBuf.length() > 2) {
      float spd = inputBuf.substring(2).toFloat();
      if (spd >= 400.0f && spd <= 6000.0f) {
        testSpeed = spd;
        stepperY.setMaxSpeed(testSpeed);
        stepperY.setSpeed(testSpeed * spinDir);
        spinStartMs = millis();
        Serial.print("Speed = ");
        Serial.print(testSpeed, 0);
        Serial.println(" steps/s");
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

  initTmcY();

  if (uartHealthy) {
    Serial.println("UART OK (0x21) - Pure UART stall-reverse active (no DIAG wire).");
    Serial.println("Commands: <thresh>, +, -, c <mA>, f <steps/s>, s (pause/resume)");
  } else {
    Serial.print("UART FAILED. Read: 0x");
    Serial.println(lastUartVer, HEX);
  }

  stepperY.setMaxSpeed(testSpeed);
  reverseAndStart(1);
}

void loop() {
  handleSerialInput();
  if (!running) return;

  stepperY.runSpeed();
  unsigned long now = millis();

  // Ignore startup/reversal dip for first 300ms
  if (now - spinStartMs <= 300) {
    return;
  }

  // Poll SG_RESULT every 15ms (~66 checks/sec)
  if (now - lastSgPollMs >= 15) {
    lastSgPollMs = now;
    uint16_t sg = uartHealthy ? driverY.SG_RESULT() : 0;

    if (now - lastPrintMs >= 150) {
      lastPrintMs = now;
      lastUartVer = driverY.version();
      bool nowHealthy = (lastUartVer == 0x21);
      if (nowHealthy && !uartHealthy) {
        initTmcY(); // Re-apply TMC2209 settings when UART link recovers
      } else {
        uartHealthy = nowHealthy;
      }
      Serial.print("SG=");
      Serial.print(sg);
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

    if (uartHealthy && sg < sgTripThreshold) {
      reverseAndStart(-spinDir);
    }
  }
}
