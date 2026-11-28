# -*- coding: utf-8 -*-
"""
painel.py - Base das duas abas do JustiToken ("Usar token" e "Compartilhar token").

Cada aba e um painel dentro da unica janela do programa (justitoken.py). O que e
da janela (bandeja, fechar, mostrar, atualizacao) o painel pede a ela.
"""

import customtkinter as ctk

import common


class Painel(ctk.CTkFrame):
    ABA = ""

    def __init__(self, janela, container):
        super().__init__(container, fg_color=common.COR_FUNDO, corner_radius=0)
        self.janela = janela

    def mostrar_janela(self):
        self.janela.mostrar_janela(self.ABA)

    def texto_status(self):
        """Linha do rodape enquanto esta aba esta a vista."""
        return ""

    def ao_exibir(self):
        """Chamado quando a aba passa a ficar visivel."""

    def ao_encerrar(self):
        """Chamado antes de o programa fechar."""
