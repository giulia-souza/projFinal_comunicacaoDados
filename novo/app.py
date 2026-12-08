"""
Interface desktop (tkinter + matplotlib) do trabalho de Codificação de Linha — Manchester.

O MESMO app roda nos 3 computadores. Quem faz o papel de slave 1, slave 2 ou master
é decidido pelo firmware gravado no ESP32 ligado àquele computador.
  - Slaves 1 e 2 : digitam a mensagem e clicam em "Criptografar e enviar".
  - Master       : recebe dos slaves, identifica de qual slave veio, mostra a forma de onda,
                   desmonta tudo e exibe a mensagem (use a mesma senha dos slaves).
Os computadores só processam o algoritmo; quem se comunica (ESP-NOW) são os ESP32.

Uso:  python app.py
"""
import queue
import tkinter as tk
from tkinter import messagebox, ttk

import matplotlib

matplotlib.use("TkAgg")
import numpy as np
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
from matplotlib.figure import Figure

import link
import manchester as m

BITS_NA_TELA = 64
NOMES_ORIGEM = {1: "SLAVE 1", 2: "MASTER", 3: "SLAVE 2"}


def chips_para_str(chips) -> str:
    """Níveis 0/1 agrupados de 16 em 16 (= 1 byte de dados por grupo)."""
    s = "".join(str(int(c)) for c in chips)
    return " ".join(s[i : i + 16] for i in range(0, len(s), 16))


def desenhar_onda(fig, ax, chips, bits, titulo):
    ax.clear()
    chips = np.asarray(chips, dtype=np.uint8)
    n_bits = len(chips) // 2
    if n_bits == 0:
        ax.set_title(titulo)
        fig.canvas.draw_idle()
        return
    y = m.niveis_para_grafico(chips)
    t = np.arange(len(chips) + 1) / 2.0  # cada bit ocupa 1 unidade; cada metade, 0,5
    ax.step(t, np.append(y, y[-1]), where="post", linewidth=2)
    ax.set_ylim(-1.9, 1.9)
    ax.set_yticks([-1, 0, 1])
    ax.set_yticklabels(["baixo", "0", "alto"])
    ax.axhline(0, color="gray", linewidth=0.5)
    ax.set_xlabel("tempo (1 unidade = 1 bit)")
    limite = min(n_bits, BITS_NA_TELA)
    ax.set_xlim(0, limite)
    ax.set_xticks(range(0, limite + 1, 1 if limite <= 32 else 8))
    ax.grid(True, axis="x", linestyle=":", alpha=0.5)
    if bits:
        for i in range(min(n_bits, BITS_NA_TELA)):
            ax.text(i + 0.5, 1.45, bits[i], ha="center", va="center", fontsize=9)
    extra = ""
    if n_bits > BITS_NA_TELA:
        extra = f"  (primeiros {BITS_NA_TELA} de {n_bits} bits — use as setas/lupa da barra)"
    ax.set_title(titulo + extra, fontsize=10)
    fig.tight_layout()
    fig.canvas.draw_idle()


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Codificação de linha — Manchester")
        self.geometry("1320x880")
        self.link = None
        self.remontadores = {}  # um por origem, para dois slaves poderem enviar ao mesmo tempo
        self.id_msg = 0
        self.ultimo_fluxo = None

        self._barra_topo()
        corpo = ttk.Frame(self)
        corpo.pack(fill="both", expand=True, padx=8, pady=4)
        corpo.columnconfigure(0, weight=1, uniform="col")
        corpo.columnconfigure(1, weight=1, uniform="col")
        corpo.rowconfigure(0, weight=1)
        self._painel_tx(corpo)
        self._painel_rx(corpo)

        self.protocol("WM_DELETE_WINDOW", self._fechar)
        self.after(100, self._poll)
        self._conectar()  # começa no modo simulado

    # ------------------------------------------------------------------ UI
    def _barra_topo(self):
        f = ttk.Frame(self)
        f.pack(fill="x", padx=8, pady=6)

        ttk.Label(f, text="Porta do ESP32:").pack(side="left")
        self.cb_porta = ttk.Combobox(f, width=42, state="readonly", values=link.listar_portas())
        self.cb_porta.set(link.SIMULADO)
        self.cb_porta.pack(side="left", padx=4)
        ttk.Button(f, text="Atualizar", command=self._atualizar_portas).pack(side="left")
        ttk.Button(f, text="Conectar", command=self._conectar).pack(side="left", padx=4)

        ttk.Label(f, text="   Convenção:").pack(side="left")
        self.cb_conv = ttk.Combobox(
            f, width=14, state="readonly", values=list(m.CONVENCOES),
        )
        self.cb_conv.set(m.CONVENCAO_PADRAO)
        self.cb_conv.pack(side="left", padx=4)

        ttk.Label(f, text="   Senha:").pack(side="left")
        self.var_senha = tk.StringVar(value="senha_utfpr")
        ttk.Entry(f, textvariable=self.var_senha, width=18, show="•").pack(side="left", padx=4)

        self.lbl_status = ttk.Label(f, text="", foreground="#555")
        self.lbl_status.pack(side="right")

    def _campo(self, pai, rotulo, altura=2):
        ttk.Label(pai, text=rotulo, font=("TkDefaultFont", 9, "bold")).pack(anchor="w", pady=(6, 0))
        t = tk.Text(pai, height=altura, wrap="char", state="disabled", font=("Consolas", 9),
                    background="#f4f4f4")
        t.pack(fill="x")
        return t

    def _grafico(self, pai):
        fig = Figure(figsize=(5.5, 2.6), dpi=100)
        ax = fig.add_subplot(111)
        canvas = FigureCanvasTkAgg(fig, master=pai)
        canvas.get_tk_widget().pack(fill="both", expand=True, pady=(8, 0))
        NavigationToolbar2Tk(canvas, pai, pack_toolbar=True).update()
        return fig, ax

    def _painel_tx(self, corpo):
        f = ttk.LabelFrame(corpo, text=" TRANSMISSÃO  (envio) ")
        f.grid(row=0, column=0, sticky="nsew", padx=4)
        ttk.Label(f, text="Mensagem escrita:", font=("TkDefaultFont", 9, "bold")).pack(anchor="w", pady=(6, 0))
        self.var_texto = tk.StringVar(value="Olá UTFPR - João")
        ttk.Entry(f, textvariable=self.var_texto).pack(fill="x")

        self.var_teste = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            f, text="Teste SEM criptografia (digite uma sequência de 0 e 1 no campo acima)",
            variable=self.var_teste,
        ).pack(anchor="w", pady=2)
        ttk.Button(f, text="Criptografar e enviar", command=self._enviar).pack(anchor="w", pady=2)

        self.tx_cifrado = self._campo(f, "Mensagem criptografada (hex):", 3)
        self.tx_bin = self._campo(f, "Mensagem em binário (ASCII estendido):", 3)
        self.tx_sinal = self._campo(f, "Mensagem com Manchester aplicado (níveis: 1 = alto, 0 = baixo; 2 por bit):", 3)
        self.fig_tx, self.ax_tx = self._grafico(f)

    def _painel_rx(self, corpo):
        f = ttk.LabelFrame(corpo, text=" RECEPÇÃO  (processo inverso) ")
        f.grid(row=0, column=1, sticky="nsew", padx=4)
        self.lbl_rx = ttk.Label(f, text="Aguardando quadros…", font=("TkDefaultFont", 10, "bold"))
        self.lbl_rx.pack(anchor="w", pady=(6, 0))
        self.rx_sinal = self._campo(f, "Sinal Manchester recebido (níveis):", 3)
        self.rx_bin = self._campo(f, "Binário recuperado (Manchester inverso):", 3)
        self.rx_cifrado = self._campo(f, "Mensagem criptografada recuperada (hex):", 3)
        self.rx_msg = self._campo(f, "Mensagem descriptografada:", 2)
        self.rx_msg.config(font=("TkDefaultFont", 11, "bold"))
        self.fig_rx, self.ax_rx = self._grafico(f)

    # ------------------------------------------------------------ helpers
    @staticmethod
    def _set(widget, texto):
        widget.config(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", texto)
        widget.config(state="disabled")

    def _status(self, texto, erro=False):
        self.lbl_status.config(text=texto, foreground="#b00020" if erro else "#555")

    def _atualizar_portas(self):
        self.cb_porta.config(values=link.listar_portas())

    # ------------------------------------------------------------ conexão
    def _conectar(self):
        if self.link:
            self.link.fechar()
            self.link = None
        try:
            self.link = link.abrir(self.cb_porta.get())
        except Exception as exc:
            self._status(f"Não conectou: {exc}", erro=True)
            messagebox.showerror("Erro de conexão", str(exc))
            return
        if isinstance(self.link, link.LoopbackLink):
            self._status("Modo simulado: o que você envia volta para este mesmo app.")
        else:
            self._status("Conectado. Aguardando o ESP responder…")

    # ------------------------------------------------------------ envio
    def _enviar(self):
        if not self.link:
            messagebox.showwarning("Sem conexão", "Conecte primeiro.")
            return
        try:
            conv = self.cb_conv.get()
            if self.var_teste.get():
                et = m.preparar_envio(bits_teste=self.var_texto.get(), convencao=conv)
                self._set(self.tx_cifrado, "(teste sem criptografia)")
            else:
                et = m.preparar_envio(texto=self.var_texto.get(), senha=self.var_senha.get(), convencao=conv)
                self._set(self.tx_cifrado, et["cifrado"].hex(" "))
            self._set(self.tx_bin, m.agrupar_binario(et["bits"]))
            self._set(self.tx_sinal, chips_para_str(et["chips"]))
            desenhar_onda(self.fig_tx, self.ax_tx, et["chips"], et["bits"],
                          f"Forma de onda transmitida — Manchester ({conv})")
            self.id_msg = (self.id_msg + 1) % 256
            quadros = m.fragmentar(et["fluxo"], self.id_msg)
            for q in quadros:
                self.link.enviar_quadro(q)
                self.update_idletasks()
            self._status(f"Enviado: {len(et['bits'])} bits em {len(quadros)} quadro(s).")
        except ValueError as exc:
            self._status(str(exc), erro=True)
            messagebox.showerror("Erro", str(exc))

    # ------------------------------------------------------------ recepção
    def _poll(self):
        while self.link is not None:
            try:
                tipo, dado = self.link.entrada.get_nowait()
            except queue.Empty:
                break
            if tipo == "RX":
                origem, quadro = dado
                self._receber_quadro(origem, quadro)
            elif tipo == "READY":
                self._status(f"ESP conectado: {dado}")
            elif tipo == "LOG":
                self._status(f"ESP: {dado}", erro="erro" in dado.lower() or "falha" in dado.lower())
        self.after(100, self._poll)

    def _receber_quadro(self, origem: int, quadro: bytes):
        nome = NOMES_ORIGEM.get(origem, f"origem {origem}")
        rem = self.remontadores.setdefault(origem, m.Remontador())
        fluxo = rem.adicionar(quadro)
        if fluxo is None:
            ok, total = rem.progresso
            self.lbl_rx.config(text=f"Recebendo de {nome}… quadro(s) {ok}/{total}")
            return
        self.lbl_rx.config(text=f"Mensagem completa recebida de: {nome}")
        try:
            conv = self.cb_conv.get()
            r = m.processar_recepcao(fluxo, senha=self.var_senha.get() or None, convencao=conv)
        except ValueError as exc:
            self._status(str(exc), erro=True)
            return
        self._set(self.rx_sinal, chips_para_str(r["chips"]))
        self._set(self.rx_bin, m.agrupar_binario(r["bits"]) if r["bits"] else "")
        self._set(self.rx_cifrado, r["cifrado"].hex(" ") if r["cifrado"] else
                  ("(sem criptografia)" if not r["criptografado"] else ""))
        if r["texto"] is not None:
            self._set(self.rx_msg, r["texto"])
        elif r["erro"]:
            self._set(self.rx_msg, f"ERRO: {r['erro']}")
        elif not r["criptografado"]:
            self._set(self.rx_msg, "(teste sem criptografia: compare o binário recuperado)")
        desenhar_onda(self.fig_rx, self.ax_rx, r["chips"], r["bits"],
                      f"Forma de onda recebida — Manchester ({conv})")

    def _fechar(self):
        if self.link:
            self.link.fechar()
        self.destroy()


if __name__ == "__main__":
    App().mainloop()
