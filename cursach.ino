const int sensorPin = A1;
const int REDLed = 3;
const int IRLed = 4;

const int settleDelayMs = 20;
const int loopDelayMs = 10;

void setup()
{
    Serial.begin(115200);
    pinMode(sensorPin, INPUT);
    pinMode(REDLed, OUTPUT);
    pinMode(IRLed, OUTPUT);

    digitalWrite(REDLed, LOW);
    digitalWrite(IRLed, LOW);
}

void loop()
{
    unsigned long t = millis();

    // ИК-канал (940 нм)
    digitalWrite(REDLed, LOW);
    digitalWrite(IRLed, HIGH);
    delay(settleDelayMs);
    int irVal = analogRead(sensorPin);

    // Красный канал (660 нм)
    digitalWrite(IRLed, LOW);
    digitalWrite(REDLed, HIGH);
    delay(settleDelayMs);
    int redVal = analogRead(sensorPin);

    // Гасим оба излучателя между циклами
    digitalWrite(REDLed, LOW);
    digitalWrite(IRLed, LOW);

    Serial.print(irVal);
    Serial.print(',');
    Serial.print(redVal);
    Serial.print(',');
    Serial.println(t);

    delay(loopDelayMs);
}