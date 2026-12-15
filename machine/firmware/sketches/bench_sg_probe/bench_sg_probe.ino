/*
 * bench_sg_probe.ino — Read-only TMC2209 state fingerprint + bounded SG-vs-speed sweep
 *
 * Purpose: determine whether StallGuard4 is armed, and at what velocity, WITHOUT
 * guessing. TCOOLTHRS/SGTHRS are write-only on the TMC2209 (TMCStepper getters
 * return the MCU shadow, not the chip), so armed-state can only be inferred from
 * how SG_RESULT behaves across velocity.
 *
 * Discriminator (sweep output):
 *   SG dead (0/stale) at ALL speeds          -> TCOOLTHRS == 0        (never armed)
 *   SG live even at 300 steps/s              -> TCOOLTHRS == 0xFFFFF  (armed always)
 *   SG dead slow, live above ~1500-2000      -> TCOOLTHRS set sanely
 *
 * SAFETY
 *   - ENABLE_PIN driven HIGH (drivers OFF) before anything else, and on every exit.
 *   - No TMC register WRITES happen unless you explicitly send 'i' or 'w'.
 *   - Motion only on explicit 'g'. Segments alternate direction, so net
 *     displacement stays ~0 and peak excursion is SEG_DEG (default 30 deg).
 *   - Any serial byte during motion aborts, disables drivers, and returns to idle.
 *   - Hard caps: per-segment step budget and a wall-clock ceiling.
 *
 * Commands (115200, newline):
 *   d   Dump readable driver state (no writes, no motion)
 *   g   Run bounded SG-vs-speed sweep (CSV to stdout)
 *   i   Apply firmware-equivalent init (begin + stealthChop + current) -- WRITES
 *   w   Write TCOOLTHRS=<v> / SGTHRS=<v>, e.g. "w t 6000" or "w s 70"  -- WRITES
 *   x   Stop motion, disable drivers
 */

#include <TMCStepper.h>

#define Y_STEP_PIN   3
#define Y_DIR_PIN    6
#define ENABLE_PIN   8   // Active LOW on CNC Shield v3.0

#define DRIVER_ADDR  0b00
#define R_SENSE      0.11f

// theta: 118.666667 steps/deg at 1/8 microstepping
constexpr float  STEPS_PER_DEG = 118.666667f;
constexpr float  SEG_DEG       = 30.0f;
constexpr int32_t SEG_STEPS    = (int32_t)(SEG_DEG * STEPS_PER_DEG); // 3560
constexpr uint32_t SWEEP_MAX_MS = 120000UL;
constexpr uint16_t POLL_MS      = 15;

// Speed staircase (steps/s). Alternating direction per segment.
const float SWEEP_RATES[] = {300.0f, 600.0f, 1200.0f, 2000.0f, 2600.0f};
constexpr uint8_t NUM_RATES = sizeof(SWEEP_RATES) / sizeof(SWEEP_RATES[0]);

TMC2209Stepper driverY(&Serial1, R_SENSE, DRIVER_ADDR);

String inputBuf;
bool initApplied = false;

void driversOff() {
  digitalWrite(ENABLE_PIN, HIGH); // active LOW -> HIGH disables
}

void driversOn() {
  digitalWrite(ENABLE_PIN, LOW);
}

void dumpState(const char* tag) {
  uint32_t gconf      = driverY.GCONF();
  bool     gconfOk    = !driverY.CRCerror;
  uint32_t chopconf   = driverY.CHOPCONF();
  uint32_t drvstatus  = driverY.DRV_STATUS();
  uint32_t ioin       = driverY.IOIN();
  uint16_t sg         = driverY.SG_RESULT();
  uint32_t tstep      = driverY.TSTEP();
  uint8_t  ifcnt      = driverY.IFCNT();
  uint8_t  pwmSum     = driverY.pwm_scale_sum();
  int16_t  pwmAuto    = driverY.pwm_scale_auto();
  bool     readOk     = !driverY.CRCerror;

  Serial.print("--- DUMP ");
  Serial.print(tag);
  Serial.println(" ---");
  Serial.print("ver=0x");       Serial.println(driverY.version(), HEX);
  Serial.print("crc_ok=");      Serial.print(gconfOk ? 1 : 0);
  Serial.print(",");            Serial.println(readOk ? 1 : 0);
  Serial.print("GCONF=0x");     Serial.println(gconf, HEX);
  Serial.print("  pdn_disable=");  Serial.print((gconf >> 6) & 1);
  Serial.print(" mstep_reg=");     Serial.print((gconf >> 7) & 1);
  Serial.print(" en_spreadCycle="); Serial.println((gconf >> 2) & 1);
  Serial.print("CHOPCONF=0x");  Serial.println(chopconf, HEX);
  Serial.print("  toff=");         Serial.print(chopconf & 0x0F);
  Serial.print(" vsense=");        Serial.print((chopconf >> 17) & 1);
  Serial.print(" mres=");          Serial.print((chopconf >> 24) & 0x0F);
  Serial.print(" (microsteps=");   Serial.print(driverY.microsteps());
  Serial.println(")");
  Serial.print("DRV_STATUS=0x"); Serial.println(drvstatus, HEX);
  Serial.print("  cs_actual=");    Serial.print((drvstatus >> 16) & 0x1F);
  Serial.print(" stst=");          Serial.print((drvstatus >> 31) & 1);
  Serial.print(" stealth=");       Serial.print((drvstatus >> 30) & 1);
  Serial.print(" uv_cp=");         Serial.print((drvstatus >> 12) & 1);
  Serial.print(" otpw=");          Serial.print(drvstatus & 1);
  Serial.print(" ot=");            Serial.println((drvstatus >> 1) & 1);
  Serial.print("IOIN=0x");      Serial.println(ioin, HEX);
  Serial.print("  DIAG_pin=");     Serial.print((ioin >> 1) & 1);
  Serial.print(" enn=");           Serial.print(ioin & 1);
  Serial.print(" pdn_uart=");      Serial.println((ioin >> 6) & 1);
  Serial.print("SG_RESULT=");   Serial.println(sg);
  Serial.print("TSTEP=");       Serial.println(tstep);
  Serial.print("IFCNT=");       Serial.println(ifcnt);
  Serial.print("pwm_scale_sum=");  Serial.print(pwmSum);
  Serial.print(" pwm_scale_auto="); Serial.println(pwmAuto);
  Serial.print("shadow_TCOOLTHRS="); Serial.print(driverY.TCOOLTHRS());
  Serial.print(" shadow_SGTHRS=");   Serial.println(driverY.SGTHRS());
  Serial.println("--- END ---");
}

void stepOnce(int8_t dir) {
  digitalWrite(Y_DIR_PIN, dir > 0 ? HIGH : LOW);
  delayMicroseconds(2);
  digitalWrite(Y_STEP_PIN, HIGH);
  delayMicroseconds(3);
  digitalWrite(Y_STEP_PIN, LOW);
}

// Sample buffer: filled during motion WITHOUT serial I/O, dumped afterwards.
// Printing or multi-register reads inside the step loop set the step rate
// instead of measuring it -- one SG_RESULT read per poll is the budget.
constexpr uint16_t MAX_SAMPLES = 800;
uint16_t bufT[MAX_SAMPLES];
uint16_t bufSg[MAX_SAMPLES];
uint8_t  bufOk[MAX_SAMPLES];
uint16_t bufN = 0;

// Returns false if aborted by host.
bool runSegment(uint8_t segIdx, float rate, int8_t dir, uint32_t sweepStartMs) {
  uint32_t intervalUs = (uint32_t)(1000000.0f / rate);
  uint32_t segStart = millis();
  uint32_t lastPoll = segStart;
  bufN = 0;
  int32_t done = 0;
  bool aborted = false;
  const char* why = "";

  for (int32_t i = 0; i < SEG_STEPS; ++i) {
    if (Serial.available()) {
      while (Serial.available()) Serial.read();
      aborted = true; why = "host byte"; break;
    }
    if (millis() - sweepStartMs > SWEEP_MAX_MS) {
      aborted = true; why = "wall-clock ceiling"; break;
    }

    stepOnce(dir);
    delayMicroseconds(intervalUs);
    ++done;

    uint32_t now = millis();
    if (now - lastPoll >= POLL_MS && bufN < MAX_SAMPLES) {
      lastPoll = now;
      uint16_t sg = driverY.SG_RESULT();      // single read -- no printing here
      bufT[bufN]  = (uint16_t)(now - segStart);
      bufSg[bufN] = sg;
      bufOk[bufN] = driverY.CRCerror ? 0 : 1;
      ++bufN;
    }
  }

  uint32_t elapsed = millis() - segStart;
  float achieved = elapsed ? (1000.0f * (float)done / (float)elapsed) : 0.0f;

  // Post-motion telemetry (safe to be slow now).
  uint32_t tstep = driverY.TSTEP();
  uint8_t  pwmS  = driverY.pwm_scale_sum();
  int16_t  pwmA  = driverY.pwm_scale_auto();
  uint32_t ioin  = driverY.IOIN();

  Serial.print("# seg="); Serial.print(segIdx);
  Serial.print(" cmd_rate="); Serial.print(rate, 0);
  Serial.print(" achieved_rate="); Serial.print(achieved, 0);
  Serial.print(" steps="); Serial.print(done);
  Serial.print(" ms="); Serial.print(elapsed);
  Serial.print(" tstep_end="); Serial.print(tstep);
  Serial.print(" pwm_sum="); Serial.print(pwmS);
  Serial.print(" pwm_auto="); Serial.print(pwmA);
  Serial.print(" diag="); Serial.println((ioin >> 1) & 1);

  for (uint16_t k = 0; k < bufN; ++k) {
    Serial.print(bufT[k]);   Serial.print(',');
    Serial.print(segIdx);    Serial.print(',');
    Serial.print(rate, 0);   Serial.print(',');
    Serial.print(achieved, 0); Serial.print(',');
    Serial.print(dir);       Serial.print(',');
    Serial.print(bufSg[k]);  Serial.print(',');
    Serial.println(bufOk[k]);
  }

  if (aborted) { Serial.print("# ABORT ("); Serial.print(why); Serial.println(")"); }
  return !aborted;
}

void runSweep() {
  Serial.println("# sweep start -- send any byte to abort");
  Serial.println("t_ms,seg,cmd_rate,achieved_rate,dir,sg,crc_ok");

  driversOn();
  delay(50);

  uint32_t startMs = millis();
  bool completed = true;
  for (uint8_t s = 0; s < NUM_RATES; ++s) {
    int8_t dir = (s % 2 == 0) ? 1 : -1;  // alternate -> net displacement ~0
    if (!runSegment(s, SWEEP_RATES[s], dir, startMs)) { completed = false; break; }
    delay(120); // let things settle between segments
  }

  driversOff();
  Serial.println(completed ? "# sweep complete" : "# sweep aborted");
  Serial.println("# drivers DISABLED");
}

void applyFirmwareInit() {
  Serial.println("# applying firmware-equivalent init (WRITES)");
  driverY.begin();
  driverY.toff(4);
  driverY.blank_time(24);
  driverY.rms_current(600);
  driverY.microsteps(8);
  driverY.en_spreadCycle(false);
  driverY.pwm_autoscale(true);
  driverY.TPWMTHRS(0);
  initApplied = true;
  Serial.println("# init applied (TCOOLTHRS/SGTHRS deliberately NOT touched)");
}

void handleWrite(const String& arg) {
  // "t 6000" or "s 70"
  if (arg.length() < 3) { Serial.println("# usage: w t <val> | w s <val>"); return; }
  char which = arg[0];
  long v = arg.substring(2).toInt();
  if (which == 't') {
    driverY.TCOOLTHRS((uint32_t)v);
    Serial.print("# TCOOLTHRS <- "); Serial.println(v);
  } else if (which == 's') {
    driverY.SGTHRS((uint8_t)constrain(v, 0, 255));
    Serial.print("# SGTHRS <- "); Serial.println(v);
  } else {
    Serial.println("# usage: w t <val> | w s <val>");
  }
}

void printMenu() {
  Serial.println("# commands: d=dump  g=sweep  i=init(WRITES)  w t|s <v>=write  x=off");
}

void setup() {
  // Drivers OFF first, before anything else touches the bus.
  pinMode(ENABLE_PIN, OUTPUT);
  driversOff();
  pinMode(Y_STEP_PIN, OUTPUT);
  pinMode(Y_DIR_PIN, OUTPUT);
  digitalWrite(Y_STEP_PIN, LOW);

  Serial.begin(115200);
  Serial1.begin(115200);
  delay(300);

  Serial.println("# bench_sg_probe -- drivers DISABLED, no writes performed");
  // Dump BEFORE any write so retained register state is preserved as evidence.
  dumpState("pre-init (chip state as left by previous software)");
  printMenu();
}

void loop() {
  while (Serial.available()) {
    char c = (char)Serial.read();
    if (c == '\r') continue;
    if (c != '\n') {
      if (inputBuf.length() < 32) inputBuf += c;
      continue;
    }
    inputBuf.trim();
    if (inputBuf.length() == 0) { inputBuf = ""; continue; }

    char cmd = inputBuf[0];
    if (cmd == 'd') {
      dumpState(initApplied ? "post-init" : "pre-init");
    } else if (cmd == 'g') {
      runSweep();
    } else if (cmd == 'i') {
      applyFirmwareInit();
      dumpState("post-init");
    } else if (cmd == 'w') {
      handleWrite(inputBuf.substring(2));
    } else if (cmd == 'x') {
      driversOff();
      Serial.println("# drivers DISABLED");
    } else {
      printMenu();
    }
    inputBuf = "";
  }
}
