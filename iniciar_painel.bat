@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Iniciando Monitor Transito Rio...
python app.py
if errorlevel 1 (
    echo.
    echo Erro ao iniciar. Verifique se o Python e as dependencias estao instalados:
    echo   pip install -r requirements.txt
    pause
)
