# -*- coding: utf-8 -*-
"""
justitoken.py - JustiToken: um programa so, que usa e compartilha tokens USB.

  Aba "Usar token"          -> anexa o token que esta em outro computador
                               (pede usuario e senha JustiSoft).
  Aba "Compartilhar token"  -> este computador empresta os tokens plugados nele.
                               Fica desligada ate o usuario ativar.

As duas podem funcionar ao mesmo tempo. Roda em Windows e Linux.

Opcoes de linha de comando:
    --aba estacao|servidor   abre nessa aba
    --autoteste              confere se o programa carrega (usado na atualizacao)
    --codigo "CONTA"         Linux: pede um codigo 2FA ao programa ja aberto
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common          # noqa: E402
import usbip_engine as eng  # noqa: E402
import bandeja          # noqa: E402
import atualizador      # noqa: E402
import codigos          # noqa: E402
import sessao as ss     # noqa: E402

try:
    import customtkinter as ctk
    from tkinter import messagebox
except Exception as e:  # pragma: no cover
    print("CustomTkinter nao instalado. Rode o instalar.bat ou o instalar.sh.", e)
    sys.exit(1)

from usb_estacao import PainelEstacao    # noqa: E402
from usb_servidor import PainelServidor  # noqa: E402

ROTULOS = {"estacao": "⬇  Usar token", "servidor": "⬆  Compartilhar token"}
NOME_TAREFA = "JustiToken"
TAREFAS_ANTIGAS = ("USBRede_Estacao", "USBRede_Servidor")
ARG_ELEVADO = "--elevado"


# ---------------------------------------------------------------------------
# Modo servidor
# ---------------------------------------------------------------------------
def modo_servidor_ligado():
    """Se o usuario nunca escolheu, liga sozinho para quem ja usava o Servidor:
    o .exe antigo com 'servidor' no nome ou um config com tokens compartilhados."""
    cfg = common.carregar_config()
    if "modo_servidor" in cfg:
        return cfg["modo_servidor"] is True
    nome = os.path.basename(sys.executable if getattr(sys, "frozen", False)
                            else sys.argv[0]).lower()
    return "servidor" in nome or bool(common.get_lista(cfg, "compartilhados"))


def reabrir_como_admin():
    """Windows: abre de novo este programa como administrador. True se abriu."""
    if not common.IS_WIN:
        return False
    import ctypes
    import subprocess
    args = [a for a in (sys.argv[1:] if getattr(sys, "frozen", False) else sys.argv)
            if a != ARG_ELEVADO] + [ARG_ELEVADO]
    os.environ["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    try:
        r = ctypes.windll.shell32.ShellExecuteW(
            None, "runas", sys.executable, subprocess.list2cmdline(args), None, 1)
        return r > 32
    except Exception:
        return False
    finally:
        os.environ.pop("PYINSTALLER_RESET_ENVIRONMENT", None)


# ---------------------------------------------------------------------------
# Um so JustiToken aberto por usuario
# ---------------------------------------------------------------------------
_trava = None


def pegar_trava(espera=12):
    """False se ja ha outro aberto. Espera um pouco porque, ao reabrir depois de
    atualizar, o processo antigo ainda pode estar saindo."""
    global _trava
    fim = time.time() + espera
    while True:
        if common.IS_WIN:
            import ctypes
            k = ctypes.WinDLL("kernel32", use_last_error=True)
            k.CreateMutexW.restype = ctypes.c_void_p
            k.CloseHandle.argtypes = [ctypes.c_void_p]
            h = k.CreateMutexW(None, False, "JustiToken_unico")
            erro = ctypes.get_last_error()
            if h and erro != 183:        # 183 = ja existe
                _trava = h
                return True
            if h:
                k.CloseHandle(h)
            elif erro == 5:              # existe e pertence a um admin
                pass
            else:
                return True              # nao deu para saber: nao impede de abrir
        else:
            import fcntl
            f = open(os.path.join(common.PASTA_BASE, ".justitoken.lock"), "w")
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                _trava = f
                return True
            except OSError:
                f.close()
        if time.time() >= fim:
            return False
        time.sleep(0.5)


# ---------------------------------------------------------------------------
# Janela
# ---------------------------------------------------------------------------
class JustiToken(ctk.CTk):
    def __init__(self, aba=None):
        super().__init__()
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")
        self.title(f"{common.APP_NAME} v{common.VERSAO}")
        try:
            common.aplicar_icone(self, "justitoken-estacao")
        except Exception:
            pass
        self.geometry("720x830")
        self.minsize(660, 700)
        self.configure(fg_color=common.COR_FUNDO)
        self.bandeja = None
        self.paineis = {}
        self.aba_atual = None

        # rodape primeiro, para nunca ser espremido
        self.lbl_status = common.criar_rodape(self)

        self.seletor = ctk.CTkSegmentedButton(
            self, values=list(ROTULOS.values()), height=40,
            font=(common.FONTE, 14, "bold"), selected_color=common.COR_DESTAQUE2,
            command=self._escolher)
        self.seletor.pack(fill="x", padx=24, pady=(12, 2))
        self.corpo = ctk.CTkFrame(self, fg_color="transparent")
        self.corpo.pack(fill="both", expand=True)

        servidor = modo_servidor_ligado()
        # decidido antes de criar os paineis, que podem apagar uma sessao vencida
        sessao_salva = bool(common.carregar_config().get("manter_conectado", False)
                            and ss.carregar_sessao())
        if aba not in ROTULOS:
            aba = "servidor" if servidor and not sessao_salva else "estacao"

        self.protocol("WM_DELETE_WINDOW", self.encerrar)
        self.paineis["servidor"] = PainelServidor(self, self.corpo)
        self.paineis["estacao"] = PainelEstacao(self, self.corpo)
        self.exibir_aba(aba)
        if servidor:
            self.paineis["servidor"].ativar()

        self._configurar_bandeja()
        # discreto como antes: quem inicia sozinho vai para perto do relogio
        if bandeja.DISPONIVEL and (sessao_salva or (
                servidor and common.carregar_config().get("auto_compartilhar"))):
            self.ocultar()
        self.after(800, self._atualizar_status)
        self.after(4000, lambda: atualizador.verificar_em_segundo_plano(self, self.log))

    # ---- abas -------------------------------------------------------------
    def _escolher(self, rotulo):
        self.exibir_aba(next(k for k, v in ROTULOS.items() if v == rotulo))

    def exibir_aba(self, aba):
        if aba != self.aba_atual:
            if self.aba_atual:
                self.paineis[self.aba_atual].pack_forget()
            self.paineis[aba].pack(fill="both", expand=True)
            self.aba_atual = aba
        self.seletor.set(ROTULOS[aba])
        self.update_idletasks()
        self.paineis[aba].ao_exibir()
        self._pintar_status()

    def log(self, msg, nivel="info"):
        """Avisos do programa (atualizacao) vao para o historico da aba a vista."""
        painel = self.paineis.get(self.aba_atual)
        if painel is not None:
            painel.log(msg, nivel)

    def _pintar_status(self):
        try:
            self.lbl_status.configure(text=self.paineis[self.aba_atual].texto_status())
        except Exception:
            pass

    def _atualizar_status(self):
        self._pintar_status()
        self.after(3000, self._atualizar_status)

    # ---- janela e bandeja -------------------------------------------------
    def _configurar_bandeja(self):
        self.bandeja = bandeja.Bandeja(self, common.APP_NAME, cor=common.COR_DESTAQUE,
                                       tipo="estacao")
        if bandeja.DISPONIVEL:
            self.bandeja.iniciar()
            self.protocol("WM_DELETE_WINDOW", self._fechar_pelo_x)

    def mostrar_janela(self, aba=None):
        if aba:
            self.exibir_aba(aba)
        self.deiconify()
        self.lift()
        self.focus_force()
        self.paineis[self.aba_atual].ao_exibir()

    def ocultar(self):
        # No Linux nem todo ambiente mostra icone na bandeja (ex.: GNOME): sumir
        # com a janela deixaria o programa inalcancavel, entao so minimiza.
        if bandeja.CONFIAVEL:
            self.withdraw()
        else:
            self.iconify()

    def _fechar_pelo_x(self):
        if bandeja.CONFIAVEL:
            self.withdraw()
        elif messagebox.askyesno(
                common.APP_NAME, "Encerrar o programa? Se este computador compartilha "
                "tokens, eles deixam de ser atendidos.\n\n(Nao = apenas minimizar)"):
            self.encerrar()
        else:
            self.iconify()

    def encerrar(self):
        for painel in self.paineis.values():
            try:
                painel.ao_encerrar()
            except Exception:
                pass
        try:
            if self.bandeja:
                self.bandeja.parar()
        except Exception:
            pass
        self.destroy()

    def procurar_atualizacao(self):
        atualizador.verificar_em_segundo_plano(self, self.log, manual=True)

    # ---- iniciar com o sistema --------------------------------------------
    def criar_inicio_automatico(self):
        """Um unico inicio automatico para o programa. Chamar fora da interface."""
        alvo = sys.executable if getattr(sys, "frozen", False) \
            else os.path.abspath(__file__)
        ok = eng.criar_tarefa_inicio(NOME_TAREFA, alvo)
        if ok:  # as tarefas dos dois programas antigos abririam em duplicidade
            for antiga in TAREFAS_ANTIGAS:
                if eng.tarefa_existe(antiga):
                    eng.remover_tarefa_inicio(antiga)
        return ok


def main(aba=None, argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if "--autoteste" in argv:
        return atualizador.autoteste()
    if "--codigo" in argv:
        return codigos.pedir_ao_programa_aberto(" ".join(argv[argv.index("--codigo") + 1:]))
    if "--aba" in argv:
        i = argv.index("--aba")
        aba = argv[i + 1] if i + 1 < len(argv) else aba
    # quem compartilha precisa de administrador: sem isso, cada pedido de uma
    # estacao abriria um aviso do Windows numa tela onde pode nao haver ninguem
    if (common.IS_WIN and ARG_ELEVADO not in argv and modo_servidor_ligado()
            and not eng.eh_admin() and reabrir_como_admin()):
        return 0
    if not pegar_trava():
        import tkinter
        raiz = tkinter.Tk()
        raiz.withdraw()
        messagebox.showinfo(common.APP_NAME, "O JustiToken ja esta aberto neste "
                            "computador (veja perto do relogio).")
        raiz.destroy()
        return 1
    JustiToken(aba).mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
