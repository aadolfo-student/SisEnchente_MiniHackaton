#include <Arduino.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/semphr.h"
#include <WiFi.h>
#include <Ultrasonic.h>

#include "fila_dados.ino"

// LED indicativo de que dados estão sendo enviados
#define LED 2

// Nome da rede Wi-Fi (por enquanto, uma rede padrão)
#define SSID "AdolfoEU:)"

// Senha da rede Wi-Fi
#define Senha "1234abcd"

// Variável do Ultrasom
Ultrasonic ultrassom(12, 13, 500000UL); // portas de entrada do sensor
WiFiServer server(1024); // cria um servidor na porta 1024
WiFiClient cliente; // variável do cliente
SemaphoreHandle_t semaforo;

FilaDados fila;

void verificar_conexao(void *pv);
void enviar_dados(void *pv);
void coletar_dados(void *pv);

void setup() {
  // put your setup code here, to run once:
  Serial.begin(115200);

  // inicializar a fila de dados
  fila_init(&fila);

  // comecamos configurando o wifi
  wifi_configurar();

  // Agora configuramos o RTOS
  rtos_configurar();
}

void loop() {
  // put your main code here, to run repeatedly:

}

void wifi_configurar() {
  // Configura o ESP para o modo STA (Station Mode)
  WiFi.mode(WIFI_MODE_STA);
  WiFi.begin(SSID, Senha);

  while(WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.println("Conectando...");
  }

  Serial.println("Conectado a rede\nConfigurando wifi...");


  // Espera a conexão do cliente
  Serial.print("Aguardando cliente...\nIP: ");
  Serial.println(WiFi.localIP());
  while(!cliente) {
    cliente = server.available();
    delay(500);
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
    NULL
  );

  xTaskCreate(
    enviar_dados,
    "Enviar dados",
    2048,
    NULL,
    2,
    NULL
  );

  xTaskCreate(
    coletar_dados,
    "Coletar dados",
    2048,
    NULL,
    3,
    NULL
  );
}

void verificar_conexao(void *pv) {
  while(1) {
    if(xSemaphoreTake(semaforo, pdMS_TO_TICKS(1)) == pdTRUE) {

      while(WiFi.status() != WL_CONNECTED) {
        Serial.println("Tentando reconectar a rede...");
        vTaskDelay(pdMS_TO_TICKS(1500));
      }

      while(!cliente.connected()) {
        Serial.print("Tentando conectar a um cliente...\nIP:");
        Serial.println(WiFi.localIP());
        cliente = server.available();
        vTaskDelay(pdMS_TO_TICKS(1500));
      }

      xSemaphoreGive(semaforo);
      vTaskDelay(pdMS_TO_TICKS(1000));
    }
  }
}

void enviar_dados(void *pv) {
  while(1) {
    if(xSemaphoreTake(semaforo, pdMS_TO_TICKS(1)) == pdTRUE) {
      Dado d;

      while(pop(&fila, &d)) {

        cliente.print("{\n");
        cliente.print("  'ultrassom': ");
        cliente.print(d.ultrassom);
        cliente.print("\n},");
        cliente.println();
      }

      xSemaphoreGive(semaforo);
      vTaskDelay(pdMS_TO_TICKS(1000));
    }
  }
}

void coletar_dados(void *pv) {
   while(1) {
    if(xSemaphoreTake(semaforo, pdMS_TO_TICKS(1)) == pdTRUE) {
      Dado d;

      if(!is_full(&fila)) {
        d.ultrassom = ultrassom.read(CM);
        push(&fila, &d);
      } else {
        Serial.println("Não é possível coletar mais dados: os últimos ainda não foram enviados!");
      }

      xSemaphoreGive(semaforo);
      vTaskDelay(pdMS_TO_TICKS(1000));
    }
  }
}




