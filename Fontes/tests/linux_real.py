# -*- coding: utf-8 -*-
"""Teste num Linux DE VERDADE (precisa de um X, ex.: xvfb-run, e do xclip).
Confere o que os testes simulados nao alcancam: janelas, copia, teclas globais,
o socket do atalho do sistema e a reabertura depois de atualizar.
    xvfb-run -a python Fontes/tests/linux_real.py
"""
import os
import sys
import time
import tempfile
import subprocess

os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp()
os.environ.setdefault("XDG_RUNTIME_DIR", tempfile.mkdtemp())
os.environ.pop("WAYLAND_DISPLAY", None)
os.environ["XDG_SESSION_TYPE"] = "x11"

FONTES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, FONTES)
import common        # noqa: E402
import codigos       # noqa: E402

FALHAS = []


def conferir(nome, ok):
    print(("OK    " if ok else "FALHA ") + nome, flush=True)
    if not ok:
        FALHAS.append(nome)


def esperar(condicao, segundos=8):
    fim = time.time() + segundos
    while time.time() < fim:
        if condicao():
            return True
        time.sleep(0.1)
    return False


def clipboard():
    p = subprocess.run(["xclip", "-selection", "clipboard", "-out"],
                       capture_output=True, text=True, timeout=5)
    return p.stdout


def apertar(*teclas):
    """Aperta as teclas pelo XTEST usando o codigo real de cada uma, como um
    teclado de verdade. (O xdotool troca o mapa do teclado e usa um codigo
    provisorio no Xvfb, o que nao representa o uso real.)"""
    from Xlib import X, XK, display
    from Xlib.ext import xtest
    d = display.Display()
    codigos_x = [d.keysym_to_keycode(XK.string_to_keysym(t)) for t in teclas]
    for c in codigos_x:
        xtest.fake_input(d, X.KeyPress, c)
    for c in reversed(codigos_x):
        xtest.fake_input(d, X.KeyRelease, c)
    d.sync()
    d.close()


# 1) area de transferencia
conferir("copiar codigo (xclip)", codigos.copiar("123456") and clipboard() == "123456")
codigos._limpar_se_igual("123456")
conferir("apagar o codigo depois", clipboard() == "")

# 2) teclas globais no X11 e pedido pelo atalho do sistema
conferir("atalhos suportados no X11", codigos.atalhos_suportados())
acionados = []
codigos.salvar_mapa({"ctrl+f10": "PROJUDI", "f12": "EPROC"})
atalhos = codigos.Atalhos(lambda: None, lambda m: None, lambda m, n="info": print("   ", m))
atalhos._acionar = lambda atalho, conta: acionados.append(conta)
atalhos.iniciar()
try:
    apertar("Control_L", "F10")
    conferir("tecla Ctrl+F10 capturada", esperar(lambda: "PROJUDI" in acionados))
    apertar("F12")
    conferir("tecla F12 capturada", esperar(lambda: "EPROC" in acionados))
    acionados.clear()
    apertar("Shift_L", "F12")  # combinacao nao cadastrada nao pode acionar nada
    time.sleep(1)
    conferir("Shift+F12 nao aciona", not acionados)
    cod = subprocess.run(["bash", os.path.join(FONTES, "..", "usb-codigo.sh"), "PJE", "TJSC"],
                         timeout=30).returncode
    conferir("usb-codigo.sh fala com o programa aberto",
             cod == 0 and esperar(lambda: "PJE TJSC" in acionados))
    conferir("socket so do dono",
             os.stat(codigos.caminho_socket()).st_mode & 0o077 == 0)
finally:
    atalhos.parar()
conferir("socket removido ao fechar", not os.path.exists(codigos.caminho_socket()))
conferir("sem programa aberto o atalho avisa", codigos.pedir_ao_programa_aberto("X") == 2)

# 3) a janela unica abre de verdade, com o modo servidor desligado e ligado
for ligado in (False, True):
    common.salvar_config({"modo_servidor": ligado, "atalhos_codigos": ""})
    roteiro = (f"import sys; sys.path.insert(0, {FONTES!r}); import usbip_engine as e, "
               "atualizador as a; e.PORTA_CONTROLE = 39241; "
               "a.verificar_em_segundo_plano = lambda *x, **k: None; import justitoken as j; "
               "app = j.JustiToken(); "
               "app.after(2000, lambda: app.exibir_aba('servidor')); "
               "app.after(4000, lambda: app.exibir_aba('estacao')); "
               "app.after(6000, lambda: (print('abriu', app.paineis['servidor'].ativo, "
               "app.paineis['servidor']._controle_ok), app.encerrar())); app.mainloop()")
    p = subprocess.run([sys.executable, "-c", roteiro], capture_output=True, text=True,
                       timeout=90)
    # sem bandeja no ambiente (como aqui e no GNOME) o pystray reclama no stderr;
    # o que nao pode haver e a janela nao abrir ou um erro na interface
    ok = (p.returncode == 0 and f"abriu {ligado} {ligado}" in p.stdout
          and "Exception in Tkinter callback" not in p.stderr)
    conferir(f"janela abre, modo servidor {'ligado' if ligado else 'desligado'}", ok)
    if not ok:
        print(p.stdout[-500:], p.stderr[-2000:])
for modulo in ("justitoken.py", "usb_servidor.py", "usb_estacao.py"):
    r = subprocess.run([sys.executable, os.path.join(FONTES, modulo), "--autoteste"],
                       timeout=60).returncode
    conferir(f"{modulo} --autoteste", r == 0)

print("FALHAS:", FALHAS or "nenhuma")
sys.exit(1 if FALHAS else 0)
