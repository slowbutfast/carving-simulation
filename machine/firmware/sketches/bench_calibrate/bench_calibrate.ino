/*
 * bench_calibrate.ino — Phase A4 interactive serial bench calibrator
 *
 * Target:  Arduino Uno R4 WiFi (arduino:renesas_uno:unor4wifi)
 * Shield:  Arduino CNC Shield v3.0 + 3x TMC2209 @ 1/8 microstepping (no jumpers)
 * Servo:   MG90D-270 on Pin 13 (SpnDir), controlled via writeMicroseconds(500..2500)
 * UART:    Serial1 (D0 RX direct, D1 TX via 1k resistor) -> Theta (Y) TMC2209 PDN_UART
 *
 * Driven by: python -m machine.bench calibrate --port <uno>
 * Protocol:  115200 baud, newline-terminated ASCII commands, replies end with "ok" or "err:<msg>"
 */

#include <AccelStepper.h>
#include <Servo.h>
#include <TMCStepper.h>

// CNC Shield v3.0 Pinout (Uno R4 WiFi)
#define X_STEP_PIN   2
#define X_DIR_PIN    5
#define Y_STEP_PIN   3
#define Y_DIR_PIN    6
#define Z_STEP_PIN   4
#define Z_DIR_PIN    7
#define ENABLE_PIN   8    // Active LOW
#define X_LIMIT_PIN  9
#define Y_LIMIT_PIN  10
#define Z_LIMIT_PIN  11
#define SERVO_PIN    13   // SpnDir

// TMC2209 UART (Theta / Y)
#define DRIVER_ADDR  0b00
#define R_SENSE      0.11f

const int MICROSTEPS_PER_REV = 1600; // 200 * 8 (1/8 microstepping)

AccelStepper stepperX(AccelStepper::DRIVER, X_STEP_PIN, X_DIR_PIN);
AccelStepper stepperY(AccelStepper::DRIVER, Y_STEP_PIN, Y_DIR_PIN);
AccelStepper stepperZ(AccelStepper::DRIVER, Z_STEP_PIN, Z_DIR_PIN);
TMC2209Stepper driverY(&Serial1, R_SENSE, DRIVER_ADDR);
Servo toolServo;

bool driversEnabled = true;
// Verified on hardware: default non-inverted Z ($3=0) moves UP on +Z and DOWN on -Z
bool dirInverted[3] = {false, false, false};
int8_t limitBlockedDir[3] = {0, 0, 0};        // +1 or -1 latched when axis hits a limit/stall
unsigned long limitLowSinceMs[3] = {0, 0, 0}; // 3 ms noise filter on X/Z limit inputs
bool yMoving = false;
int8_t yLastMoveDir = 0;
unsigned long yMoveStartMs = 0;
unsigned long yLastSgPollMs = 0;
uint8_t yStallStreak = 0;
uint16_t sgTripThreshold = 140;               // Bench-verified Theta UART stall threshold @ 2600 steps/s
float maxSpeed = 2600.0f;
float accel = 6000.0f;
uint16_t thetaRmsMa = 600;
constexpr int SERVO_SAFE_MIN_US = 820;  // Measured flat outward (S160.0)
constexpr int SERVO_VERTICAL_US = 1560; // Measured straight down (S530.0)
constexpr int SERVO_SAFE_MAX_US = 2240; // Measured flat inward  (S870.0)
int currentServoUs = SERVO_VERTICAL_US;
bool uartHealthy = false;
String rxLine;

AccelStepper* axisStepper(char axis) {
  switch (axis) {
    case 'X': case 'x': return &stepperX;
    case 'Y': case 'y': return &stepperY;
    case 'Z': case 'z': return &stepperZ;
    default: return nullptr;
  }
}

int axisIndex(char axis) {
  switch (axis) {
    case 'X': case 'x': return 0;
    case 'Y': case 'y': return 1;
    case 'Z': case 'z': return 2;
    default: return -1;
  }
}

uint8_t axisLimitPin(int idx) {
  if (idx == 0) return X_LIMIT_PIN;
  if (idx == 2) return Z_LIMIT_PIN;
  return 0; // Y uses pure-UART stall homing (no physical switch by default)
}

bool isAxisLimitActive(int idx) {
  uint8_t pin = axisLimitPin(idx);
  if (pin == 0) return false;
  return digitalRead(pin) == LOW;
}

// Checks X (D9) and Z (D11) switches with a 3 ms noise filter; halts immediately on trigger
// and latches the direction that hit the switch so the operator can still jog away.
void monitorLimits() {
  unsigned long now = millis();
  AccelStepper* steppers[3] = {&stepperX, &stepperY, &stepperZ};
  const int guarded[2] = {0, 2}; // X and Z

  for (int k = 0; k < 2; ++k) {
    int idx = guarded[k];
    if (isAxisLimitActive(idx)) {
      if (limitLowSinceMs[idx] == 0) {
        limitLowSinceMs[idx] = now;
      } else if ((now - limitLowSinceMs[idx]) >= 3) {
        long dtg = steppers[idx]->distanceToGo();
        if (dtg != 0) {
          int8_t moveDir = (dtg > 0) ? 1 : -1;
          // Stop if moving into an unknown endstop or into the already-blocked direction
          if (limitBlockedDir[idx] == 0 || limitBlockedDir[idx] == moveDir) {
            limitBlockedDir[idx] = moveDir;
            steppers[idx]->setCurrentPosition(steppers[idx]->currentPosition());
          }
        }
      }
    } else {
      limitLowSinceMs[idx] = 0;
      limitBlockedDir[idx] = 0;
    }
  }
  // Pure-UART SG_RESULT stall protection on Y (theta) while cruising
  long yDtg = stepperY.distanceToGo();
  if (yDtg != 0) {
    int8_t yDir = (yDtg > 0) ? 1 : -1;
    if (!yMoving || yDir != yLastMoveDir) {
      yMoving = true;
      yLastMoveDir = yDir;
      yMoveStartMs = now;
      yLastSgPollMs = now;
      yStallStreak = 0;
    } else if (uartHealthy &&
               (now - yMoveStartMs) >= 300 &&
               (now - yLastSgPollMs) >= 15 &&
               fabsf(stepperY.speed()) >= max(2000.0f, maxSpeed * 0.85f)) {
      yLastSgPollMs = now;
      stepperY.run();
      uint16_t sg = driverY.SG_RESULT();
      stepperY.run();
      if (!driverY.CRCerror) {
        if (sg < sgTripThreshold) {
          if (++yStallStreak >= 5) { // 5 x 15 ms = 75 ms sustained stall at cruise speed
            limitBlockedDir[1] = yDir;
            stepperY.setCurrentPosition(stepperY.currentPosition());
            yMoving = false;
            yStallStreak = 0;
          }
        } else {
          yStallStreak = 0;
        }
      }
    }
  } else {
    yMoving = false;
    yStallStreak = 0;
  }
}

bool isMoveBlockedByLimit(int idx, long delta) {
  if (delta == 0) return false;
  int8_t moveDir = (delta > 0) ? 1 : -1;
  if (idx == 1) {
    // Y (theta) UART stall lockout: blocks further pushes into the stop, clears on reverse
    if (limitBlockedDir[1] != 0) {
      if (moveDir == limitBlockedDir[1]) return true;
      limitBlockedDir[1] = 0; // Moving away from stop block -> unlock
    }
    return false;
  }
  if (!isAxisLimitActive(idx)) {
    limitBlockedDir[idx] = 0;
    return false;
  }
  return (limitBlockedDir[idx] != 0 && limitBlockedDir[idx] == moveDir);
}

void applySpeedConfig() {
  stepperX.setMaxSpeed(maxSpeed);
  stepperX.setAcceleration(accel);
  stepperY.setMaxSpeed(maxSpeed);
  // Gentler acceleration cap on Theta (Y) so the orbit drum ramps smoothly without slipping
  stepperY.setAcceleration(min(accel, 3000.0f));
  stepperZ.setMaxSpeed(maxSpeed);
  stepperZ.setAcceleration(accel);
}

bool checkAbort() {
  while (Serial.available()) {
    int c = Serial.peek();
    if (c == 0x18) {
      Serial.read();
      stepperX.stop();
      stepperY.stop();
      stepperZ.stop();
      Serial.println("STOPPED");
      return true;
    }
    break;
  }
  return false;
}

void runBlockingMove(AccelStepper* st, long deltaSteps, char axisChar) {
  int idx = axisIndex(axisChar);
  if (idx >= 0 && isMoveBlockedByLimit(idx, deltaSteps)) {
    Serial.print("err:limit_");
    Serial.println((char)toupper(axisChar));
    return;
  }
  st->move(deltaSteps);
  while (st->distanceToGo() != 0) {
    monitorLimits();
    if (st->distanceToGo() == 0) {
      Serial.print("err:limit_");
      Serial.println((char)toupper(axisChar));
      return;
    }
    if (checkAbort()) {
      st->setCurrentPosition(st->currentPosition());
      break;
    }
    st->run();
  }
  Serial.print("DONE ");
  Serial.print((char)toupper(axisChar));
  Serial.print(' ');
  Serial.println(st->currentPosition());
  Serial.println("ok");
}

void runStallTest(float speed, uint16_t thresh, long maxSteps, uint16_t rmsMa) {
  if (!uartHealthy) {
    Serial.println("err:uart_unavailable");
    return;
  }
  driverY.rms_current(rmsMa);
  driverY.en_spreadCycle(false);
  float targetSpd = fabsf(speed);
  long signedSteps = (speed >= 0.0f) ? labs(maxSteps) : -labs(maxSteps);
  long startPos = stepperY.currentPosition();
  stepperY.setCurrentPosition(startPos);
  stepperY.setMaxSpeed(targetSpd);
  stepperY.setAcceleration(min(accel, 3000.0f));
  stepperY.move(signedSteps);

  unsigned long startMs = millis();
  unsigned long lastPollMs = startMs;
  bool stalled = false;
  uint16_t lastSg = 510;
  uint8_t streak = 0;

  while (stepperY.distanceToGo() != 0) {
    if (checkAbort()) break;
    stepperY.run();
    unsigned long now = millis();
    if (now - startMs > 300 &&
        now - lastPollMs >= 15 &&
        fabsf(stepperY.speed()) >= targetSpd * 0.85f) {
      lastPollMs = now;
      stepperY.run();
      uint16_t sg = driverY.SG_RESULT();
      stepperY.run();
      if (!driverY.CRCerror) {
        lastSg = sg;
        if (sg < thresh) {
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
  stepperY.setCurrentPosition(stepperY.currentPosition());
  applySpeedConfig();
  driverY.rms_current(thetaRmsMa);

  long moved = labs(stepperY.currentPosition() - startPos);
  Serial.print("STALL ");
  Serial.print(stalled ? 1 : 0);
  Serial.print(" STEPS=");
  Serial.print(moved);
  Serial.print(" SG=");
  Serial.println(lastSg);
  Serial.println("ok");
}

void processCommand(String line) {
  line.trim();
  if (line.length() == 0) {
    Serial.println("ok");
    return;
  }

  int sp1 = line.indexOf(' ');
  String cmd = (sp1 < 0) ? line : line.substring(0, sp1);
  String rest = (sp1 < 0) ? "" : line.substring(sp1 + 1);
  rest.trim();
  cmd.toUpperCase();

  if (cmd == "PING") {
    Serial.println("PONG");
    Serial.println("ok");
  } else if (cmd == "HELP") {
    Serial.println("CMDS: PING STATUS EN DIR STEP JOG REV SPEED SERVOUS SERVO SWEEP SG CURR STALLTEST LIMITS STOP");
    Serial.println("ok");
  } else if (cmd == "STATUS") {
    int invMask = (dirInverted[0] ? 1 : 0) | (dirInverted[1] ? 2 : 0) | (dirInverted[2] ? 4 : 0);
    Serial.print("EN="); Serial.print(driversEnabled ? 1 : 0);
    Serial.print(" POS="); Serial.print(stepperX.currentPosition());
    Serial.print(','); Serial.print(stepperY.currentPosition());
    Serial.print(','); Serial.print(stepperZ.currentPosition());
    Serial.print(" INV="); Serial.print(invMask);
    Serial.print(" SPEED="); Serial.print(maxSpeed, 1);
    Serial.print(" ACCEL="); Serial.print(accel, 1);
    Serial.print(" SERVOUS="); Serial.print(currentServoUs);
    Serial.print(" UART="); Serial.println(uartHealthy ? 1 : 0);
    Serial.println("ok");
  } else if (cmd == "EN") {
    driversEnabled = (rest.toInt() != 0);
    digitalWrite(ENABLE_PIN, driversEnabled ? LOW : HIGH);
    Serial.println("ok");
  } else if (cmd == "DIR") {
    int sp = rest.indexOf(' ');
    if (sp < 0) { Serial.println("err:bad_args"); return; }
    char ax = rest[0];
    int idx = axisIndex(ax);
    AccelStepper* st = axisStepper(ax);
    if (idx < 0 || st == nullptr) { Serial.println("err:bad_axis"); return; }
    dirInverted[idx] = (rest.substring(sp + 1).toInt() != 0);
    st->setPinsInverted(dirInverted[idx], false, false);
    Serial.println("ok");
  } else if (cmd == "STEP") {
    int sp = rest.indexOf(' ');
    if (sp < 0) { Serial.println("err:bad_args"); return; }
    char ax = rest[0];
    AccelStepper* st = axisStepper(ax);
    if (st == nullptr) { Serial.println("err:bad_axis"); return; }
    long delta = rest.substring(sp + 1).toInt();
    runBlockingMove(st, delta, ax);
  } else if (cmd == "JOG") {
    // Non-blocking incremental move: extends active target immediately while loop() steps!
    int sp = rest.indexOf(' ');
    if (sp < 0) { Serial.println("err:bad_args"); return; }
    char ax = rest[0];
    int idx = axisIndex(ax);
    AccelStepper* st = axisStepper(ax);
    if (idx < 0 || st == nullptr) { Serial.println("err:bad_axis"); return; }
    long delta = rest.substring(sp + 1).toInt();
    monitorLimits();
    if (isMoveBlockedByLimit(idx, delta)) {
      Serial.print("err:limit_");
      Serial.println((char)toupper(ax));
      return;
    }
    // If reversing off a switch, start from currentPosition so stale opposite target is discarded
    if (st->distanceToGo() != 0 && ((st->distanceToGo() > 0) != (delta > 0))) {
      st->moveTo(st->currentPosition() + delta);
    } else {
      st->moveTo(st->targetPosition() + delta);
    }
    Serial.println("ok");
  } else if (cmd == "REV") {
    int sp = rest.indexOf(' ');
    if (sp < 0) { Serial.println("err:bad_args"); return; }
    char ax = rest[0];
    AccelStepper* st = axisStepper(ax);
    if (st == nullptr) { Serial.println("err:bad_axis"); return; }
    float revs = rest.substring(sp + 1).toFloat();
    long delta = lroundf(revs * (float)MICROSTEPS_PER_REV);
    runBlockingMove(st, delta, ax);
  } else if (cmd == "SPEED") {
    int sp = rest.indexOf(' ');
    if (sp < 0) { Serial.println("err:bad_args"); return; }
    float spd = rest.substring(0, sp).toFloat();
    float acc = rest.substring(sp + 1).toFloat();
    maxSpeed = constrain(spd, 50.0f, 20000.0f);
    accel = constrain(acc, 50.0f, 20000.0f);
    applySpeedConfig();
    Serial.println("ok");
  } else if (cmd == "SERVOUS") {
    int us = constrain((int)rest.toInt(), SERVO_SAFE_MIN_US, SERVO_SAFE_MAX_US);
    currentServoUs = us;
    toolServo.writeMicroseconds(currentServoUs);
    Serial.print("SERVOUS ");
    Serial.println(currentServoUs);
    Serial.println("ok");
  } else if (cmd == "SERVO") {
    float deg = constrain(rest.toFloat(), 0.0f, 270.0f);
    int us = (int)lroundf(500.0f + (deg / 270.0f) * 2000.0f);
    currentServoUs = constrain(us, SERVO_SAFE_MIN_US, SERVO_SAFE_MAX_US);
    toolServo.writeMicroseconds(currentServoUs);
    Serial.print("SERVOUS ");
    Serial.println(currentServoUs);
    Serial.println("ok");
  } else if (cmd == "SWEEP") {
    int sp1 = rest.indexOf(' ');
    int sp2 = (sp1 >= 0) ? rest.indexOf(' ', sp1 + 1) : -1;
    int minUs = (sp1 >= 0) ? constrain((int)rest.substring(0, sp1).toInt(), SERVO_SAFE_MIN_US, SERVO_SAFE_MAX_US) : SERVO_SAFE_MIN_US;
    int maxUs = (sp2 >= 0) ? constrain((int)rest.substring(sp1 + 1, sp2).toInt(), SERVO_SAFE_MIN_US, SERVO_SAFE_MAX_US) : SERVO_SAFE_MAX_US;
    int stepMs = (sp2 >= 0) ? max(2, (int)rest.substring(sp2 + 1).toInt()) : 10;
    for (int us = minUs; us <= maxUs; us += 20) {
      if (checkAbort()) break;
      toolServo.writeMicroseconds(us);
      delay(stepMs);
    }
    for (int us = maxUs; us >= minUs; us -= 20) {
      if (checkAbort()) break;
      toolServo.writeMicroseconds(us);
      delay(stepMs);
    }
    toolServo.writeMicroseconds(currentServoUs);
    Serial.println("ok");
  } else if (cmd == "SG") {
    uint8_t ver = driverY.version();
    uartHealthy = (!driverY.CRCerror && ver == 0x21);
    uint16_t sg = uartHealthy ? driverY.SG_RESULT() : 0;
    Serial.print("SG="); Serial.print(sg);
    Serial.print(" VER=0x");
    if (ver < 0x10) Serial.print('0');
    Serial.print(ver, HEX);
    Serial.print(" RMS="); Serial.print(thetaRmsMa);
    Serial.print(" MOV="); Serial.println(stepperY.distanceToGo() != 0 ? 1 : 0);
    Serial.println("ok");
  } else if (cmd == "CURR") {
    if (!uartHealthy) {
      Serial.println("err:uart_unavailable");
      return;
    }
    int ma = constrain((int)rest.toInt(), 150, 1200);
    thetaRmsMa = (uint16_t)ma;
    driverY.rms_current(thetaRmsMa);
    Serial.print("CURR ");
    Serial.println(thetaRmsMa);
    Serial.println("ok");
  } else if (cmd == "SGTHR") {
    int thr = constrain((int)rest.toInt(), 1, 510);
    sgTripThreshold = (uint16_t)thr;
    Serial.print("SGTHR ");
    Serial.println(sgTripThreshold);
    Serial.println("ok");
  } else if (cmd == "STALLTEST") {
    float spd = 2600.0f;
    uint16_t thr = sgTripThreshold;
    long maxSt = 4800;
    uint16_t rms = 400;
    sscanf(rest.c_str(), "%f %hu %ld %hu", &spd, &thr, &maxSt, &rms);
    runStallTest(spd, thr, maxSt, rms);
  } else if (cmd == "LIMITS") {
    Serial.print("LIMITS X="); Serial.print(digitalRead(X_LIMIT_PIN));
    Serial.print(" Y="); Serial.print(digitalRead(Y_LIMIT_PIN));
    Serial.print(" Z="); Serial.println(digitalRead(Z_LIMIT_PIN));
    Serial.println("ok");
  } else if (cmd == "STOP") {
    stepperX.setCurrentPosition(stepperX.currentPosition());
    stepperY.setCurrentPosition(stepperY.currentPosition());
    stepperZ.setCurrentPosition(stepperZ.currentPosition());
    yMoving = false;
    Serial.println("ok");
  } else {
    Serial.print("err:unknown_cmd:");
    Serial.println(cmd);
  }
}

void setup() {
  Serial.begin(115200);
  Serial1.begin(115200);

  pinMode(ENABLE_PIN, OUTPUT);
  digitalWrite(ENABLE_PIN, LOW);

  pinMode(X_LIMIT_PIN, INPUT_PULLUP);
  pinMode(Y_LIMIT_PIN, INPUT_PULLUP);
  pinMode(Z_LIMIT_PIN, INPUT_PULLUP);

  toolServo.attach(SERVO_PIN);
  toolServo.writeMicroseconds(currentServoUs);

  applySpeedConfig();
  stepperX.setPinsInverted(dirInverted[0], false, false);
  stepperY.setPinsInverted(dirInverted[1], false, false);
  stepperZ.setPinsInverted(dirInverted[2], false, false);

  driverY.begin();
  driverY.toff(4);
  driverY.blank_time(24);
  driverY.rms_current(600);
  driverY.microsteps(8);
  driverY.en_spreadCycle(false);
  driverY.pwm_autoscale(true);
  uartHealthy = (driverY.version() == 0x21);

  Serial.println("CarverBench 1.0 [UnoR4 TMC2209 1/8, SERVO D13, UART Serial1]");
  Serial.println("ok");
}

void loop() {
  // Continuously enforce X/Z limit switches and step all three axes non-blockingly!
  monitorLimits();
  stepperX.run();
  stepperY.run();
  stepperZ.run();

  while (Serial.available()) {
    char c = (char)Serial.read();
    if (c == 0x18) {
      stepperX.setCurrentPosition(stepperX.currentPosition());
      stepperY.setCurrentPosition(stepperY.currentPosition());
      stepperZ.setCurrentPosition(stepperZ.currentPosition());
      rxLine = "";
      Serial.println("STOPPED");
      Serial.println("ok");
      continue;
    }
    if (c == '\r') continue;
    if (c == '\n') {
      String cmd = rxLine;
      rxLine = "";
      processCommand(cmd);
    } else if (rxLine.length() < 96) {
      rxLine += c;
    }
  }
}
