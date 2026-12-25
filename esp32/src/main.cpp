// Kestrel ESP32: Wi-Fi and commands.
// Receives F B L R S on ws://IP/ws and stops after 0.5 s without a command.
// Drives the L298N slowly. Sensors are not connected yet.
#include <Arduino.h>
#include <ESPAsyncWebServer.h>
#include <WiFi.h>
#include <esp_wifi.h>
#include <string.h>

#include "secrets.h"

// Network made by the board. Set AP_PASSWORD in secrets.h (8 characters or more).
#ifndef AP_NAME
#define AP_NAME "Kestrel"
#endif
#ifndef AP_PASSWORD
#define AP_PASSWORD "kestrel2026"
#endif

const uint32_t COMMAND_TIMEOUT = 500;  // ms without a command before stopping
const uint32_t SEND_EVERY = 500;       // ms between status messages

AsyncWebServer server(80);
AsyncWebSocket ws("/ws");

// Written by the network task, read by loop()
volatile char command = 'S';
volatile uint32_t lastCommand = 0;
String counts = "{}";  // latest counts from the laptop, as JSON

// L298N pins. OUT1/OUT2 = right motors, OUT3/OUT4 = left motors.
const int ENA = 25, IN1 = 26, IN2 = 27;  // right side
const int IN3 = 14, IN4 = 13, ENB = 33;  // left side

// Speed from 0 to 255. Kept low on purpose. Raise a little if the wheels do not turn.
const int SPEED = 140;
const int TURN_SPEED = 150;  // turning on the spot needs a bit more

// One side: dir 1 = forward, -1 = backward, 0 = stop
void side(int in1, int in2, int channel, int dir, int speed) {
  digitalWrite(in1, dir > 0);
  digitalWrite(in2, dir < 0);
  ledcWrite(channel, dir == 0 ? 0 : speed);
}

void drive(char c) {
  Serial.printf("Command: %c\n", c);
  int right = 0, left = 0, speed = SPEED;
  if (c == 'F') { right = 1; left = 1; }
  if (c == 'B') { right = -1; left = -1; }
  if (c == 'L') { right = 1; left = -1; speed = TURN_SPEED; }
  if (c == 'R') { right = -1; left = 1; speed = TURN_SPEED; }
  side(IN1, IN2, 0, right, speed);
  side(IN3, IN4, 1, left, speed);
}

void setupMotors() {
  int pins[] = {IN1, IN2, IN3, IN4};
  for (int p : pins) pinMode(p, OUTPUT);
  ledcSetup(0, 1000, 8);  // channel 0, 1 kHz, 8 bit
  ledcSetup(1, 1000, 8);
  ledcAttachPin(ENA, 0);
  ledcAttachPin(ENB, 1);
}

void onMessage(AsyncWebSocket *, AsyncWebSocketClient *, AwsEventType type,
               void *arg, uint8_t *data, size_t len) {
  if (type == WS_EVT_DISCONNECT) {
    command = 'S';
    return;
  }
  if (type != WS_EVT_DATA) return;
  AwsFrameInfo *info = (AwsFrameInfo *)arg;
  bool oneLetter = info->final && info->index == 0 && info->len == 1 && len == 1 &&
                   info->opcode == WS_TEXT;
  if (!oneLetter || data[0] == 0 || !strchr("FBLRS", data[0])) return;
  lastCommand = millis();
  command = (char)data[0];
}

void setup() {
  Serial.begin(115200);
  setupMotors();
  drive('S');

  // The board makes its own Wi-Fi network. Join it from the laptop.
  WiFi.onEvent([](WiFiEvent_t, WiFiEventInfo_t) { Serial.println("Laptop joined"); },
               ARDUINO_EVENT_WIFI_AP_STACONNECTED);
  WiFi.onEvent([](WiFiEvent_t, WiFiEventInfo_t) { Serial.println("Laptop got an address"); },
               ARDUINO_EVENT_WIFI_AP_STAIPASSIGNED);
  WiFi.onEvent([](WiFiEvent_t, WiFiEventInfo_t) { Serial.println("Laptop left"); },
               ARDUINO_EVENT_WIFI_AP_STADISCONNECTED);
  WiFi.mode(WIFI_AP);
  WiFi.softAP(AP_NAME, AP_PASSWORD, 6);  // channel 6
  // Plain 20 MHz 802.11 b/g/n: some laptops fail to join otherwise
  esp_wifi_set_bandwidth(WIFI_IF_AP, WIFI_BW_HT20);
  WiFi.setTxPower(WIFI_POWER_8_5dBm);    // lower power, fewer resets on weak USB power
  Serial.printf("Wi-Fi network: %s\n", AP_NAME);
  Serial.print("Remote page on Kestrel: ");
  Serial.println(WiFi.softAPIP());

  ws.onEvent(onMessage);
  server.addHandler(&ws);
  // Simple remote control at http://192.168.4.1 (hold a button to drive)
  server.on("/", HTTP_GET, [](AsyncWebServerRequest *r) {
    r->send(200, "text/html", R"HTML(<!DOCTYPE html><html><head>
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Kestrel</title>
<style>body{font-family:sans-serif;text-align:center;background:#111;color:#eee}
button{width:90px;height:90px;margin:6px;font-size:28px;border-radius:12px;border:0;touch-action:none}
#s{background:#c33;color:#fff}</style></head><body><h2>Kestrel</h2><p id="st">Connecting</p><div id="c" style="margin:8px auto;max-width:320px;text-align:left;font-size:18px"></div>
<div><button data-c="F">&#9650;</button></div>
<div><button data-c="L">&#9664;</button><button id="s" data-c="S">&#9632;</button><button data-c="R">&#9654;</button></div>
<div><button data-c="B">&#9660;</button></div>
<script>
let ws=new WebSocket("ws://"+location.host+"/ws"),held=null;
ws.onopen=()=>st.textContent="Connected";ws.onclose=()=>st.textContent="Disconnected";
function send(c){if(ws.readyState==1)ws.send(c)}
document.querySelectorAll("button").forEach(b=>{
b.onpointerdown=()=>{held=b.dataset.c;send(held)};
b.onpointerup=b.onpointerleave=()=>{held=null;send("S")}});
setInterval(()=>{if(held)send(held)},200);
setInterval(()=>fetch("/counts").then(r=>r.json()).then(d=>{
let t=0,h="";for(const k in d){t+=d[k];h+="<div style='display:flex;justify-content:space-between'><span>"+k+"</span><b>"+d[k]+"</b></div>"}
c.innerHTML=h?h+"<hr><div style='display:flex;justify-content:space-between'><span>Total</span><b>"+t+"</b></div>":"No counts yet"}).catch(()=>{}),1000);
</script></body></html>)HTML");
  });
  server.on("/counts", HTTP_GET, [](AsyncWebServerRequest *r) {
    r->send(200, "application/json", counts);
  });
  server.begin();
}

void loop() {
  static char current = 'S';
  static uint32_t lastSend = 0;

  // From the laptop over the USB cable: one letter = a command,
  // a line starting with { = the latest counts (shown on the phone page)
  static String line;
  static bool inLine = false;
  while (Serial.available()) {
    char c = Serial.read();
    if (inLine) {
      if (c == '\n') { counts = line; inLine = false; }
      else if (line.length() < 400) line += c;
    } else if (c == '{') {
      line = "{"; inLine = true;
    } else if (c && strchr("FBLRS", c)) {
      lastCommand = millis();
      command = c;
    }
  }

  uint32_t last = lastCommand;  // read before millis(), so the difference is never negative
  if (command != 'S' && millis() - last > COMMAND_TIMEOUT) command = 'S';

  char wanted = command;
  if (wanted != current) {
    current = wanted;
    drive(current);
  }

  if (millis() - lastSend >= SEND_EVERY) {
    lastSend = millis();
    ws.cleanupClients();
    // Only real values. Add dist, temp, hum and tilt when the sensors are fitted.
    char json[32];
    snprintf(json, sizeof(json), "{\"move\":\"%c\"}", current);
    ws.textAll(json);
  }
  delay(5);
}
