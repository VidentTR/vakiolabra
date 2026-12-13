@echo off
rem KONE B (Ollama): hakee uusimman datan, kirjoittaa postauksen paikallisella mallilla ja julkaisee sen.
rem Ollama kayttaa oletuksena osoitetta http://localhost:11434. Malli valitaan muuttujalla OLLAMA_MODEL.
set REPO=C:\Git\vakiolabra
if "%OLLAMA_MODEL%"=="" set OLLAMA_MODEL=gemma3:12b

cd /d %REPO% || exit /b 1
git pull --quiet
python julkaisu.py kaikki
git add docs data\analyysi
git diff --cached --quiet && (echo Ei muutoksia. & exit /b 0)
git commit -m "Postaukset %date% %time:~0,5%"
git push
