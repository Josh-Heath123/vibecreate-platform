#include <Arduino.h>
#include <ESP32Servo.h>
#include <Adafruit_SHT31.h>

Servo servo;
Adafruit_SHT31 sht31;

void setup() {
  Serial.begin(115200);
  servo.attach(18);
  sht31.begin(0x44);
}

void loop() {
  servo.write(90);
  delay(1000);
}
