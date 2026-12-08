"""Testes do núcleo (rode: python test_core.py). Não precisa de ESP nem de interface."""
import random

import antigo.manchester_esp.manchester_esp.manchester as m


def teste_manchester_ieee():
    # IEEE 802.3: 0 = alto->baixo (1,0) ; 1 = baixo->alto (0,1)
    assert list(m.manchester_codificar("0110")) == [1, 0, 0, 1, 0, 1, 1, 0]
    assert m.manchester_decodificar([1, 0, 0, 1, 0, 1, 1, 0]) == "0110"


def teste_manchester_thomas():
    assert list(m.manchester_codificar("0110", "G. E. Thomas")) == [0, 1, 1, 0, 1, 0, 0, 1]
    assert m.manchester_decodificar([0, 1, 1, 0, 1, 0, 0, 1], "G. E. Thomas") == "0110"


def teste_erro_sem_transicao():
    try:
        m.manchester_decodificar([1, 1, 0, 1])
    except ValueError as e:
        assert "Sem transição" in str(e)
    else:
        raise AssertionError("deveria falhar")


def teste_sequencia_sem_cripto_qualquer_tamanho():
    for bits in ["1100001000000000", "1", "101", "0" * 17, "10110" * 40]:
        et = m.preparar_envio(bits_teste=bits)
        for q in m.fragmentar(et["fluxo"], 7):
            pass
        r = m.processar_recepcao(et["fluxo"])
        assert r["bits"] == bits and not r["criptografado"], bits


def teste_roundtrip_texto_com_acentos():
    msg = "Olá UTFPR - João, coração, ação, ÇÑü ÿ ½ ©"
    et = m.preparar_envio(texto=msg, senha="segredo")
    assert et["bits"] == m.bytes_para_binario(et["cifrado"])
    r = m.processar_recepcao(et["fluxo"], senha="segredo")
    assert r["texto"] == msg and r["erro"] is None


def teste_senha_errada():
    et = m.preparar_envio(texto="oi", senha="a")
    r = m.processar_recepcao(et["fluxo"], senha="b")
    assert r["texto"] is None and "senha errada" in r["erro"]


def teste_fragmentacao_desordenada_e_grande():
    msg = "abcdéfgh " * 120  # ~1000 caracteres -> vários quadros
    et = m.preparar_envio(texto=msg, senha="x")
    quadros = m.fragmentar(et["fluxo"], 3)
    assert len(quadros) > 1 and all(len(q) <= 3 + m.PEDACO_MAX for q in quadros)
    random.shuffle(quadros)
    rem = m.Remontador()
    fluxo = None
    for q in quadros:
        fluxo = rem.adicionar(q) or fluxo
    assert fluxo == et["fluxo"]
    assert m.processar_recepcao(fluxo, senha="x")["texto"] == msg


def teste_mensagem_vazia_e_caractere_invalido():
    et = m.preparar_envio(texto="", senha="x")
    assert m.processar_recepcao(et["fluxo"], senha="x")["texto"] == ""
    try:
        m.texto_para_bytes("😀")
    except ValueError:
        pass
    else:
        raise AssertionError


def teste_bit_corrompido_detectado():
    et = m.preparar_envio(texto="teste", senha="x")
    f = bytearray(et["fluxo"])
    f[10] ^= 0xFF  # estraga uns níveis
    r = m.processar_recepcao(bytes(f), senha="x")
    assert r["texto"] is None and r["erro"]


if __name__ == "__main__":
    n = 0
    for nome, fn in list(globals().items()):
        if nome.startswith("teste_"):
            fn()
            n += 1
            print("ok ", nome)
    print(f"{n} testes passaram")
