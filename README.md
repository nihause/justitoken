# JustiToken · USB pela Rede

Plugue qualquer dispositivo USB (token de certificado, pendrive, impressora, leitor) em um computador **servidor** e use-o em outro, a **estação**, como se estivesse ligado nele. Funciona em **Windows e Linux**, em qualquer combinação (servidor Linux com estação Windows e vice-versa), porque o protocolo é o USB/IP padrão.

| | Servidor (compartilha o USB) | Estação (usa o USB) |
|---|---|---|
| **Windows** | [usbipd-win](https://github.com/dorssel/usbipd-win) | [usbip-win2](https://github.com/vadimgrn/usbip-win2) |
| **Linux** | pacote `usbip` + módulo `usbip-host` | pacote `usbip` + módulo `vhci-hcd` |

A interface (Python + CustomTkinter) é a mesma nos dois sistemas.

## Instalação

**Windows:** rode `instalar.bat` e siga os passos 1 a 3.

**Linux:**

```bash
git clone https://github.com/nihause/justitoken.git
cd justitoken
./instalar.sh        # passo 1 (Python/Tk + bibliotecas), 2 (motor usbip), 4 ou 5 (servidor/estação)
./usb-servidor.sh    # ou ./usb-estacao.sh
```

No Linux, as ações que exigem root (compartilhar, anexar, firewall) passam todas por um único script, `Fontes/scripts/justitoken-priv.sh`, que valida os argumentos. Por padrão o sistema pede a senha pelo `pkexec`. A opção 3 do `instalar.sh` instala esse script em `/usr/local/lib/justitoken/` e libera **só ele** no sudoers, para não pedir senha a cada ação.

## Uso

1. **Servidor:** abra, libere o firewall (1 vez), atualize a lista e clique em *Compartilhar* no dispositivo. Anote o IP.
2. **Estação:** digite o IP do servidor, *Buscar dispositivos*, *Anexar*.
3. Fora da rede local: encaminhe a porta TCP **3240** (e **3241**, canal de controle) no roteador do servidor.

O **modo arquivos** (WebDAV, sem driver) serve só para pendrive/HD. No Windows monta uma letra de unidade; no Linux monta via GVFS (`gio mount`).

## Quem está usando cada dispositivo

Servidor e Estações mostram o **usuário logado** (ex.: "NIHAUSE está usando o dispositivo"). A Estação informa o login ao Servidor pela porta 3241. Precisa dos dois na versão 3.2.0 ou mais nova; com uma versão antiga de um dos lados, continua aparecendo o IP. A porta 3241 não tem senha: se ela estiver aberta para a internet, quem a alcançar vê esses logins.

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
| Windows | `JustiToken-Estacao-Windows.exe` | PC que usa o token |
| Windows | `JustiToken-Servidor-Windows.exe` | PC com o token plugado |
| Windows | `JustiToken-Windows-fontes.zip` | rodar pelo código-fonte |
| Linux | `JustiToken-Linux.tar.gz` | Estação e Servidor (`./instalar.sh`) |

Ficam na página de *Releases* do GitHub. `Fontes/compilar.bat` gera todos em `Instaladores/Windows` e `Instaladores/Linux`.

## Atualização

O programa consulta a última **Release** do GitHub ao abrir, a cada 6 horas e pelo menu do ícone na bandeja ("Procurar atualização"). Só oferece se a versão for mais nova **e** tiver o pacote deste sistema. Todo download é conferido pelo `SHA256SUMS.txt`.

- **`.exe`:** baixa o novo, testa, troca o arquivo mantendo o mesmo nome (atalhos e início automático continuam valendo) e reabre.
- **Linux ou código-fonte:** troca só os arquivos do programa, guarda os antigos em `.backup_atualizacao/` e restaura se algo falhar. `config.ini`, sessão, autorizações e logs nunca são tocados.
- **Clone git:** faz `git pull --ff-only` e recusa se houver alteração local.
- Manualmente: `./atualizar.sh` ou `atualizar.bat` (`python Fontes/atualizador.py --verificar`; código de saída 10 = há versão nova).
- Desligar a checagem automática: `verificar_atualizacao = false` no `config.ini`.

**Quem tem uma versão anterior à 3.2.0** em `.exe` precisa baixar a 3.2.0 uma vez à mão; daí em diante atualiza sozinho.

### Publicar uma versão

Mude o arquivo `VERSION`, faça commit e envie a etiqueta correspondente:

```bash
git tag v3.2.1
git push origin main v3.2.1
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
