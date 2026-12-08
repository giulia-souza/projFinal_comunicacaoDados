"""
Ligação entre o app e o ESP32.

Protocolo de texto na serial (115200 baud, uma linha por comando, em hexadecimal):
    PC -> ESP:  TX <hex do quadro>      manda o quadro pelo ESP-NOW
    PC -> ESP:  HELLO                   pergunta quem é
    ESP -> PC:  RX <origem> <hex>       chegou um quadro (origem: 1=slave1, 2=master, 3=slave2)
                                        a fila do app recebe ("RX", (origem, quadro))
    ESP -> PC:  READY <papel> <MAC>     resposta do HELLO / boot
    ESP -> PC:  LOG <texto>             mensagens de depuração

LoopbackLink devolve para o próprio app tudo que é enviado (teste sem ESP, só para desenvolver).
"""
import queue
import threading
import time

SIMULADO = "Simulado (sem ESP)"


def listar_portas():
    portas = [SIMULADO]
    try:
        from serial.tools import list_ports

        portas += [f"{p.device}  -  {p.description}" for p in list_ports.comports()]
    except ImportError:
        pass
    return portas


class LoopbackLink:
    """Sem hardware: o que você envia volta como recebido."""

    papel = "simulado"

    def __init__(self):
        self.entrada = queue.Queue()

    def enviar_quadro(self, quadro: bytes):
        self.entrada.put(("RX", (1, quadro)))  # simula uma mensagem vinda do slave 1

    def fechar(self):
        pass


class SerialLink:
    def __init__(self, porta: str, baud: int = 115200):
        import serial  # pip install pyserial

        self.ser = serial.Serial(porta, baud, timeout=0.2)
        self.entrada = queue.Queue()  # tuplas ("RX", bytes) | ("READY", texto) | ("LOG", texto)
        self.papel = "?"
        self._ativo = True
        self._thread = threading.Thread(target=self._ler, daemon=True)
        self._thread.start()
        time.sleep(1.5)  # abrir a serial reinicia a maioria das placas ESP32
        self.ser.write(b"HELLO\n")

    def _ler(self):
        buf = b""
        while self._ativo:
            try:
                buf += self.ser.read(256)
            except Exception as exc:  # cabo desconectado etc.
                self.entrada.put(("LOG", f"erro serial: {exc}"))
                return
            while b"\n" in buf:
                linha, buf = buf.split(b"\n", 1)
                self._tratar(linha.decode("utf-8", "replace").strip())

    def _tratar(self, linha: str):
        if linha.startswith("RX "):
            partes = linha.split()
            if len(partes) == 3:
                try:
                    # dado = (origem, quadro): origem 1 = slave 1, 2 = master, 3 = slave 2
                    self.entrada.put(("RX", (int(partes[1]), bytes.fromhex(partes[2]))))
                except ValueError:
                    self.entrada.put(("LOG", f"hex inválido: {linha[:60]}"))
        elif linha.startswith("READY"):
            self.papel = linha
            self.entrada.put(("READY", linha))
        elif linha:
            self.entrada.put(("LOG", linha))

    def enviar_quadro(self, quadro: bytes):
        self.ser.write(b"TX " + quadro.hex().encode("ascii") + b"\n")
        self.ser.flush()
        time.sleep(0.04)  # respiro entre quadros

    def fechar(self):
        self._ativo = False
        try:
            self.ser.close()
        except Exception:
            pass


def abrir(porta_escolhida: str):
    if porta_escolhida == SIMULADO:
        return LoopbackLink()
    return SerialLink(porta_escolhida.split("  -  ")[0].strip())
