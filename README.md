# JustiToken · USB pela Rede

Plugue qualquer dispositivo USB (token de certificado, pendrive, impressora, leitor) em um computador **servidor** e use-o em outro, a **estação**, como se estivesse ligado nele. Funciona em **Windows e Linux**, em qualquer combinação (servidor Linux com estação Windows e vice-versa), porque o protocolo é o USB/IP padrão.

| | Servidor (compartilha o USB) | Estação (usa o USB) |
|---|---|---|
| **Windows** | [usbipd-win](https://github.com/dorssel/usbipd-win) | [usbip-win2](https://github.com/vadimgrn/usbip-win2) |
| **Linux** | pacote `usbip` + módulo `usbip-host` | pacote `usbip` + módulo `vhci-hcd` |

A interface (Python + CustomTkinter) é a mesma nos dois sistemas.

## Um programa só

O JustiToken é um programa único com duas abas, e as duas funcionam ao mesmo tempo no mesmo computador:

- **Usar token:** anexa o token que está em outro computador (pede usuário e senha JustiSoft).
- **Compartilhar token:** empresta os tokens plugados neste computador. Vem desligada; ative onde o token está plugado. No Windows, com ela ligada, o programa pede para abrir como administrador. Não precisa de login.

Quem já usava o Servidor continua com o compartilhamento ligado (arquivo antigo com "servidor" no nome ou `config.ini` com tokens compartilhados). A escolha fica em `modo_servidor` no `config.ini`.

O **driver usbip-win2 é só do Windows** e só é necessário para *usar* tokens. Para *compartilhar*, o Windows usa o usbipd-win. O Linux já traz o USB/IP no sistema (passo 2 do `instalar.sh`).

## Instalação

**Windows:** rode `instalar.bat` e siga os passos 1 a 3.

**Linux:**

```bash
git clone https://github.com/nihause/justitoken.git
cd justitoken
./instalar.sh        # passo 1 (Python/Tk + bibliotecas), 2 (motor usbip), 4 ou 5 (servidor/estação)
./justitoken.sh
```

No Linux, as ações que exigem root (compartilhar, anexar, firewall) passam todas por um único script, `Fontes/scripts/justitoken-priv.sh`, que valida os argumentos. Por padrão o sistema pede a senha pelo `pkexec`. A opção 3 do `instalar.sh` instala esse script em `/usr/local/lib/justitoken/` e libera **só ele** no sudoers, para não pedir senha a cada ação.

## Uso

1. **Computador com os tokens:** aba *Compartilhar token*, ative, libere o firewall (1 vez) e dê um **nome** a cada token no botão *✎ Nome* (ex.: "Token Rodrigo", "Token Clayton"). Não precisa clicar em *Compartilhar*.
2. **Quem vai usar:** aba *Usar token*, IP do outro computador, *Buscar dispositivos* e **Usar**. O token é compartilhado sozinho nesse momento.
3. Fora da rede local: encaminhe a porta TCP **3240** (e **3241**, canal de controle) no roteador do computador com os tokens.

**Só aparelho com nome pode ser pedido.** Teclado, pendrive e o que estiver sem nome ficam privados e nem aparecem para os outros. Para retirar um token, apague o nome. A porta 3241 não tem senha: quem a alcançar consegue pedir os aparelhos nomeados, então só a abra para a internet se precisar. No Linux, rode o passo 3 do `instalar.sh` no computador com os tokens, senão o compartilhamento automático para pedindo a senha na tela dele.

O **modo arquivos** (WebDAV, sem driver) serve só para pendrive/HD. No Windows monta uma letra de unidade; no Linux monta via GVFS (`gio mount`).

## Quem está usando cada dispositivo

As duas abas mostram o **usuário logado**, desde que horas e quanto tempo de autorização falta (ex.: "NIHAUSE está usando o dispositivo • restam 42 min"). A Estação informa o login ao Servidor pela porta 3241. Precisa dos dois lados na versão 3.2.0 ou mais nova; com uma versão antiga de um dos lados, continua aparecendo o IP. A porta 3241 não tem senha: se ela estiver aberta para a internet, quem a alcançar vê esses logins.

## Códigos 2FA por atalho (Estação)

O botão **🔐 Códigos 2FA** abre os códigos TOTP do **advogado de contexto** do usuário logado (`USUARIO.CD_ADVOGADO_PRINCIPAL`, definido no servidor; o cliente não escolhe). Para cada conta dá para escolher uma tecla (F1 a F12, sozinha ou com Ctrl, Alt ou Ctrl+Shift). Com a tecla apertada em qualquer programa, o código atual vai para a área de transferência e a bandeja avisa. O código não entra no histórico do Win+V e é apagado após 60 s.

- Servidor: `auth/api/v1/codigos.php`, autenticado pelo mesmo token de sessão do login. Só devolve nome e código, nunca secret, login ou senha. Endereço alterável por `codigos_url` no `config.ini`.
- Os atalhos ficam em `atalhos_codigos` no `config.ini` (`ctrl+f12=Eproc TJSC|ctrl+f10=PJE`). `atalhos_codigos_ativos = false` desliga.
- F-keys sozinhas (ex.: F12) valem no sistema inteiro e roubam a tecla dos outros programas. Prefira Ctrl+F.
- **Linux em X11:** as teclas funcionam como no Windows. **Linux em Wayland** (padrão do Ubuntu e do Fedora): nenhum programa pode capturar teclas globais; crie nas configurações do teclado um atalho com o comando `/caminho/usb-codigo.sh "NOME DA CONTA"`, com a Estação aberta.
- No Linux a cópia usa `wl-copy`, `xclip` ou `xsel` (o passo 1 do `instalar.sh` instala). Só no Windows o código fica fora do histórico da área de transferência.

## Instaladores

| Sistema | Arquivo | Para quê |
|---|---|---|
| Windows | `JustiToken-Windows.exe` | o programa (usar e compartilhar) |
| Windows | `JustiToken-Windows-fontes.zip` | rodar pelo código-fonte |
| Linux | `JustiToken-Linux.tar.gz` | o mesmo programa, com instalador (`./instalar.sh`) |

Ficam na página de *Releases* do GitHub. `Fontes/compilar.bat` gera todos em `Instaladores/Windows` e `Instaladores/Linux`.

## Atualização

O programa consulta a última **Release** do GitHub ao abrir, a cada 6 horas e pelo menu do ícone na bandeja ("Procurar atualização"). Só oferece se a versão for mais nova **e** tiver o pacote deste sistema. Todo download é conferido pelo `SHA256SUMS.txt`.

- **`.exe`:** baixa o novo, testa, troca o arquivo mantendo o mesmo nome (atalhos e início automático continuam valendo) e reabre.
- **Linux ou código-fonte:** troca só os arquivos do programa, guarda os antigos em `.backup_atualizacao/` e restaura se algo falhar. `config.ini`, sessão, autorizações e logs nunca são tocados.
- **Clone git:** faz `git pull --ff-only` e recusa se houver alteração local.
- Manualmente: `./atualizar.sh` ou `atualizar.bat` (`python Fontes/atualizador.py --verificar`; código de saída 10 = há versão nova).
- Desligar a checagem automática: `verificar_atualizacao = false` no `config.ini`.

**Quem tem uma versão anterior à 3.3.0** em `.exe` precisa baixar a 3.3.0 uma vez à mão; daí em diante atualiza sozinho.

### Publicar uma versão

Mude o arquivo `VERSION`, faça commit e envie a etiqueta correspondente:

```bash
git tag v3.3.1
git push origin main v3.3.1
```

O GitHub testa em Linux e Windows, compila e publica a Release (`.github/workflows/versao.yml`). Sem Release publicada ninguém é avisado de atualização.

## Limitações conhecidas

- No Linux a sessão "manter conectado" guarda só o token (0600), nunca a senha. No Windows continua protegida pelo DPAPI.
- No Linux o `usbip` não informa qual IP usa qual dispositivo quando há mais de uma estação conectada; o servidor infere pela conexão aberta na porta 3240.
- O backend Linux foi escrito e testado com a saída de exemplo do `usbip`; teste em hardware real antes de depender dele em produção.

## Desenvolvimento

```bash
python Fontes/tests/test_linux.py
python Fontes/tests/test_atualizador.py
python Fontes/tests/test_usuario.py
xvfb-run -a python Fontes/tests/linux_real.py   # só num Linux de verdade
```
