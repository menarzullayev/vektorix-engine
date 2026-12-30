@echo off
REM Scalp bot launcher

if not exist .env (
    echo ERROR: .env file not found.
    echo Copy .env.example to .env and fill in MT5 + Telegram credentials.
    exit /b 1
)

python -m scalp connect --broker exness_demo
