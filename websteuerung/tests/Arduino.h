#pragma once
#include <stdint.h>
#include <stdlib.h>
#include <string>
#include <deque>
#include <sstream>
#define HIGH 1
#define LOW 0
#define OUTPUT 1
#define F(x) x
extern uint32_t fake_us;
extern int pulse_count;
inline uint32_t micros(){return fake_us;}
inline uint32_t millis(){return fake_us/1000;}
inline void delayMicroseconds(unsigned int n){fake_us+=n;}
inline void pinMode(uint8_t,uint8_t){}
inline void digitalWrite(uint8_t pin,int value){if(pin==5 && value==HIGH) ++pulse_count;}
struct SerialMock {
    std::deque<char> input; std::string output;
    void begin(int){}
    int available(){return (int)input.size();}
    int read(){char c=input.front();input.pop_front();return c;}
    template<class T> void print(T value){std::ostringstream s;s<<value;output+=s.str();}
    template<class T> void println(T value){print(value);output+='\n';}
    void send(const char* s){while(*s)input.push_back(*s++);}
};
extern SerialMock Serial;
