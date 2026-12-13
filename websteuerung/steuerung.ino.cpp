#include <Arduino.h>
const uint8_t STEP_PIN=5, DIR_PIN=2, ENABLE_PIN=8;
bool running=false; uint32_t lastHeartbeat=0, nextStep=0; unsigned long intervalUs=66485; char buffer[40]; uint8_t pos=0;
void stopMotor(){ running=false; digitalWrite(ENABLE_PIN,HIGH); digitalWrite(STEP_PIN,LOW); }
void setup(){ digitalWrite(ENABLE_PIN,HIGH); pinMode(ENABLE_PIN,OUTPUT); pinMode(STEP_PIN,OUTPUT); pinMode(DIR_PIN,OUTPUT); Serial.begin(9600); stopMotor(); Serial.println(F("READY")); }
void loop(){
  while(Serial.available()) { char c=Serial.read(); if(c=='\n') { buffer[pos]=0; pos=0;
    if(buffer[0]=='H') { lastHeartbeat=millis(); Serial.println(running ? F("RUN") : F("STOP")); }
    else if(buffer[0]=='S') { stopMotor(); Serial.println(F("STOP")); }
    else if(buffer[0]=='G' && (buffer[1]=='0'||buffer[1]=='1') && (buffer[2]=='0'||buffer[2]=='1')) { intervalUs=buffer[2]=='1'?2000UL:66485UL; digitalWrite(DIR_PIN,buffer[1]=='1'?HIGH:LOW); lastHeartbeat=millis(); digitalWrite(ENABLE_PIN,LOW); nextStep=micros()+intervalUs; running=true; Serial.println(F("RUN")); }
  } else if(c!='\r' && pos<sizeof(buffer)-1) buffer[pos++]=c; else if(pos>=sizeof(buffer)-1) pos=0; }
  if(running && millis()-lastHeartbeat>3000) stopMotor();
  if(running && (int32_t)(micros()-nextStep)>=0){ digitalWrite(STEP_PIN,HIGH); delayMicroseconds(5); digitalWrite(STEP_PIN,LOW); nextStep=micros()+intervalUs; }
}
