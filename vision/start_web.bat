@echo off
rem Startet die Webapp: Der Laptop erkennt Ampel und Text, das Handy zeigt das
rem Ergebnis an und spricht es. Der ESP wird automatisch gesucht. Adresse und
rem QR-Code fuer das Handy erscheinen nach dem Start.
rem Weitere Optionen werden durchgereicht, z. B.:
rem   start_web.bat --esp 192.168.1.156
rem   start_web.bat --webcam        (Laptopkamera statt ESP, z. B. ohne Brille)
rem   start_web.bat --webcam --camera 1   (andere Kamera am Laptop)
rem   start_web.bat --web-port 8080
rem   start_web.bat --window        (zusaetzlich das Kamerafenster)
rem Liegen die Modelle fuer Walk/Drive in traffic_light_demo\models, werden sie
rem mitgeladen. Dann gehen auch Drive und (mit ESP) die Touchpads der Brille.
setlocal
cd /d "%~dp0traffic_light_demo"
if not exist .venv\Scripts\python.exe (
    echo Python-Umgebung fehlt. Zuerst setup.bat ausfuehren.
    pause
    exit /b 1
)
.venv\Scripts\python.exe -c "import fastapi, uvicorn, segno" >nul 2>&1
if errorlevel 1 (
    echo Pakete fuer die Webapp fehlen. Zuerst setup.bat ausfuehren.
    pause
    exit /b 1
)

rem --webcam herausfiltern, alle anderen Optionen unveraendert weitergeben.
rem (%%* aendert sich durch shift nicht, deshalb wird ARGS neu aufgebaut.)
set WEBCAM=
set ARGS=
:argumente
if "%~1"=="" goto argumente_fertig
if /i "%~1"=="--webcam" goto webcam_gefunden
set ARGS=%ARGS% %1
goto naechstes_argument
:webcam_gefunden
set WEBCAM=1
:naechstes_argument
shift
goto argumente
:argumente_fertig

set MODELLE=
if exist models\vehicle_atlas_v1_best.pt if exist models\art_pruefer_v1_best.pt set MODELLE=--vehicle-model models\vehicle_atlas_v1_best.pt --art-model models\art_pruefer_v1_best.pt
if defined MODELLE if exist models\art_pruefer_v2_best.pt set MODELLE=%MODELLE% --art-model-v2 models\art_pruefer_v2_best.pt
if defined MODELLE if not defined WEBCAM set MODELLE=%MODELLE% --esp-touch
if defined MODELLE if defined WEBCAM echo Walk/Drive-Modelle gefunden: Walk und Drive aktiv, Laptopkamera ohne Touchpads.
if defined MODELLE if not defined WEBCAM echo Walk/Drive-Modelle gefunden: Walk, Drive und Touchpads aktiv.
if not defined MODELLE echo Nur Fussgaengermodell: Walk und Pause.
if not defined MODELLE echo Fuer Drive die Walk/Drive-Modelle nach traffic_light_demo\models kopieren.
rem Rev-A2-Brille: Bild aufrecht drehen
set QUELLE=--esp --rotate 90 --flip-stream
if defined WEBCAM set QUELLE=
if defined WEBCAM echo Laptopkamera statt ESP.
.venv\Scripts\python.exe web_server.py --model models\pedestrian_best.pt --model-mode state --state-confidence 0.60 --ocr %QUELLE% %MODELLE% %ARGS%
if errorlevel 1 pause
