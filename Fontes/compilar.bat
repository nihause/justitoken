@echo off
REM Gera todos os instaladores (Windows e Linux) em ..\Instaladores
cd /d "%~dp0.."
py -m pip install -q -r Fontesequirements.txt pyinstaller
if errorlevel 1 goto erro
py Fontes\compilar.py
if errorlevel 1 goto erro
pause
exit /b 0
:erro
echo FALHA na compilacao. Veja as mensagens acima.
pause
exit /b 1
