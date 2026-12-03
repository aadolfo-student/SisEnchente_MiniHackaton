#include <WiFi.h>
#include <Ultrasonic.h>

// LED indicativo de que dados estão sendo enviados
#define LED 2

// Nome da rede Wi-Fi (por enquanto, uma rede padrão)
#define SSID "AdolfoEU:)"

// Senha da rede Wi-Fi
#define Senha "1234abcd"

// Variável do Ultrasom


void setup() {
  // put your setup code here, to run once:
  Serial.begin(115200);
  Wifi.begin(SSID, Senha);

}

void loop() {
  // put your main code here, to run repeatedly:

}
