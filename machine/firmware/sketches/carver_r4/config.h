#pragma once
/*
 * config.h — Hardware pinout and compile-time constants for carver_r4
 *
 * Target:  Arduino Uno R4 WiFi (Renesas RA4M1, 48 MHz Cortex-M4)
 * Shield:  Arduino CNC Shield v3.0
 * Drivers: 3x TMC2209 @ 1/8 microstepping (no MS1/MS2/MS3 jumpers)
 *          X = r (mm), Y = theta (deg), Z = h (mm)
 * Servo:   MG90D-270 on Pin 13 (SpnDir) — keeps Pin 11 (Z+) for Z limit switch
 * UART:    Serial1 (D0 RX direct, D1 TX via 1k resistor) -> Y TMC2209 PDN_UART
 *          DIAG pin is NOT wired (pure-UART SG_RESULT stall homing on Y).
 */

#include <Arduino.h>

// Axis indices
constexpr uint8_t AXIS_X = 0; // r (mm)
constexpr uint8_t AXIS_Y = 1; // theta (deg)
constexpr uint8_t AXIS_Z = 2; // h (mm)
constexpr uint8_t NUM_AXES = 3;

// CNC Shield v3.0 Step / Dir / Enable pins
constexpr uint8_t STEP_PINS[NUM_AXES] = {2, 3, 4};
constexpr uint8_t DIR_PINS[NUM_AXES]  = {5, 6, 7};
constexpr uint8_t ENABLE_PIN          = 8; // Active LOW

// CNC Shield v3.0 Limit Switch pins (normally-open, INPUT_PULLUP, active LOW)
constexpr uint8_t LIMIT_PINS[NUM_AXES] = {9, 10, 11}; // X=D9, Y_fallback=D10, Z=D11

// MG90D-270 Tilt Servo pin (SpnDir header)
constexpr uint8_t SERVO_PIN = 13;
constexpr float SERVO_PULSE_MIN_US = 500.0f;
constexpr float SERVO_PULSE_MAX_US = 2500.0f;
constexpr float SERVO_S_MAX        = 1000.0f;
// Measured mechanical servo limits (2026-12-14):
//   820 us (S160.0) = flat outward, 1560 us (S530.0) = vertical down, 2240 us (S870.0) = flat inward
constexpr int   SERVO_SAFE_MIN_US  = 820;
constexpr int   SERVO_VERTICAL_US  = 1560;
constexpr int   SERVO_SAFE_MAX_US  = 2240;

// TMC2209 pure-UART on Uno R4 WiFi hardware Serial1
constexpr uint8_t TMC_Y_ADDR   = 0b00;
constexpr float   TMC_R_SENSE  = 0.11f;
constexpr uint8_t TMC_EXPECTED_VERSION = 0x21;
constexpr uint16_t TMC_MICROSTEPS = 8;

// Motion engine constants (RA4M1 48 MHz)
constexpr uint32_t STEP_TIMER_HZ       = 40000; // 25 us tick -> up to 20 kHz step rate
constexpr uint8_t  MOTION_QUEUE_SIZE   = 32;    // Segment ring buffer depth
constexpr uint8_t  SERIAL_LINE_MAX     = 120;

// GRBL 1.1 compatibility banner
#define CARVER_GRBL_BANNER "Grbl 1.1f ['$' for help]"
#define CARVER_VERSION_STR "[VER:1.1f.CarverR4:]"
