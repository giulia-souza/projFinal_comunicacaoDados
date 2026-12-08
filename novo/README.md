# Codificação de linha — Manchester (3 ESP32 + ESP-NOW)

Comunicação de Dados — UTFPR. Texto → AES-256-GCM → binário (ASCII estendido) → Manchester → gráfico → ESP-NOW → … → mensagem.

## Arquitetura (do caderno)

```
 PC slave 1 ──USB── ESP32 (ROLE 1) ))) ESP-NOW ))) 
                                                      ESP32 (ROLE 2, master) ──USB── PC master
 PC slave 2 ──USB── ESP32 (ROLE 3) ))) ESP-NOW )))      (recebe, identifica o slave, desmonta e mostra)
```

O **mesmo `app.py`** roda nos 3 PCs. O papel de cada um é definido pelo firmware do ESP ligado nele.
Os **slaves 1 e 2 enviam**; o **master recebe, identifica de qual slave veio e mostra**.
Regras do professor: a comunicação é só entre os ESP32 (ESP-NOW), o **WiFi dos computadores fica desligado**
e os computadores apenas processam o algoritmo (o cabo USB só liga o PC ao seu ESP).

## 1. Gravar os ESPs (uma vez)

1. Arduino IDE → Gerenciador de Placas → instalar **esp32 by Espressif Systems**.
2. Abrir `firmware/esp_now_node/esp_now_node.ino`.
3. Placa: *ESP32 Dev Module*. Mudar a linha `#define ROLE` e gravar:
   - 1ª placa: `ROLE 1` (slave 1, envia) · 2ª placa: `ROLE 2` (master, recebe e mostra) · 3ª placa: `ROLE 3` (slave 2, envia). **Etiquete as placas.**

## 2. Instalar o app (em cada PC)

```
pip install numpy matplotlib cryptography pyserial
python app.py
```
(Python do python.org já vem com tkinter. No Linux: `sudo apt install python3-tk`.)

## 3. Testar

1. **Sem ESP primeiro:** deixe a porta em *Simulado*, clique em Enviar. A mensagem tem que voltar do lado direito.
2. **Teste sem criptografia** (exigido no PDF): marque a caixa, digite a sequência binária da aula no campo de mensagem, envie e compare o binário recuperado.
3. **Com os ESPs:** em cada PC escolha a porta COM do ESP → Conectar (aparece "ESP conectado: READY SLAVE1 …"). Use a **mesma senha** nos 3 PCs. No slave 1 (ou no slave 2): digitar → Criptografar e enviar. **No PC do master** aparece a mensagem e "Mensagem completa recebida de: SLAVE 1" (ou SLAVE 2).
4. Convenção: *IEEE 802.3* (1 = baixo→alto, 0 = alto→baixo) ou *G. E. Thomas* (o inverso). **Use a mesma que o professor mostrou na aula** e a mesma nos dois lados.

## Como cada item do PDF é atendido

| Item | Onde |
|---|---|
| T1 interface (msg, criptografada, binário, Manchester, gráfico) | `app.py` |
| T2 onda nos dois lados | gráfico TX e gráfico RX |
| T3/T7 comunicação entre os ESP32 | ESP-NOW (firmware) + serial PC↔ESP (`link.py`) |
| T4 criptografia | `manchester.py` → `criptografar/descriptografar` |
| T5 ASCII estendido | Latin-1 (`texto_para_bytes`) |
| T6 Manchester | `manchester_codificar` |
| T8 processo inverso | `manchester_decodificar`, `processar_recepcao` |

## Explicação da criptografia (material extraclasse)

**AES-256-GCM.** AES é uma cifra de bloco simétrica (mesma chave nos dois lados) que embaralha o texto em blocos de 128 bits com 14 rodadas (SubBytes, ShiftRows, MixColumns, AddRoundKey). O modo **GCM** transforma o AES numa cifra de fluxo (contador) e ainda calcula uma **tag de autenticação** de 16 bytes: se a senha estiver errada ou um bit mudar no caminho, a descriptografia falha em vez de entregar lixo.
A chave de 256 bits vem da senha via **PBKDF2-HMAC-SHA256** (100 mil iterações, para dificultar chute de senha). A cada mensagem é sorteado um **nonce** de 12 bytes (por isso a mesma mensagem cifra diferente toda vez). Pacote enviado: `nonce (12) + texto cifrado + tag (16)`.
Obs.: o sal do PBKDF2 é fixo no app (os dois lados precisam derivar a mesma chave sem trocar nada); aceitável para o trabalho, mas num sistema real o sal seria aleatório e enviado junto.

## Formato do que vai pelo ar

`fluxo = [flags 1B][nº de bits 2B][níveis Manchester empacotados]`, cortado em quadros de até 200 B: `[id][índice][total][pedaço]`. O ESP acrescenta `[destino][origem]`. O receptor remonta os quadros em qualquer ordem; ESP-NOW por broadcast não tem confirmação, então se um quadro se perder a mensagem não completa (reenvie).

## Testes automáticos do núcleo

`python test_core.py` (Manchester nas duas convenções, acentos, senha errada, fragmentação, sinal corrompido).

## Problemas comuns

- *Porta não aparece:* instale o driver USB-serial da sua placa (CP210x ou CH340).
- *Não grava:* segure o botão BOOT enquanto aparece "Connecting…".
- *Nada chega:* confira os `ROLE` das placas e se os ESPs estão perto (testar a 1–2 m primeiro).
