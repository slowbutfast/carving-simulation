#pragma once
/*
 * servo_ctrl.h — MG90D-270 tilt servo controller on Pin 13 (SpnDir)
 *
 * Maps GRBL M3 S<0..1000> linearly to 500..2500 us via writeMicroseconds().
 * With $32=0 (spindle mode), holds pulse across G0, G4, and idle.
 */

#include <Arduino.h>
#include <Servo.h>
#include "config.h"

class ServoController {
public:
  void begin() {
    attached = false;
    lastUs = SERVO_VERTICAL_US;
    lastS = 530.0f;
  }

  void setS(float s) {
    float clamped = constrain(s, 0.0f, SERVO_S_MAX);
    int us = (int)lroundf(
      SERVO_PULSE_MIN_US +
      (clamped / SERVO_S_MAX) * (SERVO_PULSE_MAX_US - SERVO_PULSE_MIN_US)
    );
    us = constrain(us, SERVO_SAFE_MIN_US, SERVO_SAFE_MAX_US);
    if (!attached) {
      servo.attach(SERVO_PIN);
      attached = true;
    }
    servo.writeMicroseconds(us);
    lastS = clamped;
    lastUs = us;
  }

  void off() {
    if (attached) {
      servo.detach();
      attached = false;
    }
  }

  int getLastUs() const { return lastUs; }
  float getLastS() const { return lastS; }
  bool isAttached() const { return attached; }

private:
  Servo servo;
  bool attached = false;
  int lastUs = 1500;
  float lastS = 500.0f;
};
