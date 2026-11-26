/*
  Qalqan SOS-кнопка на ESP32
  --------------------------------------------------------------
  Как работает: нужно УДЕРЖАТЬ кнопку 1,5 секунды (защита от случайных нажатий).
  Устройство отправляет сигнал на компьютер с ботом по Wi-Fi (локальная сеть),
  бот записывает его на карту и сразу пишет охране в Telegram.
  Если компьютер недоступен, можно включить запасную отправку напрямую в Telegram.

  Подключение:
    Кнопка: один контакт к GPIO 4, второй к GND (внутренняя подтяжка включена).
    Светодиод: встроенный на GPIO 2 (на большинстве плат). Можно добавить зуммер на GPIO 5.

  Arduino IDE: плата «ESP32 Dev Module», установи пакет «esp32 by Espressif Systems».
  Пароль SOS_SECRET делай из букв и цифр, без пробелов и спецсимволов.
*/
#include <WiFi.h>
#include <HTTPClient.h>
#include <WiFiClientSecure.h>

// ===================== НАСТРОЙКИ =====================
const char* WIFI_SSID   = "ИМЯ_WIFI";
const char* WIFI_PASS   = "ПАРОЛЬ_WIFI";

// Адрес компьютера с ботом в локальной сети (узнай командой ipconfig) и порт панели
const char* SERVER_URL  = "http://192.168.1.50:8080/api/sos";
const char* SOS_SECRET  = "ТОТ_ЖЕ_SOS_SECRET_ЧТО_В_ENV";
const char* DEVICE_ID   = "sos-1";            // должен совпадать с id в campus.json

// Запасная отправка напрямую в Telegram (необязательно).
// Используй ОТДЕЛЬНОГО бота, созданного только для SOS: токен хранится на устройстве.
const bool  USE_TELEGRAM_FALLBACK = false;
const char* TG_TOKEN    = "";
const char* TG_CHAT_ID  = "";
const char* LOCATION_NAME = "Главный корпус, 1 этаж, холл";

const int  BUTTON_PIN   = 4;
const int  LED_PIN      = 2;
const int  BUZZER_PIN   = 5;                  // можно не подключать
const unsigned long HOLD_MS     = 1500;       // сколько держать кнопку
const unsigned long COOLDOWN_MS = 30000;      // пауза между сигналами
// =====================================================

unsigned long lastSent = 0;

void blink(int times, int ms) {
  for (int i = 0; i < times; i++) {
    digitalWrite(LED_PIN, HIGH); digitalWrite(BUZZER_PIN, HIGH); delay(ms);
    digitalWrite(LED_PIN, LOW);  digitalWrite(BUZZER_PIN, LOW);  delay(ms);
  }
}

void connectWifi() {
  if (WiFi.status() == WL_CONNECTED) return;
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  unsigned long t0 = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - t0 < 15000) { delay(300); }
  Serial.println(WiFi.status() == WL_CONNECTED ? "Wi-Fi OK" : "Wi-Fi не подключился");
}

String urlEncode(const String& s) {
  String out;
  const char* hex = "0123456789ABCDEF";
  for (size_t i = 0; i < s.length(); i++) {
    unsigned char c = s[i];
    if (isalnum(c) || c == '-' || c == '_' || c == '.' || c == '~') out += (char)c;
    else { out += '%'; out += hex[c >> 4]; out += hex[c & 15]; }
  }
  return out;
}

bool sendToServer() {
  HTTPClient http;
  String url = String(SERVER_URL) + "?secret=" + urlEncode(SOS_SECRET) + "&device=" + urlEncode(DEVICE_ID);
  http.begin(url);
  http.setTimeout(6000);
  int code = http.GET();
  http.end();
  Serial.printf("Сервер: HTTP %d\n", code);
  return code == 200;
}

bool sendToTelegram() {
  if (!USE_TELEGRAM_FALLBACK || String(TG_TOKEN).length() == 0) return false;
  WiFiClientSecure client;
  client.setInsecure();  // проще для прототипа; для продакшена добавь корневой сертификат
  HTTPClient https;
  String url = String("https://api.telegram.org/bot") + TG_TOKEN + "/sendMessage";
  if (!https.begin(client, url)) return false;
  https.addHeader("Content-Type", "application/x-www-form-urlencoded");
  String body = "chat_id=" + urlEncode(TG_CHAT_ID) + "&text=" + urlEncode(String("🆘 SOS: ") + LOCATION_NAME);
  int code = https.POST(body);
  https.end();
  Serial.printf("Telegram: HTTP %d\n", code);
  return code == 200;
}

void sendSOS() {
  connectWifi();
  bool ok = (WiFi.status() == WL_CONNECTED) && (sendToServer() || sendToTelegram());
  if (ok) { digitalWrite(LED_PIN, HIGH); delay(2000); digitalWrite(LED_PIN, LOW); }
  else    { blink(6, 120); }
  lastSent = millis();
}

void setup() {
  Serial.begin(115200);
  pinMode(BUTTON_PIN, INPUT_PULLUP);
  pinMode(LED_PIN, OUTPUT);
  pinMode(BUZZER_PIN, OUTPUT);
  connectWifi();
  blink(2, 150);
  Serial.println("Готово. Удерживай кнопку 1,5 секунды для SOS.");
}

void loop() {
  if (digitalRead(BUTTON_PIN) == LOW) {
    unsigned long t0 = millis();
    while (digitalRead(BUTTON_PIN) == LOW && millis() - t0 < HOLD_MS) {
      digitalWrite(LED_PIN, (millis() / 150) % 2);  // мигание, пока держим
      delay(10);
    }
    digitalWrite(LED_PIN, LOW);
    bool held = (millis() - t0 >= HOLD_MS);
    if (held && (lastSent == 0 || millis() - lastSent > COOLDOWN_MS)) sendSOS();
    while (digitalRead(BUTTON_PIN) == LOW) delay(10);  // ждём отпускания
  }
  delay(20);
}
