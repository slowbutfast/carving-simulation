#pragma once
/*
 * gcode_parser.h — GRBL 1.1 compatible command & G-code parser for carver_r4
 *
 * Implements the exact command surface expected by machine/grbl_settings.py,
 * machine/postprocess.py, machine/sender.py, and machine/calibrate.py:
 *   $$, $n=v, $I, $G, $X, $H, $J=, $SG,
 *   G0, G1 (G93 inverse-time & G94 mm/min), G4 P<s>, G10 L20 P1,
 *   G21, G90, G91, G93, G94, G54, M2, M3 S<n>, M5.
 */

#include <Arduino.h>
#include <ctype.h>
#include <stdlib.h>
#include <string.h>
#include "config.h"
#include "settings.h"
#include "motion.h"
#include "homing.h"
#include "tmc_uart.h"
#include "servo_ctrl.h"

enum ControllerState : uint8_t {
  STATE_IDLE  = 0,
  STATE_RUN   = 1,
  STATE_HOLD  = 2,
  STATE_ALARM = 3,
  STATE_HOME  = 4
};

class GcodeParser {
public:
  void begin(
    SettingsStore* s,
    MotionEngine* m,
    HomingController* h,
    TmcUartController* t,
    ServoController* sv
  ) {
    settings = s;
    motion = m;
    homing = h;
    tmc = t;
    servo = sv;
    resetModalState();
  }

  void resetModalState() {
    absoluteMode = true;
    inverseTimeMode = false;
    feedRate = 1000.0f;
    for (uint8_t i = 0; i < NUM_AXES; ++i) {
      wco[i] = 0.0f;
    }
    hardLimitLocked = false;
    state = (settings->data.homingEnable != 0) ? STATE_ALARM : STATE_IDLE;
  }

  void onHardLimitDetected(Stream& out) {
    hardLimitLocked = true;
    state = STATE_ALARM;
    out.println("ALARM:1");
  }

  void printStatusReport(Stream& out) {
    float mpos[NUM_AXES];
    motion->getMachinePos(mpos);

    const char* name = "Idle";
    if (state == STATE_ALARM) name = "Alarm";
    else if (state == STATE_HOME) name = "Home";
    else if (motion->isFeedHold()) name = "Hold:0";
    else if (!motion->isIdle()) name = "Run";

    out.print('<');
    out.print(name);
    out.print("|MPos:");
    out.print(mpos[AXIS_X], 3); out.print(',');
    out.print(mpos[AXIS_Y], 3); out.print(',');
    out.print(mpos[AXIS_Z], 3);
    out.print("|FS:0,");
    out.print((int)lroundf(servo->getLastS()));

    uint8_t pn = motion->readLimitMask();
    if (pn != 0) {
      out.print("|Pn:");
      if (pn & (1 << AXIS_X)) out.print('X');
      if (pn & (1 << AXIS_Y)) out.print('Y');
      if (pn & (1 << AXIS_Z)) out.print('Z');
    }
    out.println('>');
  }

  void processLine(const char* rawLine, Stream& out) {
    // Strip leading/trailing whitespace and comments (semicolon or parentheses)
    char buf[SERIAL_LINE_MAX];
    size_t n = 0;
    bool inParen = false;
    for (size_t i = 0; rawLine[i] != '\0' && n + 1 < sizeof(buf); ++i) {
      char c = rawLine[i];
      if (c == ';') break;
      if (c == '(') { inParen = true; continue; }
      if (c == ')') { inParen = false; continue; }
      if (inParen) continue;
      buf[n++] = c;
    }
    buf[n] = '\0';

    // Trim whitespace
    char* line = buf;
    while (*line && isspace((unsigned char)*line)) ++line;
    size_t len = strlen(line);
    while (len > 0 && isspace((unsigned char)line[len - 1])) {
      line[--len] = '\0';
    }
    if (len == 0) {
      out.println("ok");
      return;
    }

    // Hard-limit lock blocks every line until soft reset (0x18), matching GRBL protocol.c
    if (hardLimitLocked) {
      out.println("error:9");
      return;
    }

    if (line[0] == '$') {
      handleSystemCommand(line, out);
      return;
    }

    if (state == STATE_ALARM) {
      out.println("error:9");
      return;
    }

    handleGcodeLine(line, out);
  }

private:
  SettingsStore* settings = nullptr;
  MotionEngine* motion = nullptr;
  HomingController* homing = nullptr;
  TmcUartController* tmc = nullptr;
  ServoController* servo = nullptr;

  ControllerState state = STATE_ALARM;
  bool hardLimitLocked = false;
  bool absoluteMode = true;
  bool inverseTimeMode = false;
  float feedRate = 1000.0f;
  float wco[NUM_AXES] = {0.0f, 0.0f, 0.0f};

  bool checkSoftLimits(const float mTarget[NUM_AXES]) const {
    if (settings->data.softLimits == 0) return true;
    const CarverSettings& s = settings->data;
    for (uint8_t i = 0; i < NUM_AXES; ++i) {
      bool homeToMin = ((s.homingDirMask >> i) & 0x01) != 0;
      float lo = homeToMin ? -2.0f : -(s.maxTravel[i] + 2.0f);
      float hi = homeToMin ? (s.maxTravel[i] + 2.0f) : 2.0f;
      if (mTarget[i] < lo || mTarget[i] > hi) return false;
    }
    return true;
  }

  void handleSystemCommand(const char* line, Stream& out) {
    if (strcmp(line, "$$") == 0) {
      settings->printAll(out);
      out.println("ok");
      return;
    }
    if (strcmp(line, "$I") == 0) {
      out.println(CARVER_VERSION_STR);
      out.println("ok");
      return;
    }
    if (strcmp(line, "$G") == 0) {
      out.print("[GC:G0 G54 G21 ");
      out.print(absoluteMode ? "G90 " : "G91 ");
      out.print(inverseTimeMode ? "G93 " : "G94 ");
      out.println(servo->isAttached() ? "M3]" : "M5]");
      out.println("ok");
      return;
    }
    if (strcmp(line, "$#") == 0) {
      out.print("[G54:");
      out.print(wco[AXIS_X], 3); out.print(',');
      out.print(wco[AXIS_Y], 3); out.print(',');
      out.print(wco[AXIS_Z], 3); out.println(']');
      out.println("ok");
      return;
    }
    if (strcmp(line, "$SG") == 0) {
      uint8_t ver = tmc->readVersion();
      uint16_t sg = (ver == TMC_EXPECTED_VERSION) ? tmc->readSgResult() : 0;
      out.print("[TMC:VER=0x");
      if (ver < 0x10) out.print('0');
      out.print(ver, HEX);
      out.print(" SG="); out.print(sg);
      out.print(" THR="); out.print(settings->data.sgTripThreshold);
      out.println(']');
      out.println("ok");
      return;
    }
    if (strcmp(line, "$X") == 0) {
      state = STATE_IDLE;
      out.println("ok");
      return;
    }
    if (strcmp(line, "$H") == 0) {
      if (settings->data.homingEnable == 0) {
        out.println("error:5");
        return;
      }
      state = STATE_HOME;
      bool ok = homing->runAll(*settings, *motion, *tmc);
      if (!ok) {
        state = STATE_ALARM;
        out.println("ALARM:9");
        return;
      }
      state = STATE_IDLE;
      out.println("ok");
      return;
    }
    if (strncmp(line, "$J=", 3) == 0) {
      if (state == STATE_ALARM) {
        out.println("error:9");
        return;
      }
      handleJog(line + 3, out);
      return;
    }
    if (strcmp(line, "$RST=$") == 0) {
      settings->loadDefaults();
      settings->save();
      out.println("ok");
      return;
    }

    // $n=value setting write
    const char* eq = strchr(line + 1, '=');
    if (eq != nullptr) {
      int key = atoi(line + 1);
      float val = (float)atof(eq + 1);
      if (settings->setSetting(key, val)) {
        if (key == 142) tmc->setCurrentMa(settings->data.runRmsMa);
        out.println("ok");
      } else {
        out.println("error:3");
      }
      return;
    }
    out.println("error:3");
  }

  void handleJog(const char* body, Stream& out) {
    bool incremental = false;
    bool hasAxis[NUM_AXES] = {false, false, false};
    float wordVal[NUM_AXES] = {0.0f, 0.0f, 0.0f};
    float jogFeed = settings->data.homingSeek;

    const char* p = body;
    while (*p) {
      while (*p && isspace((unsigned char)*p)) ++p;
      if (!*p) break;
      char letter = (char)toupper((unsigned char)*p++);
      char* endp = nullptr;
      float val = strtof(p, &endp);
      if (endp == p) { out.println("error:20"); return; }
      p = endp;
      if (letter == 'G') {
        int g = (int)lroundf(val);
        if (g == 91) incremental = true;
        else if (g == 90) incremental = false;
      } else if (letter == 'X') { hasAxis[AXIS_X] = true; wordVal[AXIS_X] = val; }
      else if (letter == 'Y')   { hasAxis[AXIS_Y] = true; wordVal[AXIS_Y] = val; }
      else if (letter == 'Z')   { hasAxis[AXIS_Z] = true; wordVal[AXIS_Z] = val; }
      else if (letter == 'F')   { jogFeed = val; }
    }

    float target[NUM_AXES];
    motion->getPlannedPos(target);
    float maxDelta = 0.0f;
    for (uint8_t i = 0; i < NUM_AXES; ++i) {
      if (!hasAxis[i]) continue;
      float next = incremental ? (target[i] + wordVal[i]) : (wordVal[i] + wco[i]);
      float d = fabsf(next - target[i]);
      if (d > maxDelta) maxDelta = d;
      target[i] = next;
    }
    if (!checkSoftLimits(target)) {
      out.println("ALARM:2");
      return;
    }
    float duration = (jogFeed > 0.0f && maxDelta > 0.0f) ? (maxDelta / (jogFeed / 60.0f)) : 0.0f;
    if (!motion->queueLinearMove(target, duration, true)) {
      out.println("ALARM:1");
      return;
    }
    motion->waitUntilIdle();
    if (motion->isHardLimitTripped()) {
      onHardLimitDetected(out);
      return;
    }
    out.println("ok");
  }

  void handleGcodeLine(const char* line, Stream& out) {
    int motionCode = -1; // 0=G0, 1=G1, 4=G4, 10=G10
    bool hasAxis[NUM_AXES] = {false, false, false};
    float axisVal[NUM_AXES] = {0.0f, 0.0f, 0.0f};
    bool hasF = false, hasP = false, hasS = false;
    float fVal = 0.0f, pVal = 0.0f, sVal = 0.0f;
    int mCode = -1;
    int lVal = -1;

    const char* p = line;
    while (*p) {
      while (*p && isspace((unsigned char)*p)) ++p;
      if (!*p) break;
      char letter = (char)toupper((unsigned char)*p++);
      char* endp = nullptr;
      float val = strtof(p, &endp);
      if (endp == p) { out.println("error:2"); return; }
      p = endp;

      switch (letter) {
        case 'G': {
          int g = (int)lroundf(val);
          if (g == 0 || g == 1 || g == 4 || g == 10) motionCode = g;
          else if (g == 90) absoluteMode = true;
          else if (g == 91) absoluteMode = false;
          else if (g == 93) inverseTimeMode = true;
          else if (g == 94) inverseTimeMode = false;
          // G21 (mm), G54 (work coord 1) accepted as defaults
          break;
        }
        case 'M': mCode = (int)lroundf(val); break;
        case 'X': hasAxis[AXIS_X] = true; axisVal[AXIS_X] = val; break;
        case 'Y': hasAxis[AXIS_Y] = true; axisVal[AXIS_Y] = val; break;
        case 'Z': hasAxis[AXIS_Z] = true; axisVal[AXIS_Z] = val; break;
        case 'F': hasF = true; fVal = val; break;
        case 'P': hasP = true; pVal = val; break;
        case 'S': hasS = true; sVal = val; break;
        case 'L': lVal = (int)lroundf(val); break;
        default: break;
      }
    }

    if (mCode == 3) {
      float targetS = hasS ? sVal : servo->getLastS();
      motion->queueServo(targetS);
    } else if (mCode == 5) {
      motion->queueServo(-1.0f);
    }

    if (motionCode == 10 && lVal == 20) {
      // G10 L20 P1 X.. Y.. Z.. -> set work coordinate offset so current pose = given words
      motion->waitUntilIdle();
      float mpos[NUM_AXES];
      motion->getMachinePos(mpos);
      for (uint8_t i = 0; i < NUM_AXES; ++i) {
        if (hasAxis[i]) {
          wco[i] = mpos[i] - axisVal[i];
        }
      }
      out.println("ok");
      return;
    }

    if (motionCode == 4) {
      if (hasP && pVal > 0.0f) {
        motion->queueDwell(pVal);
      }
      out.println("ok");
      return;
    }

    bool anyAxis = hasAxis[AXIS_X] || hasAxis[AXIS_Y] || hasAxis[AXIS_Z];
    if (motionCode == 1 && !anyAxis) {
      // Matches GRBL STATUS_GCODE_NO_AXIS_WORDS (error:26)
      out.println("error:26");
      return;
    }

    if ((motionCode == 0 || motionCode == 1) && anyAxis) {
      float target[NUM_AXES];
      motion->getPlannedPos(target);
      float dist = 0.0f;
      for (uint8_t i = 0; i < NUM_AXES; ++i) {
        if (!hasAxis[i]) continue;
        float next = absoluteMode ? (axisVal[i] + wco[i]) : (target[i] + axisVal[i]);
        float d = next - target[i];
        dist += d * d;
        target[i] = next;
      }
      dist = sqrtf(dist);

      if (!checkSoftLimits(target)) {
        out.println("ALARM:2");
        return;
      }

      if (motionCode == 0) {
        // Rapid: trapezoidal ramp at axis max rates; servo stays held because $32=0
        if (!motion->queueLinearMove(target, 0.0f, true)) {
          onHardLimitDetected(out);
          return;
        }
      } else {
        float duration = 0.0f;
        if (inverseTimeMode) {
          if (!hasF || fVal <= 0.0f) { out.println("error:22"); return; }
          duration = 60.0f / fVal;
        } else {
          if (hasF && fVal > 0.0f) feedRate = fVal;
          duration = (feedRate > 0.0f) ? (dist / (feedRate / 60.0f)) : 0.0f;
        }
        if (!motion->queueLinearMove(target, duration, false)) {
          onHardLimitDetected(out);
          return;
        }
      }
    }

    if (mCode == 2) {
      motion->waitUntilIdle();
    }
    out.println("ok");
  }
};
