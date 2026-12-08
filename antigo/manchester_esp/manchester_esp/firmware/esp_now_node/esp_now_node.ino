/*
 * Nó ESP-NOW (ESP32) — o MESMO código nas 3 placas, só muda a linha ROLE abaixo.
 *
 *   ROLE 1 = SLAVE 1  (envia)        -> manda para o MASTER
 *   ROLE 2 = MASTER   (retransmite)  -> repassa tudo que recebe para o SLAVE 2
 *   ROLE 3 = SLAVE 2  (recebe)       -> entrega para o PC
 *
 * O PC conversa com o ESP pela USB (serial 115200), em linhas de texto:
 *   PC -> ESP:  TX <hex>             envia o quadro pelo ar (ESP-NOW)
 *   PC -> ESP:  HELLO                responde "READY <papel> <MAC>"
 *   ESP -> PC:  RX <origem> <hex>    quadro recebido (que era para este nó)
 *
 * Pelo ar usamos broadcast (sem precisar cadastrar MAC) com 2 bytes de cabeçalho:
 *   [destino][origem][...quadro...]   e cada nó ignora o que não é para ele.
 *
 * Arduino IDE: instale o pacote "esp32 by Espressif Systems" (Gerenciador de Placas),
 * escolha a placa "ESP32 Dev Module" e a porta COM certa. Funciona nos cores 2.x e 3.x.
 */
#include <WiFi.h>
#include <esp_now.h>
#include <esp_wifi.h>

// ======== MUDE AQUI: 1, 2 ou 3 =========
#define ROLE 1
// =======================================

#define ROLE_S1 1
#define ROLE_MASTER 2
#define ROLE_S2 3
#define CANAL_WIFI 1
#define MAX_ESPNOW 250

#if ROLE == ROLE_S1
#define DESTINO_PADRAO ROLE_MASTER
#elif ROLE == ROLE_MASTER
#define DESTINO_PADRAO ROLE_S2
#else
#define DESTINO_PADRAO ROLE_MASTER
#endif

const uint8_t BROADCAST[6] = {0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF};

// Chegada pelo ar (a assinatura do callback mudou no core 3.x)
void processaRecebido(const uint8_t *data, int len) {
  if (len < 3) return;
  uint8_t destino = data[0];
  uint8_t origem = data[1];
  if (destino != ROLE) return;  // não é para mim

  const uint8_t *quadro = data + 2;
  int n = len - 2;

  // entrega ao PC
  Serial.print("RX ");
  Serial.print(origem);
  Serial.print(" ");
  for (int i = 0; i < n; i++) {
    if (quadro[i] < 16) Serial.print("0");
    Serial.print(quadro[i], HEX);
  }
  Serial.println();

#if ROLE == ROLE_MASTER
  // o master retransmite para o slave 2
  uint8_t pacote[MAX_ESPNOW];
  pacote[0] = ROLE_S2;
  pacote[1] = ROLE_MASTER;
  memcpy(pacote + 2, quadro, n);
  esp_now_send(BROADCAST, pacote, n + 2);
#endif
}

#if ESP_ARDUINO_VERSION_MAJOR >= 3
void aoReceber(const esp_now_recv_info_t *info, const uint8_t *data, int len) {
  processaRecebido(data, len);
}
#else
void aoReceber(const uint8_t *mac, const uint8_t *data, int len) {
  processaRecebido(data, len);
}
#endif

void imprimeReady() {
  Serial.print("READY ");
  Serial.print(ROLE == ROLE_S1 ? "SLAVE1" : ROLE == ROLE_MASTER ? "MASTER" : "SLAVE2");
  Serial.print(" ");
  Serial.println(WiFi.macAddress());
}

void setup() {
  Serial.setRxBufferSize(1024);  // linhas TX chegam com ~400 caracteres
  Serial.begin(115200);
  Serial.setTimeout(50);
  WiFi.mode(WIFI_STA);
  esp_wifi_set_promiscuous(true);
  esp_wifi_set_channel(CANAL_WIFI, WIFI_SECOND_CHAN_NONE);
  esp_wifi_set_promiscuous(false);

  if (esp_now_init() != ESP_OK) {
    Serial.println("LOG erro ao iniciar ESP-NOW");
    return;
  }
  esp_now_register_recv_cb(aoReceber);

  esp_now_peer_info_t peer = {};
  memcpy(peer.peer_addr, BROADCAST, 6);
  peer.channel = CANAL_WIFI;
  peer.encrypt = false;
  esp_now_add_peer(&peer);

  imprimeReady();
}

int hexVal(char c) {
  if (c >= '0' && c <= '9') return c - '0';
  if (c >= 'a' && c <= 'f') return c - 'a' + 10;
  if (c >= 'A' && c <= 'F') return c - 'A' + 10;
  return -1;
}

void loop() {
  if (!Serial.available()) return;
  String linha = Serial.readStringUntil('\n');
  linha.trim();

  if (linha == "HELLO") {
    imprimeReady();
    return;
  }
  if (!linha.startsWith("TX ")) return;

  String hex = linha.substring(3);
  int n = hex.length() / 2;
  if (n < 1 || n > MAX_ESPNOW - 2) {
    Serial.println("LOG quadro invalido (tamanho)");
    return;
  }
  uint8_t pacote[MAX_ESPNOW];
  pacote[0] = DESTINO_PADRAO;
  pacote[1] = ROLE;
  for (int i = 0; i < n; i++) {
    int hi = hexVal(hex[2 * i]), lo = hexVal(hex[2 * i + 1]);
    if (hi < 0 || lo < 0) {
      Serial.println("LOG hex invalido");
      return;
    }
    pacote[2 + i] = (hi << 4) | lo;
  }
  esp_err_t r = esp_now_send(BROADCAST, pacote, n + 2);
  if (r != ESP_OK) Serial.println("LOG falha no envio ESP-NOW");
}
