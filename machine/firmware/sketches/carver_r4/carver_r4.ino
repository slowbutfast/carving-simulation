/*
 * carver_r4.ino — Production GRBL-1.1-compatible firmware for Arduino Uno R4 WiFi
 *
 * Target:  Arduino Uno R4 WiFi (arduino:renesas_uno:unor4wifi, Renesas RA4M1 48 MHz)
 * Shield:  Arduino CNC Shield v3.0 + 3x TMC2209 @ 1/8 microstepping (no jumpers)
 * Servo:   MG90D-270 on Pin 13 (SpnDir), controlled by M3 S<0..1000> (500..2500 us)
 * Homing:  3-cycle isolated $H: Z (D11 switch) -> X (D9 switch) -> Y (Serial1 pure-UART
 *          SG_RESULT stall homing, NO DIAG wire, NO external USB-to-serial adapter)
 *
 * Host tools:
 *   python -m machine.grbl_settings [--bench] --apply --port <uno>
 *   python -m machine.calibrate [--bench] --port <uno>
 *   python -m machine.sender --port <uno> demo.nc
 */

#include "config.h"
#include "settings.h"
#include "tmc_uart.h"
#include "servo_ctrl.h"
#include "motion.h"
#include "homing.h"
#include "gcode_parser.h"

SettingsStore settings;
TmcUartController tmc;
ServoController servo;
MotionEngine motion;
HomingController homing;
GcodeParser parser;

char rxBuf[SERIAL_LINE_MAX];
size_t rxLen = 0;

void performSoftReset() {
  motion.abortAndReset();
  servo.off();
  parser.resetModalState();
  rxLen = 0;
  Serial.println(CARVER_GRBL_BANNER);
}

void setup() {
  Serial.begin(115200);
  // Brief wait for native USB CDC on Uno R4 WiFi without blocking forever headless
  unsigned long t0 = millis();
  while (!Serial && (millis() - t0 < 1500)) {
    delay(10);
  }

  settings.begin();
  servo.begin();
  tmc.begin(settings.data.runRmsMa);
  motion.begin(&settings, &servo);
  parser.begin(&settings, &motion, &homing, &tmc, &servo);

  Serial.println(CARVER_GRBL_BANNER);
}

void loop() {
  motion.serviceDeferred();

  if (motion.isHardLimitTripped()) {
    parser.onHardLimitDetected(Serial);
    motion.abortAndReset();
  }

  while (Serial.available() > 0) {
    int raw = Serial.read();
    if (raw < 0) break;
    char c = (char)raw;

    // GRBL realtime single-byte commands (handled immediately out-of-band)
    if (c == 0x18) { // Ctrl-X soft reset
      performSoftReset();
      continue;
    }
    if (c == '?') {
      parser.printStatusReport(Serial);
      continue;
    }
    if (c == '!') {
      motion.setFeedHold(true);
      continue;
    }
    if (c == '~') {
      motion.setFeedHold(false);
      continue;
    }

    if (c == '\r') continue;
    if (c == '\n') {
      rxBuf[rxLen] = '\0';
      rxLen = 0;
      parser.processLine(rxBuf, Serial);
    } else if (rxLen + 1 < sizeof(rxBuf)) {
      rxBuf[rxLen++] = c;
    }
  }
}
