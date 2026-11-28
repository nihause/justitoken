# -*- coding: utf-8 -*-
"""
compilar.py - Gera todos os instaladores, separados por sistema.

    python Fontes/compilar.py              (no Windows: .exe + pacotes)
    python Fontes/compilar.py --so-pacotes (qualquer sistema: so os pacotes)

Resultado (nomes iguais aos da Release no GitHub; o atualizador depende deles):
    Instaladores/Windows/JustiToken-Estacao-Windows.exe
    Instaladores/Windows/JustiToken-Servidor-Windows.exe
    Instaladores/Windows/JustiToken-Windows-fontes.zip
    Instaladores/Linux/JustiToken-Linux.tar.gz
    Instaladores/SHA256SUMS.txt

So entram nos pacotes os arquivos listados abaixo: config.ini, sessao, logs e
backups da pasta de trabalho nunca sao incluidos.
"""

import os
import sys
import gzip
import glob
import shutil
import hashlib
import tarfile
import zipfile
import tempfile
import subprocess

FONTES = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(FONTES)

COMUNS = ["VERSION", "README.md", "config.example.ini"]
SO_LINUX = ["instalar.sh", "atualizar.sh", "usb-estacao.sh", "usb-servidor.sh",
            "usb-codigo.sh"]
SO_WINDOWS = ["LEIA-ME.txt", "instalar.bat", "atualizar.bat", "usb-estacao.bat",
              "usb-estacao.vbs", "usb-servidor.bat", "usb-servidor.vbs"]
CODIGO = ["Fontes/*.py", "Fontes/*.spec", "Fontes/requirements.txt",
          "Fontes/assets/icones/*.ico", "Fontes/scripts/*.sh"]

EXES = {"usb-estacao.spec": ("usb-estacao.exe", "JustiToken-Estacao-Windows.exe"),
        "usb-servidor.spec": ("usb-servidor.exe", "JustiToken-Servidor-Windows.exe")}


def versao():
    with open(os.path.join(RAIZ, "VERSION"), encoding="utf-8") as f:
        return f.read().strip()


def arquivos(especificos):
    nomes = list(COMUNS) + list(especificos)
    for padrao in CODIGO:
        achados = sorted(glob.glob(os.path.join(RAIZ, padrao)))
        nomes += [os.path.relpath(a, RAIZ).replace("\\", "/") for a in achados]
    return nomes


def conteudo(rel):
    """Bytes do arquivo com o fim de linha certo para o destino."""
    with open(os.path.join(RAIZ, rel), "rb") as f:
        dados = f.read()
    if rel.endswith(".ico"):
        return dados
    dados = dados.replace(b"\r\n", b"\n")
    if rel.endswith((".bat", ".vbs")):
        dados = dados.replace(b"\n", b"\r\n")  # .sh com CRLF nao roda no Linux
    return dados


def pacote_linux(destino):
    pasta = f"justitoken-{versao()}"
    with open(destino, "wb") as saida, \
            gzip.GzipFile(fileobj=saida, mode="wb", mtime=0) as gz, \
            tarfile.open(fileobj=gz, mode="w") as tar:
        for rel in arquivos(SO_LINUX):
            dados = conteudo(rel)
            info = tarfile.TarInfo(f"{pasta}/{rel}")
            info.size = len(dados)
            info.mode = 0o755 if rel.endswith(".sh") else 0o644
            with tempfile.SpooledTemporaryFile() as tmp:
                tmp.write(dados)
                tmp.seek(0)
                tar.addfile(info, tmp)


def pacote_windows_fontes(destino):
    pasta = f"justitoken-{versao()}"
    with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as z:
        for rel in arquivos(SO_WINDOWS):
            z.writestr(f"{pasta}/{rel}", conteudo(rel))


def compilar_exes(destino):
    # a compilacao acontece fora da pasta do projeto (Google Drive trava arquivos)
    with tempfile.TemporaryDirectory(prefix="justitoken_build_") as tmp:
        for spec, (gerado, final) in EXES.items():
            subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
                            "--workpath", os.path.join(tmp, "work"),
                            "--distpath", os.path.join(tmp, "dist"), spec],
                           cwd=FONTES, check=True)
            shutil.copyfile(os.path.join(tmp, "dist", gerado), os.path.join(destino, final))


def somas(base):
    linhas = []
    for sistema in ("Windows", "Linux"):
        for nome in sorted(os.listdir(os.path.join(base, sistema))):
            if not nome.startswith("JustiToken-"):
                continue  # instalador de terceiros e LEIA-ME nao vao para a Release
            with open(os.path.join(base, sistema, nome), "rb") as f:
                linhas.append(f"{hashlib.sha256(f.read()).hexdigest()}  {nome}\n")
    with open(os.path.join(base, "SHA256SUMS.txt"), "w", encoding="ascii", newline="\n") as f:
        f.writelines(linhas)
    return linhas


def main():
    base = os.path.join(RAIZ, "Instaladores")
    if "--saida" in sys.argv:
        base = os.path.abspath(sys.argv[sys.argv.index("--saida") + 1])
    win, lin = os.path.join(base, "Windows"), os.path.join(base, "Linux")
    os.makedirs(win, exist_ok=True)
    os.makedirs(lin, exist_ok=True)
    if "--so-pacotes" not in sys.argv:
        if os.name != "nt":
            sys.exit("Os .exe so podem ser compilados no Windows; use --so-pacotes.")
        compilar_exes(win)
    pacote_linux(os.path.join(lin, "JustiToken-Linux.tar.gz"))
    pacote_windows_fontes(os.path.join(win, "JustiToken-Windows-fontes.zip"))
    print(f"\nVersao {versao()} em {base}:")
    print("".join(somas(base)))


if __name__ == "__main__":
    main()
