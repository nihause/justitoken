# -*- coding: utf-8 -*-
"""Diagnostico temporario das teclas globais no X11 (so no Linux do GitHub)."""
import time
import select
import subprocess
from Xlib import X, XK, display, error
import Xlib

print("python-xlib", Xlib.__version__)
d = display.Display()
raiz = d.screen().root
cod = d.keysym_to_keycode(XK.string_to_keysym("F12"))
print("keycode F12", cod, "XTEST", d.has_extension("XTEST"), "foco", d.get_input_focus().focus)
erro = error.CatchError(error.BadAccess)
raiz.grab_key(cod, 0, True, X.GrabModeAsync, X.GrabModeAsync, onerror=erro)
raiz.grab_key(cod, X.Mod2Mask, True, X.GrabModeAsync, X.GrabModeAsync, onerror=erro)
d.sync()
print("erro no grab", erro.get_error())


def rodada(nome, ler):
    subprocess.run(["xdotool", "key", "F12"], check=True)
    vistos, fim = [], time.time() + 2
    while time.time() < fim:
        ler(vistos)
    print(nome, vistos)


def por_pending(vistos):
    while d.pending_events():
        e = d.next_event()
        vistos.append((e.type, getattr(e, "detail", None), getattr(e, "state", None)))
    time.sleep(0.05)


def por_select(vistos):
    if not d.pending_events():
        r = select.select([d.fileno()], [], [], 0.2)[0]
        if r:
            vistos.append("legivel")
            time.sleep(0.05)
        return
    e = d.next_event()
    vistos.append((e.type, getattr(e, "detail", None), getattr(e, "state", None)))


rodada("pending", por_pending)
rodada("select", por_select)
subprocess.run(["xdotool", "key", "F12"], check=True)
time.sleep(1)
d.sync()
n = d.pending_events()
print("depois de sync, pendentes:", n,
      [(e.type, getattr(e, "detail", None)) for e in (d.next_event() for _ in range(n))])
