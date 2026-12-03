#include <WiFi.h>
#include <Ultrasonic.h>
#include <Arduino_FreeRTOS.h>

// LED indicativo de que dados estão sendo enviados
#define LED 2

// Nome da rede Wi-Fi (por enquanto, uma rede padrão)
#define SSID "AdolfoEU:)"

// Senha da rede Wi-Fi
#define Senha "1234abcd"

// Variável do Ultrasom
Ultrasonic ultrasonic(12, 13); // portas de entrada do sensor
WiFiServer server(1024); // cria um servidor na porta 1024
WiFiClient cliente; // variável do cliente
SemaphoreHandle_t semaforo;

void verificar_conexao(void *pv);
void enviar_dados(void *pv);
void coletar_dados(void *pv);

void setup() {
  // put your setup code here, to run once:
  Serial.begin(115200);

  // comecamos configurando o wifi
  wifi_configurar();

  // Agora configuramos o RTOS
  rtos_configurar();
}

void loop() {
  // put your main code here, to run repeatedly:

}

void wifi_configurar() {
  Wifi.begin(SSID, Senha);

  while(Wifi.status() != WL_CONNECTED) {
    delay(500);
    Serial.println("Conectando...");
  }

  Serial.println("Conectado a rede\nConfigurando wifi...");

  // Configura o ESP para o modo STA (Station Mode)
  Wifi.mode(WIFI_MODE_STA);

  // Espera a conexão do cliente
  Serial.println("Aguardando cliente...\nIP: ", WiFi.localIP());
  while(!cliente) {
    cliente = server.available();
  }
  Serial.println("Cliente conectado!!");
}

void rtos_configurar() {
  semaforo = xSemaphoreCreateCounting(2, 2);

  if(semaforo == NULL) {
    Serial.println("Erro ao inicializar o ESP, tente novamente");
    while(1);
  }

  xTaskCreate(
    verificar_conexao,
    "Verificar conexao",
    2048,
    NULL,
    1,
    NULL,
  );

  xTaskCreate(
    enviar_dados,
    "Enviar dados",
    2048,
    NULL,
    2,
    NULL,
  );

  xTaskCreate(
    coletar_dados,
    "Coletar dados",
    2048,
    NULL,
    3,
    NULL,
  );
}




