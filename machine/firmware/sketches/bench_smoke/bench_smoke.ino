/*
 * bench_smoke.ino — Phase A2 continuous electronics smoke test
 *
 * Target:  Arduino Uno R4 WiFi (arduino:renesas_uno:unor4wifi)
 * Shield:  Arduino CNC Shield v3.0
 * Drivers: 3x TMC2209 in standalone 1/8 microstepping (NO MS1/MS2/MS3 jumpers)
 *          X = Radius (r), Y = Theta (orbit), Z = Height (h)
 * Servo:   MG90D-270 on Pin 13 (SpnDir) — keeps Pin 11 (Z+) free for Z limit
 *
 * Purpose: Verify power, TMC2209 Vref, smooth 3-axis stepping, and servo sweep
 *          with no brownouts before running calibration.
 */

#include <AccelStepper.h>
#include <Servo.h>

// Standard Arduino CNC Shield v3.0 Pinout
#define X_STEP_PIN 2
#define X_DIR_PIN  5

#define Y_STEP_PIN 3
#define Y_DIR_PIN  6

#define Z_STEP_PIN 4
#define Z_DIR_PIN  7

#define ENABLE_PIN 8   // Active LOW on CNC Shield v3.0
#define SERVO_PIN  13  // SpnDir pin on CNC Shield v3.0 (keeps Pin 11 / Z+ free for Z limit)

// Initialize all three TMC2209 axes (X = Radius, Y = Theta, Z = Height) and Servo
AccelStepper stepperX(AccelStepper::DRIVER, X_STEP_PIN, X_DIR_PIN);
AccelStepper stepperY(AccelStepper::DRIVER, Y_STEP_PIN, Y_DIR_PIN);
AccelStepper stepperZ(AccelStepper::DRIVER, Z_STEP_PIN, Z_DIR_PIN);
Servo toolServo;

// All three TMC2209s run at 1/8 microstepping (no jumpers) = 1,600 steps per full rev
const int MICROSTEPS = 8;
const long XZ_STEPS  = 200L * MICROSTEPS; // 1 full revolution (1,600 microsteps)
const long Y_STEPS   = 600L * MICROSTEPS; // 3 full revolutions for Theta (4,800 microsteps)

// Unified speed & acceleration across all three axes (in microsteps/sec)
const float MAX_SPEED = 1200.0f;
const float ACCEL     = 1200.0f;

// Continuous servo sweep settings
const int SERVO_MIN_ANGLE = 20;        // Lower sweep limit (degrees)
const int SERVO_MAX_ANGLE = 160;       // Upper sweep limit (degrees)
const unsigned long SERVO_STEP_MS = 15; // Lower = faster sweep, higher = slower sweep

int currentServoAngle = SERVO_MIN_ANGLE;
int servoStepDir = 1; // +1 sweeping up, -1 sweeping down
unsigned long lastServoMoveMs = 0;

bool movingForward = true;

void setup() {
  // Enable all stepper drivers (LOW = enabled)
  pinMode(ENABLE_PIN, OUTPUT);
  digitalWrite(ENABLE_PIN, LOW);

  // Attach and start servo at minimum angle
  toolServo.attach(SERVO_PIN);
  toolServo.write(currentServoAngle);

  // Configure X, Y, and Z TMC2209 axes
  stepperX.setMaxSpeed(MAX_SPEED);
  stepperX.setAcceleration(ACCEL);

  stepperY.setMaxSpeed(MAX_SPEED);
  stepperY.setAcceleration(ACCEL);

  stepperZ.setMaxSpeed(MAX_SPEED);
  stepperZ.setAcceleration(ACCEL);

  // Set initial stepper target positions
  stepperX.moveTo(XZ_STEPS);
  stepperY.moveTo(Y_STEPS);
  stepperZ.moveTo(XZ_STEPS);
}

void loop() {
  // 1. Non-blocking continuous servo sweep (runs independently of stepper positions)
  unsigned long now = millis();
  if (now - lastServoMoveMs >= SERVO_STEP_MS) {
    lastServoMoveMs = now;
    currentServoAngle += servoStepDir;

    if (currentServoAngle >= SERVO_MAX_ANGLE) {
      currentServoAngle = SERVO_MAX_ANGLE;
      servoStepDir = -1;
    } else if (currentServoAngle <= SERVO_MIN_ANGLE) {
      currentServoAngle = SERVO_MIN_ANGLE;
      servoStepDir = 1;
    }

    toolServo.write(currentServoAngle);
  }

  // 2. Reverse all three stepper axes once all reach their target
  if (stepperX.distanceToGo() == 0 &&
      stepperY.distanceToGo() == 0 &&
      stepperZ.distanceToGo() == 0) {
    movingForward = !movingForward;

    stepperX.moveTo(movingForward ? XZ_STEPS : 0);
    stepperY.moveTo(movingForward ? Y_STEPS : 0);
    stepperZ.moveTo(movingForward ? XZ_STEPS : 0);
  }

  // 3. Keep X, Y, and Z stepping smoothly at all times
  stepperX.run();
  stepperY.run();
  stepperZ.run();
}
