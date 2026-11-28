# -*- coding: utf-8 -*-
"""
tela_codigos.py - Janela "Codigos 2FA" da ESTACAO.

Mostra so as contas do advogado de contexto do usuario logado (o servidor
decide), com o codigo ao vivo, botao de copiar e a tecla de atalho de cada conta.
Os codigos ficam so em memoria; nada e gravado em disco alem do mapa de atalhos.
"""

import time
import threading

import customtkinter as ctk

import common
import api_client as api
import codigos


class JanelaCodigos(ctk.CTkToplevel):
    def __init__(self, app, atalhos):
        super().__init__(app)
        self.app = app
        self.atalhos = atalhos
        self.title(f"{common.APP_NAME}  -  Códigos 2FA")
        self.geometry("640x620")
        self.minsize(560, 420)
        self.configure(fg_color=common.COR_FUNDO)
        try:
            common.aplicar_icone(self, "justitoken-estacao")
        except Exception:
            pass

        self._contas = []            # [{id, nome, codigo}]
        self._expira_em = 0
        self._recebido_em = 0.0
        self._carregando = False
        self._vivo = True
        self._linhas = {}            # nome -> (lbl_codigo, combo)
        self._mapa = codigos.carregar_mapa()   # atalho -> nome da conta

        self.lbl_adv = ctk.CTkLabel(self, text="Carregando...", anchor="w",
                                    font=(common.FONTE, 16, "bold"),
                                    text_color=common.COR_TEXTO)
        self.lbl_adv.pack(fill="x", padx=24, pady=(16, 0))

        barra = ctk.CTkFrame(self, fg_color="transparent")
        barra.pack(fill="x", padx=24, pady=(6, 4))
        self.var_ativos = ctk.BooleanVar(value=codigos.atalhos_ativos())
        sw = ctk.CTkSwitch(barra, text="Atalhos globais ativos", variable=self.var_ativos,
                           font=(common.FONTE, 13), progress_color=common.COR_SUCESSO,
                           command=self._alternar_ativos)
        sw.pack(side="left")
        if not codigos.atalhos_suportados():
            # o interruptor continua valendo para o atalho criado no proprio sistema
            sw.configure(text="Atalho do sistema ativo (usb-codigo.sh)")
        self.lbl_tempo = ctk.CTkLabel(barra, text="", font=(common.FONTE_MONO, 13),
                                      text_color=common.COR_TEXTO_FRACO)
        self.lbl_tempo.pack(side="right")

        ctk.CTkLabel(self, anchor="w", justify="left", font=(common.FONTE, 12),
                     text_color=common.COR_TEXTO_FRACO,
                     wraplength=590,
                     text=("Escolha uma tecla para cada conta. Ao apertá-la em qualquer programa, "
                           "o código atual vai para a área de transferência (apagado em "
                           f"{codigos.LIMPAR_APOS_S}s)." if codigos.atalhos_suportados() else
                           "Neste ambiente as teclas são criadas nas configurações do sistema, "
                           "com o comando usb-codigo.sh \"NOME DA CONTA\".")
                     ).pack(fill="x", padx=24)

        self.lista = ctk.CTkScrollableFrame(self, fg_color=common.COR_PAINEL, corner_radius=16)
        self.lista.pack(fill="both", expand=True, padx=24, pady=(8, 8))

        self.lbl_msg = ctk.CTkLabel(self, text="", anchor="w", font=(common.FONTE, 12),
                                    text_color=common.COR_AVISO)
        self.lbl_msg.pack(fill="x", padx=24, pady=(0, 12))

        self.protocol("WM_DELETE_WINDOW", self._fechar)
        self._atualizar()
        self._tick()

    # ---- dados -----------------------------------------------------------
    def _atualizar(self):
        if self._carregando or not self._vivo:
            return
        self._carregando = True
        sessao = self.app.sessao

        def _t():
            try:
                r = api.listar_codigos(sessao)
                self.after(0, lambda: self._recebeu(r))
            except api.ErroApi as e:
                self.after(0, lambda: self._falhou(e))
            except Exception as e:
                self.after(0, lambda: self._falhou(api.ErroApi(str(e))))
        threading.Thread(target=_t, daemon=True).start()

    def _recebeu(self, r):
        self._carregando = False
        if not self._vivo:
            return
        self._contas = r["contas"]
        self._expira_em = max(1, r["expira_em"])
        self._recebido_em = time.time()
        adv = r["advogado"]
        oab = f"  •  {adv['oab']}" if adv.get("oab") else ""
        self.lbl_adv.configure(text=f"⚖  {adv.get('nome') or 'Advogado'}{oab}")
        self.lbl_msg.configure(text="" if self._contas else
                               "Nenhuma conta com 2FA cadastrada para este advogado.")
        self._montar_linhas()
        self._pintar_codigos()

    def _falhou(self, e):
        self._carregando = False
        if not self._vivo:
            return
        if e.nao_autorizado:
            self.app._sessao_expirada()
            return
        self.lbl_msg.configure(text=f"Não foi possível carregar os códigos: {e}")
        self.after(10000, self._atualizar)

    # ---- tela ------------------------------------------------------------
    def _atalho_da_conta(self, nome):
        for k, v in self._mapa.items():
            if v.strip().upper() == nome.strip().upper():
                return codigos.rotulo(k)
        return codigos.OPCAO_NENHUM

    def _montar_linhas(self):
        nomes = [c["nome"] for c in self._contas]
        if list(self._linhas) == nomes:
            return  # mesma lista: so os codigos mudam
        for w in self.lista.winfo_children():
            w.destroy()
        self._linhas = {}
        for c in self._contas:
            nome = c["nome"]
            lin = ctk.CTkFrame(self.lista, fg_color=common.COR_FUNDO, corner_radius=12)
            lin.pack(fill="x", padx=6, pady=4)
            ctk.CTkLabel(lin, text=nome, anchor="w", font=(common.FONTE, 14, "bold"),
                         text_color=common.COR_TEXTO, width=170).pack(side="left", padx=(14, 6), pady=12)
            lbl = ctk.CTkLabel(lin, text="------", font=(common.FONTE_MONO, 20, "bold"),
                               text_color=common.COR_SUCESSO, width=110)
            lbl.pack(side="left", padx=6)
            ctk.CTkButton(lin, text="Copiar", width=70, font=(common.FONTE, 12),
                          fg_color=common.COR_DESTAQUE, hover_color=common.COR_DESTAQUE2,
                          command=lambda n=nome: self._copiar(n)).pack(side="left", padx=6)
            combo = ctk.CTkOptionMenu(lin, values=codigos.opcoes_atalho(), width=130,
                                      font=(common.FONTE, 12),
                                      command=lambda v, n=nome: self._definir_atalho(n, v))
            combo.set(self._atalho_da_conta(nome))
            combo.pack(side="right", padx=(6, 12))
            self._linhas[nome] = (lbl, combo)

    def _pintar_codigos(self):
        for c in self._contas:
            linha = self._linhas.get(c["nome"])
            if linha:
                cod = str(c.get("codigo", ""))
                linha[0].configure(text=f"{cod[:3]} {cod[3:]}" if len(cod) == 6 else cod)

    def _restante(self):
        return max(0, int(self._recebido_em + self._expira_em - time.time() + 0.999))

    def _tick(self):
        if not self._vivo:
            return
        if self._recebido_em:
            r = self._restante()
            self.lbl_tempo.configure(text=f"⏱ {r:02d}s",
                                     text_color=common.COR_AVISO if r <= 5 else common.COR_TEXTO_FRACO)
            if r <= 0:
                self._atualizar()
        self.after(1000, self._tick)

    # ---- acoes -----------------------------------------------------------
    def _copiar(self, nome):
        cod = next((str(c.get("codigo", "")) for c in self._contas if c["nome"] == nome), "")
        if cod and codigos.copiar_e_agendar_limpeza(cod):
            self.lbl_msg.configure(text=f"Código de {nome} copiado.", text_color=common.COR_SUCESSO)
        else:
            try:  # ultima tentativa: area de transferencia do proprio Tk
                self.clipboard_clear()
                self.clipboard_append(cod)
                self.lbl_msg.configure(text=f"Código de {nome} copiado.", text_color=common.COR_SUCESSO)
            except Exception:
                self.lbl_msg.configure(text="Não consegui copiar.", text_color=common.COR_AVISO)

    def _definir_atalho(self, nome, valor):
        # uma conta so tem um atalho, e um atalho so aponta para uma conta
        self._mapa = {k: v for k, v in self._mapa.items()
                      if v.strip().upper() != nome.strip().upper()}
        if valor != codigos.OPCAO_NENHUM:
            chave = codigos.normalizar(valor)
            roubada = self._mapa.get(chave)
            self._mapa[chave] = nome
            if roubada and roubada in self._linhas:
                self._linhas[roubada][1].set(codigos.OPCAO_NENHUM)
                self.lbl_msg.configure(text=f"{valor} passou de {roubada} para {nome}.",
                                       text_color=common.COR_AVISO)
            else:
                self.lbl_msg.configure(text="", text_color=common.COR_AVISO)
        codigos.salvar_mapa(self._mapa)
        self.atalhos.iniciar()

    def _alternar_ativos(self):
        common.salvar_config({"atalhos_codigos_ativos": bool(self.var_ativos.get())})
        self.atalhos.iniciar()

    def _fechar(self):
        self._vivo = False
        self.destroy()
