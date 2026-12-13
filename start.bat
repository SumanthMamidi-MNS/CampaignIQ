@echo off
setlocal
cd /d "%~dp0"
echo === CampaignIQ - Campaign Budget Agent ===

where python >nul 2>nul || (echo [X] Python 3.12+ not found on PATH. Install it from python.org, then rerun. & pause & exit /b 1)

if not exist "dataset\marketing_requests.csv" (echo [X] dataset\ is missing. Restore it from the challenge repo. & pause & exit /b 1)

if not exist ".venv\Scripts\python.exe" (
  echo [..] Creating local environment .venv
  python -m venv .venv || (echo [X] Could not create .venv & pause & exit /b 1)
)
set PY=.venv\Scripts\python.exe

"%PY%" -m pip install -q --disable-pip-version-check -r code\requirements.txt || (echo [X] Dependency install failed & pause & exit /b 1)
echo [OK] Dependencies ready

set MODE=
if not exist ".env" if not exist "code\.env" (
  echo [!] No .env with GEMINI_API_KEY / GROQ_API_KEY found. See code\.env.example.
  echo [!] Running the deterministic offline mode instead.
  set MODE=--offline
)

if "%MODE%"=="" if not exist "code\artifacts\creative_catalog.json" (
  echo [..] Building the creative catalog - one-time, cached
  "%PY%" code\scripts\build_creative_catalog.py
)

echo [..] Generating output.csv
"%PY%" code\main.py %MODE% --resume || (echo [X] Agent run failed. See messages above. & pause & exit /b 1)

echo [..] Running the evaluator
"%PY%" code\evaluation\main.py || (echo [X] Evaluator failed & pause & exit /b 1)

echo [OK] Done: output.csv, code\evaluation\evaluation.md, code\evaluation\usage_report.md
start "" "code\evaluation\evaluation.md"
endlocal
