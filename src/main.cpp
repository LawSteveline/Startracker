#include <Arduino.h>

// HW-702 X axis, verified on this board. Active-low enable.
constexpr uint8_t X_STEP = 5;
constexpr uint8_t X_DIR = 2;
constexpr uint8_t ENABLE = 8;
constexpr uint8_t TRACKING_DIRECTION = LOW;

// 400 steps/rev, 1/32 microstepping, 101.25:1, sidereal day 86164.0905 s.
constexpr uint32_t INTERVAL_US = 66484UL;
constexpr uint32_t FRACTION_NUM = 826500UL;
constexpr uint32_t FRACTION_DEN = 1296000UL;
uint32_t nextStepUs = 0;
uint32_t fraction = 0;

void stepPulse() {
  digitalWrite(X_STEP, HIGH);
  delayMicroseconds(5);
  digitalWrite(X_STEP, LOW);
}

void scheduleNextStep() {
  nextStepUs += INTERVAL_US;
  fraction += FRACTION_NUM;
  if (fraction >= FRACTION_DEN) {
    fraction -= FRACTION_DEN;
    ++nextStepUs;
  }
}

void setup() {
  digitalWrite(ENABLE, HIGH);
  pinMode(ENABLE, OUTPUT);
  pinMode(X_STEP, OUTPUT);
  pinMode(X_DIR, OUTPUT);
  digitalWrite(X_STEP, LOW);
  digitalWrite(X_DIR, TRACKING_DIRECTION);
  Serial.begin(9600);
  Serial.println(F("Nachfuehrung startet in 5 Sekunden"));
  delay(5000);
  digitalWrite(ENABLE, LOW);
  delay(100);
  nextStepUs = micros();
  scheduleNextStep();
  Serial.println(F("Nachfuehrung laeuft"));
}

void loop() {
  if (static_cast<int32_t>(micros() - nextStepUs) >= 0) {
    stepPulse();
    scheduleNextStep();
  }
}
