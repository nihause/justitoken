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
    _tratar_controle = usb_servidor.AppServidor._tratar_controle
    _info_json = usb_servidor.AppServidor._info_json
    _usuario_de = usb_servidor.AppServidor._usuario_de
    _registrar_usuario = usb_servidor.AppServidor._registrar_usuario
    _mesmo_ip = staticmethod(usb_servidor.AppServidor._mesmo_ip)

    def __init__(self):
        self._usuarios = {}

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

    def test_ipv6_mapeado(self):
        self.assertTrue(self.srv._mesmo_ip("::ffff:192.168.0.9", "192.168.0.9"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
