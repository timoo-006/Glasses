@echo off
rem Startet Ampel- und Texterkennung mit der ESP-Kamera. Der ESP wird
rem automatisch gesucht. Weitere Optionen werden durchgereicht, zum Beispiel:
rem   start.bat --esp 192.168.1.156
rem   start.bat --ocr-engine easyocr
cd /d "%~dp0traffic_light_demo"
if not exist .venv\Scripts\python.exe (
    echo Python-Umgebung fehlt. Zuerst setup.bat ausfuehren.
    pause
    exit /b 1
)
.venv\Scripts\python.exe traffic_light_detector.py --esp %*
if errorlevel 1 pause
