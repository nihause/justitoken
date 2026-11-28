# -*- coding: utf-8 -*-
"""
atualizador.py - Atualizacao automatica do JustiToken pelas versoes publicadas
(Releases) no GitHub.

Como funciona
-------------
- A versao do programa fica no arquivo VERSION (raiz do projeto). No .exe ele
  vai embutido dentro do proprio executavel.
- Verificar: pergunta ao GitHub qual e a ultima Release publicada. So oferece
  atualizacao se ela for mais nova E tiver o pacote deste sistema:
      Windows, .exe da Estacao   -> JustiToken-Estacao-Windows.exe
      Windows, .exe do Servidor  -> JustiToken-Servidor-Windows.exe
      Linux (codigo-fonte)       -> JustiToken-Linux.tar.gz
      Windows (codigo-fonte)     -> JustiToken-Windows-fontes.zip
- Todo download e conferido pelo SHA-256 publicado em SHA256SUMS.txt.
- Aplicar:
    * .exe: baixa o novo, testa (--autoteste), troca o arquivo (o antigo vira
      .old, apagado na proxima abertura) e reabre. O nome do arquivo nao muda,
      entao atalhos e a tarefa de inicio continuam valendo.
    * pasta com o codigo: troca so os arquivos do programa, guardando os antigos
      em .backup_atualizacao/<data-hora>/. Se algo falhar, restaura.
    * clone git: "git pull --ff-only" (recusa se houver alteracao local).
  config.ini, sessao, log e autorizacoes NUNCA sao tocados.

Uso na linha de comando (instalacao por codigo-fonte):
    python atualizador.py --verificar     (codigo de saida 10 = ha versao nova)
    python atualizador.py --aplicar
"""

import os
import re
import sys
import json
import time
import shutil
import hashlib
import tarfile
import zipfile
import tempfile
import datetime
import threading
import subprocess
import urllib.error
import urllib.parse
import urllib.request

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import common  # noqa: E402

# Repositorio publico (dono/nome). Nas instalacoes por codigo-fonte pode ser
# trocado no config.ini (repo_github = dono/nome). O .exe usa sempre o padrao:
# o Servidor roda como administrador e nao deve obedecer a um arquivo editavel
# para decidir de onde baixar o proprio executavel.
REPO_PADRAO = "nihause/justitoken"
BRANCH_PADRAO = "main"
URL_API = "https://api.github.com"
# Hosts de onde um pacote pode ser baixado (sempre por HTTPS)
HOSTS_DOWNLOAD = ("github.com",)
SOMENTE_HTTPS = True

ARQ_SOMAS = "SHA256SUMS.txt"
PACOTE_EXE = {"estacao": "JustiToken-Estacao-Windows.exe",
              "servidor": "JustiToken-Servidor-Windows.exe"}
PACOTE_LINUX = "JustiToken-Linux.tar.gz"
PACOTE_WINDOWS_FONTES = "JustiToken-Windows-fontes.zip"

INTERVALO_REVERIFICAR_MS = 6 * 60 * 60 * 1000  # o Servidor fica dias aberto


def _frozen():
    return bool(getattr(sys, "frozen", False))


# No .exe a "pasta do programa" e a do executavel; AQUI aponta para a pasta
# temporaria do PyInstaller.
PASTA_APP = os.path.dirname(os.path.abspath(sys.executable)) if _frozen() \
    else os.path.dirname(AQUI)
PASTA_BACKUP = os.path.join(PASTA_APP, ".backup_atualizacao")

# O que uma atualizacao pode substituir (caminhos relativos a raiz do projeto).
# Nada fora desta lista e tocado: config.ini, sessao.dat, usb-rede.log, etc.
PERMITIDOS = (
    "VERSION", "README.md", "LICENSE", "LEIA-ME.txt",
    "instalar.bat", "instalar.sh", "atualizar.bat", "atualizar.sh",
    "usb-estacao.bat", "usb-estacao.vbs", "usb-servidor.bat", "usb-servidor.vbs",
    "usb-estacao.sh", "usb-servidor.sh", "usb-codigo.sh", "config.example.ini",
    "Fontes/",
)
# Dentro de Fontes/ nunca sobrescreve estes (dados locais / lixo de build)
IGNORADOS = ("__pycache__", ".claude", "build", "dist", "backup_")
# Dados locais de cada PC: nunca sao substituidos, em qualquer pasta
LOCAIS = ("config.ini", "sessao.dat", "autorizacoes.json")


class ErroAtualizacao(Exception):
    pass


def _repo():
    if _frozen():
        return REPO_PADRAO
    repo = str(common.carregar_config().get("repo_github") or REPO_PADRAO).strip()
    return repo if re.fullmatch(r"[\w.-]+/[\w.-]+", repo) else REPO_PADRAO


def _branch():
    return str(common.carregar_config().get("branch_github") or BRANCH_PADRAO).strip()


def url_pagina():
    return f"https://github.com/{_repo()}/releases/latest"


# ---------------------------------------------------------------------------
# Versao
# ---------------------------------------------------------------------------
def _tupla(v):
    nums = [int(n) for n in re.findall(r"\d+", v or "")[:4]]
    return tuple(nums + [0] * (4 - len(nums)))  # "3.2" == "3.2.0"


def versao_local():
    return common.versao_pacote()


def nome_pacote(papel):
    """Nome do arquivo da Release que serve para ESTA instalacao (ou None)."""
    if _frozen():
        return PACOTE_EXE.get(papel) if common.IS_WIN else None
    if common.IS_LINUX:
        return PACOTE_LINUX
    if common.IS_WIN:
        return PACOTE_WINDOWS_FONTES
    return None


# ---------------------------------------------------------------------------
# GitHub
# ---------------------------------------------------------------------------
def _abrir(url, timeout=20, aceitar=None):
    if SOMENTE_HTTPS and not url.lower().startswith("https://"):
        raise ErroAtualizacao("Endereco sem HTTPS recusado.")
    cab = {"User-Agent": f"JustiToken-Atualizador/{versao_local()}"}
    if aceitar:
        cab["Accept"] = aceitar
    return urllib.request.urlopen(urllib.request.Request(url, headers=cab),
                                  timeout=timeout)


def consultar(timeout=15):
    """Ultima Release publicada: {versao, pagina, pacotes: {nome: {url, tamanho}}}.
    Levanta ErroAtualizacao com a explicacao quando nao der para saber."""
    url = f"{URL_API}/repos/{_repo()}/releases/latest"
    try:
        with _abrir(url, timeout, "application/vnd.github+json") as r:
            dados = json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise ErroAtualizacao("Ainda nao ha nenhuma versao publicada no GitHub.")
        if e.code in (403, 429):
            raise ErroAtualizacao("O GitHub limitou as consultas deste IP; "
                                  "tente de novo em 1 hora.")
        raise ErroAtualizacao(f"O GitHub respondeu com erro {e.code}.")
    except ErroAtualizacao:
        raise
    except Exception as e:
        raise ErroAtualizacao(f"Sem acesso ao GitHub ({e}).")
    versao = str(dados.get("tag_name") or "").strip().lstrip("vV")
    if not re.fullmatch(r"\d+(\.\d+){1,3}", versao):
        raise ErroAtualizacao(f"A ultima versao publicada tem um nome invalido: {versao!r}.")
    pacotes = {}
    for a in dados.get("assets") or []:
        if a.get("name") and a.get("browser_download_url"):
            pacotes[a["name"]] = {"url": a["browser_download_url"],
                                  "tamanho": int(a.get("size") or 0)}
    return {"versao": versao, "pacotes": pacotes,
            "pagina": dados.get("html_url") or url_pagina()}


def situacao(papel=None):
    """Resumo da checagem: {disponivel, local, remota, motivo, release}."""
    res = {"disponivel": False, "local": versao_local(), "remota": None,
           "motivo": "", "release": None}
    try:
        rel = consultar()
    except ErroAtualizacao as e:
        res["motivo"] = str(e)
        return res
    res.update(release=rel, remota=rel["versao"])
    if res["local"] == "0.0.0":
        res["motivo"] = "Nao consegui ler a versao deste programa (arquivo VERSION)."
        return res
    if _tupla(rel["versao"]) <= _tupla(res["local"]):
        return res
    pacote = nome_pacote(papel)
    if not pacote or pacote not in rel["pacotes"] or ARQ_SOMAS not in rel["pacotes"]:
        res["motivo"] = (f"A versao {rel['versao']} ainda nao tem o pacote deste sistema "
                         f"({pacote or 'nao suportado'}).")
        return res
    res["disponivel"] = True
    return res


def _url_permitida(url):
    p = urllib.parse.urlsplit(url)
    if SOMENTE_HTTPS and p.scheme != "https":
        return False
    return p.hostname in HOSTS_DOWNLOAD


def _baixar(url, destino, progresso=None, rotulo="", tamanho=0):
    if not _url_permitida(url):
        raise ErroAtualizacao("Endereco de download fora do GitHub; cancelado.")
    soma = hashlib.sha256()
    baixado, ultimo = 0, -1
    with _abrir(url, timeout=60) as r, open(destino, "wb") as f:
        while True:
            bloco = r.read(262144)
            if not bloco:
                break
            f.write(bloco)
            soma.update(bloco)
            baixado += len(bloco)
            if progresso and tamanho:
                pct = min(100, baixado * 100 // tamanho)
                if pct // 25 != ultimo:
                    ultimo = pct // 25
                    progresso(f"Baixando {rotulo} ... {pct}%")
    if tamanho and baixado != tamanho:
        raise ErroAtualizacao("Download incompleto; tente de novo.")
    return soma.hexdigest()


def _soma_publicada(release, pacote):
    with tempfile.TemporaryDirectory(prefix="justitoken_sha_") as tmp:
        arq = os.path.join(tmp, ARQ_SOMAS)
        _baixar(release["pacotes"][ARQ_SOMAS]["url"], arq)
        with open(arq, encoding="utf-8", errors="replace") as f:
            for linha in f:
                partes = linha.split()
                if len(partes) == 2 and partes[1].lstrip("*") == pacote:
                    return partes[0].lower()
    raise ErroAtualizacao(f"{ARQ_SOMAS} nao informa o codigo de {pacote}.")


def baixar_pacote(release, pacote, destino, progresso=None):
    """Baixa o pacote para 'destino' e confere o SHA-256."""
    if pacote not in release["pacotes"] or ARQ_SOMAS not in release["pacotes"]:
        raise ErroAtualizacao(f"A versao publicada nao tem o arquivo {pacote}.")
    esperado = _soma_publicada(release, pacote)
    info = release["pacotes"][pacote]
    obtido = _baixar(info["url"], destino, progresso, pacote, info["tamanho"])
    if obtido != esperado:
        try:
            os.remove(destino)
        except OSError:
            pass
        raise ErroAtualizacao("O arquivo baixado nao confere (SHA-256 diferente); "
                              "nada foi alterado.")


# ---------------------------------------------------------------------------
# .exe (PyInstaller): troca do proprio executavel
# ---------------------------------------------------------------------------
def _ambiente_limpo():
    """Ambiente para abrir outro .exe do PyInstaller. Sem isto o filho tenta
    reaproveitar a pasta temporaria deste processo, que vai ser apagada."""
    env = dict(os.environ)
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def autoteste_exe(caminho):
    """Abre o executavel baixado em modo de teste. True se ele roda neste PC."""
    try:
        p = subprocess.run([caminho, "--autoteste"], env=_ambiente_limpo(),
                           timeout=120, creationflags=0x08000000 if common.IS_WIN else 0)
        return p.returncode == 0
    except OSError as e:
        # 740 = o executavel exige administrador e este processo nao e: o teste
        # nao da para rodar, mas o SHA-256 ja foi conferido.
        return getattr(e, "winerror", None) == 740
    except subprocess.TimeoutExpired:
        return False


def trocar_executavel(atual, novo):
    """Poe 'novo' no lugar de 'atual'. O Windows deixa renomear um .exe em uso,
    so nao deixa apagar; por isso o antigo vira .old."""
    antigo = atual + ".old"
    if os.path.exists(antigo):
        try:
            os.remove(antigo)
        except OSError:
            antigo = f"{atual}.{int(time.time())}.old"
    os.replace(atual, antigo)
    try:
        os.replace(novo, atual)
    except OSError:
        os.replace(antigo, atual)  # desfaz: nunca fica sem programa
        raise
    return antigo


def limpar_antigos(tentativas=6, espera=5):
    """Apaga as sobras da atualizacao anterior (o processo antigo pode demorar
    alguns segundos para soltar o arquivo)."""
    if not _frozen():
        return
    base = os.path.basename(sys.executable)

    def _t():
        for _ in range(tentativas):
            time.sleep(espera)
            sobrou = False
            try:
                nomes = os.listdir(PASTA_APP)
            except OSError:
                return
            for n in nomes:
                if n.startswith(base + ".") and n.endswith(".old"):
                    try:
                        os.remove(os.path.join(PASTA_APP, n))
                    except OSError:
                        sobrou = True
            if not sobrou:
                return
    threading.Thread(target=_t, daemon=True).start()


def _aplicar_exe(release, pacote, progresso):
    atual = os.path.abspath(sys.executable)
    novo = atual + ".novo"
    try:
        baixar_pacote(release, pacote, novo, progresso)
        progresso("Testando o programa novo antes de trocar...")
        if not autoteste_exe(novo):
            raise ErroAtualizacao("O programa novo nao abriu no teste; mantive o atual.")
        trocar_executavel(atual, novo)
    except PermissionError:
        return False, (f"Sem permissao para gravar em {PASTA_APP}. Baixe a versao nova em "
                       f"{release['pagina']}")
    finally:
        if os.path.exists(novo):
            try:
                os.remove(novo)
            except OSError:
                pass
    return True, f"Atualizado para a versao {release['versao']}."


# ---------------------------------------------------------------------------
# Instalacao por codigo-fonte
# ---------------------------------------------------------------------------
def _eh_clone_git():
    return os.path.isdir(os.path.join(PASTA_APP, ".git")) and shutil.which("git") is not None


def _git(*args):
    p = subprocess.run(["git", "-C", PASTA_APP, *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=120,
                       creationflags=0x08000000 if common.IS_WIN else 0)
    return p.returncode, ((p.stdout or "") + (p.stderr or "")).strip()


def _aplicar_git(progresso):
    cod, saida = _git("status", "--porcelain", "--untracked-files=no")
    if cod == 0 and saida:
        return False, ("Ha alteracoes locais nos arquivos do programa; para nao perde-las "
                       "a atualizacao foi cancelada. Faca commit/stash e tente de novo.")
    progresso("Baixando atualizacao (git pull)...")
    cod, saida = _git("pull", "--ff-only", "origin", _branch())
    if cod != 0:
        return False, f"git pull falhou: {saida[-300:]}"
    return True, "Atualizado via git."


def _caminho_permitido(rel):
    rel = rel.replace("\\", "/")
    if rel.startswith("/") or ".." in rel.split("/"):
        return False
    partes = rel.split("/")
    if partes[-1].lower() in LOCAIS or partes[-1].lower().endswith(".log"):
        return False
    if rel.startswith("Fontes/") and any(
            p == ign or p.startswith(ign) for p in partes[1:] for ign in IGNORADOS):
        return False
    return any(rel == p or (p.endswith("/") and rel.startswith(p)) for p in PERMITIDOS)


def _extrair(pacote, destino):
    """Extrai .zip ou .tar.gz recusando caminhos que saiam de 'destino' e links."""
    raiz = os.path.realpath(destino) + os.sep

    def _dentro(nome):
        return os.path.realpath(os.path.join(destino, nome)).startswith(raiz)

    if zipfile.is_zipfile(pacote):
        with zipfile.ZipFile(pacote) as z:
            if not all(_dentro(n) for n in z.namelist()):
                raise ErroAtualizacao("Pacote com caminho invalido; cancelado.")
            z.extractall(destino)
        return
    try:
        with tarfile.open(pacote, "r:gz") as t:
            membros = t.getmembers()
            if not all((m.isfile() or m.isdir()) and _dentro(m.name) for m in membros):
                raise ErroAtualizacao("Pacote com caminho invalido; cancelado.")
            if hasattr(tarfile, "data_filter"):
                t.extractall(destino, members=membros, filter="data")
            else:
                t.extractall(destino, members=membros)
    except tarfile.TarError:
        raise ErroAtualizacao("O arquivo baixado nao e um pacote valido.")


def _achar_raiz(extraido):
    if os.path.isfile(os.path.join(extraido, "VERSION")):
        return extraido
    for nome in os.listdir(extraido):
        if os.path.isfile(os.path.join(extraido, nome, "VERSION")):
            return os.path.join(extraido, nome)
    raise ErroAtualizacao("O pacote baixado nao parece ser do JustiToken (sem VERSION).")


def copiar_arquivos(origem, destino_app, pasta_backup):
    """Copia os arquivos permitidos de 'origem' sobre 'destino_app'. Se falhar no
    meio, restaura tudo. Retorna a lista dos caminhos relativos alterados."""
    plano = []
    for base, _dirs, arquivos in os.walk(origem):
        for nome in arquivos:
            full = os.path.join(base, nome)
            rel = os.path.relpath(full, origem).replace("\\", "/")
            if not _caminho_permitido(rel):
                continue
            destino = os.path.join(destino_app, *rel.split("/"))
            if os.path.isfile(destino):
                with open(full, "rb") as a, open(destino, "rb") as b:
                    if a.read() == b.read():
                        continue
            plano.append((rel, full, destino))
    # VERSION por ultimo: se a copia parar no meio, a versao antiga continua
    # marcada e a atualizacao e oferecida de novo.
    plano.sort(key=lambda x: x[0] == "VERSION")

    feitos = []  # (destino, copia_do_antigo ou None)
    try:
        for rel, full, destino in plano:
            copia = None
            if os.path.isfile(destino):
                copia = os.path.join(pasta_backup, *rel.split("/"))
                os.makedirs(os.path.dirname(copia), exist_ok=True)
                shutil.copy2(destino, copia)
            os.makedirs(os.path.dirname(destino), exist_ok=True)
            feitos.append((destino, copia))
            shutil.copyfile(full, destino)
            if os.name != "nt" and rel.endswith(".sh"):
                os.chmod(destino, 0o755)  # sem isto o atalho do Linux para de abrir
    except Exception:
        for destino, copia in reversed(feitos):
            try:
                if copia:
                    shutil.copyfile(copia, destino)
                else:
                    os.remove(destino)
            except OSError:
                pass
        raise
    return [p[0] for p in plano]


def _instalar_dependencias(progresso):
    """So dentro do ambiente virtual criado pelo instalar.sh; nunca mexe no
    Python do sistema sem o usuario pedir."""
    if sys.prefix == getattr(sys, "base_prefix", sys.prefix):
        return False
    progresso("Atualizando as bibliotecas...")
    req = os.path.join(PASTA_APP, "Fontes", "requirements.txt")
    try:
        p = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-r", req],
                           capture_output=True, timeout=600)
        return p.returncode == 0
    except Exception:
        return False


def _aplicar_pacote(release, pacote, progresso):
    with tempfile.TemporaryDirectory(prefix="justitoken_upd_") as tmp:
        arq = os.path.join(tmp, pacote)
        baixar_pacote(release, pacote, arq, progresso)
        extr = os.path.join(tmp, "x")
        os.makedirs(extr)
        _extrair(arq, extr)
        origem = _achar_raiz(extr)
        backup = os.path.join(PASTA_BACKUP,
                              datetime.datetime.now().strftime("%Y%m%d_%H%M%S"))
        progresso("Aplicando arquivos...")
        alterados = copiar_arquivos(origem, PASTA_APP, backup)
    msg = f"Atualizado para a versao {release['versao']} ({len(alterados)} arquivo(s))."
    if "Fontes/requirements.txt" in alterados and not _instalar_dependencias(progresso):
        msg += (" As bibliotecas mudaram: rode o passo 1 do instalador "
                "(instalar.sh ou instalar.bat).")
    return True, msg


def aplicar(progresso=None, papel=None):
    """Aplica a atualizacao. Retorna (ok, mensagem)."""
    progresso = progresso or (lambda _t: None)
    try:
        if not _frozen() and _eh_clone_git():
            return _aplicar_git(progresso)
        s = situacao(papel)
        if not s["disponivel"]:
            return False, s["motivo"] or f"Voce ja esta na versao {s['local']}."
        if _frozen():
            return _aplicar_exe(s["release"], nome_pacote(papel), progresso)
        return _aplicar_pacote(s["release"], nome_pacote(papel), progresso)
    except ErroAtualizacao as e:
        return False, str(e)
    except Exception as e:
        return False, f"Falha na atualizacao: {e}"


def reiniciar(app=None):
    """Reabre o programa ja na versao nova."""
    try:
        if app is not None and getattr(app, "bandeja", None):
            app.bandeja.parar()  # senao sobra um icone fantasma ao lado do relogio
    except Exception:
        pass
    try:
        if _frozen():
            args = [sys.executable] + sys.argv[1:]
        else:
            args = [sys.executable] + sys.argv
        if os.name == "nt":
            subprocess.Popen(args, env=_ambiente_limpo(), close_fds=True,
                             cwd=os.getcwd() if not _frozen() else PASTA_APP,
                             creationflags=0x00000200)  # CREATE_NEW_PROCESS_GROUP
            os._exit(0)
        os.execv(sys.executable, args)
    except Exception as e:
        common.registrar_log("ATUALIZADOR", f"[ERRO] nao consegui reabrir: {e}")


def autoteste():
    """Usado por --autoteste: confirma que o programa carrega por inteiro."""
    try:
        import customtkinter as ctk
        ctk.set_default_color_theme("blue")  # le arquivos embutidos no .exe
        if versao_local() == "0.0.0":
            return 3
        return 0
    except Exception:
        return 1


# ---------------------------------------------------------------------------
# Integracao com as janelas (Servidor / Estacao)
# ---------------------------------------------------------------------------
def verificar_em_segundo_plano(app, log, papel, manual=False):
    """Checa sem travar a janela; se houver versao nova, pergunta se atualiza.
    A checagem automatica repete a cada 6 h e se desliga com
    verificar_atualizacao = false no config.ini. 'manual' = pedida pelo usuario."""
    if not manual:
        limpar_antigos()
        _agendar(app, log, papel)
        if common.carregar_config().get("verificar_atualizacao") is False:
            return
    _checar(app, log, papel, manual)


def _agendar(app, log, papel):
    def _repetir():
        if common.carregar_config().get("verificar_atualizacao") is not False:
            _checar(app, log, papel, False)
        _agendar(app, log, papel)
    try:
        # um unico ciclo por janela, mesmo que o usuario saia e entre de novo
        antigo = getattr(app, "_ciclo_atualizacao", None)
        if antigo:
            app.after_cancel(antigo)
        app._ciclo_atualizacao = app.after(INTERVALO_REVERIFICAR_MS, _repetir)
    except Exception:
        pass


def _checar(app, log, papel, manual):
    if getattr(app, "_atualizando", False):
        return

    def _t():
        s = situacao(papel)
        app.after(0, lambda: _resultado(app, log, papel, manual, s))
    threading.Thread(target=_t, daemon=True).start()


def _resultado(app, log, papel, manual, s):
    from tkinter import messagebox
    if not s["disponivel"]:
        texto = s["motivo"] or f"Voce esta na versao mais nova ({s['local']})."
        if manual:
            log(texto, "aviso" if s["motivo"] else "ok")
            messagebox.showinfo(common.APP_NAME, texto)
        return
    if getattr(app, "_atualizando", False):
        return
    # nao insiste a cada 6 h numa versao que o usuario ja recusou
    if not manual and getattr(app, "_versao_recusada", None) == s["remota"]:
        return
    log(f"Atualizacao disponivel: {s['local']} -> {s['remota']}.", "aviso")
    app._atualizando = True
    try:
        app.mostrar_janela()
    except Exception:
        pass
    if not messagebox.askyesno(
            common.APP_NAME,
            f"Ha uma versao nova ({s['remota']}). Voce usa a {s['local']}.\n\n"
            "Atualizar agora? O programa baixa e reinicia sozinho."):
        app._versao_recusada = s["remota"]
        app._atualizando = False
        return

    def _t():
        ok, texto = aplicar(lambda t: app.after(0, lambda: log(t, "info")), papel)
        app.after(0, lambda: _fim(app, log, ok, texto))
    threading.Thread(target=_t, daemon=True).start()


def _fim(app, log, ok, texto):
    from tkinter import messagebox
    log(texto, "ok" if ok else "erro")
    if ok:
        messagebox.showinfo(common.APP_NAME, texto + "\n\nO programa vai reiniciar.")
        reiniciar(app)
        app._atualizando = False
        return
    app._atualizando = False
    if messagebox.askyesno(common.APP_NAME,
                           texto + "\n\nAbrir a pagina de download no navegador?"):
        import webbrowser
        webbrowser.open(url_pagina())


if __name__ == "__main__":
    modo = (sys.argv[1] if len(sys.argv) > 1 else "--verificar")
    if modo == "--verificar":
        s = situacao()
        if s["remota"] is None or (s["motivo"] and not s["disponivel"]):
            print(f"Versao local {s['local']}. {s['motivo']}")
            sys.exit(2)
        print(f"Versao local {s['local']}, publicada {s['remota']}. "
              + ("HA ATUALIZACAO." if s["disponivel"] else "Voce esta em dia."))
        sys.exit(10 if s["disponivel"] else 0)
    elif modo == "--aplicar":
        ok, msg = aplicar(print)
        print(msg)
        sys.exit(0 if ok else 1)
    else:
        print(__doc__)
        sys.exit(64)
