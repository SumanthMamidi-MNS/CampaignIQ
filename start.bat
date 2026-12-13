@echo off
setlocal
cd /d "%~dp0"
echo === CampaignIQ - Campaign Budget Agent ===
echo     start.bat        set up, then open the dashboard (generates results only if missing)
echo     start.bat run    regenerate output.csv with the agent (uses API quota), evaluate, then open the dashboard
echo.

where python >nul 2>nul || (echo [X] Python 3.12+ not found on PATH. Install it from python.org, then rerun. & pause & exit /b 1)

if not exist "dataset\marketing_requests.csv" (echo [X] dataset\ is missing. Restore it from the challenge repo. & pause & exit /b 1)

if not exist ".venv\Scripts\python.exe" (
  echo [..] Creating local environment .venv
  python -m venv .venv || (echo [X] Could not create .venv & pause & exit /b 1)
)
set "PY=.venv\Scripts\python.exe"

"%PY%" -m pip install -q --disable-pip-version-check -r code\requirements.txt || (echo [X] Dependency install failed & pause & exit /b 1)
echo [OK] Dependencies ready

if /i "%~1"=="run" goto run_agent
if not exist "output.csv" (
  echo [..] No output.csv yet - generating it first
  goto run_agent
)
goto evaluate

:run_agent
set "MODE="
if not exist ".env" if not exist "code\.env" (
  echo [!] No .env with GEMINI_API_KEY / GROQ_API_KEY found. See code\.env.example.
  echo [!] Running the deterministic offline mode instead.
  set "MODE=--offline"
)
if not defined MODE if not exist "code\artifacts\creative_catalog.json" (
  echo [..] Building the creative catalog - one-time, cached
  "%PY%" code\scripts\build_creative_catalog.py
)
echo [..] Generating output.csv
"%PY%" code\main.py %MODE% --resume || (echo [X] Agent run failed. See messages above. & pause & exit /b 1)
echo [..] Running the evaluator
"%PY%" code\evaluation\main.py || (echo [X] Evaluator failed & pause & exit /b 1)
goto dashboard

:evaluate
if not exist "code\evaluation\evaluation.json" (
  echo [..] Running the evaluator
  "%PY%" code\evaluation\main.py || (echo [X] Evaluator failed & pause & exit /b 1)
)

:dashboard
echo [OK] Results: output.csv, code\evaluation\evaluation.md, code\evaluation\usage_report.md
echo [..] Opening the dashboard at http://127.0.0.1:8765  (press Ctrl+C to stop)
set "OPEN=--open"
if "%CAMPAIGNIQ_NO_BROWSER%"=="1" set "OPEN="
"%PY%" code\dashboard\server.py --port 8765 %OPEN%
endlocal
