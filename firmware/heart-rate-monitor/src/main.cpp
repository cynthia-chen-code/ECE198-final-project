#include <Wire.h>
#include "MAX30105.h"
#include "heartRate.h"
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>

// ---- Tuning ----
const long FINGER_MIN   = 20000;
const byte MIN_BEATS    = 2;
const long BEAT_TIMEOUT = 5000;
const int  BPM_MIN      = 35;
const int  BPM_MAX      = 210;
// ----------------

Adafruit_SSD1306 display(128, 64, &Wire, -1, 400000, 400000);
MAX30105 sensor;

const byte RATE_SIZE = 4;
byte rates[RATE_SIZE];
byte rateSpot = 0;
byte beatCount = 0;
long lastBeat = 0;
int bpmAvg = 0;
unsigned long totalBeats = 0;   // every beat the detector fires, for debugging
unsigned long lastPrint = 0;

void setup() {
  Serial.begin(115200);
  unsigned long t = millis();
  while (!Serial && millis() - t < 2000) {}

  Wire.begin();
  display.begin(SSD1306_SWITCHCAPVCC, 0x3C);
  sensor.begin(Wire, I2C_SPEED_FAST);
  sensor.setup();

  display.clearDisplay();
  display.setTextColor(SSD1306_WHITE);
  display.setTextSize(2);
  display.setCursor(0, 0);
  display.println("HR Monitor");
  display.display();
  Serial.println("HR v7");
}

void loop() {
  long ir = sensor.getIR();

  if (checkForBeat(ir)) {
    totalBeats++;
    long now = millis();
    if (lastBeat != 0) {
      float bpm = 60000.0 / (now - lastBeat);
      if (bpm > BPM_MIN && bpm < BPM_MAX) {
        rates[rateSpot++] = (byte)bpm;
        rateSpot %= RATE_SIZE;
        if (beatCount < RATE_SIZE) beatCount++;
        int sum = 0;
        for (byte i = 0; i < beatCount; i++) sum += rates[i];
        bpmAvg = sum / beatCount;
      }
    }
    lastBeat = now;
  }

  if (millis() - lastPrint >= 1000) {
    lastPrint = millis();
    bool fingerOn   = ir > FINGER_MIN;
    bool recentBeat = lastBeat != 0 && (millis() - lastBeat) < BEAT_TIMEOUT;
    bool enough     = beatCount >= MIN_BEATS;
    int quality = (fingerOn && recentBeat && enough) ? 1 : 0;

    Serial.print(millis());
    Serial.print(",");
    Serial.print(quality ? bpmAvg : 0);
    Serial.print(",");
    Serial.println(quality);

    display.clearDisplay();
    display.setTextColor(SSD1306_WHITE);
    display.setTextSize(1);
    display.setCursor(0, 0);
    if (quality) display.print("Signal OK");
    else if (fingerOn) display.print("Reading...");
    else display.print("Place finger");
    display.setCursor(0, 55);
    display.print("IR ");
    display.print(ir / 1000);
    display.print("k  beats ");
    display.print(totalBeats);

    display.setTextSize(4);
    display.setCursor(0, 16);
    if (quality) display.print(bpmAvg);
    else display.print("--");
    display.display();
  }
}
