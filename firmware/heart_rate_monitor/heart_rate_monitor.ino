#include <Wire.h>
#include "MAX30105.h"
#include "heartRate.h"
//need to include header files later

MAX30105 sensor;

const byte RATE_SIZE = 4;
byte rates[RATE_SIZE];
byte rateSpot = 0;
byte beatCount = 0;
long lastBeat = 0;
int bpmAvg = 0;
unsigned long lastPrint = 0;

void setup() {
  Serial.begin(115200);
  Wire.begin();
  if (!sensor.begin(Wire, I2C_SPEED_FAST)) {
    Serial.println("Sensor not found");
    while (1);
  }
  sensor.setup();
}

void loop() {
  long ir = sensor.getIR();

  if (checkForBeat(ir)) {
    long delta = millis() - lastBeat;
    lastBeat = millis();
    float bpm = 60.0 / (delta / 1000.0);
    if (bpm > 40 && bpm < 200) {
      rates[rateSpot++] = (byte)bpm;
      rateSpot %= RATE_SIZE;
      if (beatCount < RATE_SIZE) beatCount++;
      int sum = 0;
      for (byte i = 0; i < RATE_SIZE; i++) sum += rates[i];
      bpmAvg = sum / RATE_SIZE;
    }
  }

  if (millis() - lastPrint >= 1000) {
    lastPrint = millis();
    bool fingerOn = ir > 50000;
    bool recentBeat = (millis() - lastBeat) < 3000;
    bool warmedUp = beatCount >= RATE_SIZE;
    int quality = (fingerOn && recentBeat && warmedUp) ? 1 : 0;

    Serial.print(millis());
    Serial.print(",");
    Serial.print(quality ? bpmAvg : 0);
    Serial.print(",");
    Serial.println(quality);
  }
}

