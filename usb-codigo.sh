#!/usr/bin/env bash
# Copia o codigo 2FA de uma conta, pedindo ao programa Estacao ja aberto.
# Use num atalho de teclado do sistema (principalmente em Wayland):
#   usb-codigo.sh "NOME DA CONTA"
RAIZ="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="$RAIZ/.venv/bin/python"; [ -x "$PY" ] || PY=python3
cd "$RAIZ/Fontes" && exec "$PY" usb_estacao.py --codigo "$@"
