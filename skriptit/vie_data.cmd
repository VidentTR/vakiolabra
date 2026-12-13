@echo off
rem KONE A (kappyra.py): kopioi lukitus- ja tulostiedostot repoon ja vie ne GitHubiin.
rem Aja lukitse_h:n jalkeen (la) ja tulokset-ajon jalkeen (su).
rem Muuta polut tarvittaessa:
set KAPPYRA=C:\Git\kappyra_ajastus\ajastus
set REPO=C:\Git\vakiolabra

cd /d %REPO% || exit /b 1
git pull --quiet
robocopy "%KAPPYRA%\loki" "%REPO%\data" kohteet_*.csv ennakko_*.csv lukitukset.csv tulokset.csv /NJH /NJS /NP >nul
git add data
git diff --cached --quiet && (echo Ei uutta dataa. & exit /b 0)
git commit -m "Data %date% %time:~0,5%"
git push
