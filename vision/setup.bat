@echo off
rem Richtet die Python-Umgebungen fuer Ampel- und Texterkennung ein und laedt
rem die OCR-Modelle. Einmalig mit Internet ausfuehren, danach laeuft alles
rem offline. Das Fussgaengermodell liegt schon im Repository.
rem Eine schon eingerichtete Umgebung wird nicht veraendert; nur fehlende
rem Pakete fuer die Webapp werden ergaenzt.
rem Anderes Python waehlen: set PYTHON=py -3.12 und dann setup.bat
setlocal
cd /d "%~dp0traffic_light_demo"
if "%PYTHON%"=="" set PYTHON=python

rem YOLO, Kamerafenster und EasyOCR. EasyOCR kommt mit --no-deps, sonst zieht
rem es opencv-python-headless nach und das Kamerafenster geht nicht mehr.
.venv\Scripts\python.exe -m pip show -q ultralytics easyocr opencv-python >nul 2>&1
if errorlevel 1 (
    echo Richte Hauptumgebung .venv ein ...
    if not exist .venv\Scripts\python.exe %PYTHON% -m venv .venv || goto fehler
    .venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-ocr.txt || goto fehler
    .venv\Scripts\python.exe -m pip install --no-deps easyocr==1.7.2 || goto fehler
) else (
    echo Hauptumgebung .venv ist schon eingerichtet.
)

rem Webapp (Webserver und QR-Code); fehlt sie, wird sie auch in einer schon
rem eingerichteten Umgebung nachinstalliert.
.venv\Scripts\python.exe -m pip show -q fastapi uvicorn websockets segno >nul 2>&1
if errorlevel 1 (
    echo Installiere Pakete fuer die Webapp ...
    .venv\Scripts\python.exe -m pip install -r requirements-web.txt || goto fehler
) else (
    echo Pakete fuer die Webapp sind schon installiert.
)

rem PaddleOCR braucht ein eigenes OpenCV und numpy und laeuft deshalb getrennt.
.venv-paddle\Scripts\python.exe -m pip show -q paddlepaddle paddleocr setuptools >nul 2>&1
if errorlevel 1 (
    echo Richte PaddleOCR-Umgebung .venv-paddle ein ...
    if not exist .venv-paddle\Scripts\python.exe %PYTHON% -m venv .venv-paddle || goto fehler
    .venv-paddle\Scripts\python.exe -m pip install setuptools || goto fehler
    .venv-paddle\Scripts\python.exe -m pip install paddlepaddle==3.2.1 -i https://www.paddlepaddle.org.cn/packages/stable/cpu/ || goto fehler
    .venv-paddle\Scripts\python.exe -m pip install "paddleocr>=3.4.0" || goto fehler
) else (
    echo PaddleOCR-Umgebung .venv-paddle ist schon eingerichtet.
)

echo Pruefe OCR-Modelle, Download nur beim ersten Mal ...
.venv\Scripts\python.exe text_reader.py --engine easyocr --download-models || goto fehler
.venv\Scripts\python.exe text_reader.py --download-models || goto fehler

echo.
echo Fertig. Starten mit start_web.bat (Webapp) oder start.bat (Kamerafenster)
pause
exit /b 0

:fehler
echo.
echo Einrichtung fehlgeschlagen, siehe Meldungen oben.
pause
exit /b 1
