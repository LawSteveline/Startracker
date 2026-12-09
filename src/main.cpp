#include <Arduino.h>

// Some HW-702 boards swap STEP and DIR compared with other V4 shields.
constexpr uint8_t X_STEP = 5;
constexpr uint8_t X_DIR = 2;
constexpr uint8_t ENABLE = 8; // Active low.
constexpr unsigned int levels[] = {995, 500, 300, 200, 140, 100, 70, 45, 25, 4};

void stepPulse(unsigned int lowTime) {
  PORTD |= _BV(PD5);  // Arduino Nano D5
  delayMicroseconds(2);
  PORTD &= ~_BV(PD5);
  delayMicroseconds(lowTime);
}

void setup() {
  digitalWrite(ENABLE, HIGH);
  pinMode(ENABLE, OUTPUT);
  pinMode(X_STEP, OUTPUT);
  pinMode(X_DIR, OUTPUT);
  digitalWrite(X_STEP, LOW);
  digitalWrite(X_DIR, LOW);
  Serial.begin(9600);
  Serial.println("Stufentest startet in 5 Sekunden");
  delay(5000);
  digitalWrite(ENABLE, LOW);
  delay(100);
  for (uint8_t stage = 0; stage < 10; ++stage) {
    Serial.print("Stufe ");
    Serial.println(stage + 1);
    unsigned long start = millis();
    while (millis() - start < 2000UL) stepPulse(levels[stage]);
  }
  Serial.println("Bremsen");
  for (uint16_t i = 0; i < 20000; ++i) {
    unsigned int lowTime = 4U + (unsigned int)(991UL * i / 19999UL);
    stepPulse(lowTime);
  }
  digitalWrite(ENABLE, HIGH);
  Serial.println("Test beendet");
}

void loop() {}
