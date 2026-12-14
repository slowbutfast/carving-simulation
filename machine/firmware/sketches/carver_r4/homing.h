#pragma once
/*
 * homing.h — 3-cycle isolated homing ($H) for carver_r4
 *
 * Cycle 0: Z (h)     -> D11 switch (Z_Home_Switch top), lifts cutter clear first
 * Cycle 1: X (r)     -> D9 switch  (outer rail stop)
 * Cycle 2: Y (theta) -> Pure-UART Serial1 SG_RESULT stall homing (alone, X/Z idle!)
 *                       or D10 switch fallback when $144=1
 */

#include <Arduino.h>
#include "config.h"
#include "settings.h"
#include "motion.h"
#include "tmc_uart.h"

class HomingController {
public:
  bool runAll(SettingsStore& settings, MotionEngine& motion, TmcUartController& tmc) {
    motion.waitUntilIdle();
    motion.setHomingActive(true);

    bool ok = homeSwitchAxis(AXIS_Z, settings, motion) &&
              homeSwitchAxis(AXIS_X, settings, motion) &&
              homeThetaAxis(settings, motion, tmc);

    motion.setHomingActive(false);
    if (ok) {
      motion.zeroPosition();
    }
    return ok;
  }

private:
  int8_t homingDirection(uint8_t axis, const CarverSettings& s) {
    // GRBL $23: bit=0 homes toward +max, bit=1 homes toward -min
    bool toMin = ((s.homingDirMask >> axis) & 0x01) != 0;
    return toMin ? -1 : 1;
  }

  bool checkSerialReset() {
    while (Serial.available()) {
      if (Serial.peek() == 0x18) return true;
      break;
    }
    return false;
  }

  bool stepAxisByCount(
    uint8_t axis,
    int8_t dir,
    int32_t steps,
    float rateUnitsPerMin,
    const CarverSettings& s,
    MotionEngine& motion
  ) {
    float stepsPerSec = (rateUnitsPerMin / 60.0f) * s.stepsPerUnit[axis];
    if (stepsPerSec < 50.0f) stepsPerSec = 50.0f;
    if (stepsPerSec > 8000.0f) stepsPerSec = 8000.0f;
    uint32_t delayUs = (uint32_t)(1000000.0f / stepsPerSec);

    for (int32_t i = 0; i < steps; ++i) {
      if (checkSerialReset()) return false;
      motion.stepSingleImmediate(axis, dir);
      delayMicroseconds(delayUs);
    }
    return true;
  }

  bool seekSwitch(
    uint8_t axis,
    int8_t dir,
    float rateUnitsPerMin,
    int32_t maxSteps,
    const CarverSettings& s,
    MotionEngine& motion
  ) {
    float stepsPerSec = (rateUnitsPerMin / 60.0f) * s.stepsPerUnit[axis];
    if (stepsPerSec < 50.0f) stepsPerSec = 50.0f;
    if (stepsPerSec > 8000.0f) stepsPerSec = 8000.0f;
    uint32_t delayUs = (uint32_t)(1000000.0f / stepsPerSec);

    for (int32_t i = 0; i < maxSteps; ++i) {
      if (checkSerialReset()) return false;
      if (motion.isLimitTriggered(axis)) {
        delay(s.homingDebounceMs > 25 ? 25 : s.homingDebounceMs);
        if (motion.isLimitTriggered(axis)) return true;
      }
      motion.stepSingleImmediate(axis, dir);
      delayMicroseconds(delayUs);
    }
    return false;
  }

  bool homeSwitchAxis(uint8_t axis, SettingsStore& settings, MotionEngine& motion) {
    const CarverSettings& s = settings.data;
    int8_t dir = homingDirection(axis, s);
    int32_t maxSeek = (int32_t)lroundf((s.maxTravel[axis] + 20.0f) * s.stepsPerUnit[axis]);
    int32_t pullOff = (int32_t)lroundf(s.homingPullOff * s.stepsPerUnit[axis]);

    // 1. Fast seek
    if (!seekSwitch(axis, dir, s.homingSeek, maxSeek, s, motion)) return false;
    // 2. Pull off to release switch
    if (!stepAxisByCount(axis, -dir, pullOff * 2, s.homingSeek, s, motion)) return false;
    delay(s.homingDebounceMs);
    // 3. Slow precision touch-off
    if (!seekSwitch(axis, dir, s.homingFeed, pullOff * 4 + 200, s, motion)) return false;
    // 4. Final pull-off
    if (!stepAxisByCount(axis, -dir, pullOff, s.homingFeed, s, motion)) return false;
    return true;
  }

  bool homeThetaAxis(SettingsStore& settings, MotionEngine& motion, TmcUartController& tmc) {
    const CarverSettings& s = settings.data;
    if (s.thetaHomingMode == 1) {
      // Physical switch fallback on D10
      return homeSwitchAxis(AXIS_Y, settings, motion);
    }

    // Pure-UART Serial1 SG_RESULT stall homing (X and Z are stationary!)
    if (!tmc.checkHealth()) {
      return false; // Refuse to move Y if UART link is broken
    }

    int8_t dir = homingDirection(AXIS_Y, s);
    int32_t maxSeek = (int32_t)lroundf((s.maxTravel[AXIS_Y] + 20.0f) * s.stepsPerUnit[AXIS_Y]);
    int32_t pullOff = (int32_t)lroundf(s.homingPullOff * s.stepsPerUnit[AXIS_Y]);

    // Dedicated bench-tuned Theta StallGuard4 step rate ($145, default 2600 steps/s)
    float stepsPerSec = constrain(s.thetaStallSpeed, 200.0f, 8000.0f);
    uint32_t stepIntervalUs = (uint32_t)(1000000.0f / stepsPerSec);

    tmc.prepareForHoming(s.homingRmsMa);
    delay(10);

    unsigned long startMs = millis();
    unsigned long lastPollMs = startMs;
    bool stalled = false;
    uint8_t streak = 0;

    for (int32_t i = 0; i < maxSeek; ++i) {
      if (checkSerialReset()) {
        tmc.restoreRunCurrent(s.runRmsMa);
        return false;
      }
      motion.stepSingleImmediate(AXIS_Y, dir);
      delayMicroseconds(stepIntervalUs);

      unsigned long now = millis();
      if (now - startMs > s.stallGraceMs && now - lastPollMs >= 15) {
        lastPollMs = now;
        bool valid = false;
        uint16_t sg = tmc.readSgResult(&valid);
        if (valid) {
          if (sg < s.sgTripThreshold) {
            if (++streak >= 2) {
              stalled = true;
              break;
            }
          } else {
            streak = 0;
          }
        }
      }
    }

    if (!stalled) {
      tmc.restoreRunCurrent(s.runRmsMa);
      return false; // Safety timeout -> ALARM:9
    }

    // Pull off away from the stop block, then restore full carving current
    bool pulled = stepAxisByCount(AXIS_Y, -dir, pullOff, s.homingSeek, s, motion);
    tmc.restoreRunCurrent(s.runRmsMa);
    return pulled;
  }
};
