#pragma once
/*
 * tmc_uart.h — Pure-UART Serial1 TMC2209 driver wrapper for Theta (Y)
 *
 * Uses Uno R4 WiFi hardware Serial1 (D0 RX direct, D1 TX via 1k resistor to PDN_UART).
 * DIAG wire is NOT required: stall homing polls SG_RESULT() while X and Z are stationary.
 */

#include <Arduino.h>
#include <TMCStepper.h>
#include "config.h"

class TmcUartController {
public:
  TmcUartController() : driver(&Serial1, TMC_R_SENSE, TMC_Y_ADDR) {}

  void begin(uint16_t runRmsMa) {
    Serial1.begin(115200);
    driver.begin();
    driver.toff(4);
    driver.blank_time(24);
    driver.rms_current(runRmsMa);
    driver.microsteps(TMC_MICROSTEPS);
    driver.en_spreadCycle(false); // StealthChop required for StallGuard4
    driver.pwm_autoscale(true);
    driver.TPWMTHRS(0);
    healthy = (driver.version() == TMC_EXPECTED_VERSION);
  }

  bool checkHealth() {
    uint8_t ver = driver.version();
    healthy = (ver == TMC_EXPECTED_VERSION);
    return healthy;
  }

  uint8_t readVersion() {
    return driver.version();
  }

  void setCurrentMa(uint16_t rmsMa) {
    if (healthy) {
      driver.rms_current(rmsMa);
    }
  }

  void prepareForHoming(uint16_t homingRmsMa) {
    driver.en_spreadCycle(false);
    driver.TPWMTHRS(0);
    driver.rms_current(homingRmsMa);
  }

  void restoreRunCurrent(uint16_t runRmsMa) {
    driver.rms_current(runRmsMa);
  }

  uint16_t readSgResult(bool* validOut = nullptr) {
    uint16_t val = driver.SG_RESULT();
    bool ok = !driver.CRCerror;
    if (validOut != nullptr) *validOut = ok;
    if (ok) lastSg = val;
    return val;
  }

  bool isHealthy() const { return healthy; }
  uint16_t getLastSg() const { return lastSg; }

private:
  TMC2209Stepper driver;
  bool healthy = false;
  uint16_t lastSg = 0;
};
