#include <cassert>
#include <iostream>
#include "Arduino.h"
uint32_t fake_us=0;
int pulse_count=0;
SerialMock Serial;
#include "../steuerung.ino.cpp"
void command(const char* value){Serial.send(value);loop();}
void advance(uint32_t us){fake_us+=us;loop();}
int main(){
    setup(); assert(!running);
    command("M0,3,42\n"); assert(running);
    for(int i=0;i<3;i++)advance(10001);
    assert(!running && moveDone==3 && moveState=='D' && pulse_count==3);
    Serial.output.clear(); command("H\n"); assert(Serial.output=="D,42,3,3\n");
    command("M1,10,43\n"); advance(10001); command("S\n");
    assert(!running && moveState=='A' && moveDone==1);
    command("M0,200001,44\n"); assert(!running);
    command("M0,5,45\n"); advance(3001000); assert(!running && moveState=='A');
    command("M0,600,46\n"); assert(intervalUs==10000); uint32_t first=intervalUs;
    for(int i=0;i<250;i++){ command("H\n"); advance(intervalUs+10); }
    assert(intervalUs==2000 && intervalUs<first);
    for(int i=0;i<200;i++){ command("H\n"); advance(intervalUs+10); }
    assert(intervalUs>2000);
    while(running){ command("H\n"); advance(intervalUs+10); }
    assert(moveDone==600 && moveState=='D');
    command("G00\n"); assert(intervalUs==66485); command("S\n");
    std::cout << "OK: step count, smooth acceleration and deceleration, slow rate, stop, watchdog\n";
}
