# -*- coding: utf-8 -*-
"""O nome do usuario logado aparece no lugar do IP: conversa real pela rede local
entre o codigo da Estacao e o canal de controle do Servidor (USB simulado).
Rode:  python Fontes/tests/test_usuario.py
"""
import os
import sys
import socket
import threading
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import usbip_engine as eng  # noqa: E402
import usb_servidor         # noqa: E402


class ServidorSemTela:
    """So a parte de rede do Servidor, sem abrir janela."""
    _tratar_controle = usb_servidor.PainelServidor._tratar_controle
    _info_json = usb_servidor.PainelServidor._info_json
    _usuario_de = usb_servidor.PainelServidor._usuario_de
    _registrar_usuario = usb_servidor.PainelServidor._registrar_usuario
    _mesmo_ip = staticmethod(usb_servidor.PainelServidor._mesmo_ip)
    _restante = usb_servidor.PainelServidor._restante
    _frase_uso = usb_servidor.PainelServidor._frase_uso
    _nome_do_aparelho = usb_servidor.PainelServidor._nome_do_aparelho
    _registrar_prazo = usb_servidor.PainelServidor._registrar_prazo
    _registrar_devolucao = usb_servidor.PainelServidor._registrar_devolucao
    _atender_pedido = usb_servidor.PainelServidor._atender_pedido

    def __init__(self):
        self._usuarios, self._desde, self._prazos = {}, {}, {}
        self._trava_pedido = threading.Lock()
        self.avisos = []

    def log(self, msg, nivel="info"):
        self.avisos.append(msg)

    def atualizar_lista(self, disp=None):
        pass

    def after(self, _ms, funcao):
        pass


class TestNomeDeQuemUsa(unittest.TestCase):
    def setUp(self):
        self.disp = {"busid": "3-2", "chave": "abc", "descricao": "Token",
                     "compartilhado": True, "em_uso": True, "cliente": "127.0.0.1"}
        self.srv = ServidorSemTela()
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        s.listen(8)
        self.addCleanup(s.close)

        def _servir():
            while True:
                try:
                    conn, addr = s.accept()
                except OSError:
                    return
                self.srv._tratar_controle(conn, addr)
        threading.Thread(target=_servir, daemon=True).start()
        for p in (mock.patch.object(eng, "PORTA_CONTROLE", s.getsockname()[1]),
                  mock.patch.object(eng, "listar_dispositivos_servidor",
                                    lambda: [dict(self.disp)]),
                  mock.patch.object(usb_servidor.common, "carregar_nomes", return_value={})):
            p.start()
            self.addCleanup(p.stop)

    def _usuario(self):
        return eng.consultar_servidor("127.0.0.1")["dispositivos"]["3-2"]["usuario"]

    def test_estacao_antiga_continua_pelo_ip(self):
        self.assertEqual(self._usuario(), "")

    def test_nome_anunciado_aparece(self):
        self.assertTrue(eng.anunciar_uso("127.0.0.1", "3-2", "NIHAUSE"))
        self.assertEqual(self._usuario(), "NIHAUSE")

    def test_nome_com_espaco_e_quebra_de_linha(self):
        self.assertTrue(eng.anunciar_uso("127.0.0.1", "3-2", "MARIA\r\nDA  SILVA"))
        self.assertEqual(self._usuario(), "MARIA DA SILVA")

    def test_outro_ip_assumiu_nao_mostra_nome_velho(self):
        eng.anunciar_uso("127.0.0.1", "3-2", "NIHAUSE")
        self.disp["cliente"] = "192.168.0.50"
        self.assertEqual(self._usuario(), "")

    def test_livre_nao_mostra_nome(self):
        eng.anunciar_uso("127.0.0.1", "3-2", "NIHAUSE")
        self.disp.update(em_uso=False, cliente="")
        self.assertEqual(self._usuario(), "")

    def test_versao_do_protocolo_nao_mudou(self):
        info = eng.consultar_servidor("127.0.0.1")
        self.assertEqual(info["versao"], "2.0.0")  # estacoes antigas conferem isto

    # ---- compartilhar sob pedido, tempo restante e devolucao --------------
    def _preparar_pedido(self, nomes):
        self.disp.update(compartilhado=False, em_uso=False, cliente="")
        self.pedidos = []

        def _compartilhar(busid):
            self.pedidos.append(busid)
            self.disp["compartilhado"] = True
            return True, ""
        for p in (mock.patch.object(eng, "compartilhar", _compartilhar),
                  mock.patch.object(eng, "dispositivo_servidor", lambda b: dict(self.disp)),
                  mock.patch.object(usb_servidor.common, "carregar_nomes",
                                    return_value=nomes)):
            p.start()
            self.addCleanup(p.stop)

    def test_nomeado_aparece_e_e_compartilhado_quando_pedem(self):
        self._preparar_pedido({"abc": "Token Clayton"})
        info = eng.consultar_servidor("127.0.0.1")
        d = info["dispositivos"]["3-2"]
        self.assertEqual((d["nome"], d["compartilhado"], d["disponivel"]),
                         ("Token Clayton", False, True))
        self.assertEqual([x["busid"] for x in eng.juntar_disponiveis([], info)], ["3-2"])
        self.assertEqual(eng.pedir_uso("127.0.0.1", "3-2", "NIHAUSE"), (True, ""))
        self.assertEqual(self.pedidos, ["3-2"])

    def test_sem_nome_nao_aparece_nem_pode_ser_puxado(self):
        self._preparar_pedido({})
        self.assertEqual(eng.consultar_servidor("127.0.0.1")["dispositivos"], {})
        ok, msg = eng.pedir_uso("127.0.0.1", "3-2", "INTRUSO")
        self.assertFalse(ok)
        self.assertIn("sem nome", msg)
        self.assertEqual(self.pedidos, [], "o teclado ou pendrive nao pode ser puxado")

    def test_servidor_antigo_nao_trava_o_anexar(self):
        with mock.patch.object(eng, "_comando_controle",
                               return_value="ERRO comando invalido"):
            self.assertEqual(eng.pedir_uso("x", "3-2"), (True, ""))

    def test_tempo_restante_e_devolucao(self):
        eng.anunciar_uso("127.0.0.1", "3-2", "NIHAUSE", 3600)
        d = eng.consultar_servidor("127.0.0.1")["dispositivos"]["3-2"]
        self.assertTrue(3590 <= d["restante"] <= 3600, d["restante"])
        frase = self.srv._frase_uso("3-2", "127.0.0.1")
        self.assertIn("NIHAUSE está usando", frase)
        self.assertIn("desde", frase)
        self.assertIn("restam", frase)
        self.assertTrue(eng.avisar_liberado("127.0.0.1", "3-2"))
        self.assertEqual(self.srv._usuario_de("3-2", "127.0.0.1"), "")
        self.assertIsNone(self.srv._restante("3-2", "127.0.0.1"))

    def test_ipv6_mapeado(self):
        self.assertTrue(self.srv._mesmo_ip("::ffff:192.168.0.9", "192.168.0.9"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
