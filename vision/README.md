# Ampel- und Texterkennung

Alles im Ordner `vision` ausführen. Windows: `.bat` statt `.sh`.

**1. Einmalig einrichten**

```bash
./setup.sh
```

**2. WLAN eintragen** (ESP-IDF aktiv, Mac: `source ~/.espressif/tools/activate_idf_v6.1.sh`)

```bash
idf.py -C sample_project menuconfig
```

Unter `WLAN-Manager` Name und Passwort eintragen, `S` speichern, `Q` beenden.
Nur 2,4-GHz-WLAN, beim iPhone-Hotspot „Kompatibilität maximieren“ einschalten.
Das Passwort wird nicht gepusht.

**3. ESP flashen**

```bash
idf.py -C sample_project build flash
```

**4. Starten** (Laptop im selben WLAN wie der ESP)

```bash
./start.sh
```

`T` liest Text vor, `Q` beendet.
