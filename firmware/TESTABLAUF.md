# Erster Test an der Platine

Stand: 09.11.2026. Die Firmware ist gebaut, aber noch nicht auf Rev A2 getestet.
Ergebnisse und gemessene Werte nach dem Test hier ergänzen.

## Start und Versorgung

- Quad-PSRAM und 8 MB Flash im Bootlog prüfen.
- Akkuspannung mit Multimeter und `/status` vergleichen; bei Abweichung die
  Kalibrierung `BRILLE_AKKU_KORR` in der Board-Library prüfen.
- Kamera darf beim Start und im Setup noch nicht laufen.
- PWDN/RESET dürfen nicht aktiv mit 3,3 V getrieben werden.

## WLAN

- Setup-WLAN erscheint mit zufälligem Passwort aus dem USB-Monitor.
- Portal unter Android/iPhone/Notebook prüfen; manueller Aufruf über
  `http://192.168.4.1/` muss ebenfalls funktionieren.
- Falsches Passwort eingeben: erneuter Versuch möglich, aber keine Verlängerung
  des 180-Sekunden-Limits. Ohne Erfolg muss der AP verschwinden und das Board schlafen.
- Richtiges Passwort: neue IP notieren, AP muss nach wenigen Sekunden verschwinden.
- Nach dem Wechsel darf `/setup/token` vom Zielnetz nicht mehr abrufbar sein.
- `/status` und Logs dürfen das Passwort des Zielnetzes nicht enthalten.
- Hotspot kurz aus- und einschalten: Wiederverbindung prüfen. Bei mehr als
  60 Sekunden Ausfall muss die Brille schlafen, ohne einen neuen AP zu öffnen.
- Nach einem Neustart ist erneut Setup erforderlich; keine Zugangsdaten aus
  einem vorherigen Start dürfen automatisch benutzt werden.

## Touchpads

- Starten, ohne die Pads zu beruehren. In `/status` erscheint nach der
  Kalibrierung `touch_ready: true`, `recognition_mode: "walk"` und
  `recognition_enabled: true`.
- TP1 halten und loslassen. `recognition_enabled` wechselt einmal. Mit dem
  naechsten Antippen laeuft die Erkennung wieder.
- TP2/TP3 waehlen Walk/Drive. Mit `--esp-touch` muss die Laptop-Demo den
  Modus anzeigen und die alte Farbbestaetigung verwerfen.
- Beim Tragen und bei laufendem WLAN-Stream auf Fehlausloesungen achten.

## Kamera

- Webseite öffnen: noch kein Kamerastart.
- Livebild starten, Bildausrichtung und Schärfe prüfen, Bildrate notieren.
- Livebild stoppen: Kamera muss spätestens nach etwa 15 Sekunden ohne Abruf
  in Power-down gehen. Ruhestrom und Erwärmung vergleichen.
- Einzelbild herunterladen und als JPEG öffnen. Aufnahme erneut starten,
  nachdem die Kamera bereits im Power-down war.
- Stream und Einzelbild gleichzeitig versuchen: gültiges JPEG oder klare
  „nicht bereit“-Antwort, kein Absturz. Für Datensammlung möglichst Stream stoppen.

## Akkuschutz

Die Abschaltung mit einer geeigneten einstellbaren Versorgung am vorgesehenen
Akkuanschluss prüfen, nicht durch absichtliches Tiefentladen der LiPos.

- Unter 3,5 V: Warnung und rote LED.
- Unter 3,3 V: Kamera und Funk aus, auch bei laufendem Stream.
- Bei Timer-Wakeup und 3,5 V: kein WLAN-/Kamerastart.
- Erst ab 3,6 V: normaler Start mit neuem Setup.
- Ohne gültige Akkumessung: Schutzmodus statt Weiterbetrieb.
- Ruhestrom im Deep Sleep messen; die Software trennt den Akku nicht elektrisch.

## Messwerte

| Prüfung | Ergebnis / Messwert |
| --- | --- |
| Datum, Firmware-Commit, Board | offen |
| Multimeter / angezeigte Akkuspannung | offen |
| Abschalt- und Wiederanlaufspannung | offen |
| Ruhestrom im Deep Sleep | offen |
| AP-Abschaltung nach Verbindung / Timeout | offen |
| Kamera, Bildrate, Schärfe | offen |
| Erwärmung bei Stream und ohne Abruf | offen |
