@echo off
rem Hakee uusimman datan, kirjoittaa postaukset paikallisella mallilla (Ollama) ja julkaisee ne.
rem Malli valitaan muuttujalla OLLAMA_MODEL (oletus gemma4:12b).
set REPO=C:\Git\vakiolabra
if "%OLLAMA_MODEL%"=="" set OLLAMA_MODEL=gemma4:12b

cd /d %REPO% || exit /b 1
git pull --quiet
python julkaisu.py kaikki
git add docs data\analyysi
git diff --cached --quiet && (echo Ei muutoksia. & exit /b 0)
git commit -m "Postaukset %date% %time:~0,5%"
git push
