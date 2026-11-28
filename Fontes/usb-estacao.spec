# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_submodules
from PyInstaller.utils.hooks import collect_all
import sys
sys.path.insert(0, SPECPATH)
from versao_exe import arquivo_versao


datas = []
binaries = []
hiddenimports = []
hiddenimports += collect_submodules('pystray')
hiddenimports += ['api_client', 'sessao', 'tela_login', 'codigos', 'tela_codigos']
tmp_ret = collect_all('customtkinter')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
datas += [('assets/icones/justitoken-estacao.ico', 'assets/icones'), ('../VERSION', '.')]


a = Analysis(
    ['usb_estacao.py'],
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
    name='usb-estacao',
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
    version=arquivo_versao(SPECPATH, 'usb-estacao', 'Estacao', 'JustiToken'),
)
