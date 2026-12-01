@echo off
setlocal
cd /d "%~dp0.."

if not exist ".venv\Scripts\python.exe" (
  echo Ambiente .venv nao encontrado.
  echo Rode antes: python -m venv .venv ^&^& .venv\Scripts\pip install -e ".[dev]"
  pause
  exit /b 1
)

if not exist ".env" (
  if exist ".env.example" (
    copy /y ".env.example" ".env" >nul
    echo Arquivo .env criado a partir de .env.example — edite usuario/senha se ainda nao fez.
  )
)

REM Garante browsers do Playwright no caminho padrao do usuario
set "PLAYWRIGHT_BROWSERS_PATH="
if not exist "%LOCALAPPDATA%\ms-playwright\chromium-1255\chrome-win64\chrome.exe" (
  echo Instalando Chromium do Playwright ^(primeira vez^)...
  ".venv\Scripts\playwright.exe" install chromium
)

echo Iniciando Reembolso Unimed CNU...
echo Feche esta janela para encerrar o app.
echo.

".venv\Scripts\python.exe" -m streamlit run reembolso\ui\app.py

pause
