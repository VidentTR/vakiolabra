@echo off
rem Vakiolabra - ajastettu ajo. Kaytto:  ajo.cmd ennakko ^| lukitse ^| lukitse_h ^| tulokset
rem Ajaa vaiheen kappyra-kansiossa, vie datan GitHubiin ja julkaisee postaukset. Loki: kappyra\loki\ajastus.log
setlocal
set KAPPYRA=C:\Git\kappyra_ajastus\ajastus
set REPO=C:\Git\vakiolabra
set LOG=%KAPPYRA%\loki\ajastus.log
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
set VAIHE=%1
if "%VAIHE%"=="" (echo Kaytto: ajo.cmd ennakko^|lukitse^|lukitse_h^|tulokset & exit /b 1)

echo. >> "%LOG%"
echo ===== %date% %time:~0,5%  %VAIHE% ===== >> "%LOG%"
if "%ODDS_API_KEY%"=="" echo VAROITUS: ODDS_API_KEY puuttuu, kertoimet tulevat vanhemmasta lahteesta >> "%LOG%"

cd /d "%KAPPYRA%" || exit /b 1
if /i "%VAIHE%"=="ennakko" (
    python ennakko.py >> "%LOG%" 2>&1
) else (
    python kappyra.py %VAIHE% >> "%LOG%" 2>&1
)
call "%REPO%\skriptit\vie_data.cmd" >> "%LOG%" 2>&1
call "%REPO%\skriptit\julkaise.cmd" >> "%LOG%" 2>&1
echo ===== valmis %time:~0,5% ===== >> "%LOG%"
endlocal
