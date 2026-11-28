# -*- coding: utf-8 -*-
"""
codigos.py - Codigos 2FA (TOTP) por atalho de teclado, na ESTACAO.

- Os codigos vem do sistema 'auth' (api_client.listar_codigos). O servidor so
  entrega as contas do advogado de contexto do usuario logado; secret, login e
  senha nunca chegam aqui.
- Cada atalho global (ex.: Ctrl+F12) aponta para uma conta. Ao apertar, o codigo
  atual vai para a area de transferencia e aparece um balao na bandeja.
- A copia fica fora do historico da area de transferencia do Windows (Win+V) e
  e apagada depois de LIMPAR_APOS_S, se ainda for o mesmo codigo.
- Atalhos globais: Windows (RegisterHotKey) e Linux em sessao X11 (python-xlib).
  No Linux com Wayland nenhum programa pode capturar teclas globais: ali o
  usuario cria um atalho no proprio sistema que roda
      usb-codigo.sh "NOME DA CONTA"
  e o pedido chega ao programa aberto por um socket local, so do usuario.
- No Linux a copia usa wl-copy, xclip ou xsel; sem nenhum deles, a area de
  transferencia da propria janela.

Formato no config.ini (chave 'atalhos_codigos'):
    ctrl+f12=Eproc TJSC|ctrl+f10=PJE
"""

import os
import sys
import time
import shutil
import socket
import select
import threading
import subprocess

import common
import api_client as api

WINDOWS = sys.platform == "win32"
LINUX = sys.platform.startswith("linux")
LIMPAR_APOS_S = 60          # apaga o codigo da area de transferencia depois disso
CACHE_MARGEM_S = 2          # nao reaproveita codigo que vence em menos que isso

MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000
_MODS = {"alt": MOD_ALT, "ctrl": MOD_CONTROL, "shift": MOD_SHIFT, "win": MOD_WIN}

# Opcoes oferecidas na tela: F1..F12 sozinhas ou com Ctrl, Alt, Ctrl+Shift.
OPCAO_NENHUM = "(nenhum)"
PREFIXOS = ["", "ctrl+", "alt+", "ctrl+shift+"]
TECLAS = [f"f{n}" for n in range(1, 13)]


def opcoes_atalho():
    return [OPCAO_NENHUM] + [rotulo(p + t) for p in PREFIXOS for t in TECLAS]


def rotulo(atalho):
    """'ctrl+f12' -> 'Ctrl+F12'."""
    return "+".join(x.upper() if (x[0] == "f" and x[1:].isdigit()) else x.capitalize()
                    for x in normalizar(atalho).split("+"))


def normalizar(atalho):
    return (atalho or "").strip().lower().replace(" ", "")


def parsear(atalho):
    """'ctrl+shift+f10' -> (mods, vk). Levanta ValueError se invalido."""
    partes = normalizar(atalho).split("+")
    tecla, mods = partes[-1], 0
    for m in partes[:-1]:
        if m not in _MODS:
            raise ValueError(f"modificador invalido: {m}")
        mods |= _MODS[m]
    if tecla.startswith("f") and tecla[1:].isdigit() and 1 <= int(tecla[1:]) <= 24:
        return mods, 0x70 + int(tecla[1:]) - 1
    if len(tecla) == 1 and tecla.isalnum():
        return mods, ord(tecla.upper())
    raise ValueError(f"tecla invalida: {tecla}")


# ---------------------------------------------------------------------------
# Mapa atalho -> conta (config.ini)
# ---------------------------------------------------------------------------
def carregar_mapa():
    bruto = str(common.carregar_config().get("atalhos_codigos", "") or "")
    mapa = {}
    for item in bruto.split("|"):
        if "=" not in item:
            continue
        k, nome = item.split("=", 1)
        k, nome = normalizar(k), nome.strip()
        if k and nome:
            mapa[k] = nome
    return mapa


def salvar_mapa(mapa):
    texto = "|".join(f"{k}={v}" for k, v in mapa.items() if k and v)
    return common.salvar_config({"atalhos_codigos": texto})


def atalhos_ativos():
    return bool(common.carregar_config().get("atalhos_codigos_ativos", True))


# ---------------------------------------------------------------------------
# Area de transferencia (Windows, ctypes)
# ---------------------------------------------------------------------------
CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x2


def _w32():
    import ctypes
    from ctypes import wintypes
    u, k = ctypes.windll.user32, ctypes.windll.kernel32
    u.OpenClipboard.argtypes = [wintypes.HWND]
    u.OpenClipboard.restype = wintypes.BOOL
    u.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    u.SetClipboardData.restype = wintypes.HANDLE
    u.GetClipboardData.argtypes = [wintypes.UINT]
    u.GetClipboardData.restype = wintypes.HANDLE
    u.RegisterClipboardFormatW.argtypes = [wintypes.LPCWSTR]
    u.RegisterClipboardFormatW.restype = wintypes.UINT
    k.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    k.GlobalAlloc.restype = wintypes.HGLOBAL
    k.GlobalLock.argtypes = [wintypes.HGLOBAL]
    k.GlobalLock.restype = ctypes.c_void_p
    k.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    return ctypes, u, k


def _abrir_clipboard(u):
    for _ in range(20):  # outro programa pode estar segurando por instantes
        if u.OpenClipboard(None):
            return True
        time.sleep(0.025)
    return False


def _alocar(k, ctypes, dados):
    h = k.GlobalAlloc(GMEM_MOVEABLE, len(dados))
    ptr = k.GlobalLock(h)
    ctypes.memmove(ptr, dados, len(dados))
    k.GlobalUnlock(h)
    return h


# ---------------------------------------------------------------------------
# Area de transferencia (Linux)
# ---------------------------------------------------------------------------
# A janela registra aqui (ler, gravar) para quando nao houver ferramenta externa.
_area_tk = None


def definir_area_da_janela(ler, gravar):
    global _area_tk
    _area_tk = (ler, gravar)


def _ferramenta_linux():
    """(comando_copiar, comando_colar) da primeira ferramenta disponivel."""
    if os.environ.get("WAYLAND_DISPLAY") and shutil.which("wl-copy") and shutil.which("wl-paste"):
        return ["wl-copy"], ["wl-paste", "--no-newline"]
    if os.environ.get("DISPLAY"):
        if shutil.which("xclip"):
            return (["xclip", "-selection", "clipboard", "-in"],
                    ["xclip", "-selection", "clipboard", "-out"])
        if shutil.which("xsel"):
            return ["xsel", "--clipboard", "--input"], ["xsel", "--clipboard", "--output"]
    return None


def _gravar_linux(texto):
    f = _ferramenta_linux()
    if f:
        try:
            # saida descartada: estas ferramentas deixam um processo vivo segurando
            # a copia, e capturar a saida travaria aqui
            p = subprocess.run(f[0], input=texto.encode("utf-8"), timeout=5,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if p.returncode == 0:
                return True
        except Exception:
            pass
    if _area_tk:
        try:
            return bool(_area_tk[1](texto))
        except Exception:
            return False
    return False


def _ler_linux():
    f = _ferramenta_linux()
    if f:
        try:
            p = subprocess.run(f[1], capture_output=True, timeout=5)
            return p.stdout.decode("utf-8", "replace") if p.returncode == 0 else None
        except Exception:
            return None
    if _area_tk:
        try:
            return _area_tk[0]()
        except Exception:
            return None
    return None


# ---------------------------------------------------------------------------
# Copiar / limpar (os dois sistemas)
# ---------------------------------------------------------------------------
def copiar(texto):
    """Copia 'texto' (no Windows, fora do historico do Win+V). True se deu."""
    if not WINDOWS:
        return _gravar_linux(texto)
    ctypes, u, k = _w32()
    if not _abrir_clipboard(u):
        return False
    try:
        u.EmptyClipboard()
        u.SetClipboardData(CF_UNICODETEXT, _alocar(k, ctypes, (texto + "\0").encode("utf-16-le")))
        for nome in ("ExcludeClipboardContentFromMonitorProcessing", "CanIncludeInClipboardHistory"):
            fmt = u.RegisterClipboardFormatW(nome)
            if fmt:
                u.SetClipboardData(fmt, _alocar(k, ctypes, b"\0\0\0\0"))
        return True
    finally:
        u.CloseClipboard()


def _ler_texto():
    ctypes, u, k = _w32()
    if not _abrir_clipboard(u):
        return None
    try:
        h = u.GetClipboardData(CF_UNICODETEXT)
        if not h:
            return None
        ptr = k.GlobalLock(h)
        try:
            return ctypes.wstring_at(ptr)
        finally:
            k.GlobalUnlock(h)
    finally:
        u.CloseClipboard()


def _limpar_se_igual(texto):
    if not WINDOWS:
        if _ler_linux() == texto:
            _gravar_linux("")
        return
    ctypes, u, k = _w32()
    if _ler_texto() != texto:
        return  # o usuario copiou outra coisa nesse meio tempo: nao mexe
    if _abrir_clipboard(u):
        try:
            u.EmptyClipboard()
        finally:
            u.CloseClipboard()


def copiar_e_agendar_limpeza(codigo):
    if not copiar(codigo):
        return False
    t = threading.Timer(LIMPAR_APOS_S, _limpar_se_igual, args=(codigo,))
    t.daemon = True
    t.start()
    return True


# ---------------------------------------------------------------------------
# Linux: teclas globais no X11 e pedido vindo do atalho do sistema
# ---------------------------------------------------------------------------
def sessao_wayland():
    return (os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland"
            or bool(os.environ.get("WAYLAND_DISPLAY")))


def atalhos_suportados():
    """True se este programa consegue capturar teclas globais aqui."""
    if WINDOWS:
        return True
    if not LINUX or sessao_wayland() or not os.environ.get("DISPLAY"):
        return False
    try:
        import Xlib.display  # noqa: F401
        return True
    except Exception:
        return False


def caminho_socket():
    base = os.environ.get("XDG_RUNTIME_DIR")
    if not base or not os.path.isdir(base):
        base = common.PASTA_BASE
    return os.path.join(base, "justitoken-codigos.sock")


def pedir_ao_programa_aberto(conta):
    """usb_estacao.py --codigo NOME. Retorna o codigo de saida do processo."""
    if not LINUX:
        print("--codigo e usado so no Linux.")
        return 64
    if not conta.strip():
        print('Uso: usb-codigo.sh "NOME DA CONTA"')
        return 64
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(5)
            s.connect(caminho_socket())
            s.sendall(conta.strip().encode("utf-8") + b"\n")
            return 0 if s.recv(16).startswith(b"OK") else 1
    except OSError:
        print("A Estacao nao esta aberta (ou ninguem entrou com usuario e senha).")
        return 2


# ---------------------------------------------------------------------------
# Atalhos globais
# ---------------------------------------------------------------------------
class Atalhos:
    """Registra os atalhos do mapa e, a cada tecla, copia o codigo da conta.

    obter_sessao: funcao que devolve a Sessao atual (ou None).
    notificar(msg): balao/aviso ao usuario.  log(msg, nivel): linha de log.
    """

    def __init__(self, obter_sessao, notificar, log):
        self._sessao = obter_sessao
        self._notificar = notificar
        self._log = log
        self._thread = None
        self._tid = None
        self._parar_x11 = threading.Event()
        self._socket = None
        self._pronto = threading.Event()
        self._cache = None            # (momento, expira_em, {nome_upper: codigo})
        self._lock = threading.Lock()

    # -- ciclo de vida -------------------------------------------------------
    def iniciar(self):
        """(Re)carrega o mapa do config.ini e registra os atalhos."""
        self.parar()
        with self._lock:
            self._cache = None  # outro login = outro advogado: nunca reaproveitar
        if not atalhos_ativos():
            return
        if LINUX:
            self._abrir_socket()
        mapa = carregar_mapa()
        if not mapa:
            return
        if not atalhos_suportados():
            if LINUX:
                self._log("[2FA] este ambiente nao permite teclas globais ao programa. Crie "
                          "um atalho no sistema com: usb-codigo.sh \"NOME DA CONTA\"",
                          "aviso")
            return
        self._pronto.clear()
        self._parar_x11 = threading.Event()
        laco = self._laco if WINDOWS else self._laco_x11
        self._thread = threading.Thread(target=laco, args=(mapa,), daemon=True)
        self._thread.start()
        self._pronto.wait(2)

    def parar(self):
        self._parar_x11.set()
        if self._thread and self._tid:
            import ctypes
            ctypes.windll.user32.PostThreadMessageW(self._tid, 0x0012, 0, 0)  # WM_QUIT
        if self._thread:
            self._thread.join(2)
        self._thread = self._tid = None
        self._fechar_socket()

    # -- Linux: socket do atalho do sistema -----------------------------------
    def _abrir_socket(self):
        caminho = caminho_socket()
        try:
            if os.path.exists(caminho):
                os.remove(caminho)
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            anterior = os.umask(0o177)  # nasce so para o proprio usuario
            try:
                s.bind(caminho)
            finally:
                os.umask(anterior)
            os.chmod(caminho, 0o600)
            s.listen(4)
        except OSError as e:
            self._log(f"[2FA] nao consegui abrir o canal de atalho: {e}", "aviso")
            return
        self._socket = s

        def _servir():
            while True:
                try:
                    conn, _ = s.accept()
                except OSError:
                    return  # fechado em parar()
                with conn:
                    try:
                        conn.settimeout(5)
                        conta = conn.recv(256).decode("utf-8", "replace").strip()
                        if not conta:
                            continue
                        conn.sendall(b"OK\n")
                        threading.Thread(target=self._acionar,
                                         args=("atalho do sistema", conta),
                                         daemon=True).start()
                    except OSError:
                        pass
        threading.Thread(target=_servir, daemon=True).start()

    def _fechar_socket(self):
        s, self._socket = self._socket, None
        if s is None:
            return
        try:
            s.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        s.close()
        try:
            os.remove(caminho_socket())
        except OSError:
            pass

    # -- Linux: teclas globais no X11 -----------------------------------------
    def _laco_x11(self, mapa):
        parar = self._parar_x11
        try:
            from Xlib import X, XK, display, error
            d = display.Display()
        except Exception as e:
            self._log(f"[2FA] nao consegui ligar os atalhos no X11: {e}", "aviso")
            self._pronto.set()
            return
        try:
            raiz = d.screen().root
            masc = {MOD_ALT: X.Mod1Mask, MOD_CONTROL: X.ControlMask,
                    MOD_SHIFT: X.ShiftMask, MOD_WIN: X.Mod4Mask}
            relevantes = X.Mod1Mask | X.ControlMask | X.ShiftMask | X.Mod4Mask
            # Num Lock e Caps Lock contam como modificadores: registra as 4 variacoes
            travas = (0, X.LockMask, X.Mod2Mask, X.LockMask | X.Mod2Mask)
            ids = {}
            for atalho, conta in mapa.items():
                try:
                    mods, _vk = parsear(atalho)
                except ValueError as e:
                    self._log(f"[2FA] atalho '{atalho}' ignorado: {e}", "aviso")
                    continue
                tecla = atalho.split("+")[-1]
                nome = tecla.upper() if len(tecla) > 1 else tecla
                codigo = d.keysym_to_keycode(XK.string_to_keysym(nome))
                mascara = 0
                for bit, mx in masc.items():
                    if mods & bit:
                        mascara |= mx
                if not codigo:
                    self._log(f"[2FA] tecla {rotulo(atalho)} nao existe neste teclado.", "aviso")
                    continue
                erro = error.CatchError(error.BadAccess)
                for t in travas:
                    raiz.grab_key(codigo, mascara | t, True, X.GrabModeAsync,
                                  X.GrabModeAsync, onerror=erro)
                d.sync()
                if erro.get_error():
                    self._log(f"[2FA] {rotulo(atalho)} ja esta em uso por outro programa.",
                              "aviso")
                    continue
                ids[(codigo, mascara)] = (atalho, conta)
            if ids:
                self._log("[2FA] atalhos ativos: " + ", ".join(
                    f"{rotulo(a)} = {c}" for a, c in ids.values()))
            self._pronto.set()
            apertadas = set()  # evita repeticao com a tecla segurada
            while not parar.is_set():
                if not d.pending_events():
                    select.select([d.fileno()], [], [], 0.2)
                    continue
                ev = d.next_event()
                if ev.type == X.KeyRelease:
                    apertadas.discard(ev.detail)
                elif ev.type == X.KeyPress and ev.detail not in apertadas:
                    apertadas.add(ev.detail)
                    alvo = ids.get((ev.detail, ev.state & relevantes))
                    if alvo:
                        threading.Thread(target=self._acionar, args=alvo,
                                         daemon=True).start()
        except Exception as e:
            self._log(f"[2FA] atalhos do X11 pararam: {e}", "aviso")
        finally:
            self._pronto.set()
            try:
                d.close()  # o X libera as teclas ao fechar a conexao
            except Exception:
                pass

    def _laco(self, mapa):
        import ctypes
        from ctypes import wintypes
        u, k = ctypes.windll.user32, ctypes.windll.kernel32
        self._tid = k.GetCurrentThreadId()
        ids = {}
        for i, (atalho, conta) in enumerate(mapa.items(), start=1):
            try:
                mods, vk = parsear(atalho)
            except ValueError as e:
                self._log(f"[2FA] atalho '{atalho}' ignorado: {e}", "aviso")
                continue
            if u.RegisterHotKey(None, i, mods | MOD_NOREPEAT, vk):
                ids[i] = (atalho, conta)
            else:
                self._log(f"[2FA] {rotulo(atalho)} ja esta em uso por outro programa.", "aviso")
        if ids:
            self._log("[2FA] atalhos ativos: " + ", ".join(
                f"{rotulo(a)} = {c}" for a, c in ids.values()))
        self._pronto.set()
        msg = wintypes.MSG()
        try:
            while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == 0x0312 and msg.wParam in ids:  # WM_HOTKEY
                    atalho, conta = ids[msg.wParam]
                    threading.Thread(target=self._acionar, args=(atalho, conta),
                                     daemon=True).start()
        finally:
            for i in ids:
                u.UnregisterHotKey(None, i)

    # -- acao ----------------------------------------------------------------
    def _codigos(self):
        """Dict {NOME_EM_MAIUSCULAS: codigo}; reaproveita o ultimo se ainda vale."""
        with self._lock:
            if self._cache:
                quando, expira, dados = self._cache
                if time.time() - quando < expira - CACHE_MARGEM_S:
                    return dados
            r = api.listar_codigos(self._sessao())
            dados = {str(c.get("nome", "")).strip().upper(): str(c.get("codigo", ""))
                     for c in r["contas"]}
            self._cache = (time.time(), r["expira_em"], dados)
            return dados

    def _acionar(self, atalho, conta):
        try:
            codigo = self._codigos().get(conta.strip().upper())
            if not codigo:
                self._notificar(f"2FA: conta '{conta}' não encontrada para este advogado.")
                return
            if copiar_e_agendar_limpeza(codigo):
                self._notificar(f"{conta}: código copiado.")
                self._log(f"[2FA] {rotulo(atalho)}: código de '{conta}' copiado.")
            else:
                self._notificar("2FA: não consegui usar a área de transferência.")
        except api.ErroApi as e:
            self._notificar(f"2FA: {e}")
            self._log(f"[2FA] {rotulo(atalho)}: {e}", "aviso")
        except Exception as e:  # nunca derruba a thread do atalho
            self._log(f"[2FA] erro inesperado: {e}", "erro")
