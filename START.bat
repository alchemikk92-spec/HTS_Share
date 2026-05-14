@echo off
REM ===========================================================
REM   HTS cTrader Alert Dashboard - skrypt startowy (Windows)
REM ===========================================================
cd /d "%~dp0"

REM Pierwsze uruchomienie: utworzenie venv i instalacja paczek
if not exist ".venv\Scripts\python.exe" (
    echo [Setup] Tworze srodowisko virtualne...
    python -m venv .venv
    call .venv\Scripts\activate.bat
    echo [Setup] Instaluje zaleznosci...
    pip install --upgrade pip
    pip install -r requirements.txt
) else (
    call .venv\Scripts\activate.bat
)

echo.
echo [Run] Uruchamiam Streamlit na http://localhost:8501
echo [Run] Flask webhook bedzie nasluchiwac na http://127.0.0.1:8765/webhook
echo.

streamlit run trading_view_ctrader.py
pause
