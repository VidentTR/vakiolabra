@echo off
rem Vakiolabra - kannettavan tehtava: lisaa Gemman ingressit postauksiin, joilta ne puuttuvat, ja julkaisee.
rem Lukitukset tekee GitHub Actions. Tama skripti ei lukitse mitaan.
setlocal
set REPO=C:\Git\vakiolabra
set LOG=%REPO%\ai.log
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
if "%OLLAMA_MODEL%"=="" set OLLAMA_MODEL=gemma4:12b

echo. >> "%LOG%"
echo ===== %date% %time:~0,5% ===== >> "%LOG%"

rem odota verkkoa enintaan 10 min (kone on voinut juuri herata)
set /a N=0
:verkko
powershell -NoProfile -Command "try{[void][Net.Dns]::GetHostEntry('github.com');exit 0}catch{exit 1}" >nul 2>&1 && goto verkko_ok
set /a N+=1
if %N% geq 40 (echo VIRHE: ei verkkoa >> "%LOG%" & goto loppu)
timeout /t 15 /nobreak >nul
goto verkko
:verkko_ok

cd /d "%REPO%" || goto loppu
git pull --rebase -X theirs >> "%LOG%" 2>&1
python julkaisu.py kaikki >> "%LOG%" 2>&1
git add docs data\analyysi
git diff --cached --quiet && (echo Ei uusia ingresseja. >> "%LOG%" & goto loppu)
git commit -m "Ingressit %date% %time:~0,5%" >> "%LOG%" 2>&1
for /l %%i in (1,1,3) do (
  git pull --rebase -X theirs >> "%LOG%" 2>&1 && git push >> "%LOG%" 2>&1 && goto valmis
  timeout /t 15 /nobreak >nul
)
echo VIRHE: push epaonnistui >> "%LOG%"
goto loppu
:valmis
echo valmis %time:~0,5% >> "%LOG%"
:loppu
endlocal
