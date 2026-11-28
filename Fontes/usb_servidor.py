# -*- coding: utf-8 -*-
"""
usb_servidor.py - SERVIDOR (USB/IP).

Roda no PC onde o dispositivo USB esta plugado.
Compartilha QUALQUER USB (pendrive, HD, token, impressora...) pela rede,
usando o motor usbipd-win. A Estacao anexa o dispositivo e ele passa a
funcionar como se estivesse plugado nela.

Visual moderno com CustomTkinter.
"""

import os
import sys
import json
import time
import socket
import threading
import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common          # noqa: E402
import usbip_engine as eng  # noqa: E402
import atualizador   # noqa: E402
from painel import Painel  # noqa: E402
import sessao as ss          # noqa: E402

try:
    import customtkinter as ctk
    from tkinter import messagebox
except Exception as e:  # pragma: no cover
    print("CustomTkinter nao instalado. Rode o instalar.bat em C:\\usb.", e)
    sys.exit(1)


class PainelServidor(Painel):
    """Aba "Compartilhar token": empresta os USB deste computador."""
    ABA = "servidor"

    def __init__(self, janela, container):
        super().__init__(janela, container)
        self.linhas = {}  # busid -> widgets
        self._usuarios = {}  # busid -> (ip da estacao, usuario logado nela)
        self._desde = {}     # busid -> quando esse usuario pegou
        self._prazos = {}    # busid -> (ip da estacao, fim da autorizacao)
        self._vivos = {}     # busid -> (rotulo na tela, ip) com contagem ao vivo
        self._retrato = None  # estado desenhado, para so redesenhar se mudar
        self._trava_pedido = threading.Lock()
        self.ativo = False
        self._controle_ok = False
        self._ip = common.ip_local()
        self._n_compartilhados = 0
        self._montar_convite()

    # ---- ligar / desligar o compartilhamento ------------------------------
    def _montar_convite(self):
        self.convite = ctk.CTkFrame(self, fg_color=common.COR_PAINEL, corner_radius=16)
        self.convite.pack(fill="x", padx=24, pady=24)
        ctk.CTkLabel(self.convite, text="Este computador não está compartilhando tokens",
                     font=(common.FONTE, 18, "bold"),
                     text_color=common.COR_TEXTO).pack(padx=20, pady=(22, 6))
        ctk.CTkLabel(self.convite, wraplength=560, font=(common.FONTE, 13),
                     text_color=common.COR_TEXTO_FRACO,
                     text="Ative no computador onde o token está plugado. Outras pessoas "
                          "poderão usá-lo pela rede, e você continua podendo usar tokens "
                          "de outros computadores na outra aba.").pack(padx=20)
        ctk.CTkButton(self.convite, text="Compartilhar tokens deste computador",
                      height=42, font=(common.FONTE, 14, "bold"),
                      fg_color=common.COR_SUCESSO, hover_color="#16a34a",
                      command=self._pedir_ativacao).pack(pady=22)

    def _pedir_ativacao(self):
        common.salvar_config({"modo_servidor": True})
        if common.IS_WIN and not eng.eh_admin():
            if messagebox.askyesno(
                    common.APP_NAME, "Para compartilhar, o programa precisa abrir como "
                    "administrador. Reabrir agora?\n\n(Nao = o Windows pede permissao "
                    "a cada acao, inclusive quando outra pessoa pedir o token)"):
                atualizador.reiniciar(self.janela)  # reabre e pede o administrador
                return
        self.ativar()

    def _desativar(self):
        if messagebox.askyesno(common.APP_NAME, "Parar de compartilhar os tokens deste "
                               "computador? O programa reinicia."):
            common.salvar_config({"modo_servidor": False})
            atualizador.reiniciar(self.janela)

    def ativar(self):
        if self.ativo:
            return
        self.ativo = True
        self.convite.destroy()
        self._montar_ui()
        self.after(300, self.verificar_motor)
        self.after(500, self._iniciar_controle)
        self.after(1000, self._tick_uso)
        self.after(5000, self._atualizar_periodico)

    def ao_exibir(self):
        if self.ativo:
            self.atualizar_lista()

    # ---- UI ---------------------------------------------------------------
    def _montar_ui(self):
        # Historico primeiro (fundo), para a lista ficar com o que sobrar
        self.caixa_log = ctk.CTkTextbox(self, height=90, font=(common.FONTE_MONO, 12),
                                        fg_color="#0b0f18",
                                        text_color=common.COR_TEXTO_FRACO,
                                        corner_radius=12)
        self.caixa_log.pack(fill="x", padx=24, pady=(0, 8), side="bottom")
        self.caixa_log.configure(state="disabled")

        # Banner de instalacao do motor (aparece so se faltar)
        self.banner = ctk.CTkFrame(self, fg_color="#3a2a12", corner_radius=12)
        self.lbl_banner = ctk.CTkLabel(
            self.banner, text="Verificando motor usbipd-win...",
            font=(common.FONTE, 13),
            text_color=common.COR_AVISO, justify="left")
        self.lbl_banner.pack(side="left", padx=16, pady=12)
        self.btn_banner = ctk.CTkButton(
            self.banner, text="Instalar motor", width=150,
            fg_color=common.COR_AVISO, hover_color="#d97706",
            text_color="#1a1206", font=(common.FONTE, 13, "bold"),
            command=self.instalar_motor)
        self.btn_banner.pack(side="right", padx=12, pady=10)
        # fixa a faixa no topo desde ja (sera escondida se o motor existir)
        self.banner.pack(fill="x", padx=24, pady=(4, 6))

        # Cartao endereco
        self.info = ctk.CTkFrame(self, fg_color=common.COR_PAINEL, corner_radius=16)
        info = self.info
        info.pack(fill="x", padx=24, pady=10)
        self.lbl_endereco = ctk.CTkLabel(
            info, justify="left", font=(common.FONTE, 14),
            text_color=common.COR_TEXTO,
            text=(f"Endereco deste servidor:\n"
                  f"   IP: {self._ip}     Porta: {eng.PORTA_USBIP}\n"
                  f"Use esse IP na Estacao para anexar os dispositivos."))
        self.lbl_endereco.pack(anchor="w", padx=20, pady=14, side="left")
        ctk.CTkButton(info, text="🛡  Liberar Firewall", width=160,
                      fg_color=common.COR_FUNDO, hover_color=common.COR_DESTAQUE2,
                      font=(common.FONTE, 13),
                      command=self.liberar_firewall).pack(side="right", padx=16)

        # Opcoes: auto-compartilhar + iniciar com o Windows
        cfg = common.carregar_config()
        op = ctk.CTkFrame(self, fg_color="transparent")
        op.pack(fill="x", padx=26, pady=(2, 0))
        self.var_auto = ctk.BooleanVar(value=bool(cfg.get("auto_compartilhar", False)))
        ctk.CTkSwitch(op, text="Compartilhar automaticamente ao iniciar",
                      variable=self.var_auto, font=(common.FONTE, 13),
                      progress_color=common.COR_SUCESSO,
                      command=self._salvar_auto).pack(side="left")
        ctk.CTkButton(op, text=common.TXT_INICIAR_SISTEMA, width=250,
                      font=(common.FONTE, 12),
                      fg_color=common.COR_PAINEL, hover_color=common.COR_DESTAQUE2,
                      command=self.configurar_inicio).pack(side="right")

        # Barra de acoes da lista
        barra = ctk.CTkFrame(self, fg_color="transparent")
        barra.pack(fill="x", padx=24, pady=(8, 2))
        ctk.CTkLabel(barra, text="Dispositivos USB conectados a este PC",
                     font=(common.FONTE, 14, "bold"),
                     text_color=common.COR_TEXTO).pack(side="left")
        ctk.CTkButton(barra, text="↻ Atualizar", width=120,
                      fg_color=common.COR_FUNDO, hover_color=common.COR_DESTAQUE2,
                      font=(common.FONTE, 13),
                      command=self.atualizar_lista).pack(side="right")

        # Lista rolavel de dispositivos
        self.lista = ctk.CTkScrollableFrame(self, fg_color=common.COR_PAINEL,
                                            corner_radius=16)
        self.lista.pack(fill="both", expand=True, padx=24, pady=(6, 8))

        ctk.CTkButton(barra, text="Parar de compartilhar", width=150,
                      fg_color=common.COR_FUNDO, hover_color=common.COR_ERRO,
                      font=(common.FONTE, 12),
                      command=self._desativar).pack(side="right", padx=(0, 8))
        self.lista._scrollbar.configure(height=0)

    # ---- logica -----------------------------------------------------------
    def _salvar_auto(self):
        common.salvar_config({"auto_compartilhar": self.var_auto.get()})
        self.log(f"Auto-compartilhar {'ligado' if self.var_auto.get() else 'desligado'}.",
                 "info")

    def configurar_inicio(self):
        self.var_auto.set(True)
        common.salvar_config({"auto_compartilhar": True, "modo_servidor": True})
        self.log(common.TXT_CONFIG_INICIO, "info")

        def _t():
            ok = self.janela.criar_inicio_automatico()
            self.after(0, lambda: self.log(
                "Pronto! Vai abrir e compartilhar sozinho no logon." if ok
                else "Falha ao criar a tarefa de inicio.",
                "ok" if ok else "erro"))
        threading.Thread(target=_t, daemon=True).start()

    def auto_compartilhar_inicio(self):
        busids = common.get_lista(common.carregar_config(), "compartilhados")
        if not busids:
            return
        self.log(f"Auto-compartilhar: {len(busids)} dispositivo(s) salvo(s)...", "info")

        def _t():
            for b in busids:
                eng.compartilhar(b)
            self.after(0, self.atualizar_lista)
        threading.Thread(target=_t, daemon=True).start()

    def verificar_motor(self):
        if eng.servidor_instalado():
            self.banner.pack_forget()
            self.log(f"{common.APP_NAME} v{common.VERSAO} - motor {common.MOTOR_SERVIDOR} pronto "
                     f"({eng.servidor_versao() or 'ok'}).", "ok")
            self.atualizar_lista()
            if self.var_auto.get():
                self.auto_compartilhar_inicio()
        else:
            self.lbl_banner.configure(
                text=f"Motor '{common.MOTOR_SERVIDOR}' nao instalado.\n"
                     "Ele e necessario para compartilhar os dispositivos.")
            self.banner.pack(fill="x", padx=24, pady=(4, 6), before=self.info)
            self.log("Motor nao instalado. Clique em 'Instalar motor'.", "aviso")

    def instalar_motor(self):
        self.btn_banner.configure(text="Instalando...", state="disabled")
        self.log(common.TXT_INSTALANDO_SERVIDOR, "info")

        def _t():
            ok, msg = eng.instalar_servidor()
            self.after(0, lambda: self._fim_install(ok, msg))
        threading.Thread(target=_t, daemon=True).start()

    def _fim_install(self, ok, msg):
        self.btn_banner.configure(text="Instalar motor", state="normal")
        self.log(msg, "ok" if ok else "erro")
        if ok:
            self.verificar_motor()
        else:
            messagebox.showerror(common.APP_NAME, msg)

    def liberar_firewall(self):
        self.log("Criando regra de firewall para as portas 3240 e 3241 (admin)...", "info")
        threading.Thread(target=eng.garantir_firewall_servidor, daemon=True).start()

    @staticmethod
    def _retrato_de(disp):
        return tuple((d["busid"], d["compartilhado"], d["em_uso"], d["cliente"])
                     for d in disp)

    def _atualizar_periodico(self):
        """A cada 5 s confere se algo mudou; so redesenha se mudou."""
        if self.winfo_viewable() and eng.servidor_instalado():
            def _t():
                try:
                    disp = eng.listar_dispositivos_servidor()
                except Exception:
                    return

                def _f():
                    if self._retrato_de(disp) != self._retrato:
                        self.atualizar_lista(disp)
                self.after(0, _f)
            threading.Thread(target=_t, daemon=True).start()
        self.after(5000, self._atualizar_periodico)

    def _tick_uso(self):
        """Conta o tempo restante de quem esta usando, segundo a segundo."""
        for busid, (rotulo, ip) in list(self._vivos.items()):
            try:
                rotulo.configure(text=self._frase_uso(busid, ip))
            except Exception:
                self._vivos.pop(busid, None)
        self.after(1000, self._tick_uso)

    def atualizar_lista(self, disp=None):
        if not self.ativo or not eng.servidor_instalado():
            return
        for w in self.lista.winfo_children():
            w.destroy()
        self.linhas.clear()
        self._vivos.clear()

        if disp is None:
            disp = eng.listar_dispositivos_servidor()
        self._retrato = self._retrato_de(disp)
        self._n_compartilhados = sum(1 for d in disp if d["compartilhado"])
        if not disp:
            ctk.CTkLabel(self.lista, text="Nenhum dispositivo USB encontrado.",
                         font=(common.FONTE, 13),
                         text_color=common.COR_TEXTO_FRACO).pack(pady=20)
            return

        nomes = common.carregar_nomes()
        # os nomeados (tokens oferecidos) aparecem primeiro
        for d in sorted(disp, key=lambda x: (not nomes.get(x["chave"]), x["busid"])):
            self._linha_dispositivo(d, nomes.get(d["chave"], ""))

    def _linha_dispositivo(self, d, nome=""):
        cartao = ctk.CTkFrame(self.lista, fg_color=common.COR_FUNDO, corner_radius=12)
        cartao.pack(fill="x", padx=8, pady=6)

        quem = ""  # linha propria: ao lado dos botoes a frase ficaria cortada
        if d["em_uso"]:
            estado_txt, cor = "● em uso", common.COR_AVISO
            quem = self._frase_uso(d["busid"], d["cliente"])
        elif nome:  # nomeado = oferecido: compartilha sozinho quando pedirem
            estado_txt, cor = "● disponível  •  compartilha quando pedirem", common.COR_SUCESSO
        elif d["compartilhado"]:
            estado_txt, cor = "● compartilhado  •  livre", common.COR_SUCESSO
        else:
            estado_txt, cor = "○ privado  •  dê um nome para oferecer", common.COR_TEXTO_FRACO
        if d["compartilhado"]:
            btn_txt, btn_cor, btn_hov = "Parar", common.COR_ERRO, "#dc2626"
            acao = lambda b=d["busid"]: self._toggle(b, ligar=False)
        else:
            btn_txt, btn_cor, btn_hov = "Compartilhar", common.COR_SUCESSO, "#16a34a"
            acao = lambda b=d["busid"]: self._toggle(b, ligar=True)

        # botoes primeiro (lado direito), para nunca serem espremidos pelo texto.
        # Aparelho nomeado nao precisa de botao: e compartilhado sob pedido.
        if not nome:
            ctk.CTkButton(cartao, text=btn_txt, width=120, height=36,
                          font=(common.FONTE, 13, "bold"),
                          fg_color=btn_cor, hover_color=btn_hov,
                          command=acao).pack(side="right", padx=(0, 14), pady=10)
        if d["em_uso"]:
            ctk.CTkButton(cartao, text="Liberar uso", width=100, height=36,
                          font=(common.FONTE, 13, "bold"),
                          fg_color=common.COR_AVISO, hover_color="#d97706",
                          text_color="#1a1206",
                          command=lambda b=d["busid"]: self._forcar_liberar(b)
                          ).pack(side="right", padx=(0, 8), pady=10)
        ctk.CTkButton(cartao, text="✎ Nome", width=80, height=36,
                      font=(common.FONTE, 13),
                      fg_color=common.COR_PAINEL, hover_color=common.COR_DESTAQUE2,
                      command=lambda: self._renomear(d, nome)
                      ).pack(side="right", padx=(0, 14 if nome else 8), pady=10)

        esq = ctk.CTkFrame(cartao, fg_color="transparent")
        esq.pack(side="left", fill="x", expand=True, padx=14, pady=8)
        ctk.CTkLabel(esq, text=nome or d["descricao"], font=(common.FONTE, 14, "bold"),
                     text_color=common.COR_TEXTO, anchor="w").pack(anchor="w")
        sub = f"BUSID {d['busid']}"
        if nome:
            sub += f"  •  {d['descricao']}"
        elif d["vidpid"]:
            sub += f"  •  {d['vidpid']}"
        ctk.CTkLabel(esq, text=sub, font=(common.FONTE, 11),
                     text_color=common.COR_TEXTO_FRACO, anchor="w").pack(anchor="w")
        ctk.CTkLabel(esq, text=estado_txt, font=(common.FONTE, 11, "bold"),
                     text_color=cor, anchor="w").pack(anchor="w")
        if quem:
            rotulo = ctk.CTkLabel(esq, text=quem, font=(common.FONTE, 12, "bold"),
                                  text_color=cor, anchor="w", justify="left")
            rotulo.pack(anchor="w")
            self._vivos[d["busid"]] = (rotulo, d["cliente"])

    def _renomear(self, d, nome_atual=""):
        atual = f"\nNome atual: {nome_atual}" if nome_atual else ""
        dialogo = ctk.CTkInputDialog(
            title=f"{common.APP_NAME} - nome do dispositivo",
            text=f"Nome para {d['descricao']} (BUSID {d['busid']})"
                 f"{atual}\n\nEx.: Token Rodrigo. Com nome, as estacoes podem pedir este aparelho e ele e compartilhado sozinho. Deixe vazio para retirar.")
        novo = dialogo.get_input()
        if novo is None:  # cancelou
            return
        novo = novo.strip()
        if common.salvar_nome(d["chave"], novo):
            self.log(f"{d['busid']}: nome {'definido como ' + repr(novo) if novo else 'removido'}.",
                     "ok")
            # sem nome deixa de ser oferecido: para de compartilhar se estiver livre
            if not novo and nome_atual and d["compartilhado"] and not d["em_uso"]:
                self._toggle(d["busid"], ligar=False)
        else:
            self.log(f"Falha ao salvar o nome de {d['busid']}.", "erro")
        self.atualizar_lista()

    def _toggle(self, busid, ligar):
        acao_txt = "Compartilhando" if ligar else "Parando"
        self.log(f"{acao_txt} {busid} (vai pedir admin)...", "info")

        def _t():
            if ligar:
                ok, _ = eng.compartilhar(busid)
            else:
                ok, _ = eng.descompartilhar(busid)
            self.after(0, lambda: self._fim_toggle(ok, busid, ligar))
        threading.Thread(target=_t, daemon=True).start()

    def _fim_toggle(self, ok, busid, ligar):
        if ok:
            # mantem a lista salva no ini para auto-compartilhar no proximo inicio
            salvos = common.get_lista(common.carregar_config(), "compartilhados")
            if ligar and busid not in salvos:
                salvos.append(busid)
            elif not ligar and busid in salvos:
                salvos.remove(busid)
            common.salvar_config({"compartilhados": ",".join(salvos)})
            self.log(f"{busid} {'compartilhado' if ligar else 'parado'}.", "ok")
        else:
            self.log(f"Falha na operacao com {busid}.", "erro")
        self.atualizar_lista()

    def _forcar_liberar(self, busid):
        self.log(f"Liberando uso de {busid} (vai pedir admin)...", "info")

        def _t():
            ok, msg = eng.forcar_liberar(busid)
            self.after(0, lambda: self._fim_forcar_liberar(ok, busid, msg))
        threading.Thread(target=_t, daemon=True).start()

    def _fim_forcar_liberar(self, ok, busid, msg=""):
        if ok:
            self.log(f"{busid} livre para outra estacao anexar.", "ok")
        else:
            detalhe = f" ({msg})" if msg else ""
            self.log(f"Falha ao liberar {busid}.{detalhe}", "erro")
        self.atualizar_lista()

    # ---- canal de controle (Estacao pede para liberar/forcar) -------------
    def _iniciar_controle(self):
        """Sobe um servidor TCP simples na porta 3241 que atende as estacoes:
        'INFO' (versao, nomes e quem usa cada dispositivo) e 'FORCAR <busid>'."""
        def _serv():
            try:
                srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                srv.bind(("0.0.0.0", eng.PORTA_CONTROLE))
                srv.listen(5)
            except Exception as e:
                self.after(0, lambda: self.log(
                    f"Canal de controle (porta {eng.PORTA_CONTROLE}) indisponivel: {e}",
                    "aviso"))
                return
            self.after(0, lambda: self.log(
                f"Canal de controle ativo na porta {eng.PORTA_CONTROLE} "
                f"(permite Forcar a partir das estacoes).", "ok"))
            self._controle_ok = True
            while True:
                try:
                    conn, addr = srv.accept()
                except Exception:
                    break
                threading.Thread(target=self._tratar_controle,
                                 args=(conn, addr), daemon=True).start()
        threading.Thread(target=_serv, daemon=True).start()

    # ---- quem esta usando -------------------------------------------------
    @staticmethod
    def _mesmo_ip(a, b):
        limpo = lambda ip: str(ip or "").lower().replace("::ffff:", "").strip("[]")
        return limpo(a) == limpo(b)

    def _usuario_de(self, busid, ip_cliente):
        """Nome anunciado pela estacao que esta com o busid. So vale se o IP
        confere (no Linux o IP pode nao ser conhecido)."""
        registro = self._usuarios.get(busid)
        if registro and (not ip_cliente or self._mesmo_ip(registro[0], ip_cliente)):
            return registro[1]
        return ""

    def _restante(self, busid, ip_cliente):
        """Segundos que faltam na autorizacao de quem esta usando, ou None."""
        prazo = self._prazos.get(busid)
        if prazo and (not ip_cliente or self._mesmo_ip(prazo[0], ip_cliente)):
            return max(0, int(round(prazo[1] - time.monotonic())))
        return None

    def _frase_uso(self, busid, ip_cliente):
        usuario = self._usuario_de(busid, ip_cliente)
        if not usuario:  # estacao de versao antiga: so da para saber o IP
            return f"👤 em uso por {ip_cliente or 'outra estação'}"
        texto = f"👤 {usuario} está usando o dispositivo"
        detalhes = []
        if busid in self._desde:
            detalhes.append(f"desde {self._desde[busid]:%H:%M}")
        resta = self._restante(busid, ip_cliente)
        if resta is not None:
            detalhes.append(f"restam {ss.formatar_tempo(resta)}" if resta
                            else "tempo esgotado")
        return texto + ("\n      " + "  •  ".join(detalhes) if detalhes else "")

    def _nome_do_aparelho(self, busid):
        d = eng.dispositivo_servidor(busid) or {}
        return (common.carregar_nomes().get(d.get("chave", ""))
                or d.get("descricao") or busid)

    def _registrar_usuario(self, busid, ip, usuario):
        if self._usuarios.get(busid) == (ip, usuario):
            return
        self._usuarios[busid] = (ip, usuario)
        self._desde[busid] = datetime.datetime.now()

        def _f():
            self.log(f"{usuario} esta usando {self._nome_do_aparelho(busid)}.", "info")
            self.atualizar_lista()
        self.after(0, _f)

    def _registrar_prazo(self, busid, ip, segundos):
        novo = (ip, time.monotonic() + max(0, min(int(segundos), 86400)))
        antigo = self._prazos.get(busid)
        self._prazos[busid] = novo
        if not antigo or antigo[0] != ip:
            self.after(0, self.atualizar_lista)

    def _registrar_devolucao(self, busid, ip):
        registro = self._usuarios.get(busid)
        if not registro or not self._mesmo_ip(registro[0], ip):
            return
        self._usuarios.pop(busid, None)
        self._desde.pop(busid, None)
        self._prazos.pop(busid, None)

        def _f():
            self.log(f"{registro[1]} devolveu {self._nome_do_aparelho(busid)}.", "ok")
            self.atualizar_lista()
        self.after(1500, _f)  # o usbipd leva um instante para soltar

    def _atender_pedido(self, busid, ip, usuario):
        """Uma estacao quer usar: compartilha na hora, so se o aparelho foi
        oferecido (tem nome) ou ja estava compartilhado. Retorna (ok, msg)."""
        with self._trava_pedido:
            d = next((x for x in eng.listar_dispositivos_servidor()
                      if x["busid"] == busid), None)
            if d is None:
                return False, "aparelho nao encontrado no outro computador"
            if d["compartilhado"]:
                return True, ""
            nome = common.carregar_nomes().get(d["chave"])
            if not nome:
                return False, "este aparelho nao foi disponibilizado (esta sem nome)"
            quem = usuario or ip
            self.after(0, lambda: self.log(f"{quem} pediu {nome}: compartilhando...", "info"))
            ok, saida = eng.compartilhar(busid)
            if not ok:
                motivo = " ".join((saida or "falha ao compartilhar").split())[-200:]
                self.after(0, lambda: self.log(f"Nao compartilhei {nome}: {motivo}", "erro"))
                return False, motivo

            def _f():
                self.log(f"{nome} compartilhado automaticamente para {quem}.", "ok")
                self.atualizar_lista()
            self.after(0, _f)
            return True, ""

    def _info_json(self, ip_estacao):
        nomes = common.carregar_nomes()
        dispositivos = []
        for d in eng.listar_dispositivos_servidor():
            if not d["compartilhado"] and not nomes.get(d["chave"]):
                continue  # privado: a estacao nem fica sabendo
            cliente = d["cliente"]
            if d["em_uso"] and not cliente and "clientes" in d:
                # Linux: o usbip nao diz qual busid esta com qual IP. Se a
                # estacao que perguntou tem conexao aberta, considera dela;
                # se nao deu para listar as conexoes, nao acusa perda.
                lista = d["clientes"]
                cliente = ip_estacao if (lista is None or ip_estacao in lista) else ""
            dispositivos.append({
                "busid": d["busid"],
                "nome": nomes.get(d["chave"], ""),
                "descricao": d["descricao"],
                "em_uso": d["em_uso"],
                "cliente": cliente,
                "compartilhado": d["compartilhado"],
                "disponivel": True,
                "usuario": self._usuario_de(d["busid"], cliente) if d["em_uso"] else "",
                "restante": self._restante(d["busid"], cliente) if d["em_uso"] else None,
            })
        return json.dumps({"app": common.APP_NAME, "versao": common.VERSAO_PROTOCOLO,
                           "voce": ip_estacao, "dispositivos": dispositivos},
                          ensure_ascii=False)

    def _tratar_controle(self, conn, addr):
        try:
            conn.settimeout(150)
            dados = conn.recv(256).decode("utf-8", "replace").strip()
            partes = dados.split()
            if len(partes) == 1 and partes[0].upper() == "INFO":
                conn.sendall((self._info_json(addr[0]) + "\n").encode("utf-8"))
            elif len(partes) >= 3 and partes[0].upper() == "USUARIO":
                usuario = eng.limpar_nome_usuario(dados.split(None, 2)[2])
                self._registrar_usuario(partes[1][:32], addr[0], usuario)
                conn.sendall(b"OK\n")
            elif len(partes) == 3 and partes[0].upper() == "PRAZO" and partes[2].isdigit():
                self._registrar_prazo(partes[1][:32], addr[0], int(partes[2]))
                conn.sendall(b"OK\n")
            elif len(partes) == 2 and partes[0].upper() == "LIBERADO":
                self._registrar_devolucao(partes[1][:32], addr[0])
                conn.sendall(b"OK\n")
            elif len(partes) >= 2 and partes[0].upper() == "PEDIR":
                usuario = eng.limpar_nome_usuario(" ".join(partes[2:]))
                ok, msg = self._atender_pedido(partes[1][:32], addr[0], usuario)
                conn.sendall(b"OK\n" if ok else f"ERRO {msg}\n".encode("utf-8"))
            elif len(partes) == 2 and partes[0].upper() == "FORCAR":
                busid = partes[1]
                self.after(0, lambda: self.log(
                    f"{addr[0]} pediu para FORCAR a liberacao de {busid}...", "info"))
                ok, msg = eng.forcar_liberar(busid)
                conn.sendall(b"OK\n" if ok else (f"ERRO {msg}\n".encode("utf-8")))
                self.after(0, lambda: (self.log(
                    f"{busid} liberado a pedido de {addr[0]}."
                    if ok else f"Falha ao liberar {busid}: {msg}",
                    "ok" if ok else "erro"), self.atualizar_lista()))
            else:
                conn.sendall(b"ERRO comando invalido\n")
        except Exception:
            pass
        finally:
            try:
                conn.close()
            except Exception:
                pass

    def log(self, msg, nivel="info"):
        if not self.ativo:
            common.registrar_log("SERVIDOR", msg)
            return
        hora = datetime.datetime.now().strftime("%H:%M:%S")
        prefixo = {"ok": "[OK] ", "erro": "[ERRO] ",
                   "aviso": "[!] ", "info": ""}.get(nivel, "")
        self.caixa_log.configure(state="normal")
        self.caixa_log.insert("end", f"{hora}  {prefixo}{msg}\n")
        self.caixa_log.see("end")
        self.caixa_log.configure(state="disabled")
        common.registrar_log("SERVIDOR", f"{prefixo}{msg}")

    # ---- barra de status (rodape) -----------------------------------------
    def texto_status(self):
        if not self.ativo:
            return "•  Compartilhamento desligado"
        motor = "ok ✓" if eng.servidor_instalado() else "NAO instalado ✗"
        ctrl = "ativo ✓" if self._controle_ok else "iniciando..."
        adm = "admin ✓" if eng.eh_admin() else "SEM admin ✗"
        return (f"•  Motor: {motor}  •  IP: {self._ip}  •  Controle: {ctrl}  •  {adm}  "
                f"•  Compartilhados: {self._n_compartilhados}")


if __name__ == "__main__":
    import justitoken  # um programa so: este arquivo abre na aba "Compartilhar token"
    sys.exit(justitoken.main(aba="servidor"))
