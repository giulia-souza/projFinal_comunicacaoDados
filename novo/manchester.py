"""
Núcleo do trabalho: Manchester + criptografia + ASCII estendido + fragmentação.

Fluxo do transmissor:
    texto -> bytes (Latin-1 / ASCII estendido) -> AES-256-GCM -> binário
          -> Manchester (2 "chips" por bit) -> bytes empacotados -> quadros ESP-NOW

Fluxo do receptor (inverso):
    quadros -> chips -> Manchester inverso -> binário -> bytes
            -> AES-GCM inverso -> bytes -> texto
"""
import hashlib
import os
import struct

import numpy as np

CHARSET = "latin-1"  # ISO-8859-1: ASCII estendido (acentos e letras especiais)

# Convenções de Manchester (nível de cada metade do bit: 1 = alto, 0 = baixo)
#   IEEE 802.3 : bit 0 = alto->baixo   | bit 1 = baixo->alto
#   G. E. Thomas: bit 0 = baixo->alto  | bit 1 = alto->baixo
CONVENCOES = {
    "IEEE 802.3": {"0": (1, 0), "1": (0, 1)},
    "G. E. Thomas": {"0": (0, 1), "1": (1, 0)},
}
CONVENCAO_PADRAO = "IEEE 802.3"


# --------------------------------------------------------------------------
# Texto <-> bytes <-> binário (ASCII estendido)
# --------------------------------------------------------------------------
def texto_para_bytes(texto: str) -> bytes:
    try:
        return texto.encode(CHARSET)
    except UnicodeEncodeError as exc:
        raise ValueError(
            "A mensagem tem caractere fora do ASCII estendido (Latin-1). "
            "Evite emojis e símbolos especiais."
        ) from exc


def bytes_para_texto(dados: bytes) -> str:
    return dados.decode(CHARSET)


def bytes_para_binario(dados: bytes) -> str:
    return "".join(format(b, "08b") for b in dados)


def binario_para_bytes(bits: str) -> bytes:
    bits = bits.replace(" ", "")
    if len(bits) % 8 != 0:
        raise ValueError("A sequência binária não tem tamanho múltiplo de 8.")
    return bytes(int(bits[i : i + 8], 2) for i in range(0, len(bits), 8))


def agrupar_binario(bits: str, tam: int = 8) -> str:
    bits = bits.replace(" ", "")
    return " ".join(bits[i : i + tam] for i in range(0, len(bits), tam))


def validar_binario(bits: str) -> str:
    bits = bits.replace(" ", "").replace("\n", "")
    if not bits or any(c not in "01" for c in bits):
        raise ValueError("A sequência deve conter apenas 0 e 1.")
    return bits


# --------------------------------------------------------------------------
# Criptografia: AES-256-GCM, chave derivada da senha com PBKDF2-HMAC-SHA256
# Pacote: nonce (12 bytes) + texto cifrado + tag de autenticação (16 bytes)
# --------------------------------------------------------------------------
SAL_FIXO = b"utfpr-comdados-2026"  # sal fixo do app (os dois lados precisam do mesmo)
NONCE_TAM = 12
TAG_TAM = 16
PBKDF2_ITER = 100_000

_cache_chave = {}


def derivar_chave(senha: str) -> bytes:
    if not senha:
        raise ValueError("A senha não pode ser vazia.")
    if senha not in _cache_chave:
        _cache_chave[senha] = hashlib.pbkdf2_hmac(
            "sha256", senha.encode("utf-8"), SAL_FIXO, PBKDF2_ITER, dklen=32
        )
    return _cache_chave[senha]


def criptografar(dados: bytes, senha: str) -> bytes:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    nonce = os.urandom(NONCE_TAM)
    cifrado = AESGCM(derivar_chave(senha)).encrypt(nonce, dados, None)
    return nonce + cifrado  # cifrado já inclui a tag no final


def descriptografar(pacote: bytes, senha: str) -> bytes:
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    if len(pacote) < NONCE_TAM + TAG_TAM:
        raise ValueError("Pacote criptografado incompleto.")
    nonce, cifrado = pacote[:NONCE_TAM], pacote[NONCE_TAM:]
    try:
        return AESGCM(derivar_chave(senha)).decrypt(nonce, cifrado, None)
    except InvalidTag as exc:
        raise ValueError(
            "Falha ao descriptografar: senha errada ou dados alterados na transmissão."
        ) from exc


# --------------------------------------------------------------------------
# Manchester
# --------------------------------------------------------------------------
def manchester_codificar(bits: str, convencao: str = CONVENCAO_PADRAO) -> np.ndarray:
    """Cada bit vira 2 níveis (1 = alto, 0 = baixo). Retorna array de 0/1 de tamanho 2*N."""
    tabela = CONVENCOES[convencao]
    chips = []
    for b in validar_binario(bits):
        chips.extend(tabela[b])
    return np.array(chips, dtype=np.uint8)


def manchester_decodificar(chips, convencao: str = CONVENCAO_PADRAO) -> str:
    """Inverso: compara as duas metades de cada bit. Metades iguais = erro (sem transição)."""
    chips = list(chips)
    if len(chips) % 2 != 0:
        raise ValueError("Sinal Manchester inválido: quantidade ímpar de níveis.")
    inverso = {v: k for k, v in CONVENCOES[convencao].items()}
    bits = []
    for i in range(0, len(chips), 2):
        par = (int(chips[i]), int(chips[i + 1]))
        if par not in inverso:
            raise ValueError(
                f"Sem transição no meio do bit {i // 2} (par {par}): "
                "sinal corrompido ou convenção errada."
            )
        bits.append(inverso[par])
    return "".join(bits)


def niveis_para_grafico(chips) -> np.ndarray:
    """0/1 -> -1/+1 (nível lógico para plotar)."""
    return np.array(chips, dtype=np.int8) * 2 - 1


# --------------------------------------------------------------------------
# Mensagem completa -> fluxo de bytes -> quadros (fragmentos) para o ESP-NOW
#
# fluxo = [flags (1)] [nº de bits de dados (2, big-endian)] [chips empacotados]
#   flags bit0 = 1 se a mensagem está criptografada
# quadro = [id da mensagem (1)] [índice (1)] [total (1)] [pedaço do fluxo]
# ESP-NOW aceita até 250 bytes; o ESP usa 2 de cabeçalho -> pedaço <= 200 é folga.
# --------------------------------------------------------------------------
PEDACO_MAX = 200


def montar_fluxo(bits: str, criptografado: bool, convencao: str = CONVENCAO_PADRAO) -> bytes:
    chips = manchester_codificar(bits, convencao)
    empacotado = np.packbits(chips).tobytes()
    return struct.pack(">BH", 1 if criptografado else 0, len(bits)) + empacotado


def ler_fluxo(fluxo: bytes):
    """Retorna (criptografado, n_bits, chips)."""
    if len(fluxo) < 3:
        raise ValueError("Fluxo recebido curto demais.")
    flags, n_bits = struct.unpack(">BH", fluxo[:3])
    chips = np.unpackbits(np.frombuffer(fluxo[3:], dtype=np.uint8))[: 2 * n_bits]
    if len(chips) < 2 * n_bits:
        raise ValueError("Fluxo recebido incompleto (faltam níveis).")
    return bool(flags & 1), n_bits, chips


def fragmentar(fluxo: bytes, id_msg: int):
    pedacos = [fluxo[i : i + PEDACO_MAX] for i in range(0, len(fluxo), PEDACO_MAX)] or [b""]
    if len(pedacos) > 255:
        raise ValueError("Mensagem grande demais (máx. ~50 KB de fluxo).")
    return [bytes([id_msg & 0xFF, i, len(pedacos)]) + p for i, p in enumerate(pedacos)]


class Remontador:
    """Junta os quadros recebidos. Chame adicionar(quadro); devolve o fluxo quando completo."""

    def __init__(self):
        self.id_atual = None
        self.total = 0
        self.partes = {}

    def adicionar(self, quadro: bytes):
        if len(quadro) < 3:
            return None
        id_msg, idx, total = quadro[0], quadro[1], quadro[2]
        if id_msg != self.id_atual:
            self.id_atual, self.total, self.partes = id_msg, total, {}
        self.partes[idx] = quadro[3:]
        if len(self.partes) == self.total:
            fluxo = b"".join(self.partes[i] for i in range(self.total))
            self.id_atual, self.partes = None, {}
            return fluxo
        return None

    @property
    def progresso(self):
        return len(self.partes), self.total


# --------------------------------------------------------------------------
# Funções "de alto nível" usadas pela interface
# --------------------------------------------------------------------------
def preparar_envio(texto=None, senha=None, bits_teste=None, convencao=CONVENCAO_PADRAO):
    """
    Modo normal: texto + senha.   Modo teste (sem criptografia): bits_teste = "1100..."
    Retorna dict com todas as etapas (a interface mostra cada uma).
    """
    if bits_teste is not None:
        bits = validar_binario(bits_teste)
        etapas = {"original": None, "cifrado": None}
        cripto = False
    else:
        original = texto_para_bytes(texto)
        cifrado = criptografar(original, senha)
        bits = bytes_para_binario(cifrado)
        etapas = {"original": original, "cifrado": cifrado}
        cripto = True
    chips = manchester_codificar(bits, convencao)
    fluxo = montar_fluxo(bits, cripto, convencao)
    etapas.update(bits=bits, chips=chips, fluxo=fluxo, criptografado=cripto)
    return etapas


def processar_recepcao(fluxo: bytes, senha=None, convencao=CONVENCAO_PADRAO):
    """Inverso. Se a mensagem é criptografada e há senha, devolve também o texto."""
    cripto, n_bits, chips = ler_fluxo(fluxo)
    res = {"criptografado": cripto, "chips": chips, "n_bits": n_bits, "erro": None,
           "bits": None, "cifrado": None, "texto": None}
    try:
        res["bits"] = manchester_decodificar(chips, convencao)
    except ValueError as exc:
        res["erro"] = str(exc)
        return res
    if cripto and n_bits % 8 == 0:
        res["cifrado"] = binario_para_bytes(res["bits"])
        if senha:
            try:
                res["texto"] = bytes_para_texto(descriptografar(res["cifrado"], senha))
            except ValueError as exc:
                res["erro"] = str(exc)
    return res
