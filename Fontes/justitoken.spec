# -*- mode: python ; coding: utf-8 -*-
# Um executavel so, com as abas "Usar token" e "Compartilhar token".
# Sem uac_admin: quem so usa tokens nao precisa de administrador; no modo
# Servidor o proprio programa pede para reabrir como administrador.
from PyInstaller.utils.hooks import collect_submodules
from PyInstaller.utils.hooks import collect_all
import sys
sys.path.insert(0, SPECPATH)
from versao_exe import arquivo_versao

datas = []
binaries = []
hiddenimports = []
hiddenimports += collect_submodules('pystray')
hiddenimports += ['api_client', 'sessao', 'tela_login', 'codigos', 'tela_codigos',
                  'painel', 'usb_estacao', 'usb_servidor']
tmp_ret = collect_all('customtkinter')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
datas += [('assets/icones/justitoken-estacao.ico', 'assets/icones'),
          ('assets/icones/justitoken-servidor.ico', 'assets/icones'),
          ('../VERSION', '.')]


a = Analysis(
    ['justitoken.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='justitoken',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='assets/icones/justitoken-estacao.ico',
    version=arquivo_versao(SPECPATH, 'justitoken', 'USB pela rede'),
)
