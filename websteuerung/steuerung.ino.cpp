#include <Arduino.h>
const uint8_t STEP_PIN=5, DIR_PIN=2, ENABLE_PIN=8;
bool running=false; uint32_t lastHeartbeat=0, nextStep=0; unsigned long intervalUs=66485; char buffer[40]; uint8_t pos=0;
bool finiteMove=false; bool rampFast=false; uint16_t rampSteps=0; char moveState='I'; uint32_t moveId=0, moveDone=0, moveTarget=0;
const uint32_t RAMP_START_US=10000UL, RAMP_FAST_US=2000UL, RAMP_LENGTH=250UL;
uint32_t rampInterval(uint32_t n){ if(n>RAMP_LENGTH)n=RAMP_LENGTH; return RAMP_START_US-(RAMP_START_US-RAMP_FAST_US)*n/RAMP_LENGTH; }
void stopMotor(){ running=false; digitalWrite(ENABLE_PIN,HIGH); digitalWrite(STEP_PIN,LOW); }
void setup(){ digitalWrite(ENABLE_PIN,HIGH); pinMode(ENABLE_PIN,OUTPUT); pinMode(STEP_PIN,OUTPUT); pinMode(DIR_PIN,OUTPUT); Serial.begin(9600); stopMotor(); Serial.println(F("READY")); }
void loop(){
  while(Serial.available()) { char c=Serial.read(); if(c=='\n') { buffer[pos]=0; pos=0;
    if(buffer[0]=='V') { Serial.println(F("VER,1")); }
    else if(buffer[0]=='H') { lastHeartbeat=millis(); if(moveState!='I'){ Serial.print(moveState); Serial.print(','); Serial.print(moveId); Serial.print(','); Serial.print(moveDone); Serial.print(','); Serial.println(moveTarget); } else Serial.println(running ? F("RUN") : F("STOP")); }
    else if(buffer[0]=='S') { if(finiteMove) moveState='A'; finiteMove=false; stopMotor(); Serial.println(F("STOP")); }
    else if(buffer[0]=='G' && (buffer[1]=='0'||buffer[1]=='1') && (buffer[2]=='0'||buffer[2]=='1')) { finiteMove=false; moveState='I'; rampFast=buffer[2]=='1'; rampSteps=0; intervalUs=rampFast?RAMP_START_US:66485UL; digitalWrite(DIR_PIN,buffer[1]=='1'?HIGH:LOW); lastHeartbeat=millis(); digitalWrite(ENABLE_PIN,LOW); nextStep=micros()+intervalUs; running=true; Serial.println(F("RUN")); }
    else if(buffer[0]=='M' && (buffer[1]=='0'||buffer[1]=='1') && buffer[2]==',') { char* end; unsigned long n=strtoul(buffer+3,&end,10); if(*end==',') { char* finish; unsigned long id=strtoul(end+1,&finish,10); if(!*finish && n>0 && n<=200000UL && id>0 && !running) { moveId=id; moveDone=0; moveTarget=n; moveState='M'; finiteMove=true; rampFast=true; rampSteps=0; intervalUs=RAMP_START_US; digitalWrite(DIR_PIN,buffer[1]=='1'?HIGH:LOW); lastHeartbeat=millis(); digitalWrite(ENABLE_PIN,LOW); nextStep=micros()+intervalUs; running=true; } } }
  } else if(c!='\r' && pos<sizeof(buffer)-1) buffer[pos++]=c; else if(pos>=sizeof(buffer)-1) pos=0; }
  if(running && millis()-lastHeartbeat>3000) { if(finiteMove) moveState='A'; finiteMove=false; stopMotor(); }
  if(running && (int32_t)(micros()-nextStep)>=0){ digitalWrite(STEP_PIN,HIGH); delayMicroseconds(5); digitalWrite(STEP_PIN,LOW); if(finiteMove && ++moveDone>=moveTarget){ moveState='D'; finiteMove=false; stopMotor(); } else { if(rampFast){ if(rampSteps<RAMP_LENGTH) ++rampSteps; uint32_t n=rampSteps; if(finiteMove && moveTarget-moveDone<n) n=moveTarget-moveDone; intervalUs=rampInterval(n); } nextStep=micros()+intervalUs; } }
}
