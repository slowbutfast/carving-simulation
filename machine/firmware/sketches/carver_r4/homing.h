#pragma once
/*
 * homing.h — 3-cycle isolated homing ($H) for carver_r4
 *
 * Cycle 0: Z (h)     -> D11 switch (Z_Home_Switch top), lifts cutter clear first
 * Cycle 1: X (r)     -> D9 switch  (outer rail stop)
 * Cycle 2: Y (theta) -> $144=0: Pure-UART Serial1 SG_RESULT rolling-average stall homing
 *                       (alone, X/Z idle, smoothly ramped to $145 = 2600 steps/s),
 *                       $144=1: D10 switch fallback,
 *                       $144=2: manual Theta home (skips Y motion and zeroes Y at current pos).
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

  float axisMaxSeekStepsPerSec(uint8_t axis) const {
    // Keep Z (400 steps/mm) gentle during homing so leadscrew never stalls or overshoots
    return (axis == AXIS_Z) ? 2400.0f : 3000.0f;
  }

  bool stepAxisByCount(
    uint8_t axis,
    int8_t dir,
    int32_t steps,
    float rateUnitsPerMin,
    const CarverSettings& s,
    MotionEngine& motion
  ) {
    float targetRate = (rateUnitsPerMin / 60.0f) * s.stepsPerUnit[axis];
    targetRate = constrain(targetRate, 100.0f, axisMaxSeekStepsPerSec(axis));
    float curRate = min(targetRate, 400.0f);
    constexpr float accel = 3000.0f;

    for (int32_t i = 0; i < steps; ++i) {
      if (checkSerialReset()) return false;
      motion.stepSingleImmediate(axis, dir);
      uint32_t delayUs = (uint32_t)(1000000.0f / curRate);
      delayMicroseconds(delayUs);
      if (curRate < targetRate) {
        curRate += accel * ((float)delayUs * 1e-6f);
        if (curRate > targetRate) curRate = targetRate;
      }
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
    float targetRate = (rateUnitsPerMin / 60.0f) * s.stepsPerUnit[axis];
    targetRate = constrain(targetRate, 100.0f, axisMaxSeekStepsPerSec(axis));
    float curRate = min(targetRate, 400.0f);
    constexpr float accel = 3000.0f;

    for (int32_t i = 0; i < maxSteps; ++i) {
      if (checkSerialReset()) return false;
      if (motion.isLimitTriggered(axis)) {
        delay(s.homingDebounceMs > 25 ? 25 : s.homingDebounceMs);
        if (motion.isLimitTriggered(axis)) return true;
      }
      motion.stepSingleImmediate(axis, dir);
      uint32_t delayUs = (uint32_t)(1000000.0f / curRate);
      delayMicroseconds(delayUs);
      if (curRate < targetRate) {
        curRate += accel * ((float)delayUs * 1e-6f);
        if (curRate > targetRate) curRate = targetRate;
      }
    }
    return false;
  }

  bool homeSwitchAxis(uint8_t axis, SettingsStore& settings, MotionEngine& motion) {
    const CarverSettings& s = settings.data;
    int8_t dir = homingDirection(axis, s);
    int32_t maxSeek = (int32_t)lroundf((s.maxTravel[axis] + 20.0f) * s.stepsPerUnit[axis]);
    int32_t pullOff = (int32_t)lroundf(s.homingPullOff * s.stepsPerUnit[axis]);

    // 1. Fast ramped seek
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
    if (s.thetaHomingMode == 2) {
      // Manual Theta home: operator positioned arm at stop block before $H.
      // Ensure normal run current is active, skip Y motion, and let runAll() zero MPos.
      tmc.restoreRunCurrent(s.runRmsMa);
      Serial.println("[MSG:Y manual home -> Y=0]");
      return true;
    }
    if (s.thetaHomingMode == 1) {
      return homeSwitchAxis(AXIS_Y, settings, motion);
    }

    // Pure-UART Serial1 SG_RESULT rolling-average stall homing (X and Z are stationary!)
    if (!tmc.checkHealth()) {
      return false; // Refuse to move Y if UART link is broken
    }

    int8_t dir = homingDirection(AXIS_Y, s);
    int32_t maxSeek = (int32_t)lroundf((s.maxTravel[AXIS_Y] + 20.0f) * s.stepsPerUnit[AXIS_Y]);
    int32_t pullOff = (int32_t)lroundf(s.homingPullOff * s.stepsPerUnit[AXIS_Y]);

    // Smoothly ramp from 400 steps/s -> $145 (2600 steps/s) at 3000 steps/s^2
    float targetRate = constrain(s.thetaStallSpeed, 400.0f, 6000.0f);
    float curRate = min(targetRate, 400.0f);
    constexpr float accel = 3000.0f;

    // 12-sample rolling average @ 15 ms = ~180 ms sustained stall window
    constexpr uint8_t WIN_SAMPLES = 12;
    uint16_t sgRing[WIN_SAMPLES];
    uint8_t sgHead = 0;
    uint8_t sgCount = 0;
    uint32_t sgSum = 0;

    tmc.prepareForHoming(s.homingRmsMa);
    delay(10);

    unsigned long startMs = millis();
    unsigned long lastPollMs = startMs;
    bool stalled = false;

    for (int32_t i = 0; i < maxSeek; ++i) {
      if (checkSerialReset()) {
        tmc.restoreRunCurrent(s.runRmsMa);
        return false;
      }
      motion.stepSingleImmediate(AXIS_Y, dir);
      uint32_t stepIntervalUs = (uint32_t)(1000000.0f / curRate);
      delayMicroseconds(stepIntervalUs);

      if (curRate < targetRate) {
        curRate += accel * ((float)stepIntervalUs * 1e-6f);
        if (curRate > targetRate) curRate = targetRate;
      }

      unsigned long now = millis();
      bool atCruise = (curRate >= targetRate * 0.85f) && ((now - startMs) >= s.stallGraceMs);
      if (atCruise && (now - lastPollMs >= 15)) {
        lastPollMs = now;
        bool valid = false;
        uint16_t sg = tmc.readSgResult(&valid);
        if (valid) {
          if (sgCount < WIN_SAMPLES) {
            sgRing[sgHead] = sg;
            sgSum += sg;
            sgHead = (uint8_t)((sgHead + 1) % WIN_SAMPLES);
            ++sgCount;
          } else {
            sgSum -= sgRing[sgHead];
            sgRing[sgHead] = sg;
            sgSum += sg;
            sgHead = (uint8_t)((sgHead + 1) % WIN_SAMPLES);
          }
          if (sgCount >= WIN_SAMPLES) {
            uint16_t avgSg = (uint16_t)(sgSum / WIN_SAMPLES);
            if (avgSg < s.sgTripThreshold) {
              stalled = true;
              break;
            }
          }
        }
      }
    }

    if (!stalled) {
      tmc.restoreRunCurrent(s.runRmsMa);
      return false; // Safety timeout -> ALARM:9
    }

    // Pull off smoothly away from stop block, then restore full carving current
    bool pulled = stepAxisByCount(AXIS_Y, -dir, pullOff, s.homingSeek, s, motion);
    tmc.restoreRunCurrent(s.runRmsMa);
    return pulled;
  }
};
