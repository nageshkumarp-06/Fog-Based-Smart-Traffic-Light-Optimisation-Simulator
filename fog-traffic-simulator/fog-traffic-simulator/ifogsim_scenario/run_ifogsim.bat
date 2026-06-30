@echo off
REM run_ifogsim.bat
REM ===============
REM Compile and run the iFogSim-inspired Java traffic fog scenario.
REM
REM Requirements: Java 8+ (java and javac on PATH)
REM Usage: double-click or run from cmd inside ifogsim_scenario\

echo ============================================================
echo   iFogSim Traffic Fog Computing Scenario
echo ============================================================

REM Compile
echo.
echo [1/2] Compiling Java source...
if not exist out mkdir out
javac -d out src\org\fog\traffic\FogTrafficScenario.java
if errorlevel 1 (
    echo ERROR: Compilation failed.
    pause
    exit /b 1
)
echo   Compilation successful.

REM Run
echo.
echo [2/2] Running simulation...
java -cp out org.fog.traffic.FogTrafficScenario
if errorlevel 1 (
    echo ERROR: Simulation failed.
    pause
    exit /b 1
)

echo.
echo [DONE] Results saved to ifogsim_scenario\results\
pause
