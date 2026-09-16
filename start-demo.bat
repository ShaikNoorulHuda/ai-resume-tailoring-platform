@echo off
setlocal enabledelayedexpansion
set ROOT=%~dp0

echo ============================================
echo  AI Career Intelligence -- Local Demo Launcher
echo ============================================
echo.

rem --- 2. Check Python ------------------------------------------------
where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python was not found on PATH. Install Python 3.11+ and try again.
    pause
    exit /b 1
)

rem --- 3. Check Node/npm ------------------------------------------------
where npm >nul 2>nul
if errorlevel 1 (
    echo [ERROR] npm was not found on PATH. Install Node.js and try again.
    pause
    exit /b 1
)

rem --- 4. Backend virtual environment ------------------------------------------------
if not exist "%ROOT%backend\venv\Scripts\python.exe" (
    echo Creating backend virtual environment...
    python -m venv "%ROOT%backend\venv"
    if errorlevel 1 (
        echo [ERROR] Failed to create the backend virtual environment.
        pause
        exit /b 1
    )
)
set BACKEND_PYTHON=%ROOT%backend\venv\Scripts\python.exe

rem --- 5. Backend dependencies ------------------------------------------------
echo Installing backend dependencies (skipped automatically if already satisfied)...
"%BACKEND_PYTHON%" -m pip install --quiet --disable-pip-version-check -r "%ROOT%backend\requirements.txt"
if errorlevel 1 (
    echo [ERROR] Backend dependency install failed.
    pause
    exit /b 1
)

rem --- 6. Frontend dependencies ------------------------------------------------
if not exist "%ROOT%frontend\node_modules" (
    echo Installing frontend dependencies -- this can take a few minutes the first time...
    pushd "%ROOT%frontend"
    call npm install
    popd
    if errorlevel 1 (
        echo [ERROR] Frontend dependency install failed.
        pause
        exit /b 1
    )
)

rem --- 7. Local demo configuration ------------------------------------------------
if not exist "%ROOT%backend\.env" (
    echo Creating backend\.env for local demo mode ^(no API keys needed^)...
    for /f "delims=" %%S in ('powershell -NoProfile -Command "[System.Guid]::NewGuid().ToString('N') + [System.Guid]::NewGuid().ToString('N')"') do set DEMO_JWT_SECRET=%%S
    (
        echo DATABASE_URL=sqlite:///./career_intel.db
        echo JWT_SECRET=!DEMO_JWT_SECRET!
        echo JWT_ALGORITHM=HS256
        echo ACCESS_TOKEN_EXPIRE_MINUTES=15
        echo REFRESH_TOKEN_EXPIRE_DAYS=7
        echo FRONTEND_ORIGIN=http://localhost:3000
        echo ENV=development
        echo ANTHROPIC_API_KEY=
        echo ANTHROPIC_MODEL=claude-haiku-4-5-20251001
        echo ADZUNA_APP_ID=
        echo ADZUNA_APP_KEY=
        echo E2E_FAKE_PROVIDERS=false
        echo AI_PROVIDER=demo
        echo JOB_PROVIDER=demo
    ) > "%ROOT%backend\.env"
) else (
    echo backend\.env already exists -- leaving it as-is. If it doesn't already have
    echo   AI_PROVIDER=demo
    echo   JOB_PROVIDER=demo
    echo add those two lines yourself to run fully offline with no API keys.
)
if not exist "%ROOT%frontend\.env.local" (
    if exist "%ROOT%frontend\.env.example" copy /y "%ROOT%frontend\.env.example" "%ROOT%frontend\.env.local" >nul
)

rem --- 8. Database migrations ------------------------------------------------
echo Applying database migrations...
pushd "%ROOT%backend"
"%BACKEND_PYTHON%" -m alembic upgrade head
if errorlevel 1 (
    echo [ERROR] Database migration failed.
    popd
    pause
    exit /b 1
)
popd

rem --- 9. Start backend ------------------------------------------------
echo Starting backend on http://localhost:8000 ...
start "career-intel backend" /D "%ROOT%backend" cmd /k "%BACKEND_PYTHON%" -m uvicorn app.main:app --reload --port 8000

rem --- 10. Start frontend ------------------------------------------------
echo Starting frontend on http://localhost:3000 ...
start "career-intel frontend" /D "%ROOT%frontend" cmd /k npm run dev

rem --- 11/12. Wait for both services, verify health ------------------------------------------------
echo.
echo Waiting for backend to become healthy...
set BACKEND_READY=0
for /l %%i in (1,1,30) do (
    if !BACKEND_READY! == 0 (
        curl -s -o nul -w "%%{http_code}" http://localhost:8000/health > "%TEMP%\_ci_health.txt" 2>nul
        set /p HEALTH_CODE=<"%TEMP%\_ci_health.txt"
        if "!HEALTH_CODE!" == "200" (
            set BACKEND_READY=1
        ) else (
            timeout /t 2 /nobreak >nul
        )
    )
)
del "%TEMP%\_ci_health.txt" >nul 2>nul
if !BACKEND_READY! == 0 (
    echo [WARNING] Backend did not report healthy within 60 seconds -- check the backend window for errors.
) else (
    echo Backend is healthy.
)

echo Waiting for frontend to become reachable...
set FRONTEND_READY=0
for /l %%i in (1,1,30) do (
    if !FRONTEND_READY! == 0 (
        curl -s -o nul -w "%%{http_code}" http://localhost:3000/ > "%TEMP%\_ci_front.txt" 2>nul
        set /p FRONT_CODE=<"%TEMP%\_ci_front.txt"
        if "!FRONT_CODE!" == "200" (
            set FRONTEND_READY=1
        ) else (
            timeout /t 2 /nobreak >nul
        )
    )
)
del "%TEMP%\_ci_front.txt" >nul 2>nul
if !FRONTEND_READY! == 0 (
    echo [WARNING] Frontend did not report reachable within 60 seconds -- check the frontend window for errors.
) else (
    echo Frontend is reachable.
)

rem --- Seed demo accounts (safe to run every time -- idempotent) ------------------------------------------------
rem Runs from inside backend\ (pushd), not %ROOT% -- app.config's Settings
rem reads .env via a path relative to the CURRENT WORKING DIRECTORY, not
rem the script file's location, so running this from %ROOT% would look for
rem %ROOT%\.env (doesn't exist) instead of backend\.env and crash on a
rem missing JWT_SECRET even though backend\.env is right there.
if !BACKEND_READY! == 1 (
    echo.
    echo Seeding demo accounts ^(safe to run repeatedly^)...
    pushd "%ROOT%backend"
    "%BACKEND_PYTHON%" scripts\seed_demo.py --backend http://localhost:8000
    popd
)

rem --- 13. Open browser ------------------------------------------------
echo.
echo Opening browser...
start "" http://localhost:3000

echo.
echo ============================================
echo  Backend:  http://localhost:8000/docs
echo  Frontend: http://localhost:3000
echo  Demo user:  demo@example.com / demo-password-123
echo  Demo admin: demo-admin@example.com / demo-admin-password-123
echo  ^(local demo credentials only -- not real secrets^)
echo.
echo  Two windows opened for the backend and frontend.
echo  Close them ^(or this window^) to stop the demo.
echo ============================================
pause
