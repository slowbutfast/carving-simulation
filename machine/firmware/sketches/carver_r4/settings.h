#pragma once
/*
 * settings.h — EEPROM-persisted GRBL $ settings store for carver_r4
 */

#include <Arduino.h>
#include <EEPROM.h>
#include "config.h"

constexpr uint32_t SETTINGS_MAGIC   = 0x43525634UL; // "CRV4"
constexpr uint16_t SETTINGS_VERSION = 7;

struct CarverSettings {
  uint32_t magic;
  uint16_t version;
  uint8_t  dirInvertMask;      // $3   bit0=X, bit1=Y, bit2=Z
  uint8_t  limitInvert;        // $5   0=NO (INPUT_PULLUP)
  uint8_t  softLimits;         // $20  0=off (bench), 1=on
  uint8_t  hardLimits;         // $21  0=off (bench), 1=on
  uint8_t  homingEnable;       // $22  0=off (bench), 1=on
  uint8_t  homingDirMask;      // $23  bit=1 homes toward min (default 3: X/Y min, Z max)
  float    homingFeed;         // $24  units/min
  float    homingSeek;         // $25  units/min
  uint16_t homingDebounceMs;   // $26  ms
  float    homingPullOff;      // $27  mm or deg
  uint8_t  laserMode;          // $32  must be 0 to hold servo through G0/G4/idle
  float    stepsPerUnit[NUM_AXES]; // $100, $101, $102
  float    maxRate[NUM_AXES];      // $110, $111, $112 (units/min)
  float    accel[NUM_AXES];        // $120, $121, $122 (units/s^2)
  float    maxTravel[NUM_AXES];    // $130, $131, $132 (mm, deg, mm)
  // Uno R4 pure-UART TMC2209 Theta homing settings ($140..$145)
  uint16_t sgTripThreshold;    // $140 0..510 (bench-verified: 140 @ 2600 steps/s)
  uint16_t homingRmsMa;        // $141 mA during Y homing (default 600)
  uint16_t runRmsMa;           // $142 mA during run (default 600)
  uint16_t stallGraceMs;       // $143 startup grace window ms (default 300)
  uint8_t  thetaHomingMode;    // $144 0=pure-UART SG_RESULT, 1=D10 switch, 2=manual Y=0
  float    thetaStallSpeed;    // $145 Theta pure-UART homing speed in steps/s (bench-verified: 2600)
  uint32_t checksum;
};

class SettingsStore {
public:
  CarverSettings data;

  static uint32_t computeChecksum(const CarverSettings& s) {
    const uint8_t* bytes = reinterpret_cast<const uint8_t*>(&s);
    size_t len = sizeof(CarverSettings) - sizeof(uint32_t);
    uint32_t hash = 2166136261UL;
    for (size_t i = 0; i < len; ++i) {
      hash ^= bytes[i];
      hash *= 16777619UL;
    }
    return hash;
  }

  void loadDefaults() {
    data.magic = SETTINGS_MAGIC;
    data.version = SETTINGS_VERSION;
    data.dirInvertMask = 0;      // Verified on hardware: default Z ($3=0) moves UP on +Z
    data.limitInvert = 0;
    data.softLimits = 1;
    data.hardLimits = 1;
    data.homingEnable = 1;
    data.homingDirMask = 3;      // X -> X- inner switch, Y -> min/manual, Z -> Z+ top switch
    data.homingFeed = 100.0f;
    data.homingSeek = 1000.0f;
    data.homingDebounceMs = 250;
    data.homingPullOff = 1.0f;
    data.laserMode = 0;

    // 3x TMC2209 @ 1/8 microstepping (no MS jumpers); verified 2026-12-14 (T8x8 Z leadscrew!)
    data.stepsPerUnit[AXIS_X] = 40.0f;
    data.stepsPerUnit[AXIS_Y] = 118.666667f;
    data.stepsPerUnit[AXIS_Z] = 200.0f;

    data.maxRate[AXIS_X] = 3600.0f;
    data.maxRate[AXIS_Y] = 2235.395f; // ~0.65 rad/s verified smooth for thermal wax carving
    data.maxRate[AXIS_Z] = 900.0f;

    data.accel[AXIS_X] = 200.0f;
    data.accel[AXIS_Y] = 90.0f;
    data.accel[AXIS_Z] = 50.0f;

    data.maxTravel[AXIS_X] = 182.0f;  // 4.5 mm headroom inside 186.5 mm X- to X+ rail span
    data.maxTravel[AXIS_Y] = 336.0f;  // 4.0 deg headroom inside 340 deg stop-to-stop span
    data.maxTravel[AXIS_Z] = 151.5f;  // 4.0 mm headroom above -155.5 mm baseplate (T8x8)

    data.sgTripThreshold = 140;
    data.homingRmsMa = 600;
    data.runRmsMa = 600;
    data.stallGraceMs = 300;
    data.thetaHomingMode = 2; // Manual Theta home until FspTimer StallGuard / D10 switch is enabled
    data.thetaStallSpeed = 2600.0f;
    data.checksum = computeChecksum(data);
  }

  void begin() {
    CarverSettings stored;
    EEPROM.get(0, stored);
    if (stored.magic == SETTINGS_MAGIC &&
        stored.version == SETTINGS_VERSION &&
        stored.checksum == computeChecksum(stored)) {
      data = stored;
    } else {
      loadDefaults();
      save();
    }
  }

  void save() {
    data.magic = SETTINGS_MAGIC;
    data.version = SETTINGS_VERSION;
    data.checksum = computeChecksum(data);
    EEPROM.put(0, data);
  }

  bool setSetting(int key, float val) {
    switch (key) {
      case 3:   data.dirInvertMask = (uint8_t)((int)lroundf(val) & 0x07); break;
      case 5:   data.limitInvert = (val != 0.0f) ? 1 : 0; break;
      case 20:  data.softLimits = (val != 0.0f) ? 1 : 0; break;
      case 21:  data.hardLimits = (val != 0.0f) ? 1 : 0; break;
      case 22:  data.homingEnable = (val != 0.0f) ? 1 : 0; break;
      case 23:  data.homingDirMask = (uint8_t)((int)lroundf(val) & 0x07); break;
      case 24:  if (val <= 0.0f) return false; data.homingFeed = val; break;
      case 25:  if (val <= 0.0f) return false; data.homingSeek = val; break;
      case 26:  if (val < 0.0f) return false; data.homingDebounceMs = (uint16_t)lroundf(val); break;
      case 27:  if (val < 0.0f) return false; data.homingPullOff = val; break;
      case 32:  data.laserMode = (val != 0.0f) ? 1 : 0; break;
      case 100: if (val <= 0.0f) return false; data.stepsPerUnit[AXIS_X] = val; break;
      case 101: if (val <= 0.0f) return false; data.stepsPerUnit[AXIS_Y] = val; break;
      case 102: if (val <= 0.0f) return false; data.stepsPerUnit[AXIS_Z] = val; break;
      case 110: if (val <= 0.0f) return false; data.maxRate[AXIS_X] = val; break;
      case 111: if (val <= 0.0f) return false; data.maxRate[AXIS_Y] = val; break;
      case 112: if (val <= 0.0f) return false; data.maxRate[AXIS_Z] = val; break;
      case 120: if (val <= 0.0f) return false; data.accel[AXIS_X] = val; break;
      case 121: if (val <= 0.0f) return false; data.accel[AXIS_Y] = val; break;
      case 122: if (val <= 0.0f) return false; data.accel[AXIS_Z] = val; break;
      case 130: if (val <= 0.0f) return false; data.maxTravel[AXIS_X] = val; break;
      case 131: if (val <= 0.0f) return false; data.maxTravel[AXIS_Y] = val; break;
      case 132: if (val <= 0.0f) return false; data.maxTravel[AXIS_Z] = val; break;
      case 140: if (val < 0.0f || val > 510.0f) return false; data.sgTripThreshold = (uint16_t)lroundf(val); break;
      case 141: if (val < 100.0f || val > 2000.0f) return false; data.homingRmsMa = (uint16_t)lroundf(val); break;
      case 142: if (val < 100.0f || val > 2000.0f) return false; data.runRmsMa = (uint16_t)lroundf(val); break;
      case 143: if (val < 0.0f || val > 2000.0f) return false; data.stallGraceMs = (uint16_t)lroundf(val); break;
      case 144: {
        int mode = (int)lroundf(val);
        if (mode < 0 || mode > 2) return false;
        data.thetaHomingMode = (uint8_t)mode;
        break;
      }
      case 145: if (val < 200.0f || val > 8000.0f) return false; data.thetaStallSpeed = val; break;
      default:  return false;
    }
    save();
    return true;
  }

  void printAll(Stream& out) const {
    out.print("$3=");   out.println(data.dirInvertMask);
    out.print("$5=");   out.println(data.limitInvert);
    out.print("$20=");  out.println(data.softLimits);
    out.print("$21=");  out.println(data.hardLimits);
    out.print("$22=");  out.println(data.homingEnable);
    out.print("$23=");  out.println(data.homingDirMask);
    out.print("$24=");  out.println(data.homingFeed, 3);
    out.print("$25=");  out.println(data.homingSeek, 3);
    out.print("$26=");  out.println(data.homingDebounceMs);
    out.print("$27=");  out.println(data.homingPullOff, 3);
    out.print("$32=");  out.println(data.laserMode);
    out.print("$100="); out.println(data.stepsPerUnit[AXIS_X], 3);
    out.print("$101="); out.println(data.stepsPerUnit[AXIS_Y], 3);
    out.print("$102="); out.println(data.stepsPerUnit[AXIS_Z], 3);
    out.print("$110="); out.println(data.maxRate[AXIS_X], 3);
    out.print("$111="); out.println(data.maxRate[AXIS_Y], 3);
    out.print("$112="); out.println(data.maxRate[AXIS_Z], 3);
    out.print("$120="); out.println(data.accel[AXIS_X], 3);
    out.print("$121="); out.println(data.accel[AXIS_Y], 3);
    out.print("$122="); out.println(data.accel[AXIS_Z], 3);
    out.print("$130="); out.println(data.maxTravel[AXIS_X], 3);
    out.print("$131="); out.println(data.maxTravel[AXIS_Y], 3);
    out.print("$132="); out.println(data.maxTravel[AXIS_Z], 3);
    out.print("$140="); out.println(data.sgTripThreshold);
    out.print("$141="); out.println(data.homingRmsMa);
    out.print("$142="); out.println(data.runRmsMa);
    out.print("$143="); out.println(data.stallGraceMs);
    out.print("$144="); out.println(data.thetaHomingMode);
    out.print("$145="); out.println(data.thetaStallSpeed, 3);
  }
};
