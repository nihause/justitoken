# -*- coding: utf-8 -*-
"""Roda um comando no GitHub Actions; se falhar, mostra o fim da saida como
aviso da execucao (visivel na pagina sem baixar os registros).
    python Fontes/tests/ci.py comando argumentos...
"""
import sys
import subprocess

p = subprocess.run(sys.argv[1:], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
saida = p.stdout.decode("utf-8", "replace")
sys.stdout.buffer.write(saida.encode("utf-8"))
sys.stdout.flush()
if p.returncode != 0:
    fim = saida[-3500:].replace("%", "%25").replace("\r", "").replace("\n", "%0A")
    print(f"\n::error title=Falhou {' '.join(sys.argv[1:3])[:80]}::{fim}", flush=True)
sys.exit(p.returncode)
