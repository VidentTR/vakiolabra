@echo off
rem Vakiolabra - ajastettu ajo. Kaytto:  ajo.cmd ennakko ^| lukitse ^| lukitse_h ^| tulokset
rem Ajaa vaiheen kappyra-kansiossa, vie datan GitHubiin ja julkaisee postaukset. Loki: kappyra\loki\ajastus.log
rem - odottaa, etta edellinen ajo on valmis (useampi myohastynyt ajo voi kaynnistya samaan aikaan)
rem - odottaa verkkoyhteytta enintaan 10 min (kone on voinut juuri herata lepotilasta)
setlocal
set KAPPYRA=C:\Git\kappyra_ajastus\ajastus
set REPO=C:\Git\vakiolabra
set LOG=%KAPPYRA%\loki\ajastus.log
set LUKKO=%KAPPYRA%\loki\ajo.lukko
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
set VAIHE=%1
if "%VAIHE%"=="" (echo Kaytto: ajo.cmd ennakko^|lukitse^|lukitse_h^|tulokset & exit /b 1)

rem --- yksi ajo kerrallaan (lukko vanhenee 60 min kuluttua) ---
set /a N=0
:lukko
mkdir "%LUKKO%" 2>nul && goto lukko_ok
set /a N+=1
if %N% geq 120 (echo VAROITUS: lukko %LUKKO% vanha, ohitetaan >> "%LOG%" & goto lukko_ok)
timeout /t 30 /nobreak >nul
goto lukko
:lukko_ok

echo. >> "%LOG%"
echo ===== %date% %time:~0,5%  %VAIHE% ===== >> "%LOG%"
if "%ODDS_API_KEY%"=="" echo VAROITUS: ODDS_API_KEY puuttuu, kertoimet tulevat vanhemmasta lahteesta >> "%LOG%"

rem --- odota verkkoa (github.com ja veikkaus.fi) ---
set /a N=0
:verkko
powershell -NoProfile -Command "try{[void][Net.Dns]::GetHostEntry('github.com');[void][Net.Dns]::GetHostEntry('www.veikkaus.fi');exit 0}catch{exit 1}" >nul 2>&1 && goto verkko_ok
set /a N+=1
if %N% geq 40 (echo VIRHE: ei verkkoyhteytta 10 minuuttiin, ajo keskeytetaan >> "%LOG%" & goto loppu)
timeout /t 15 /nobreak >nul
goto verkko
:verkko_ok
if %N% gtr 0 echo Verkko saatiin %N% yrityksen jalkeen >> "%LOG%"

cd /d "%KAPPYRA%" || goto loppu
if /i "%VAIHE%"=="ennakko" (
    python ennakko.py >> "%LOG%" 2>&1
) else (
    python kappyra.py %VAIHE% >> "%LOG%" 2>&1
)
call "%REPO%\skriptit\vie_data.cmd" >> "%LOG%" 2>&1
call "%REPO%\skriptit\julkaise.cmd" >> "%LOG%" 2>&1
echo ===== valmis %time:~0,5% ===== >> "%LOG%"

:loppu
rmdir "%LUKKO%" 2>nul
endlocal
