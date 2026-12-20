// Smart Temperature Monitor - Arduino side (version 2: adjustable alarm limit)
// Wiring (from the project notes):
//   LCD 16x2 : RS=2, E=3, D4=4, D5=5, D6=6, D7=7
//   Green LED: pin 8      Red LED: pin 9      Buzzer: pin 12
//   Thermistor 10k NTC: 5V -> thermistor -> A0 -> 10k resistor -> GND
//
// Sends one line per second to the laptop over USB:  T:24.3,A:0,L:40.0
//   T = temperature in Celsius, A = 1 when alarm (buzzer) is ON, L = alarm limit in Celsius
//
// The laptop can change the alarm limit by sending a line like:  L:45.0
// The new limit (30 to 60 C) is saved in EEPROM, so it is remembered after power off.

#include <LiquidCrystal.h>
#include <EEPROM.h>

LiquidCrystal lcd(2, 3, 4, 5, 6, 7);   // RS, E, D4, D5, D6, D7

const int GREEN_LED = 8;
const int RED_LED   = 9;
const int BUZZER    = 12;
const int THERM_PIN = A0;

// Thermistor settings
const float SERIES_R  = 10000.0;  // the 10k resistor to GND
const float NOMINAL_R = 10000.0;  // thermistor resistance at 25 C
const float NOMINAL_T = 25.0;
const float BETA      = 3950.0;   // change if readings are off (3435 / 3950 / 4050)

// Alarm limit (can be changed from the laptop)
float limitC = 40.0;              // default limit, buzzer turns ON at this temperature
const float HYST_C    = 1.0;      // turns OFF again 1 degree below the limit
const float LIMIT_MIN = 30.0;
const float LIMIT_MAX = 60.0;

// EEPROM storage of the limit
const int EE_FLAG = 0;            // holds 0xA5 when a limit has been saved
const int EE_VAL  = 1;            // the saved float

bool alarmOn = false;
char cmd[16];
byte cmdLen = 0;

void loadLimit() {
  if (EEPROM.read(EE_FLAG) == 0xA5) {
    float v;
    EEPROM.get(EE_VAL, v);
    if (v >= LIMIT_MIN && v <= LIMIT_MAX) limitC = v;
  }
}

void saveLimit(float v) {
  limitC = v;
  EEPROM.put(EE_VAL, v);
  EEPROM.update(EE_FLAG, 0xA5);
}

// Reads commands from the laptop, for example "L:45.0"
void handleSerial() {
  while (Serial.available()) {
    char ch = Serial.read();
    if (ch == '\n' || ch == '\r') {
      if (cmdLen > 2 && cmd[0] == 'L' && cmd[1] == ':') {
        cmd[cmdLen] = 0;
        float v = atof(cmd + 2);
        if (v >= LIMIT_MIN && v <= LIMIT_MAX) saveLimit(v);
      }
      cmdLen = 0;
    } else if (cmdLen < sizeof(cmd) - 1) {
      cmd[cmdLen++] = ch;
    }
  }
}

float readTempC() {
  long sum = 0;
  for (int i = 0; i < 20; i++) {
    sum += analogRead(THERM_PIN);
    delay(5);
  }
  float adc = sum / 20.0;
  if (adc < 1 || adc > 1022) return NAN;               // sensor wire problem
  float r = SERIES_R * (1023.0 / adc - 1.0);           // thermistor resistance
  float k = 1.0 / (1.0 / (NOMINAL_T + 273.15) + log(r / NOMINAL_R) / BETA);
  return k - 273.15;
}

void waitAndListen() {            // about 0.9 s, while still listening to the laptop
  for (int i = 0; i < 9; i++) {
    handleSerial();
    delay(100);
  }
}

void setup() {
  Serial.begin(9600);
  lcd.begin(16, 2);
  pinMode(GREEN_LED, OUTPUT);
  pinMode(RED_LED, OUTPUT);
  pinMode(BUZZER, OUTPUT);
  loadLimit();
  lcd.setCursor(0, 0);
  lcd.print("Temperature     ");
}

void loop() {
  handleSerial();
  float c = readTempC();

  if (isnan(c)) {
    digitalWrite(GREEN_LED, LOW);
    digitalWrite(RED_LED, LOW);
    digitalWrite(BUZZER, LOW);
    lcd.setCursor(0, 1);
    lcd.print("Sensor error    ");
    Serial.println("E:1");
    waitAndListen();
    return;
  }

  float f = c * 9.0 / 5.0 + 32.0;

  if (!alarmOn && c >= limitC) alarmOn = true;
  else if (alarmOn && c <= limitC - HYST_C) alarmOn = false;

  digitalWrite(RED_LED, alarmOn ? HIGH : LOW);
  digitalWrite(GREEN_LED, alarmOn ? LOW : HIGH);
  digitalWrite(BUZZER, alarmOn ? HIGH : LOW);

  lcd.setCursor(0, 0);
  lcd.print("Temperature     ");
  lcd.setCursor(0, 1);
  lcd.print(c, 1);
  lcd.write((uint8_t)223);   // degree symbol
  lcd.print("C ");
  lcd.print(f, 1);
  lcd.write((uint8_t)223);
  lcd.print("F    ");

  Serial.print("T:");
  Serial.print(c, 1);
  Serial.print(",A:");
  Serial.print(alarmOn ? 1 : 0);
  Serial.print(",L:");
  Serial.println(limitC, 1);

  waitAndListen();
}
