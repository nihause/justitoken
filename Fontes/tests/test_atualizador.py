# -*- coding: utf-8 -*-
"""Testa a atualizacao de ponta a ponta contra um "GitHub" local (sem internet).
Rode:  python Fontes/tests/test_atualizador.py
"""
import os
import sys
import json
import shutil
import hashlib
import tarfile
import tempfile
import threading
import unittest
import http.server
from unittest import mock

FONTES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, FONTES)
import atualizador as at  # noqa: E402
import compilar           # noqa: E402


class GitHubFalso:
    """Serve /repos/x/y/releases/latest e os arquivos da Release."""

    def __init__(self):
        self.versao, self.arquivos = None, {}
        eu = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                if self.path.endswith("/releases/latest"):
                    if eu.versao is None:
                        return self.send_error(404)
                    corpo = json.dumps({"tag_name": "v" + eu.versao, "assets": [
                        {"name": n, "size": len(d),
                         "browser_download_url": f"{eu.url}/arq/{n}"}
                        for n, d in eu.arquivos.items()]}).encode()
                else:
                    corpo = eu.arquivos.get(self.path.rsplit("/", 1)[-1])
                    if corpo is None:
                        return self.send_error(404)
                self.send_response(200)
                self.send_header("Content-Length", str(len(corpo)))
                self.end_headers()
                self.wfile.write(corpo)

        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.srv.server_port}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def publicar(self, versao, arquivos, somas=None):
        self.versao = versao
        self.arquivos = dict(arquivos)
        if somas is None:
            somas = "".join(f"{hashlib.sha256(d).hexdigest()}  {n}\n"
                            for n, d in arquivos.items())
        self.arquivos[at.ARQ_SOMAS] = somas.encode()


def _escrever(raiz, rel, texto):
    arq = os.path.join(raiz, *rel.split("/"))
    os.makedirs(os.path.dirname(arq), exist_ok=True)
    with open(arq, "w", encoding="utf-8", newline="\n") as f:
        f.write(texto)


def _ler(raiz, rel):
    with open(os.path.join(raiz, *rel.split("/")), encoding="utf-8") as f:
        return f.read()


def _tar(tmp, versao, arquivos):
    origem = os.path.join(tmp, "novo")
    shutil.rmtree(origem, ignore_errors=True)
    for rel, texto in {"VERSION": versao + "\n", **arquivos}.items():
        _escrever(origem, rel, texto)
    destino = os.path.join(tmp, "p.tar.gz")
    with tarfile.open(destino, "w:gz") as t:
        t.add(origem, arcname=f"justitoken-{versao}")
    with open(destino, "rb") as f:
        return f.read()


class TestAtualizacao(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.gh = GitHubFalso()

    @classmethod
    def tearDownClass(cls):
        cls.gh.srv.shutdown()
        cls.gh.srv.server_close()

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="jt_teste_")
        self.app = os.path.join(self.tmp, "app")
        _escrever(self.app, "VERSION", "3.2.0\n")
        _escrever(self.app, "Fontes/usb_estacao.py", "antigo\n")
        _escrever(self.app, "usb-estacao.sh", "#!/bin/sh\n")
        _escrever(self.app, "config.ini", "[config]\nmeu = 1\n")
        self.gh.publicar("3.2.0", {})
        for alvo, valor in (("URL_API", self.gh.url), ("HOSTS_DOWNLOAD", ("127.0.0.1",)),
                            ("SOMENTE_HTTPS", False), ("PASTA_APP", self.app),
                            ("PASTA_BACKUP", os.path.join(self.app, ".backup_atualizacao"))):
            p = mock.patch.object(at, alvo, valor)
            p.start()
            self.addCleanup(p.stop)
        for p in (mock.patch.object(at.common, "carregar_config", return_value={}),
                  mock.patch.object(at, "versao_local",
                                    lambda: _ler(self.app, "VERSION").strip()),
                  mock.patch.object(at, "nome_pacote", return_value=at.PACOTE_LINUX)):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def _publicar_33(self, **extra):
        dados = _tar(self.tmp, "3.3.0", {"Fontes/usb_estacao.py": "novo\n",
                                         "usb-estacao.sh": "#!/bin/sh\necho 2\n",
                                         "config.ini": "[config]\nmeu = HACK\n"})
        self.gh.publicar("3.3.0", {at.PACOTE_LINUX: dados}, **extra)

    def test_sem_release_publicada(self):
        self.gh.versao = None
        s = at.situacao()
        self.assertFalse(s["disponivel"])
        self.assertIn("nenhuma versao publicada", s["motivo"])

    def test_mesma_versao_nao_oferece(self):
        s = at.situacao()
        self.assertFalse(s["disponivel"])
        self.assertEqual(s["motivo"], "")

    def test_versao_mais_antiga_nao_oferece(self):
        self.gh.publicar("3.1.9", {at.PACOTE_LINUX: b"x"})
        self.assertFalse(at.situacao()["disponivel"])

    def test_sem_o_pacote_deste_sistema(self):
        self.gh.publicar("3.3.0", {"JustiToken-Estacao-Windows.exe": b"x"})
        s = at.situacao()
        self.assertFalse(s["disponivel"])
        self.assertIn(at.PACOTE_LINUX, s["motivo"])

    def test_versao_local_ilegivel_nao_fica_cobrando(self):
        self._publicar_33()
        with mock.patch.object(at, "versao_local", return_value="0.0.0"):
            self.assertFalse(at.situacao()["disponivel"])

    def test_atualiza_e_preserva_config(self):
        self._publicar_33()
        ok, msg = at.aplicar()
        self.assertTrue(ok, msg)
        self.assertEqual(_ler(self.app, "VERSION").strip(), "3.3.0")
        self.assertEqual(_ler(self.app, "Fontes/usb_estacao.py"), "novo\n")
        self.assertIn("meu = 1", _ler(self.app, "config.ini"))
        if os.name != "nt":
            self.assertTrue(os.access(os.path.join(self.app, "usb-estacao.sh"), os.X_OK))
        copias = os.listdir(at.PASTA_BACKUP)
        self.assertEqual(_ler(os.path.join(at.PASTA_BACKUP, copias[0]),
                              "Fontes/usb_estacao.py"), "antigo\n")
        self.assertFalse(at.situacao()["disponivel"], "nao pode oferecer de novo")

    def test_sha_errado_nao_altera_nada(self):
        self._publicar_33(somas="0" * 64 + f"  {at.PACOTE_LINUX}\n")
        ok, msg = at.aplicar()
        self.assertFalse(ok)
        self.assertIn("SHA-256", msg)
        self.assertEqual(_ler(self.app, "Fontes/usb_estacao.py"), "antigo\n")

    def test_download_fora_do_github_recusado(self):
        self._publicar_33()
        with mock.patch.object(at, "HOSTS_DOWNLOAD", ("github.com",)):
            ok, msg = at.aplicar()
        self.assertFalse(ok)
        self.assertIn("fora do GitHub", msg)

    def test_falha_no_meio_restaura(self):
        self._publicar_33()
        original = shutil.copyfile

        def _falha_no_sh(origem, destino, *a, **k):
            if destino.endswith("usb-estacao.sh") and "justitoken_upd_" in origem:
                raise OSError("disco cheio")
            return original(origem, destino, *a, **k)
        with mock.patch.object(at.shutil, "copyfile", _falha_no_sh):
            ok, _msg = at.aplicar()
        self.assertFalse(ok)
        self.assertEqual(_ler(self.app, "Fontes/usb_estacao.py"), "antigo\n")
        self.assertEqual(_ler(self.app, "VERSION").strip(), "3.2.0")

    def test_pacote_com_caminho_malicioso(self):
        mau = os.path.join(self.tmp, "mau.tar.gz")
        _escrever(self.tmp, "x", "x")
        with tarfile.open(mau, "w:gz") as t:
            t.add(os.path.join(self.tmp, "x"), arcname="../../fora.txt")
        with self.assertRaises(at.ErroAtualizacao):
            at._extrair(mau, os.path.join(self.tmp, "dest"))

    def test_troca_do_executavel(self):
        atual, novo = os.path.join(self.tmp, "p.exe"), os.path.join(self.tmp, "p.exe.novo")
        _escrever(self.tmp, "p.exe", "v1")
        _escrever(self.tmp, "p.exe.novo", "v2")
        antigo = at.trocar_executavel(atual, novo)
        self.assertEqual(_ler(self.tmp, "p.exe"), "v2")
        with open(antigo) as f:
            self.assertEqual(f.read(), "v1")

    def test_troca_que_falha_mantem_o_atual(self):
        _escrever(self.tmp, "p.exe", "v1")
        with self.assertRaises(OSError):
            at.trocar_executavel(os.path.join(self.tmp, "p.exe"),
                                 os.path.join(self.tmp, "nao-existe"))
        self.assertEqual(_ler(self.tmp, "p.exe"), "v1")


class TestPacotes(unittest.TestCase):
    """Os instaladores gerados precisam funcionar e nao levar dados locais."""

    def test_pacote_linux(self):
        with tempfile.TemporaryDirectory() as tmp:
            arq = os.path.join(tmp, at.PACOTE_LINUX)
            compilar.pacote_linux(arq)
            with tarfile.open(arq) as t:
                nomes = [m.name.split("/", 1)[1] for m in t.getmembers()]
                for m in t.getmembers():
                    if m.name.endswith(".sh"):
                        self.assertEqual(m.mode, 0o755, m.name)
                        self.assertNotIn(b"\r", t.extractfile(m).read(), m.name)
            for n in ("VERSION", "instalar.sh", "usb-codigo.sh", "Fontes/atualizador.py",
                      "Fontes/scripts/justitoken-priv.sh"):
                self.assertIn(n, nomes)
            for n in nomes:
                self.assertTrue(at._caminho_permitido(n), n)
            at._extrair(arq, os.path.join(tmp, "x"))
            self.assertTrue(at._achar_raiz(os.path.join(tmp, "x")))


if __name__ == "__main__":
    unittest.main(verbosity=2)
