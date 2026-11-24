@echo off
rem Startet Fussgaengerampel- und Texterkennung mit der ESP-Kamera. Der ESP
rem wird automatisch gesucht. Weitere Optionen werden durchgereicht, z. B.:
rem   start.bat --esp 192.168.1.156
rem   start.bat --ocr-engine easyocr
rem Das Bild der Rev-A2-Brille wird mit --rotate 90 --flip-stream aufrecht gedreht.
cd /d "%~dp0traffic_light_demo"
if not exist .venv\Scripts\python.exe (
    echo Python-Umgebung fehlt. Zuerst setup.bat ausfuehren.
    pause
    exit /b 1
)
.venv\Scripts\python.exe traffic_light_detector.py --model models\pedestrian_best.pt --model-mode state --state-confidence 0.60 --esp --rotate 90 --flip-stream --ocr %*
if errorlevel 1 pause
