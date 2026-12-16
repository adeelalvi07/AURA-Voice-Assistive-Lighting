
const int LDR_PIN = 2;

const int LED_PINS[] = {3, 4, 5, 6, 7};
const int LED_COUNT = 5;

unsigned long previousTime = 0;
const unsigned long SENSOR_INTERVAL = 500;

bool lightsOn = false;

void setup() {
  Serial.begin(9600);
  Serial.setTimeout(50);

  pinMode(LDR_PIN, INPUT);

  for (int i = 0; i < LED_COUNT; i++) {
    pinMode(LED_PINS[i], OUTPUT);
    digitalWrite(LED_PINS[i], LOW);
  }

  Serial.println("SYSTEM,READY");
}

void setLights(bool state) {
  lightsOn = state;

  for (int i = 0; i < LED_COUNT; i++) {
    digitalWrite(LED_PINS[i], state ? HIGH : LOW);
  }

  Serial.println(state ? "ACK,LED,ON" : "ACK,LED,OFF");
}

void loop() {

  if (Serial.available()) {
    String command = Serial.readStringUntil('\n');
    command.trim();

    if (command == "LED,ON") {
      setLights(true);
    }
    else if (command == "LED,OFF") {
      setLights(false);
    }
    else if (command == "PING") {
      Serial.println("ACK,PING");
    }
    else {
      Serial.println("ERR,UNKNOWN_COMMAND");
    }
  }

  if (millis() - previousTime >= SENSOR_INTERVAL) {
    previousTime = millis();

    int sensorValue = digitalRead(LDR_PIN);

    Serial.print("SENSOR,");
    Serial.print(sensorValue);
    Serial.print(",");
    Serial.println(millis());
  }
}
