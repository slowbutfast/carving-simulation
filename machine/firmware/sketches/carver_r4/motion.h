#pragma once
/*
 * motion.h — FspTimer 40 kHz 3-axis DDA + ring-buffered motion engine (Uno R4 WiFi)
 *
 * - BLOCK_G93_LINEAR: exact integer DDA over totalTicks = dt * 40000 with zero-pause
 *   handoff between consecutive G93 G1 frames.
 * - BLOCK_TRAPEZOID:  smooth accel/cruise/decel velocity profile for G0 rapids and $J= jogs.
 * - BLOCK_DWELL:      timed G4 pause executed in sequence inside the ring buffer.
 * - BLOCK_SERVO:      synchronized M3 S<n> / M5 servo command executed in sequence.
 */

#include <Arduino.h>
#include <FspTimer.h>
#include "config.h"
#include "settings.h"
#include "servo_ctrl.h"

enum BlockType : uint8_t {
  BLOCK_G93_LINEAR = 0,
  BLOCK_TRAPEZOID  = 1,
  BLOCK_DWELL      = 2,
  BLOCK_SERVO      = 3
};

struct MotionBlock {
  BlockType type;
  int32_t  absSteps[NUM_AXES];
  int8_t   dir[NUM_AXES];
  int32_t  maxSteps;
  uint32_t totalTicks;     // G93 duration or dwell ticks
  float    cruiseRate;     // Trapezoid cruise step rate (dominant steps/s)
  float    accelRate;      // Trapezoid accel (dominant steps/s^2)
  int32_t  accelSteps;     // Steps spent accelerating
  int32_t  decelStart;     // Step index where decel starts
  float    servoS;         // For BLOCK_SERVO (>=0 => M3 S, <0 => M5)
};

class MotionEngine {
public:
  static MotionEngine* instance;

  void begin(SettingsStore* settingsPtr, ServoController* servoPtr) {
    settings = settingsPtr;
    servo = servoPtr;
    instance = this;

    pinMode(ENABLE_PIN, OUTPUT);
    digitalWrite(ENABLE_PIN, LOW); // Enabled (active LOW)

    for (uint8_t i = 0; i < NUM_AXES; ++i) {
      pinMode(STEP_PINS[i], OUTPUT);
      pinMode(DIR_PINS[i], OUTPUT);
      digitalWrite(STEP_PINS[i], LOW);
      digitalWrite(DIR_PINS[i], LOW);
      pinMode(LIMIT_PINS[i], INPUT_PULLUP);
      stepPos[i] = 0;
      plannedSteps[i] = 0;
    }

    startTimer();
  }

  bool isLimitTriggered(uint8_t axis) const {
    bool rawLow = (digitalRead(LIMIT_PINS[axis]) == LOW);
    return (settings->data.limitInvert == 0) ? rawLow : !rawLow;
  }

  uint8_t readLimitMask() const {
    uint8_t mask = 0;
    if (isLimitTriggered(AXIS_X)) mask |= (1 << AXIS_X);
    if (settings->data.thetaHomingMode == 1 && isLimitTriggered(AXIS_Y)) mask |= (1 << AXIS_Y);
    if (isLimitTriggered(AXIS_Z)) mask |= (1 << AXIS_Z);
    return mask;
  }

  void setHomingActive(bool active) {
    homingActive = active;
  }

  void setFeedHold(bool hold) {
    feedHold = hold;
  }

  bool isFeedHold() const { return feedHold; }
  bool isHardLimitTripped() const { return hardLimitTripped; }

  bool isIdle() const {
    noInterrupts();
    bool idle = (!blockActive && qHead == qTail);
    interrupts();
    return idle;
  }

  bool isQueueFull() const {
    noInterrupts();
    uint8_t next = (uint8_t)((qHead + 1) % MOTION_QUEUE_SIZE);
    bool full = (next == qTail);
    interrupts();
    return full;
  }

  void getMachinePos(float outPos[NUM_AXES]) const {
    noInterrupts();
    int32_t snap[NUM_AXES] = {stepPos[0], stepPos[1], stepPos[2]};
    interrupts();
    for (uint8_t i = 0; i < NUM_AXES; ++i) {
      outPos[i] = (float)snap[i] / settings->data.stepsPerUnit[i];
    }
  }

  void getPlannedPos(float outPos[NUM_AXES]) const {
    for (uint8_t i = 0; i < NUM_AXES; ++i) {
      outPos[i] = (float)plannedSteps[i] / settings->data.stepsPerUnit[i];
    }
  }

  void zeroPosition() {
    noInterrupts();
    for (uint8_t i = 0; i < NUM_AXES; ++i) {
      stepPos[i] = 0;
      plannedSteps[i] = 0;
    }
    interrupts();
  }

  void abortAndReset() {
    noInterrupts();
    qHead = 0;
    qTail = 0;
    blockActive = false;
    feedHold = false;
    hardLimitTripped = false;
    for (uint8_t i = 0; i < NUM_AXES; ++i) {
      digitalWrite(STEP_PINS[i], LOW);
      plannedSteps[i] = stepPos[i];
    }
    interrupts();
  }

  // Direct single step used by homing.h while ISR queue is idle
  void stepSingleImmediate(uint8_t axis, int8_t dir) {
    bool inv = ((settings->data.dirInvertMask >> axis) & 0x01) != 0;
    bool pinHigh = (dir > 0) ? !inv : inv;
    digitalWrite(DIR_PINS[axis], pinHigh ? HIGH : LOW);
    delayMicroseconds(2);
    digitalWrite(STEP_PINS[axis], HIGH);
    delayMicroseconds(3);
    digitalWrite(STEP_PINS[axis], LOW);
    noInterrupts();
    stepPos[axis] += dir;
    plannedSteps[axis] = stepPos[axis];
    interrupts();
  }

  bool queueLinearMove(const float targetMachine[NUM_AXES], float durationSec, bool trapezoidal) {
    MotionBlock blk{};
    int32_t targetSteps[NUM_AXES];
    int32_t maxSt = 0;
    float minDurationForRates = 0.0f;

    for (uint8_t i = 0; i < NUM_AXES; ++i) {
      targetSteps[i] = (int32_t)lroundf(targetMachine[i] * settings->data.stepsPerUnit[i]);
      int32_t delta = targetSteps[i] - plannedSteps[i];
      blk.dir[i] = (delta >= 0) ? 1 : -1;
      blk.absSteps[i] = labs(delta);
      if (blk.absSteps[i] > maxSt) maxSt = blk.absSteps[i];

      float maxStepsPerSec = (settings->data.maxRate[i] / 60.0f) * settings->data.stepsPerUnit[i];
      if (maxStepsPerSec > (float)(STEP_TIMER_HZ / 2)) {
        maxStepsPerSec = (float)(STEP_TIMER_HZ / 2);
      }
      if (blk.absSteps[i] > 0 && maxStepsPerSec > 0.0f) {
        float axisTime = (float)blk.absSteps[i] / maxStepsPerSec;
        if (axisTime > minDurationForRates) minDurationForRates = axisTime;
      }
    }

    if (maxSt == 0) {
      return true;
    }

    float effDuration = (durationSec > minDurationForRates) ? durationSec : minDurationForRates;
    if (effDuration < 1.0f / (float)STEP_TIMER_HZ) effDuration = 1.0f / (float)STEP_TIMER_HZ;

    blk.maxSteps = maxSt;
    if (!trapezoidal) {
      blk.type = BLOCK_G93_LINEAR;
      uint32_t ticks = (uint32_t)lroundf(effDuration * (float)STEP_TIMER_HZ);
      if (ticks < (uint32_t)maxSt) ticks = (uint32_t)maxSt;
      blk.totalTicks = ticks;
    } else {
      blk.type = BLOCK_TRAPEZOID;
      float cruise = (float)maxSt / effDuration;
      if (cruise > (float)(STEP_TIMER_HZ / 2)) cruise = (float)(STEP_TIMER_HZ / 2);
      // Limiting dominant-axis acceleration across all moving axes
      float minAccelDom = 1e9f;
      for (uint8_t i = 0; i < NUM_AXES; ++i) {
        if (blk.absSteps[i] > 0) {
          float axisAccelSteps = settings->data.accel[i] * settings->data.stepsPerUnit[i];
          float domAccel = axisAccelSteps * ((float)maxSt / (float)blk.absSteps[i]);
          if (domAccel < minAccelDom) minAccelDom = domAccel;
        }
      }
      if (minAccelDom < 50.0f) minAccelDom = 50.0f;
      blk.cruiseRate = cruise;
      blk.accelRate = minAccelDom;
      int32_t accelSt = (int32_t)lroundf((cruise * cruise) / (2.0f * minAccelDom));
      if (accelSt > maxSt / 2) accelSt = maxSt / 2;
      blk.accelSteps = accelSt;
      blk.decelStart = maxSt - accelSt;
    }

    if (!pushBlock(blk)) return false;
    for (uint8_t i = 0; i < NUM_AXES; ++i) {
      plannedSteps[i] = targetSteps[i];
    }
    return true;
  }

  bool queueDwell(float seconds) {
    if (seconds <= 0.0f) return true;
    MotionBlock blk{};
    blk.type = BLOCK_DWELL;
    blk.totalTicks = (uint32_t)lroundf(seconds * (float)STEP_TIMER_HZ);
    if (blk.totalTicks == 0) blk.totalTicks = 1;
    return pushBlock(blk);
  }

  bool queueServo(float sValue) {
    MotionBlock blk{};
    blk.type = BLOCK_SERVO;
    blk.servoS = sValue;
    return pushBlock(blk);
  }

  // Must be called regularly from loop() to execute deferred servo blocks safely outside ISR
  void serviceDeferred() {
    if (pendingServoAction) {
      noInterrupts();
      float s = pendingServoS;
      pendingServoAction = false;
      interrupts();
      if (s >= 0.0f) {
        servo->setS(s);
      } else {
        servo->off();
      }
    }
  }

  void waitUntilIdle() {
    while (!isIdle()) {
      serviceDeferred();
      delay(1);
    }
    serviceDeferred();
  }

  static void timerCallback(timer_callback_args_t* p_args) {
    (void)p_args;
    if (instance != nullptr) {
      instance->onTick();
    }
  }

private:
  FspTimer stepTimer;
  SettingsStore* settings = nullptr;
  ServoController* servo = nullptr;

  MotionBlock queue[MOTION_QUEUE_SIZE];
  volatile uint8_t qHead = 0;
  volatile uint8_t qTail = 0;

  volatile bool blockActive = false;
  MotionBlock cur;
  uint32_t curTick = 0;
  int32_t  curStep = 0;
  int32_t  ddaAcc[NUM_AXES] = {0, 0, 0};
  float    trapRate = 0.0f;
  float    trapPhase = 0.0f;

  volatile int32_t stepPos[NUM_AXES] = {0, 0, 0};
  int32_t plannedSteps[NUM_AXES] = {0, 0, 0};

  volatile bool feedHold = false;
  volatile bool homingActive = false;
  volatile bool hardLimitTripped = false;
  volatile bool pendingServoAction = false;
  volatile float pendingServoS = -1.0f;

  void startTimer() {
    uint8_t timerType = GPT_TIMER;
    int8_t channel = FspTimer::get_available_timer(timerType);
    if (channel < 0) {
      timerType = AGT_TIMER;
      channel = FspTimer::get_available_timer(timerType);
    }
    if (channel < 0) {
      FspTimer::force_use_of_pwm_reserved_timer();
      timerType = GPT_TIMER;
      channel = FspTimer::get_available_timer(timerType);
    }
    stepTimer.begin(
      TIMER_MODE_PERIODIC,
      timerType,
      channel,
      (float)STEP_TIMER_HZ,
      0.0f,
      MotionEngine::timerCallback
    );
    stepTimer.setup_overflow_irq();
    stepTimer.open();
    stepTimer.start();
  }

  bool pushBlock(const MotionBlock& blk) {
    while (isQueueFull()) {
      if (hardLimitTripped) return false;
      serviceDeferred();
      delay(1);
    }
    noInterrupts();
    queue[qHead] = blk;
    qHead = (uint8_t)((qHead + 1) % MOTION_QUEUE_SIZE);
    interrupts();
    return true;
  }

  void applyDirPins(const MotionBlock& blk) {
    for (uint8_t i = 0; i < NUM_AXES; ++i) {
      bool inv = ((settings->data.dirInvertMask >> i) & 0x01) != 0;
      bool pinHigh = (blk.dir[i] > 0) ? !inv : inv;
      digitalWrite(DIR_PINS[i], pinHigh ? HIGH : LOW);
    }
  }

  void startNextBlock() {
    if (qTail == qHead) {
      blockActive = false;
      return;
    }
    cur = queue[qTail];
    qTail = (uint8_t)((qTail + 1) % MOTION_QUEUE_SIZE);

    if (cur.type == BLOCK_SERVO) {
      pendingServoS = cur.servoS;
      pendingServoAction = true;
      blockActive = false;
      return;
    }

    curTick = 0;
    curStep = 0;
    for (uint8_t i = 0; i < NUM_AXES; ++i) {
      ddaAcc[i] = 0;
    }
    if (cur.type == BLOCK_TRAPEZOID) {
      trapRate = 100.0f;
      if (trapRate > cur.cruiseRate) trapRate = cur.cruiseRate;
      trapPhase = 0.0f;
      for (uint8_t i = 0; i < NUM_AXES; ++i) {
        ddaAcc[i] = cur.maxSteps / 2;
      }
    }
    if (cur.type == BLOCK_G93_LINEAR || cur.type == BLOCK_TRAPEZOID) {
      applyDirPins(cur);
    }
    blockActive = true;
  }

  void onTick() {
    if (hardLimitTripped || feedHold) return;

    // Hard-limit guard during normal motion
    if (!homingActive && settings->data.hardLimits != 0 && blockActive &&
        (cur.type == BLOCK_G93_LINEAR || cur.type == BLOCK_TRAPEZOID)) {
      if (readLimitMask() != 0) {
        hardLimitTripped = true;
        blockActive = false;
        qHead = qTail;
        return;
      }
    }

    if (!blockActive) {
      if (pendingServoAction) return; // Let loop() apply servo before continuing
      startNextBlock();
      if (!blockActive) return;
    }

    if (cur.type == BLOCK_DWELL) {
      ++curTick;
      if (curTick >= cur.totalTicks) {
        blockActive = false;
      }
      return;
    }

    if (cur.type == BLOCK_G93_LINEAR) {
      uint8_t stepMask = 0;
      for (uint8_t i = 0; i < NUM_AXES; ++i) {
        if (cur.absSteps[i] > 0) {
          ddaAcc[i] += cur.absSteps[i];
          if (ddaAcc[i] >= (int32_t)cur.totalTicks) {
            ddaAcc[i] -= (int32_t)cur.totalTicks;
            stepMask |= (1 << i);
          }
        }
      }
      emitStepPulse(stepMask);
      ++curTick;
      if (curTick >= cur.totalTicks) {
        blockActive = false;
      }
      return;
    }

    if (cur.type == BLOCK_TRAPEZOID) {
      // Update instantaneous dominant step rate
      constexpr float dt = 1.0f / (float)STEP_TIMER_HZ;
      if (curStep < cur.accelSteps) {
        trapRate += cur.accelRate * dt;
        if (trapRate > cur.cruiseRate) trapRate = cur.cruiseRate;
      } else if (curStep >= cur.decelStart) {
        trapRate -= cur.accelRate * dt;
        if (trapRate < 100.0f) trapRate = 100.0f;
      } else {
        trapRate = cur.cruiseRate;
      }

      trapPhase += trapRate * dt;
      if (trapPhase >= 1.0f) {
        trapPhase -= 1.0f;
        uint8_t stepMask = 0;
        for (uint8_t i = 0; i < NUM_AXES; ++i) {
          if (cur.absSteps[i] > 0) {
            ddaAcc[i] += cur.absSteps[i];
            if (ddaAcc[i] >= cur.maxSteps) {
              ddaAcc[i] -= cur.maxSteps;
              stepMask |= (1 << i);
            }
          }
        }
        emitStepPulse(stepMask);
        ++curStep;
        if (curStep >= cur.maxSteps) {
          blockActive = false;
        }
      }
    }
  }

  void emitStepPulse(uint8_t mask) {
    if (mask == 0) return;
    for (uint8_t i = 0; i < NUM_AXES; ++i) {
      if (mask & (1 << i)) {
        digitalWrite(STEP_PINS[i], HIGH);
        stepPos[i] += cur.dir[i];
      }
    }
    delayMicroseconds(2);
    for (uint8_t i = 0; i < NUM_AXES; ++i) {
      if (mask & (1 << i)) {
        digitalWrite(STEP_PINS[i], LOW);
      }
    }
  }
};

MotionEngine* MotionEngine::instance = nullptr;
